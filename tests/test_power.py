import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import power


class Power(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name) / "0123456789ab"
        self.d.mkdir()
        (self.d / "final.mp4").write_bytes(b"verified")
        self.sid = "ses_test"
        self.api = Mock(return_value=dict(queue_running=[], queue_pending=[]))
        self.shutdown = self.enterContext(patch.object(power, "shutdown"))
        self.report = self.enterContext(patch.object(power, "report", return_value=True))
        self.clock = self.enterContext(patch.object(power, "time"))
        self.now = 0
        self.clock.monotonic.side_effect = lambda: self.now
        self.clock.sleep.side_effect = self.advance
        self.enterContext(power.rendering(self.d, self.sid))
        self.assertIn("已设置", self.control("arm"))

    def advance(self, seconds):
        self.now += seconds

    def control(self, operation):
        return power.control(self.d.parent, self.sid, operation)

    def test_commands(self):
        import video
        menu = video.commands(self.d.name)
        for action in ["进度", "停止", "继续"]:
            self.assertIn(f"[分镜视频] {action} {self.d.name}", menu)
        for action in ["完成后关机", "取消关机", "关机状态"]:
            self.assertIn(f"[分镜视频] {action}", menu)
        for alias in ["状态", "取消", "续作", "恢复"]:
            self.assertIn(alias, menu)

    def test_complete(self):
        self.assertIn("没有正在运行", power.control(self.d.parent, "ses_other", "cancel"))
        self.assertIn("已设置", self.control("status"))
        power.finish(self.d, self.sid, self.api, True)
        self.assertEqual(self.now, 60)
        self.shutdown.assert_called_once_with()

    def test_cancel_during_countdown(self):
        def cancel(seconds):
            self.advance(seconds)
            self.assertIn("倒计时", self.control("status"))
            self.assertIn("取消", self.control("cancel"))
        self.clock.sleep.side_effect = cancel
        power.finish(self.d, self.sid, self.api, True)
        self.assertEqual(self.now, 1)
        self.shutdown.assert_not_called()

    def test_busy_at_deadline(self):
        self.api.side_effect = lambda _: dict(queue_running=[1] if self.now >= 60 else [], queue_pending=[])
        power.finish(self.d, self.sid, self.api, True)
        self.assertEqual(self.now, 60)
        self.shutdown.assert_not_called()

    def test_blockers(self):
        power.finish(self.d, self.sid, self.api, False)
        self.report.return_value = False
        power.finish(self.d, self.sid, self.api, True)
        self.report.return_value = True
        self.api.side_effect = OSError()
        power.finish(self.d, self.sid, self.api, True)
        self.api.side_effect = None
        (self.d / "stop.request").touch()
        power.finish(self.d, self.sid, self.api, True)
        self.assertEqual(self.now, 0)
        self.shutdown.assert_not_called()

    def test_resume_resets_request(self):
        with power.transaction(self.d.parent) as db:
            db.execute("DELETE FROM active")
        with power.rendering(self.d, self.sid):
            self.assertIn("未设置", self.control("status"))
            power.finish(self.d, self.sid, self.api, True)
        self.shutdown.assert_not_called()
