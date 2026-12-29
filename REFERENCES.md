# 参考代码与取舍

以下按公开接口独立实现，括号内为核对时 GitHub blob 的短 SHA。
- [OpenCode 技能布局](https://github.com/anomalyco/opencode/blob/dev/services/site/src/docs/content/skills.mdx)（3829aae0）使用项目级 SKILL.md 和同目录脚本。通知另按本机版本接口测试。
- [llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)（1458f308）用 /v1/models 探测，普通对话转发至已运行服务。
- [ComfyUI API 示例](https://github.com/Comfy-Org/ComfyUI/blob/master/script_examples/websockets_api_example.py)（58f26cfb）按 prompt_id 关联请求与历史。采用本机 HTTP 轮询，重连无需保持 WebSocket。
- [ComfyUI 服务端](https://github.com/Comfy-Org/ComfyUI/blob/master/server.py)（04c66361）核对指定 ID、中断和 /free 双标志，只在双队列为空时请求释放。
- [PyAV](https://github.com/PyAV-Org/PyAV/blob/main/examples/basics/remux.py)（8de80acb）参考容器封装边界。首帧替换、裁帧与音轨对齐需要解码重编码，保留项目原有逐帧合成。

## 分享对话中的项目

逐项核对 用户提供的分享对话，采用用户最后明确的逐镜输入。以下是独立实现的机制，未复制第三方源码或引入其依赖。
- [H3 Long Video](https://github.com/ooizj/ComfyUI-H3-Long-Video/blob/514b98373191c3703ce315cdcd0d4030844da0f5/long_video.py) GPL-3.0。联合采样后解码音频、成对裁去首尾重叠。采用末帧续接和音画同裁，适配工作量中等。跨段潜变量常驻会增加显存，本项目仅保存磁盘素材。
- [沐阳 H3](https://github.com/civilcoco/ComfyUI-MiniMaxH3-Myang/blob/78d6792bd8415fbf45c5f4daaa7aa12627787492/roughcut_export.py) GPL-3.0。参考 _resampled_audio 的采样边界与 asset_library.py 的资产记录。按镜保存首帧摘要、精确重采样并淡化切口，工作量中等。
- [Calliope](https://github.com/benjiyaya/Calliope/blob/03b277554c18747113fa7201944e0edb6c12caeb/calliope-backend/src/calliope/llm_probe.py) MIT。独立探测模型列表，结合 calliope-web/src/lib/comfy/promptInput.ts 的输入分类思路采用显式节点映射，工作量小。
- [Clapboard](https://github.com/ratneshjha/Clapboard/blob/4bdeaf1196893d7421f3cd0d385288f594926b1e/h3.py) MIT。参考 check_workflow、build、last_frame 与 default_workflows/video_minimax.json 的原声连接方式，保留本地低显存工作流，工作量中等。
- 其余候选 Smart Director、comfyui-h3-editor、ComfyUI-AI-Drama-Studio、DiffuseCut、AIMovieStudiov2、VideoAgent、StoryMind、script2video、comfyui_orchestrator、storybored 作为备选。此次不引入剧本生成、云端代理、完整剪辑界面或额外调度服务。仅上述四个重点项目做了源码核对。
