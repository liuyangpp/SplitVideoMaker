# SplitVideoMaker

在 **Windows** 上用 OpenCode 规划分镜，用本机 ComfyUI 渲染连续镜头，最后合成带可选中文配音的 MP4。可以从文字开始，也可以上传一张图片作为第一帧。

**已经安装？** 打开安装了技能的 OpenCode 项目，选择能调用终端工具的模型，发送下面这条消息。第一次建议先做 6 秒短片。

```text
使用 SplitVideoMaker 生成 6 秒视频。
第一镜 3 秒，清晨的湖面上，一艘红色小船缓慢向右移动。旁白：“出发了。”
第二镜 3 秒，镜头跟随同一艘红船向右，水面泛起涟漪，保持晨光和船身颜色不变。
```

收到 **12 位任务号** 后，可以离开聊天界面等待后台渲染。保留 ComfyUI 和工作进程运行，完成后打开任务目录里的 **`final.mp4`**。

[安装与配置](#安装与配置) · [提示词示例](#提示词示例) · [时长规则](#时长规则) · [查询和停止](#查询和停止) · [命令行](#命令行) · [输出文件](#输出文件) · [常见问题](#常见问题) · [更新与测试](#更新与测试)

## 安装与配置

### 1. 准备运行环境

| 组件 | 要求 |
| --- | --- |
| Windows | 当前脚本使用 `msvcrt` 文件锁和 Windows 后台进程。中文配音还需要 Windows PowerShell 与中文 SAPI 语音。 |
| OpenCode | 在项目中加载 [SKILL.md](SKILL.md)。模型需要能运行终端命令。需要看图规划时，选择支持图片输入的模型。 |
| Python | 建议使用 Python 3.10 或更高版本。命令行需要能执行 `python`。负责图片和视频处理的解释器需安装 `av`、`Pillow`、`numpy`。 |
| ComfyUI | 与技能运行在同一台电脑，使用 `http://127.0.0.1:8188`。需要支持下方工作流及按 `prompt_id` 中断任务。 |
| Git | 用于安装和后续更新。直接使用命令行脚本时可以不启动 OpenCode。 |

技能不绑定聊天模型，也不要求另开 llama-server。**渲染工作流有独立的模型依赖**，只切换 OpenCode 里的聊天模型不会改变 ComfyUI 的渲染模型。

### 2. 安装到 OpenCode 项目

在 PowerShell 中进入你平时用 OpenCode 打开的项目根目录。下面使用示例路径，请替换为自己的项目目录。

```powershell
Set-Location 'D:\MyProject'
git clone https://github.com/liuyangpp/SplitVideoMaker.git .opencode/skills/SplitVideoMaker
$skill = '.opencode/skills/SplitVideoMaker'
$video = "$skill/scripts/video.py"
```

已安装的用户请看[更新与测试](#更新与测试)。后续命令均从项目根目录执行。重新打开 PowerShell 后，请重新设置 `$skill` 和 `$video`。

### 3. 配置 ComfyUI

仓库提供 [API 工作流](scripts/workflow.json)，不包含模型权重。先确认 ComfyUI 能找到下列工作流中配置的文件。若本机文件名或子目录不同，请同步调整对应节点的输入值。

| 节点 | 用途 | 工作流中的文件名 |
| --- | --- | --- |
| `127` | 视频生成模型 | `minimax_h3_fused_refdelta_r1024_turbo8_mystic07_int8_convrot.safetensors` |
| `128` | MiniMax 文本编码器 | `qwen3vl_32b_heretic_minimax_h3_nvfp4.safetensors` |
| `119` | 视频 VAE | `minimax_h3_video_vae_int8_convrot.safetensors` |
| `120` | 工作流保留的音频 VAE 节点，当前旁白由 SAPI 合成 | `minimax_h3_audio_vae_fp32.safetensors` |

渲染器会从 ComfyUI 的 `/system_stats` 读取启动参数，再通过本地文件系统传递首帧和取回视频。**请显式传入 `--input-directory` 和 `--output-directory`，使用绝对路径**。若已有 ComfyUI 启动器，在原启动参数中设置即可，不要同时启动两个 8188 服务。

例如，在另一个 PowerShell 窗口运行以下命令，按实际安装路径修改：

```powershell
Set-Location 'D:\ComfyUI'
& '.\.venv\Scripts\python.exe' '.\main.py' --listen 127.0.0.1 --port 8188 --input-directory 'D:\ComfyUI\input' --output-directory 'D:\ComfyUI\output'
```

在项目窗口检查启动参数及工作流节点。第二条检查会列出当前 ComfyUI 缺少的节点类型，包括图生视频和尾帧续接需要的 `LoadImage`。

```powershell
(Invoke-RestMethod 'http://127.0.0.1:8188/system_stats').system.argv
$nodes = (Invoke-RestMethod 'http://127.0.0.1:8188/object_info').PSObject.Properties.Name
$graph = Get-Content "$skill/scripts/workflow.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$required = @($graph.PSObject.Properties.Value.class_type) + 'LoadImage'
$required | Sort-Object -Unique | Where-Object { $_ -notin $nodes }
```

重点检查 `MiniMaxH3ImageToVideo`、`MiniMaxH3SigmaShift`、`MiniMaxChunkFeedForward`、`H3SLAAttention` 和 `ResolutionSelector`。没有输出表示节点类型齐全，模型文件和显存是否足够还要通过短片验证。修改工作流时请保留脚本引用的节点编号。

### 4. 配置 Python 和成片目录

默认使用运行脚本的 Python，成片写入当前用户的 `Videos\SplitVideoMaker`。若想使用 ComfyUI 虚拟环境或自定义输出目录，首次安装时复制配置模板：

```powershell
if (-not (Test-Path "$skill/local.json")) {
    Copy-Item "$skill/local.example.json" "$skill/local.json"
}
# 用文本编辑器打开 $skill/local.json 并按下方示例修改
```

将路径换成本机实际值。JSON 中可用正斜杠，`output` 是技能保存任务和成片的目录，与 ComfyUI 临时输出目录分开。

```json
{
  "python": "D:/ComfyUI/.venv/Scripts/python.exe",
  "output": "D:/Videos/SplitVideoMaker"
}
```

配置优先级为环境变量 `SPLIT_VIDEO_PYTHON`、`SPLIT_VIDEO_OUTPUT`，其次是 `local.json`，最后是默认值。`local.json` 已被 Git 忽略。切换输出根目录后，旧任务需切回原目录才能查询或合成。

用配置中的解释器检查依赖。缺包时再执行安装命令。

```powershell
$py = (Get-Content "$skill/local.json" -Raw -Encoding UTF8 | ConvertFrom-Json).python
& $py -c "import av, PIL, numpy; print('Media dependencies OK')"
# 仅缺少依赖时执行
# & $py -m pip install av Pillow numpy
python -B $video check
```

看到 `ComfyUI running 0 pending 0` 表示解释器路径存在、队列可访问且空闲。`check` 不会加载模型，也不会生成视频。

## 提示词示例

### 上传图片作为首帧

把图片和指令放在**同一条用户消息**中。图片用于第一段，后续段使用上一段实际保留的末帧。为了减少画面跳变，请写清主体外观、动作方向和光线变化。

```text
使用 SplitVideoMaker，以这次上传的图片作为首帧，制作 8 秒视频。
第一镜 4 秒，保持原图构图，红船向画面右侧缓慢漂移，水面出现细小波纹。
第二镜 4 秒，继续跟随红船向右，镜头轻轻拉远，保持船身颜色和远山轮廓。
全片静音。
```

- 每次一张静态 PNG、JPEG 或 WebP，最大 20 MiB、4000 万像素，宽高比约 1:3 至 3:1。
- 图片会校正方向、铺白透明区域，并按近似原比例缩放到约 40 万像素，宽高对齐 32。保留原图请另存备份。
- 终端脚本通过当前会话最后一条用户消息读取附件，依赖 OpenCode V2 的本机数据库格式。若模型无法取得会话号或附件，请改用 `--image`。
- 尾帧续接能减少突变，不能保证人物、服饰和背景在长视频里始终一致。

### 指定每镜 10 秒，共 50 秒

```text
使用 SplitVideoMaker 生成 50 秒视频，每段分镜 10 秒。
分镜 1 (0-10s)：清晨，镜头从岸边芦苇缓缓抬起，展现湖面。
分镜 2 (10-20s)：同一片湖面，一艘红船从左侧驶入。
分镜 3 (20-30s)：镜头向右跟随红船，水面留下细长波纹。
分镜 4 (30-40s)：红船减速靠近木码头，保持晨光方向。
分镜 5 (40-50s)：镜头拉远，红船停靠，远山与湖面同框。
```

上例解析为 **5 镜，每镜 240 帧，合计 1200 帧**。时间区间应从 0 开始，连续、不重叠。不要在同一条提示词里给出相互矛盾的总时长和逐镜时长。

### 中文台词、旁白与静音

```text
使用 SplitVideoMaker 制作 10 秒视频。
第一镜 5 秒，女孩站在码头望向湖面。台词：“今天的风真轻。”
第二镜 5 秒，镜头转向水面上的倒影。旁白：“小船慢慢离开了岸边。”
```

将台词放在对应镜头内，用中文双引号包住。标题、路牌等不需要朗读的文字尽量不用引号。没有识别到台词时输出无声视频。要强制静音，请写 `全片静音`。

配音使用 Windows 中文 SAPI 单一音色，不区分角色，不做精准口型同步。脚本会尝试加快语速，仍放不下时会提示缩短台词或延长分镜。请播放 `final.mp4` 检查声音，原始分段不包含最终配音。

## 时长规则

| 指令 | 计划结果 |
| --- | --- |
| `总时长6秒，第一镜1秒，第二镜2秒，第三镜3秒` | 3 镜，分别为 1、2、3 秒 |
| `总时长10秒，每镜3秒` | 4 镜，最后一镜 1 秒 |
| `30秒，5个分镜` | 每镜 6 秒 |
| `60秒一镜到底` | 1 个 60 秒渲染段 |
| `第一镜61秒` | 同一镜头分成两个 30.5 秒的连续段 |

**镜头**是故事中的画面单元，**渲染段**是一次 ComfyUI 任务。每段成片最多 60 秒，超长镜头会均分为多个连续段。单次任务总长最多 10 分钟。成片为 24 fps，按帧取整。底层模型可能补帧，合成时会按计划裁剪并处理接缝。

只写总时长时会按描述与节奏规划。若希望单镜，请明确写“一镜到底”。**60 秒是程序上限，不代表显卡一定能完成单段 60 秒渲染。** 长镜头容易增加内存和显存占用，建议先试 3～5 秒。

## 查询和停止

以下 `0123456789ab` 是示例，请换成提交任务时返回的 **12 位十六进制任务号**。它与 OpenCode 的 `ses_...` 会话号、ComfyUI 的 `prompt_id` 不同。

| 操作 | 在 OpenCode 中发送 |
| --- | --- |
| 查询进度 | `使用 SplitVideoMaker 查询任务 0123456789ab 的进度` |
| 停止任务 | `使用 SplitVideoMaker 停止任务 0123456789ab` |
| 重新合成 | `使用 SplitVideoMaker 重新合成任务 0123456789ab` |

1. **已提交**表示任务已登记。查看进度时只查询一次，不要重复提交相同提示词。
2. **已请求停止**表示停止标记已写入。工作进程会检查标记，按任务号和渲染标记核对归属，仅撤销对应队列项或中断对应 `prompt_id`。配音或编码中可能需要等待当前步骤结束。
3. **已停止**后保留已完成片段。若 ComfyUI 队列空闲，脚本会向 `/free` 请求卸载模型并释放缓存，**保留 8188 服务**。释放异步完成，下次渲染会重新加载模型。还有其他运行或排队任务时跳过卸载。
4. **已完成**后打开 `final.mp4`。只有所有片段齐全时才能重新合成。`merge` 不补渲染缺失片段，成功时会覆盖原成片，请先备份。

停止功能需要正在运行的新版工作进程。已经退出的进程无法响应停止标记。当前没有断点续渲染命令。

## 命令行

在项目根目录执行。下列生成命令是不同用法，**一次选一条**。同一输出目录一次仅运行一个生成或合成任务。ComfyUI 已有任务时，脚本可能拒绝提交。

```powershell
$video = '.opencode/skills/SplitVideoMaker/scripts/video.py'
python -B $video check

# 文生视频，默认后台运行
python -B $video create '第一镜3秒，湖面起雾。第二镜3秒，晨光穿透薄雾。'

# 本地图片作为首帧
python -B $video create '第一镜4秒，红船缓慢向右移动。' --image 'D:\Pictures\boat.png'

# 从当前 OpenCode 会话的最后一条用户消息读取图片
python -B $video create '第一镜4秒，保持原图构图，镜头缓慢推进。' --session 'ses_替换为真实会话号'

# 前台运行，等待任务结束
python -B $video create '第一镜3秒，阳光照亮山谷。' --wait
```

`--image`、`--session` 和从标准输入读取原始图片字节的 `--stdin-image` 互斥。直接使用命令行时，建议写完整分镜，脚本不会额外调用语言模型补写细节。

```powershell
$job = '0123456789ab'
python -B $video status $job
# 仅在需要停止时执行
python -B $video stop $job
python -B $video status $job
# 仅在所有分段齐全并已备份旧成片时执行
python -B $video merge $job
```

## 输出文件

每个任务独立保存在 `<输出根目录>/<任务号>/`。根据输入和任务状态，目录中可能有以下文件。

| 文件 | 用途 |
| --- | --- |
| `final.mp4` | 成片，H.264 视频，有配音时包含 AAC 音轨 |
| `request.json`、`storyboard.json` | 输入描述、每段镜头编号、帧数和提示词 |
| `status.txt`、`render.log` | 最近状态和后台工作进程日志 |
| `reference.png` | 处理后的首帧图片，仅图生视频生成 |
| `0.json`、`1.json` 等 | 每次提交的工作流和 ComfyUI 任务 ID |
| `0.mp4`、`0.png` 等 | 原始片段和该段实际保留的末帧，从 0 编号 |
| `speech-ready.json`、`voice-*.wav` | 配音时间安排和语音文件 |
| `stop.request` | 已发出停止请求的标记 |

输出文件可能包含私人图片、完整提示词与音频。建议把输出目录放在 Git 仓库之外，不要提交 `local.json`、OpenCode 数据库或个人素材。

## 常见问题

| 现象 | 处理方式 |
| --- | --- |
| OpenCode 找不到技能 | 核对项目根目录下的 `.opencode/skills/SplitVideoMaker/SKILL.md`，重新加载项目。模型还需要有终端工具权限。 |
| `check` 连接失败 | 确认本机 ComfyUI 已启动，打开 [队列接口](http://127.0.0.1:8188/queue) 检查端口。 |
| 提示找不到输入或输出目录 | 检查 `/system_stats` 返回的 `argv`。两个目录参数要分别写成参数名、空格、路径。 |
| 节点校验失败 | 对照 `workflow.json` 检查模型名称、节点类型和输入选项。`check` 成功不代表工作流能运行。 |
| 未收到图片 | 在同一条消息中只附一张图，或使用 `--image` 和本地绝对路径。 |
| 音轨缺失或报 `Chinese voice missing` | 播放成片而非分段。检查台词引号、是否写了静音指令，以及 Windows 是否安装简体中文 SAPI 语音。 |
| 分段数量超出预期 | 核对 `storyboard.json` 的 `scene` 和 `frames`。同一镜头超过 60 秒会拆段。旧任务保留创建时的计划。 |
| 渲染中断、显存不足 | 先查看 `status.txt`、`render.log` 和 ComfyUI 控制台。缩短单镜时长，确认队列空闲后再提交。 |
| 停止后显存暂未下降 | 查看状态是否显示已请求、跳过或未确认。检查是否有其他任务，资源释放不会关闭 ComfyUI。 |
| 任务号找不到 | 检查任务号是否为 12 位，以及当前 `output` 配置是否与创建任务时一致。 |

## 更新与测试

等待渲染结束后，在项目根目录运行。若 `git status` 显示本地修改，请先保存自己的改动。

```powershell
$skill = '.opencode/skills/SplitVideoMaker'
git -C $skill status --short
git -C $skill pull --ff-only
python -B "$skill/tests/test_timing.py"
python -B "$skill/tests/test_stop.py"
python -B "$skill/scripts/video.py" check
```

前两项测试离线检查时间解析、定向停止及空闲时的资源释放逻辑，不会启动真实渲染。更新后建议再生成一段短片，核对分镜衔接、配音和任务状态。
