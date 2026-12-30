"""Clear, actionable errors for submission and background execution."""
import json
import subprocess
import urllib.error


def explain(exc):
    detail = str(exc).strip() or type(exc).__name__
    lower = detail.lower()
    if isinstance(exc, json.JSONDecodeError):
        return f'分镜 JSON 格式错误（第 {exc.lineno} 行、第 {exc.colno} 列）。请检查逗号、引号和括号，修正后重新提交。'
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)) or 'timed out' in lower or '超时' in detail:
        return '操作超时，任务是否已提交无法确认。请先查看 ComfyUI 队列和已有任务进度，确认后再续作或重新提交，避免重复生成。'
    if isinstance(exc, urllib.error.URLError) or any(x in lower for x in ('connection refused', '连接被拒绝', 'winerror 10061')):
        return 'ComfyUI 服务未启动或无法连接（127.0.0.1:8188）。请启动 ComfyUI 服务；如果已经启动，请检查服务状态和 8188 端口，确认可访问后再重试。'
    if any(x in lower for x in ('out of memory', 'cuda error: out of memory', '显存不足')):
        return '显存不足（'+detail[:300]+'）。请等待其他 GPU 任务结束、释放显存，并缩短每镜时长或降低工作流分辨率后重试。'
    if isinstance(exc, subprocess.CalledProcessError):
        return '视频处理或校验程序执行失败。请查看任务目录中的 render.log，检查视频和音频依赖；排除问题后使用继续命令。'
    if 'comfyui 正忙' in lower:
        return detail + '。请等待 ComfyUI 队列空闲后再试。'
    if '未找到任务' in detail or '无效任务号' in detail:
        return detail + '。请在原项目中使用回执里的 12 位任务号。'
    if '时长' in detail or '分镜' in detail or 'scene_id' in detail or 'duration' in detail:
        return detail + '。请检查每镜编号、时长和正文，修正后重新提交。'
    return detail[:500] + '。请查看任务目录中的 render.log 或检查相关配置；排除问题后再重试。'
