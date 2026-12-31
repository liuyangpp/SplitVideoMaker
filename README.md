# SplitVideoMaker

OpenCode 的本地分镜调度器。你提供一张首帧和逐镜正文，调度器负责验证、顺序提交、续帧、保留原声、合并和回报。在 OpenCode 选择 SVM Scheduler 即可直接调度，视频生成由 ComfyUI 执行。程序不启动、切换、卸载聊天模型或关闭 ComfyUI。无云端调用、独立 TTS 或外部音轨依赖。

**首次安装请先完成[环境配置](#安装与配置)**。已安装的用户可以直接[提交分镜](#一次上手)、[查看进度或续作](#任务操作)，或[更新已有安装](#更新已有安装)。

| 环节 | 输入与结果 |
| --- | --- |
| OpenCode | 分步发送分镜和首帧，或在同一条消息中发送，收到任务号后即可继续聊天 |
| 本地桥接 | 普通聊天转发到模型，视频请求按用户提供的镜号和秒数生成任务清单 |
| ComfyUI | 每次只渲染一段，以前段的有效尾帧作为下一段的首帧 |
| 本地合成 | 对齐画面和原声，验证帧数和音轨后生成 `final.mp4` |

## 一次上手

在 Windows 项目根目录双击 start-svm.bat 可直接进入新的 SVM 会话。安装时把仓库根目录的 start-svm.bat 复制到 OpenCode 项目根目录，启动器通过本机 OpenCode API 选择 svm/scheduler。

在项目中打开 OpenCode，选择 SVM Scheduler（svm/scheduler）。可以分步输入：先发送 [SVM]，按提示发送分镜文字，再单独发送一张首帧图片，收到图片后提交任务。输入过程中发送 [SVM] 取消输入可取消；分步输入保存在当前会话的内存中，插件重启后需重新开始。

要让每镜都使用同一句话，在同一会话分两次发送。先单独发送以下文字，省略分镜时长和附件。

~~~text
[SVM] 严格按照图片中女人的样貌和服饰
~~~

收到提示后，发送以下分镜并附一张首帧，也可下一条单独补图。

~~~text
第一镜2秒：她望向湖面。
第二镜3秒：她转身看向远山。
~~~

SVM 会把“严格按照图片中女人的样貌和服饰”原样加在这两镜各自的正文前。公共提示词仅用于本次输入。也可以写成 [SVM]（公共提示词），同一条消息接着写逐镜时长和描述。

也可以在同一条消息附加一张图片并发送以下内容。

```text
[SVM]
第一镜4秒：清晨的湖面，镜头缓慢前推。风吹过芦苇。旁白：“早上好。”
第二镜6秒：镜头向右平移，一只小船进入画面，传来划桨声。
```

如果先发送了 `[SVM]` 分镜但忘记附图，按提示在同一会话单独发送一张首帧图片，即会使用刚才的分镜提交任务。等待期间发送其他文字会取消这次待补图请求；重新发送分镜可开始新的请求。插件重启后需重新发送分镜。

精确原文推荐使用 JSON。prompt 内部的引号、空格、换行和时间表达均原样传递。台词直接写在 prompt 中。每镜的 duration 为秒数。

```text
[SVM] {"shots":[{"scene_id":1,"duration":3,"prompt":"远景，水面泛起波纹。"},{"scene_id":2,"duration":5,"prompt":"镜头拉远。旁白：“出发吧。”"}]}
```

- 输入可用 PNG、JPEG、WebP 静态图，单张最多 20 MiB、4000 万像素，宽高比约 1:3 至 3:1。校正方向，白底处理透明区域，按约 40 万像素和 32 倍数缩放。
- 中文支持“每镜10秒，第一镜：湖面 第二镜：远山”和“分镜 1 (0-2s): 湖面 分镜 2 (2-5s): 远山”。正文含复杂数字、时间或镜号时用 JSON，避免把正文解析成标记。多镜请明确分镜边界。
- 每秒 24 帧，按最近帧取整，单镜至少两帧，单任务最多 600 秒。超过 60 秒的单镜按工作流上限均分，沿用同一镜号和原文。60 秒是逻辑上限，显存不足时请主动缩短每镜。
- 首镜使用上传首帧，后续镜头使用前一段有效尾帧。H3 会向上对齐采样帧数。成片裁去多余帧和跨镜重复帧，起始四帧做过渡，音频同步裁切。H3 原生生成对白和环境音，语言、台词逐字准确性、人物一致性与口型均取决于生成模型。不会自动补写或补配音。短镜请为台词留出首尾余量。建议直接写“旁白”并用引号标注台词，过长的说话方式说明有时会被模型念出来。

## OpenCode 调度器

将 opencode-plugin/index.ts 放到项目 .opencode/plugins/splitvideo-control/index.ts。将 opencode-plugin/opencode.json 的 providers.svm 合入项目 opencode.json，保留其他配置。插件在本机 127.0.0.1:18089 提供 OpenCode 回执接口。选择 svm/scheduler 后，插件直接处理 [SVM] 指令，回执服务只展示执行结果和后台通知。普通聊天切回日常使用的模型。使用 SVM Scheduler 时无需手动选择或调用 SplitVideoMaker skill，但必须保留 .opencode/skills/SplitVideoMaker 目录：插件需要调用其中的脚本。启动 ComfyUI 并确认 local.json 中的媒体 Python 可用即可新建任务。

要在选择 SVM 时自动显示用法，可启动后台监听器 `scripts/guide_watcher.py`，并将它加入当前用户的 Windows 登录启动项。它监听本机 OpenCode 的模型切换事件，每个会话最多显示一次；任务提交后不再重复显示。用法消息会留在聊天记录中。

```powershell
$watcher = (Resolve-Path '.opencode/skills/SplitVideoMaker/scripts/guide_watcher.py').Path
$pythonw = (Get-Command pythonw.exe).Source
$launch = '"' + $pythonw + '" -B "' + $watcher + '"'
Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name SVMGuide -Value $launch
Start-Process -FilePath $pythonw -ArgumentList '-B', ('"' + $watcher + '"') -WindowStyle Hidden
```

新任务成功提交后，当前 OpenCode 会话自动命名为 `SVM-` 加视频任务号，例如 `SVM-d31fb39c3cdc`，与回执中的任务号一致。查询、停止、续作和提交失败不会改名。同一会话提交新任务时，名称更新为新任务号。改名失败不影响已提交任务，回执会提示手动改名。

恢复任务的标准指令为 `[SVM] 继续 任务号`，兼容旧称“续作”。恢复只读取已有工作流并连接 ComfyUI，不再探测聊天模型端口。

将下列示例中的编号换成回执里的 12 位任务号。每条单独发送。

```text
[SVM] 进度 0123456789ab
[SVM] 停止 0123456789ab
[SVM] 继续 0123456789ab
[SVM] 合成 0123456789ab
```

运行时每段完成会回报段数、镜号和累计时长。最后一段完成后需要合成校验，最终通知含本地链接和完整路径。手机不能直接访问电脑的 file 链接。OpenCode V2 通知依赖本机服务和会话记录，服务离线时查看 status.txt 和 progress.log。每个项目仅允许一个执行器持锁。停止只针对本任务的 prompt_id 和输出标记。已经进入最终编码时可能先完成编码。

续作先核对输入摘要、完成记录、ComfyUI 历史和队列。有记录则找回成片或等待，已校验的分段跳过。确认渲染失败或片段校验失败后最多自动再试一次。网络异常可手动续作，历史与队列都已丢失时可能重新渲染该段。合成只用于新版已齐备分段，成功后覆盖 final.mp4。任务结束只在运行、等待队列同时为空时请求 /free，端口保留。显存释放异步生效。

## 安装与配置

### 1. 项目

Windows、Python 3.11+、OpenCode V2、已启动的 ComfyUI 和具备 PyAV、Pillow、NumPy 的媒体 Python。将本版本放在项目的 .opencode/skills/SplitVideoMaker，保留脚本目录结构。先在希望保存视频的项目根目录打开 PowerShell。已有安装时请跳至[更新已有安装](#更新已有安装)。

```powershell
git clone https://github.com/liuyangpp/SplitVideoMaker.git .opencode/skills/SplitVideoMaker
```

复制配置模板。后续代码块请在同一个 PowerShell 窗口运行。

```powershell
$skill = '.opencode/skills/SplitVideoMaker'
$video = "$skill/scripts/video.py"
if (-not (Test-Path "$skill/local.json")) { Copy-Item "$skill/local.example.json" "$skill/local.json" }
```

### 2. 本机服务（可选桥接模式）

编辑 local.json。python 填安装了 av、numpy 和 Pillow 的解释器绝对路径。合成直接使用 PyAV 调用 FFmpeg 库。model_port 默认 18088，bridge_port 默认 8080，两者必须不同。ComfyUI 使用 127.0.0.1:8188。如 /system_stats 不含 --input-directory 或 --output-directory，用 comfy_input 和 comfy_output 分别指定 ComfyUI 的绝对交接目录。这两个字段不改变项目输出位置。

```powershell
# 检查本地配置和媒体依赖
$cfg = Get-Content "$skill/local.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$py = $cfg.python
& $py -B -c "import av, numpy, PIL"
# 仅在缺少依赖时运行下一行
# & $py -m pip install av numpy Pillow

# 检查 ComfyUI 和工作流
Invoke-RestMethod 'http://127.0.0.1:8188/queue'
python -B $video check

# 以下为可选的旧版聊天桥接配置
Invoke-RestMethod "http://127.0.0.1:$($cfg.model_port)/v1/models"
Invoke-RestMethod 'http://127.0.0.1:8188/queue'
python -B $video check

# 桥接将占用当前终端，另开一个终端进行后续操作
python -B "$skill/scripts/bridge.py"
```

已启动桥接时无需重复运行。将 OpenCode 的兼容提供商 baseURL 设置为 http://127.0.0.1:8080/v1，选用与实际模型一致的别名并启用图片输入。桥接仅监听回环地址。普通聊天转发至模型，分镜指令由程序直接解析。RTX 4060 8 GB 推荐聊天模型常驻 CPU，渲染时不并发请求模型。使用 GPU 模型仍需自行留出空间。

如果本地模型已经占用 8080，可把 `model_port` 改为 8080、`bridge_port` 改为 8081，OpenCode 的 `baseURL` 也要改成 `http://127.0.0.1:8081/v1`。不要把桥接上游指向桥接自身。请使用允许本机免密访问的模型接口，保留回环监听。

在第二个终端进入同一项目根目录，重新设置变量并验证转发。随后在 OpenCode 中打开该项目并选择 `SplitVideoMaker` 技能。第一次测试建议只做两个短镜头。

```powershell
$skill = '.opencode/skills/SplitVideoMaker'
$video = "$skill/scripts/video.py"
$cfg = Get-Content "$skill/local.json" -Raw -Encoding UTF8 | ConvertFrom-Json
Invoke-RestMethod "http://127.0.0.1:$($cfg.bridge_port)/v1/models"
```

### 3. 配置 ComfyUI

仓库提供 [API 工作流](scripts/workflow.json)，不包含模型权重。先确认 ComfyUI 能找到下列工作流中配置的文件。若本机文件名或子目录不同，请同步调整对应节点的输入值。

| 节点 | 用途 | 工作流中的文件名 |
| --- | --- | --- |
| `127` | 视频生成模型 | `minimax_h3_fused_refdelta_r1024_turbo8_mystic07_int8_convrot.safetensors` |
| `128` | MiniMax 文本编码器 | `qwen3vl_32b_heretic_minimax_h3_nvfp4.safetensors` |
| `119` | 视频 VAE | `minimax_h3_video_vae_int8_convrot.safetensors` |
| `120` | 原声音频 VAE | `minimax_h3_audio_vae_fp32.safetensors` |

内置工作流依赖 MiniMaxH3ImageToVideo、MiniMaxH3SigmaShift、MiniMaxChunkFeedForward、H3SLAAttention、LoadImage、VAEDecodeAudio、CreateVideo 等节点。采样器 125 的联合潜变量同时连接视频和音频解码器，906 音频连接 130，最终 92 保存有声 MP4。

用下面的命令检查内置工作流依赖。输出的每一行都是本机尚未注册的节点类型。没有输出仅代表节点类型齐全，仍需检查权重文件并试渲染。

```powershell
$graph = Get-Content "$skill/scripts/workflow.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$nodes = (Invoke-RestMethod 'http://127.0.0.1:8188/object_info').PSObject.Properties.Name
$graph.PSObject.Properties.Value.class_type | Sort-Object -Unique | Where-Object { $_ -notin $nodes }
```

### 4. 自定义工作流

仅使用信任的本地 ComfyUI API 格式 JSON。在 local.json 增加 workflow 绝对路径和 mapping 对象，例如下面的映射。键值必须指向实际存在且连接到输出端的 节点ID.字段名。

```json
{"prompt":"1.value","image":"905.image","seconds":"133.value","seed":"129.noise_seed","width":"131.width","height":"131.height","output":"92.filename_prefix"}
```

prompt、image、output 必填，seconds 和 frames 二选一。seed、width、height 可选。工作流需接收单张输入图文件名，输出指定前缀的 24 fps 有声 MP4，支持多一帧续接。直接使用 frames 时工作流自行处理网格对齐。修改后重启桥接，新任务使用新快照。check 检查连接和映射，真实节点、权重与显存仍需短片实测。

例如，工作流中提供正文的节点从 `1` 改成 `777`，输入字段仍为 `value`，就把 `mapping.prompt` 改成 `777.value`，同时确认工作流内部连线也使用新节点。映射只负责填值，不会替你重连工作流。可先在 ComfyUI 中手动运行一次，确认能导出有声 MP4，再导出 API 格式。

## 文件与故障定位

以任务号 `0123456789ab` 为例，输出路径相对于发起请求的项目根目录。

```text
SplitVideoMaker/0123456789ab/
  request.json       用户原始输入
  storyboard.json    各段镜号、提示词、帧数
  profile.json       本次任务的工作流、映射、种子和素材摘要
  reference.png      标准化后的首帧
  0.json / 0.mp4     第一个请求的工作流、任务 ID 和对应片段
  0.png / 0.ok       有效尾帧和校验记录
  status.txt         当前状态或最终结果
  progress.log       各阶段进度
  render.log         后台执行日志
  final.mp4          校验通过的有声成片
```


任务在当前项目的 SplitVideoMaker/任务号 下。会话按本机 OpenCode 记录识别，没有会话时使用技能安装项目。任务目录包含 request.json、storyboard.json、profile.json、首帧、分段图与视频、工作流请求、校验摘要、进度、通知、日志和 final.mp4。ComfyUI 服务交接时需要临时输入图和输出 MP4，正常取回后清理。旧任务留在原目录。不要公开提交素材、local.json、会话信息或任务日志。

- 无回执时检查调度器 18089、ComfyUI 8188 端口和附件是否在同一条消息。缺图或格式冲突会拒绝提交。
- 卡在渲染时检查任务目录的 render.log 和对应镜号 JSON 中的 id。先检查 /queue 与 /history，再决定是否续作。
- 没有音轨时检查音频 VAE 和 CreateVideo 的 audio 连接。缺失、异常或完全静音的音轨不会作为有声成片通过校验。
- 查询不调用模型。原生工具模式也可通过脚本使用当前会话附件，必须传实际会话号，禁止猜测。

```powershell
python -B $video create '第一镜3秒：湖面。第二镜3秒：远山。' --image 'D:/images/first.png' --wait
python -B $video create '第一镜3秒：湖面。' --session ses_实际会话号
python -B $video status 0123456789ab
python -B $video stop 0123456789ab
python -B $video resume 0123456789ab
python -B $video merge 0123456789ab
python -B -m unittest discover -s "$skill/tests"
$py = (Get-Content "$skill/local.json" -Raw | ConvertFrom-Json).python
& $py -B "$skill/tests/verify_job.py" './SplitVideoMaker/0123456789ab'
```

## 更新已有安装

先等正在执行的任务结束，退出桥接后再更新。若 `git status` 显示本地代码有改动，请先保留改动，避免覆盖自定义工作流。以下命令只允许快进更新。

```powershell
$skill = '.opencode/skills/SplitVideoMaker'
git -C $skill status --short
git -C $skill pull --ff-only
python -B "$skill/scripts/video.py" check
python -B "$skill/scripts/bridge.py"
```

升级后，将新版 opencode-plugin/index.ts 复制到项目 .opencode/plugins/splitvideo-control/index.ts，并按上文合并 SVM provider 配置，然后重启 OpenCode。命令前缀已从 `[分镜视频]` 改为 `[SVM]`，旧前缀不再识别。请保留 skill 目录及其中脚本，无需在 SVM Scheduler 会话中手动调用 skill。

从旧版升级时，请保留自己的 `local.json` 并对照 `local.example.json` 补齐端口。旧版的 `output` 不再决定新任务位置。旧任务不自动迁移。新版需要首帧和有声工作流，不用旧版 TTS 补声。

**发布注意事项**　仓库只提供配置模板和通用工作流。技能自己的忽略规则不影响外层项目。若外层项目也使用 Git，请把 `/SplitVideoMaker/` 加到外层项目的 `.gitignore`，并检查是否已有跟踪文件，避免提交生成素材、提示词和会话记录。

详见 [验收目标](GOAL.md)、[进度与恢复](PROGRESS.md)、[参考项目](REFERENCES.md)。

### 运行中的聊天命令

新建和续作的回执会带上本次任务的命令清单。发送时每条命令单独占一条消息。

- [SVM] 进度 0123456789ab（也可用状态）
- [SVM] 停止 0123456789ab（也可用取消）
- [SVM] 继续 0123456789ab（也可用续作、恢复）
- [SVM] 完成后关机
- [SVM] 关机状态
- [SVM] 取消关机

前三条使用回执中的任务号。关机默认关闭，仅对当前会话正在执行的这一次任务有效，续作需重新设置。成片通过帧数、时长、音轨检查，ComfyUI 接受空闲释放请求，OpenCode 接受完成和倒计时通知后，后台计时 60 秒。倒计时中可取消，任务失败、停止、队列变忙或检查异常时跳过关机。Windows 关机请求不强制关闭应用，未保存的文件可能阻止关机。
