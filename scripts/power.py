"""One-shot shutdown owned by the worker holding the project render lock."""
import os
import sqlite3
import subprocess
import time
from contextlib import contextmanager, closing
from pathlib import Path

from svm_events import report


@contextmanager
def transaction(root):
    with closing(sqlite3.connect(root / ".power.sqlite")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS active (job TEXT, session TEXT, pid INTEGER, state TEXT, deadline REAL)")
        yield db


@contextmanager
def rendering(d, sid):
    with transaction(d.parent) as db:
        db.execute("DELETE FROM active")
        db.execute("INSERT INTO active VALUES (?,?,?,'off',0)", (d.name, sid, os.getpid()))
    try:
        yield
    finally:
        with transaction(d.parent) as db:
            db.execute("DELETE FROM active WHERE pid=?", (os.getpid(),))


def control(root, sid, action):
    missing = "本会话没有正在运行的分镜任务，未设置关机。"
    if not sid or not (root / ".power.sqlite").is_file():
        return missing
    with transaction(root) as db:
        row = db.execute("SELECT job,pid,state,deadline FROM active WHERE session=?", (sid,)).fetchone()
        if not row:
            return missing
        job, pid, state, deadline = row
        import ctypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x100000, False, pid)
        if not handle:
            return missing
        try:
            if kernel.WaitForSingleObject(ctypes.c_void_p(handle), 0) != 258:
                return missing
        finally:
            kernel.CloseHandle(ctypes.c_void_p(handle))
        prefix = f"任务 {job} · "
        if action == "cancel":
            db.execute("UPDATE active SET state='off', deadline=0")
            return prefix + "已取消关机。"
        if state == "countdown":
            return prefix + f"关机倒计时剩余 {max(0, int(deadline-time.monotonic()+0.999))} 秒。"
        if action == "arm" and state == "off":
            db.execute("UPDATE active SET state='armed'")
            state = "armed"
        if state == "armed":
            return prefix + "已设置完成后关机，成功后倒计时 60 秒。可发送 [分镜视频] 取消关机"
        return prefix + "未设置关机。"


def idle(api):
    queue = api("queue")
    return queue["queue_running"] == [] and queue["queue_pending"] == []


def shutdown():
    exe = Path(os.environ["SystemRoot"]) / "System32" / "shutdown.exe"
    subprocess.run([str(exe), "/s", "/t", "0"], check=True, creationflags=subprocess.CREATE_NO_WINDOW)


def finish(d, sid, api, ready):
    def enabled(db, state):
        return db.execute("SELECT 1 FROM active WHERE job=? AND session=? AND pid=? AND state=?",
                          (d.name, sid, os.getpid(), state)).fetchone() is not None

    def safe():
        return not (d / "stop.request").exists() and (d / "final.mp4").stat().st_size > 0 and idle(api)

    try:
        with transaction(d.parent) as db:
            if not enabled(db, "armed"):
                return
        if not ready or not safe():
            raise ValueError("成片通知、资源释放或空闲检查未通过")
        if not report(d, "power", f"任务 {d.name} 已完成，60 秒后关机。发送 [分镜视频] 取消关机 可取消。", sid=sid):
            raise ValueError("倒计时通知发送失败")
        deadline = time.monotonic() + 60
        with transaction(d.parent) as db:
            if not enabled(db, "armed"):
                return
            db.execute("UPDATE active SET state='countdown', deadline=?", (deadline,))
        while True:
            with transaction(d.parent) as db:
                if not enabled(db, "countdown"):
                    return
            if not safe():
                raise ValueError("检测到其他任务或停止请求")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(1, remaining))
        with transaction(d.parent) as db:
            if enabled(db, "countdown"):
                shutdown()
    except Exception as exc:
        report(d, "powererror", f"任务 {d.name} 已跳过关机。{str(exc)[:140]}", sid=sid)
