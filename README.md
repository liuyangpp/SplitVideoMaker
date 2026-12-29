# SplitVideoMaker

OpenCode 分镜视频技能。由当前多模态模型规划镜头，本机 ComfyUI 负责渲染。支持图片首帧、尾帧续接、中文合成配音与后台进度查询。

## 环境与安装

在 Windows 的 OpenCode 项目根目录执行以下命令。已安装时直接进入技能目录维护，不要重复克隆。

    git clone https://github.com/liuyangpp/SplitVideoMaker.git .opencode/skills/SplitVideoMaker
    python -B .opencode/skills/SplitVideoMaker/scripts/video.py check

- 需要 Python 3、Windows PowerShell、中文 SAPI 语音，以及安装了 PyAV、Pillow 和 NumPy 的 ComfyUI Python 环境。默认使用当前 Python，成片保存在用户目录的 Videos/SplitVideoMaker。复制 local.example.json 为 local.json 后填写本机 Python 和输出目录的绝对路径。环境变量 SPLIT_VIDEO_PYTHON、SPLIT_VIDEO_OUTPUT 可覆盖配置。
- 启动本机 ComfyUI，端口 8188，启动参数需包含 --input-directory 和 --output-directory。按 scripts/workflow.json 安装对应 MiniMax H3 模型和节点。仓库不含权重。
- 本地附件读取适配 OpenCode V2 的 session_message 存储格式。其他版本可以使用 --image 指定本地图片。
- 选择能调用终端工具的图片输入模型，在 OpenCode 加载 SplitVideoMaker。技能本身不依赖额外的语言模型服务。

## 使用

上传一张图片并发送“使用 SplitVideoMaker，生成 8 秒视频。第一镜 4 秒，红船靠岸，旁白：“到家了。”第二镜 4 秒，沿水面缓慢拉远。”实际台词请用中文双引号。完整命令见 [SKILL.md](SKILL.md)。

任务目录包含分镜、片段、参考图与成片，请勿提交到仓库。用 status 查看状态，merge 会覆盖原任务的 final.mp4。语音为单一中文合成音色，不保证口型同步。

## 日常维护

在项目的 .opencode/skills/SplitVideoMaker 目录执行以下命令。先同步再修改，提交前检查变更。

    git pull --ff-only
    git status --short
    git diff
    git add SKILL.md README.md scripts
    git diff --cached
    git commit -m "更新分镜逻辑"
    git push

测试时先执行 python -B scripts/video.py check，然后用短片验证生成、续接、进度与音轨。不要将密钥、个人附件或数据库加入版本库。

## 时长与分镜

时间区间优先，例如“总时长50秒，每段分镜10秒”，依次标注 0-10s、10-20s、20-30s、30-40s、40-50s，得到5镜，每镜240帧。总时长和每镜时长只用于校验，冲突时停止提交。使用“一镜到底”或“第一镜60秒”指定单镜。没有明确镜数和镜头描述时，按节奏自动规划。

每段成片最长60秒（24 fps，1440帧）。超过上限的镜头均分为连续段，跨段继承上一段尾帧。底层模型会补齐帧数，合成时按计划裁剪。单次总长仍为10分钟。长镜头需要更多显存和内存，实际能力取决于本机 ComfyUI 和模型。用 python -B tests/test_timing.py 离线验证解析。

## 停止任务

在项目根目录替换为自己的12位任务号：

    python -B .opencode/skills/SplitVideoMaker/scripts/video.py stop 0123456789ab
    python -B .opencode/skills/SplitVideoMaker/scripts/video.py status 0123456789ab

也可在 OpenCode 里说“使用 SplitVideoMaker 停止任务 0123456789ab”。仅适用于新版启动的后台任务。停止请求在工作进程检查时生效，已完成片段保留。渲染期间只撤销本任务的队列项或指定 prompt_id 中断；需要 ComfyUI 支持按 prompt_id 中断。语音和视频编码过程中需等待当前步骤结束。

新版工作进程确认停止后，若 ComfyUI 没有运行中或排队中的任务，会通过 /free 请求卸载模型并释放缓存，保留 8188 服务。释放异步执行，进度记录会显示是否已请求、跳过或未确认。再次生成时需重新加载模型。
