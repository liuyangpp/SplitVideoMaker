import { createServer } from "node:http"
import { Plugin } from "@opencode/plugin"
import { execFile } from "node:child_process"
import { promisify } from "node:util"
import { join } from "node:path"

const envelope = /(?:^|\n)(?:\[SVM_RESULT\] 已执行。仅原样展示以下结果，不再调用工具。|\[SVM_EVENT [a-f0-9]{12} (?:part\d+|final|failed|stopped|power|powererror)\]\r?\n这是本地视频任务通知。只转述下列结果及链接，不执行工具，不提交任务。)\r?\n([\s\S]+)$/

// OpenCode requires a provider even for already executed prompt hooks.
function listenForReceipts() {
  const server = createServer(async (req, res) => {
    if (req.headers.origin || req.headers.host !== "127.0.0.1:18089") return res.writeHead(403).end()
    if (req.url === "/v1/models") return res.end(JSON.stringify({object:"list",data:[{id:"scheduler",object:"model"}]}))
    if (req.method !== "POST" || req.url !== "/v1/chat/completions") return res.writeHead(404).end()
    try {
      const chunks = []
      let size = 0
      for await (const chunk of req) {
        size += chunk.length
        if (size > 64000000) return res.writeHead(413).end()
        chunks.push(chunk)
      }
      const request = JSON.parse(Buffer.concat(chunks).toString("utf8"))
      const last = request.messages.findLast(m => m.role === "user")
      const parts = Array.isArray(last?.content) ? last.content : [{text:last?.content}]
      const text = parts.map(p => envelope.exec(p.text ?? "")?.[1].trim()).find(Boolean)
        || "请在同一条消息附首帧并输入 #SVM# 第一镜2秒：湖面泛起涟漪。普通聊天请切换聊天模型。"
      const base = {id:"chatcmpl-svm",model:"scheduler",created:Math.floor(Date.now()/1000)}
      const message = {role:"assistant",content:text}
      if (!request.stream) {
        res.writeHead(200,{"Content-Type":"application/json"})
        return res.end(JSON.stringify({...base,object:"chat.completion",choices:[{index:0,message,finish_reason:"stop"}]}))
      }
      const chunk = (delta,finish_reason) => "data: "+JSON.stringify({...base,object:"chat.completion.chunk",choices:[{index:0,delta,finish_reason}]})+"\n\n"
      res.writeHead(200,{"Content-Type":"text/event-stream"})
      res.end(chunk(message,null)+chunk({},"stop")+"data: [DONE]\n\n")
    } catch {
      res.writeHead(400).end()
    }
  })
  server.on("error", error => console.error("SVM scheduler",error.message))
  server.listen(18089,"127.0.0.1")
  server.unref()
}

const run = promisify(execFile)
const actions = { "继续":"resume", "续作":"resume", "恢复":"resume", "进度":"status", "状态":"status", "停止":"stop", "取消":"stop", "合成":"merge" }

export default Plugin.define({
  id: "splitvideo-control",
  async setup(ctx) {
    if (typeof createServer === "function") listenForReceipts()
    const pendingResults = new Map<string,string>()
    // Only the same session's next image-only message may complete a missing frame.
    const awaitingFrame = new Map<string,string>()
    const retryFrames = new Map<string,{frame: Buffer, name: string}>()
    const awaitingStory = new Set<string>()
    const sharedRules = new Map<string,string>()
    const seeds = new Map<string,string>()
    await ctx.session.hook("prompt", async event => {
      pendingResults.delete(event.sessionID)
      const text = (event.prompt.text || "").trim()
      const files = event.prompt.files ?? []
      const selected = /^@SplitVideoMaker(?:\s|$)/i.test(text) ||
        event.prompt.skills?.some(skill => skill.id === "SplitVideoMaker")
      let q = text.replace(/^@SplitVideoMaker(?:\s+|$)/i, "")
      const seedMatch = /^#SVM#\s*([^#\s]+)#/i.exec(q)
      if (seedMatch) {
        if (!/^\d{1,15}$/.test(seedMatch[1])) {
          pendingResults.set(event.sessionID,"种子必须是 0 到 999999999999999 的整数。")
          event.prompt.skills = []
          return
        }
        seeds.set(event.sessionID,seedMatch[1])
        q = "#SVM# " + q.slice(seedMatch[0].length).trimStart()
      }
      let imageOnly = /^(?:\[Image\s+\d+\]\s*)*$/i.test(q) && files.some(file => {
        const f = file as {uri?: string, mime?: string}
        return f.mime?.startsWith("image/") || /^data:(?:image\/[^;,]+|application\/octet-stream);base64,/i.test(f.uri ?? "")
      })
      // OpenCode may convert long pasted text into a text attachment.
      if (awaitingStory.has(event.sessionID) && (!q || /^(?:\[Image\s+\d+\]\s*)*$/i.test(q))) {
        const pasted = new Set<string>()
        for (const file of files) {
          const input = file as {uri?: string, mime?: string, data?: string}
          const match = /^data:text\/plain(?:;charset=utf-8)?;base64,/i.exec(input.uri ?? "")
          const data = match ? input.uri!.slice(match[0].length) : input.mime === "text/plain" ? input.data : undefined
          if (data) pasted.add(Buffer.from(data, "base64").toString("utf8").trim())
        }
        if (pasted.size > 1) {
          pendingResults.set(event.sessionID, "请只发送一份分镜稿。")
          event.prompt.skills = []
          return
        }
        if (pasted.size === 1) {
          q = [...pasted][0]
          if (q) imageOnly = false
        }
      }
      // A guided draft belongs to this session and never launches without both inputs.
      const guidedCancel = /^#SVM#\s*取消输入$/.test(q)
      if (guidedCancel) {
        seeds.delete(event.sessionID)
        sharedRules.delete(event.sessionID)
        retryFrames.delete(event.sessionID)
        awaitingStory.delete(event.sessionID)
        awaitingFrame.delete(event.sessionID)
        pendingResults.set(event.sessionID, "已取消本次分步输入。")
        event.prompt.skills = []
        return
      }
      const initial = /^#SVM#\s*([\s\S]*)$/.exec(q)
      const control = /^(?:(?:继续|续作|恢复|进度|状态|停止|取消|合成)\s*(?:任务)?\s*[a-f0-9]{12}|完成后关机|取消关机|关机状态)$/i.test(initial?.[1] ?? "")
      const hasTime = /(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百]+)\s*(?:秒|分钟|[sS]\b)/.test(initial?.[1] ?? "")
      if (initial && files.length === 0 && !control && !hasTime && !/^[\[{]/.test(initial[1].trim())) {
        if (!seedMatch) seeds.delete(event.sessionID)
        sharedRules.set(event.sessionID,initial[1].trim())
        awaitingFrame.delete(event.sessionID)
        awaitingStory.add(event.sessionID)
        pendingResults.set(event.sessionID, "请发送分镜提示词，包括每镜时长和画面描述，并附一张首帧图片；也可随后单独发送图片。发送 #SVM# 取消输入可取消。")
        event.prompt.skills = []
        return
      }
      if (awaitingStory.has(event.sessionID) && !/^#SVM#/i.test(q)) {
        if (imageOnly || !q) {
          pendingResults.set(event.sessionID, "请先发送分镜提示词，包括每镜时长和画面描述；之后再发送首帧图片。")
          event.prompt.skills = []
          return
        }
        awaitingStory.delete(event.sessionID)
        const shared=sharedRules.get(event.sessionID) || ""
        q = "#SVM# " + (shared ? JSON.stringify({svm_shared:shared,svm_story:q}) : q)
        sharedRules.delete(event.sessionID)
      } else if (awaitingStory.has(event.sessionID) && /^#SVM#/i.test(q)) {
        awaitingStory.delete(event.sessionID)
        if (!control && sharedRules.get(event.sessionID)) q="#SVM# "+JSON.stringify({svm_shared:sharedRules.get(event.sessionID),svm_story:q.replace(/^#SVM#\s*/,"")})
        sharedRules.delete(event.sessionID)
      }
      const retry = retryFrames.get(event.sessionID)
      const replaceOnly = retry && imageOnly
      if (replaceOnly) q = "#SVM# 替换首帧"
      else if (retry && q && !q.startsWith("#SVM#")) q = "#SVM# " + q
      if (imageOnly && awaitingFrame.has(event.sessionID)) {
        q = awaitingFrame.get(event.sessionID)!
      } else if (!imageOnly) {
        awaitingFrame.delete(event.sessionID)
      }
      if (selected && (!q || q === "#SVM#")) {
        const scripts = new Set<string>()
        for (const file of files) {
          const input = file as {uri?: string, mime?: string, data?: string}
          const match = /^data:text\/plain(?:;charset=utf-8)?;base64,/i.exec(input.uri ?? "")
          const data = match ? input.uri!.slice(match[0].length) : input.mime === "text/plain" ? input.data : undefined
          if (data) scripts.add(Buffer.from(data, "base64").toString("utf8").trim())
        }
        if (scripts.size > 1) {
          pendingResults.set(event.sessionID, "请只附一份分镜稿。")
          event.prompt.skills = []
          return
        }
        const [script] = scripts
        if (script && (script.startsWith("#SVM#") || q)) {
          q = script.startsWith("#SVM#") ? script : q + " " + script
        }
      }
      const power = /^#SVM#\s*(完成后关机|取消关机|关机状态)$/.exec(text.replace(/^@SplitVideoMaker\s+/i, ""))
      const command = /^#SVM#\s*(继续|续作|恢复|进度|状态|停止|取消|合成)\s*(?:任务)?\s*([a-f0-9]{12})$/i.exec(q)
      const create = /^#SVM#\s*([\s\S]+)$/.exec(q)
      if (command && files.length) return
      if (!command && !create) return

      const root = ctx.location.directory
      const script = join(root, ".opencode","skills","SplitVideoMaker","scripts","video.py")
      const args = ["-B",script]
      let image: Buffer | undefined
      let filename = "图片"
      const imageFiles = new Set<typeof files[number]>()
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
            filename = (file as {name?:string}).name || filename
            imageFiles.add(file)
            image = frame
          }
          if (replaceOnly && image) {
            retryFrames.set(event.sessionID,{frame:image,name:filename})
            pendingResults.set(event.sessionID,"已更新首帧，请发送分镜提示词。")
            event.prompt.files = files.filter(file => !imageFiles.has(file))
            event.prompt.text = filename
            event.prompt.skills = []
            return
          }
          if (!image && retry) {
            image = retry.frame
            filename = retry.name
          }
          if (!image) {
            awaitingFrame.set(event.sessionID,q)
            throw new Error("请附一张可读取的首帧图片；可在本会话单独发送图片，收到后将使用刚才的分镜提交任务。")
          }
          if (!/^ses_[a-zA-Z0-9]+$/.test(event.sessionID)) throw new Error("缺少有效会话号")
          args.push("create", "--stdin-image", "--notify-session", event.sessionID)
          if (seeds.has(event.sessionID)) args.push("--seed",seeds.get(event.sessionID)!)
          args.push("--", create[1].trim())
        }
        // Consume before launching: an uncertain result must not trigger a duplicate.
        awaitingFrame.delete(event.sessionID)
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
        if (create && image) {
          const job = /任务 ([a-f0-9]{12}) 已提交/.exec(result)?.[1]
          if (job) {
            seeds.delete(event.sessionID)
            retryFrames.delete(event.sessionID)
            event.prompt.files = files.filter(file => {
              const f = file as {uri?: string, mime?: string}
              return !f.mime?.startsWith("image/") && !/^data:(?:image\/[^;,]+|application\/octet-stream);base64,/i.test(f.uri ?? "")
            })
            event.prompt.text = (event.prompt.text || "").replace(/\[Image\s+\d+\]/gi, "").trim() + `\n\n🖼️ ${filename}`
          }
        }
      } catch (error) {
        if (error.code === "ENOENT") {
          result = "SVM 无法启动 Python。请检查 Python 是否已安装并加入 PATH，然后重启 OpenCode。"
        } else if (error.killed || error.code === "ETIMEDOUT") {
          result = "SVM 请求超时，任务是否已提交无法确认。请先检查 ComfyUI 队列和已有任务进度，再决定是否续作或重新提交，避免重复生成。"
        } else {
          result = String(error.stderr || error.message || "未知错误").trim().slice(-1500)
        }
      }
      if (args[2] === "create" && image && !/(?:任务 [a-f0-9]{12} 已提交|^已提交 [a-f0-9]{12})/.test(result)) {
        retryFrames.set(event.sessionID,{frame:image,name:filename})
        result += "\n首帧已暂存，可直接重发提示词，或附新图替换。发送 #SVM# 取消输入可清除暂存。"
      }
      pendingResults.set(event.sessionID, result)
      event.prompt.skills = []
    })
    // Keep status and video links intact even on very small chat models.
    const replies = new Map<string,string>()
    await ctx.session.hook("context", event => {
      replies.delete(event.sessionID)
      const pending = pendingResults.get(event.sessionID)
      if (pending !== undefined) {
        pendingResults.delete(event.sessionID)
        event.messages.push({role:"user",content:[{type:"text",text:"[SVM_RESULT] 已执行。仅原样展示以下结果，不再调用工具。\n"+pending}]})
      }
      // Skill documentation mentions both markers. Match only complete envelopes.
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
