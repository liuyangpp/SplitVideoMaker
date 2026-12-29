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
      const q = (event.prompt.text || "").trim()
      const m = /^\[分镜视频\]\s*(继续|续作|恢复|进度|状态|停止|取消)\s*(?:任务)?\s*([a-f0-9]{12})$/i.exec(q)
      if (!m || event.prompt.files?.length) return
      const action = actions[m[1]]
      const job = m[2].toLowerCase()
      const root = ctx.location.directory
      const script = join(root, ".opencode","skills","SplitVideoMaker","scripts","video.py")
      const args = ["-B",script,action,job]
      if (action === "resume") args.push("--notify-session",event.sessionID)
      let result
      try {
        const r = await run("python", args, {cwd:root, windowsHide:true, timeout:20000,
          env:{...process.env,PYTHONUTF8:"1"}})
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
      const last = JSON.stringify(event.messages.at(-1) ?? {})
      if (!last.includes("[SVM_RESULT]") && !last.includes("[SVM_EVENT ")) return
      for (const k of Object.keys(event.tools)) delete event.tools[k]
      if (event.model.providerID === "local") {
        let message = ""
        JSON.parse(last, (_, value) => {
          if (typeof value === "string" && /\[SVM_(?:RESULT|EVENT )/.test(value)) message = value
          return value
        })
        const body = message.split(/\[SVM_(?:RESULT|EVENT [a-f0-9]{12} \w+)\][^\n]*\n/).at(-1)
          ?.replace(/^这是本地视频任务通知。[^\n]*\n/, "").trim()
        if (body && message !== body) {
          replies.set(event.sessionID, body)
          event.options.maxTokens = 1
        }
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
