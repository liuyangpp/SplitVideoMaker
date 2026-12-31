---
name: SplitVideoMaker
description: 在 OpenCode 中将用户提供的逐镜原文和唯一首帧交给本地 ComfyUI，保留工作流原声，查询、停止、续作或合成项目内的任务。
---

# 本地分镜调度

在 OpenCode 插件中，单独发送 [SVM] 加无时长文字可设置本次公共提示词。提示用户随后发送逐镜时长、描述和首帧。解析器自动将公共提示词加到每镜开头，避免重复添加。

只负责调度。用户必须附一张首帧和逐镜提示词、时长。缺失时说明缺少什么。禁止自行生成、改写、翻译、扩写或补全提示词。对白和环境声属于原文。不要启动、停止或切换模型和 ComfyUI，不调用 TTS，不上传文件。只讨论方案时不要运行。

使用项目内的 .opencode/skills/SplitVideoMaker/scripts/video.py。项目启用原生命令插件时，带有 [SVM_RESULT] 的消息已经执行，直接展示结果。收到提交回执就报告任务号，不要再调用脚本。SVM_EVENT 只展示通知原文和链接，禁止执行工具。

原生工具模式下，从当前 OpenCode 运行环境取得本会话实际 ID，使用 create 加原文和 --session 参数读取当前消息的唯一附件。没有可确认的会话 ID 时，只使用用户明确提供的本地首帧路径和 --image 参数。不要猜测会话，不要将用户原文拼成可执行命令。调用脚本时将原文作为单个参数传递。不要输出附件数据。

    python -B .opencode/skills/SplitVideoMaker/scripts/video.py check
    python -B .opencode/skills/SplitVideoMaker/scripts/video.py create '第一镜2秒：湖面。第二镜3秒：远山。' --session ses_实际会话号
    python -B .opencode/skills/SplitVideoMaker/scripts/video.py status 0123456789ab

[SVM] 继续 加12位任务号对应 resume。任务号绝不是会话号。控制已有任务不需要首帧。若未安装命令插件，使用终端工具直接运行 python -B .opencode/skills/SplitVideoMaker/scripts/video.py resume 任务号，不要在 JavaScript execute 中直接编写 Python，不要查找 ses_任务号。查询只执行一次。仅在明确要求时把 status 换成 stop、resume 或 merge，传入真实任务号。停止时保留已完成片段。续作复用任务号。合成会覆盖成片。禁止轮询或重复提交。每个项目使用自己的 SplitVideoMaker/任务号 目录。收到完成通知后必须返回时长、任务号、成片链接和本机路径。

新建和续作回执列出全部聊天命令。运行期间直接在原会话发送 [SVM] 完成后关机、[SVM] 关机状态 或 [SVM] 取消关机。仅由插件处理明确的单条命令。每次运行默认关闭，成功后倒计时 60 秒。禁止模型代为调用系统关机命令。
