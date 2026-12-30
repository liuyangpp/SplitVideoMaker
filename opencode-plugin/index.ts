import { Plugin } from "@opencode/plugin"
import { execFile } from "node:child_process"
import { promisify } from "node:util"
import { join } from "node:path"

const run = promisify(execFile)
const actions = { "继续":"resume", "续作":"resume", "恢复":"resume", "进度":"status", "状态":"status", "停止":"stop", "取消":"stop" }

export default Plugin.define({
  id: "splitvideo-control",
  async setup(ctx) {
    await ctx.session.hook("prompt", async event => {
      const text = (event.prompt.text || "").trim()
      const files = event.prompt.files ?? []
      const selected = /^@SplitVideoMaker(?:\s|$)/i.test(text) ||
        event.prompt.skills?.some(skill => skill.id === "SplitVideoMaker")
      let q = text.replace(/^@SplitVideoMaker(?:\s+|$)/i, "")
      if (selected && (!q || q === "[分镜视频]")) {
        const scripts = new Set<string>()
        for (const file of files) {
          const input = file as {uri?: string, mime?: string, data?: string}
          const match = /^data:text\/plain(?:;charset=utf-8)?;base64,/i.exec(input.uri ?? "")
          const data = match ? input.uri!.slice(match[0].length) : input.mime === "text/plain" ? input.data : undefined
          if (data) scripts.add(Buffer.from(data, "base64").toString("utf8").trim())
        }
        if (scripts.size > 1) {
          event.prompt.text = "[分镜视频]\n[SVM_RESULT] 已执行。仅原样展示以下结果，不再调用工具。\n请只附一份分镜稿。"
          event.prompt.skills = []
          return
        }
        const [script] = scripts
        if (script && (script.startsWith("[分镜视频]") || q)) {
          q = script.startsWith("[分镜视频]") ? script : q + " " + script
        }
      }
      const power = /^\[分镜视频\]\s*(完成后关机|取消关机|关机状态)$/.exec(text.replace(/^@SplitVideoMaker\s+/i, ""))
      const command = /^\[分镜视频\]\s*(继续|续作|恢复|进度|状态|停止|取消)\s*(?:任务)?\s*([a-f0-9]{12})$/i.exec(q)
      const create = /^\[分镜视频\]\s*([\s\S]+)$/.exec(q)
      if (command && files.length) return
      if (!command && !create) return

      const root = ctx.location.directory
      const script = join(root, ".opencode","skills","SplitVideoMaker","scripts","video.py")
      const args = ["-B",script]
      let image: Buffer | undefined
      let result
      try {
        if (power && !files.length) {
          const operations = { "完成后关机":"arm", "取消关机":"cancel", "关机状态":"status" }
          args.push("power", operations[power[1]], "--session", event.sessionID)
        } else if (command) {
          const action = actions[command[1]]
          args.push(action, command[2].toLowerCase())
          if (action === "resume") args.push("--notify-session",event.sessionID)
        } else if (create) {
          // OpenCode can include the same image as an upload and a mention.
          for (const file of files) {
            const input = file as {uri?: string, mime?: string, data?: string}
            const match = /^data:(image\/[^;,]+|application\/octet-stream);base64,/i.exec(input.uri ?? "")
            const encoded = match ? input.uri!.slice(match[0].length) : input.data
            if (!match && !input.mime?.startsWith("image/")) continue
            if (!encoded) throw new Error("首帧图片缺少数据，请重新附图")
            const frame = Buffer.from(encoded, "base64")
            if (!frame.length || frame.length > 20 * 1024 ** 2) throw new Error("请附一张20MiB以内的首帧图片")
            if (image && !image.equals(frame)) throw new Error("检测到多张不同的图片，请只保留一张首帧")
            image = frame
          }
          if (!image) throw new Error("请附一张可读取的首帧图片")
          if (!/^ses_[a-zA-Z0-9]+$/.test(event.sessionID)) throw new Error("缺少有效会话号")
          args.push("create", "--stdin-image", "--notify-session", event.sessionID, "--", create[1].trim())
        }
        const pending = run("python", args, {cwd:root, windowsHide:true, timeout:image ? 60000 : 20000,
          env:{...process.env,PYTHONUTF8:"1"}})
        if (image) {
          // The prompt hook runs before the new message is stored in SQLite.
          const input = pending.child.stdin!
          input.on("error", error => {
            if (error.code !== "EPIPE") pending.child.kill()
          })
          input.end(image)
        }
        const r = await pending
        result = r.stdout.trim()
      } catch (error) {
        result = String(error.stderr || error.message).trim().slice(-450)
      }
      event.prompt.text = q+"\n[SVM_RESULT] 已执行。仅原样展示以下结果，不再调用工具。\n"+result
      event.prompt.skills = []
    })
    // Keep status and video links intact even on very small chat models.
    const replies = new Map<string,string>()
    await ctx.session.hook("context", event => {
      replies.delete(event.sessionID)
      // Skill documentation mentions both markers. Match only complete envelopes.
      const envelope = /(?:^|\n)(?:\[SVM_RESULT\] 已执行。仅原样展示以下结果，不再调用工具。|\[SVM_EVENT [a-f0-9]{12} (?:part\d+|final|failed|stopped|power|powererror)\]\r?\n这是本地视频任务通知。只转述下列结果及链接，不执行工具，不提交任务。)\r?\n([\s\S]+)$/
      let body = ""
      JSON.stringify(event.messages.at(-1) ?? {}, (_, value) => {
        if (typeof value === "string" && !body) body = envelope.exec(value)?.[1].trim() ?? ""
        return value
      })
      if (!body) return
      for (const k of Object.keys(event.tools)) delete event.tools[k]
      if (event.model.providerID === "local") {
        replies.set(event.sessionID, body)
        event.options.maxTokens = 1
      }
      event.system.push({type:"text",text:"分镜程序已执行。只复述末条结果和链接，不推理，不再调用工具。"})
    })
    await ctx.session.hook("http.response", async event => {
      if (event.kind !== "primary" || !event.response.ok ||
          !event.response.headers.get("content-type")?.includes("text/event-stream")) return
      const text = replies.get(event.sessionID)
      if (!text) return
      replies.delete(event.sessionID)
      await event.response.body?.cancel().catch(() => {})
      const chunk = (delta,finish_reason) => "data: "+JSON.stringify({
        id:"chatcmpl-svm",object:"chat.completion.chunk",created:Math.floor(Date.now()/1000),
        model:event.model.id,choices:[{index:0,delta,finish_reason}]
      })+"\n\n"
      event.response = new Response(chunk({role:"assistant",content:text},null)+
          chunk({},"stop")+"data: [DONE]\n\n",{headers:{"content-type":"text/event-stream"}})
    })
  }
})
