import {readFileSync} from "node:fs"
import assert from "node:assert/strict"
import {stripTypeScriptTypes} from "node:module"
const read = path => readFileSync(new URL(path,import.meta.url),"utf8")
const source = stripTypeScriptTypes(read("../opencode-plugin/index.ts")).replace("const run = promisify(execFile)", "").replace(/^import .*$/gm,"").replace("export default Plugin.define(","return (")
const hooks={}
await Function(source)().setup({session:{hook:(k,f)=>hooks[k]=f}})
async function check(text, expected, sessionID="test"){
 const e={sessionID,messages:[{role:"user",content:[{text}]}],tools:{shell:{}},model:{providerID:"local"},options:{},system:[]}
 hooks.context(e)
 assert.equal("shell" in e.tools,!expected)
 assert.equal(e.options.maxTokens,expected?1:undefined)
 const r={...e,kind:"primary",response:new Response("normal",{headers:{"content-type":"text/event-stream"}})}
 await hooks["http.response"](r)
 assert.ok((await r.response.text()).includes(expected||"normal"))
}
await check("@SplitVideoMaker #SVM# 山间日出\n"+read("../SKILL.md"))
await check("#SVM# 进度 012345abcdef\n[SVM_RESULT] 已执行。仅原样展示以下结果，不再调用工具。\n查询成功","查询成功")
await check("[SVM_EVENT 012345abcdef final]\r\n这是本地视频任务通知。只转述下列结果及链接，不执行工具，不提交任务。\r\n已完成","已完成")
await check("说明 [SVM_RESULT] 示例\n普通文字")

import {join} from "node:path"
const calls = []
function mockRun(cmd,args) {
  const call = {cmd,args}
  calls.push(call)
  const pending = Promise.resolve({stdout:"已提交 123456abcdef"})
  pending.child = {stdin:{on(){},end(data){call.image=data}}}
  return pending
}
const plugin = Function("run","join",source)(mockRun,join)
await plugin.setup({location:{directory:"E:/Agent-workspace"},session:{hook:(k,f)=>hooks[k]=f}})
const first = {mime:"image/jpeg",data:Buffer.from("frame").toString("base64")}
const prompt = {text:"@SplitVideoMaker #SVM# 分镜 1（0-10 秒）\r\n山间日出",files:[first],skills:[{}]}
const originalText = prompt.text
const sessionID="ses_test123"
await hooks.prompt({sessionID,prompt})
assert.equal(calls.length,1)
assert.equal(prompt.text,originalText)
assert.deepEqual(calls[0].args.slice(2),["create","--stdin-image","--notify-session",sessionID,"--","分镜 1（0-10 秒）\r\n山间日出"])
assert.equal(calls[0].image.toString(),"frame")
assert.deepEqual(prompt.skills,[])
await check(prompt.text,"已提交 123456abcdef",sessionID)
const duplicate = {text:"#SVM# 第一镜2秒：山",files:[{uri:"data:image/jpeg;base64,"+first.data},{uri:"data:image/jpeg;base64,"+first.data,mention:{start:0,end:1}}]}
await hooks.prompt({sessionID,prompt:duplicate})
assert.equal(calls.length,2)
assert.equal(calls[1].image.toString(),"frame")
const different = {text:"#SVM# 第一镜2秒：山",files:[first,{...first,data:"YWJj"}]}
await hooks.prompt({sessionID,prompt:different})
assert.equal(different.text,"#SVM# 第一镜2秒：山")
await check(different.text,"多张不同",sessionID)
await hooks.prompt({sessionID,prompt:{text:"讨论分镜",files:[first]}})
assert.equal(calls.length,2)
await hooks.prompt({sessionID,prompt:{text:"#SVM# 进度 012345abcdef"}})
assert.deepEqual(calls[2].args.slice(2),["status","012345abcdef"])

const missing = {text:"#SVM# 第一镜2秒：湖面",files:[]}
await hooks.prompt({sessionID,prompt:missing})
assert.equal(missing.text,"#SVM# 第一镜2秒：湖面")
await check(missing.text,"请附一张可读取",sessionID)
assert.equal(calls.length,3)
const story = "分镜 1（0-2 秒）\n湖面涟漪。".padEnd(2400,"水")
const pasted = {name:"Pasted Text",uri:"data:text/plain;base64,"+Buffer.from("#SVM# "+story).toString("base64")}
const fresh = {text:"@SplitVideoMaker",skills:[{id:"SplitVideoMaker"}],files:[pasted,first]}
await hooks.prompt({sessionID:"ses_new",prompt:fresh})
assert.equal(calls.length,4)
assert.equal(calls[3].args.at(-1),story)
assert.equal(calls[3].args.at(-3),"ses_new")
await check(fresh.text,"已提交 123456abcdef","ses_new")
await hooks.prompt({sessionID,prompt:{text:"分析附件",files:[pasted,first]}})
assert.equal(calls.length,4)
for (const [name, operation] of [["完成后关机","arm"],["取消关机","cancel"],["关机状态","status"]]) {
  const msg = {text:"#SVM# "+name,files:[]}
  await hooks.prompt({sessionID,prompt:msg})
  assert.deepEqual(calls.at(-1).args.slice(2),["power",operation,"--session",sessionID])
}
await check("[SVM_EVENT 012345abcdef power]\n这是本地视频任务通知。只转述下列结果及链接，不执行工具，不提交任务。\n60 秒后关机","60 秒后关机")

// A missing frame can be supplied in the next image-only turn, once and in the same session.
const before = calls.length
const draft = {text:"#SVM# 第一镜2秒：湖面",files:[]}
await hooks.prompt({sessionID:"ses_draft123",prompt:draft})
await check(draft.text,"单独发送图片","ses_draft123")
assert.equal(calls.length,before)
await hooks.prompt({sessionID:"ses_other123",prompt:{text:"",files:[first]}})
assert.equal(calls.length,before)
const attachment = {text:"[Image 1]",files:[first]}
await hooks.prompt({sessionID:"ses_draft123",prompt:attachment})
assert.equal(attachment.text,"[Image 1]")
assert.equal(calls.length,before+1)
assert.equal(calls.at(-1).args.at(-1),"第一镜2秒：湖面")
assert.equal(calls.at(-1).image.toString(),"frame")
await check(attachment.text,"已提交 123456abcdef","ses_draft123")
await hooks.prompt({sessionID:"ses_draft123",prompt:{text:"",files:[first]}})
assert.equal(calls.length,before+1)
await hooks.prompt({sessionID:"ses_cancel123",prompt:{text:"#SVM# 第一镜2秒：山",files:[]}})
await hooks.prompt({sessionID:"ses_cancel123",prompt:{text:"先不用了",files:[]}})
await hooks.prompt({sessionID:"ses_cancel123",prompt:{text:"",files:[first]}})
assert.equal(calls.length,before+1)

// Guided mode accepts a bare marker, then text, then an image in the same session.
const guidedStart = calls.length
const guided = "ses_guided123"
await hooks.prompt({sessionID:guided,prompt:{text:"#SVM#",files:[]}})
await check("#SVM#","请发送分镜提示词",guided)
assert.equal(calls.length,guidedStart)
await hooks.prompt({sessionID:guided,prompt:{text:"",files:[first]}})
await check("","请先发送分镜提示词",guided)
assert.equal(calls.length,guidedStart)
await hooks.prompt({sessionID:"ses_else123",prompt:{text:"第一镜2秒：其他",files:[]}})
assert.equal(calls.length,guidedStart)
const guidedText="第一镜2秒：湖面\n第二镜3秒：远山"
await hooks.prompt({sessionID:guided,prompt:{text:guidedText,files:[]}})
await check(guidedText,"单独发送图片",guided)
assert.equal(calls.length,guidedStart)
await hooks.prompt({sessionID:guided,prompt:{text:"",files:[first]}})
assert.equal(calls.length,guidedStart+1)
assert.equal(calls.at(-1).args.at(-1),guidedText)

assert.equal(calls.at(-1).image.toString(),"frame")
await check("","已提交 123456abcdef",guided)
await hooks.prompt({sessionID:guided,prompt:{text:"",files:[first]}})
assert.equal(calls.length,guidedStart+1)
await hooks.prompt({sessionID:guided,prompt:{text:"#SVM#",files:[]}})
await hooks.prompt({sessionID:guided,prompt:{text:"#SVM# 取消输入",files:[]}})
await check("#SVM# 取消输入","已取消",guided)
await hooks.prompt({sessionID:guided,prompt:{text:"第一镜2秒：不应提交",files:[]}})
assert.equal(calls.length,guidedStart+1)
await hooks.prompt({sessionID:guided,prompt:{text:"#SVM#",files:[]}})
await hooks.prompt({sessionID:guided,prompt:{text:"第一镜2秒：云",files:[first]}})
assert.equal(calls.length,guidedStart+2)
assert.equal(calls.at(-1).args.at(-1),"第一镜2秒：云")

// Cancellation works while waiting for an image, and the frame cannot submit later.
await hooks.prompt({sessionID:guided,prompt:{text:"#SVM#",files:[]}})
await hooks.prompt({sessionID:guided,prompt:{text:"第一镜2秒：风",files:[]}})
await hooks.prompt({sessionID:guided,prompt:{text:"#SVM# 取消输入",files:[]}})
await check("#SVM# 取消输入","已取消",guided)
await hooks.prompt({sessionID:guided,prompt:{text:"",files:[first]}})
assert.equal(calls.length,guidedStart+2)
// The scheduler provider receives the same guided response through the context envelope.
await hooks.prompt({sessionID:guided,prompt:{text:"#SVM#",files:[]}})
const schedulerContext={sessionID:guided,messages:[],tools:{shell:{}},model:{providerID:"svm"},options:{},system:[]}
hooks.context(schedulerContext)
assert.ok(JSON.stringify(schedulerContext.messages).includes("请发送分镜提示词"))
assert.equal("shell" in schedulerContext.tools,false)

// Pasted long story text may be represented as an attachment by OpenCode.
const pastedSession="ses_pasted123"
await hooks.prompt({sessionID:pastedSession,prompt:{text:"#SVM#",files:[]}})
const attachedStory={uri:"data:text/plain;base64,"+Buffer.from(guidedText).toString("base64")}
await hooks.prompt({sessionID:pastedSession,prompt:{text:"",files:[attachedStory]}})
await check("","单独发送图片",pastedSession)
await hooks.prompt({sessionID:pastedSession,prompt:{text:"",files:[first]}})
assert.equal(calls.length,guidedStart+3)
assert.equal(calls.at(-1).args.at(-1),guidedText)

// OpenCode can send pasted text and an image as separate attachments in one message.
const combinedSession="ses_combined123"
await hooks.prompt({sessionID:combinedSession,prompt:{text:"#SVM#",files:[]}})
const combinedStart=calls.length
await hooks.prompt({sessionID:combinedSession,prompt:{text:"",files:[attachedStory,first]}})
assert.equal(calls.length,combinedStart+1)
assert.equal(calls.at(-1).args.at(-1),guidedText)
assert.equal(calls.at(-1).image.toString(),"frame")
await check("","已提交 123456abcdef",combinedSession)

// A successful submission replaces the image attachment with a link to its saved frame.
const linkHooks={}
function successfulRun() {
 const pending=Promise.resolve({stdout:"任务 123456abcdef 已提交"})
 pending.child={stdin:{on(){},end(){}}}
 return pending
}
const linkPlugin=Function("run","join",source)(successfulRun,join)
await linkPlugin.setup({location:{directory:"E:/Agent-workspace"},session:{hook:(k,f)=>linkHooks[k]=f}})
const linked={text:"#SVM# 第一镜2秒：湖面",files:[{...first,name:"frame.jpg"}]}
await linkHooks.prompt({sessionID:"ses_link123",prompt:linked})
assert.equal(linked.files.length,0)
assert.match(linked.text,/🖼️ frame\.jpg/)
const failedHooks={}
function failedRun() {
 const pending=Promise.reject(new Error('提交失败'))
 pending.child={stdin:{on(){},end(){}}}
 return pending
}
await Function("run","join",source)(failedRun,join).setup({location:{directory:"E:/Agent-workspace"},session:{hook:(k,f)=>failedHooks[k]=f}})
const failed={text:"#SVM# 第一镜2秒：湖面",files:[first]}
await failedHooks.prompt({sessionID:"ses_failed123",prompt:failed})
assert.equal(failed.files.length,1)
const retried=[]
const retryHooks={}
function retryRun(){
 const pending=retried.length<2?Promise.reject(new Error("提交失败")):Promise.resolve({stdout:"任务 123456abcdef 已提交"})
 pending.child={stdin:{on(){},end(bytes){retried.push(bytes.toString())}}}
 return pending
}
await Function("run","join",source)(retryRun,join).setup({location:{directory:"E:/Agent-workspace"},session:{hook:(k,f)=>retryHooks[k]=f}})
const sendRetry=(text,files=[],sessionID="ses_retry123")=>retryHooks.prompt({sessionID,prompt:{text,files}})
await sendRetry("#SVM# 第一镜2秒：湖面",[first])
await sendRetry("第一镜3秒：远山",[],"ses_other123")
await sendRetry("第一镜3秒：远山")
await sendRetry("",[{...first,data:Buffer.from("new").toString("base64")}])
assert.deepEqual(retried,["frame","frame"])
await sendRetry("第一镜2秒：雪山")
await sendRetry("第一镜2秒：重复")
assert.deepEqual(retried,["frame","frame","new"])

const sharedSid="ses_shared123"
const sharedText="严格按照上传图片中女人的样貌和服饰生成视频中的女主，不允许改变样貌和服饰。"
const sharedBefore=calls.length
await hooks.prompt({sessionID:sharedSid,prompt:{text:"#SVM# "+sharedText,files:[]}})
await check("","请发送分镜提示词",sharedSid)
assert.equal(calls.length,sharedBefore)
await hooks.prompt({sessionID:sharedSid,prompt:{text:"第一镜2秒：湖面\n第二镜3秒：远山",files:[]}})
await check("","单独发送图片",sharedSid)
await hooks.prompt({sessionID:sharedSid,prompt:{text:"",files:[first]}})
assert.equal(calls.length,sharedBefore+1)
assert.deepEqual(JSON.parse(calls.at(-1).args.at(-1)),{svm_shared:sharedText,svm_story:"第一镜2秒：湖面\n第二镜3秒：远山"})

const seedSid="ses_seed123"
await hooks.prompt({sessionID:seedSid,prompt:{text:"#SVM#591061427#保持服饰",files:[]}})
await check("","请发送分镜提示词",seedSid)
await hooks.prompt({sessionID:seedSid,prompt:{text:"第一镜2秒：湖面",files:[]}})
await check("","单独发送图片",seedSid)
await hooks.prompt({sessionID:seedSid,prompt:{text:"",files:[first]}})
assert.equal(calls.at(-1).args[calls.at(-1).args.indexOf('--seed')+1],'591061427')
assert.equal(JSON.parse(calls.at(-1).args.at(-1)).svm_shared,'保持服饰')
const countBeforeInvalid=calls.length
await hooks.prompt({sessionID:"ses_invalid123",prompt:{text:"#SVM#-1#规则",files:[]}})
await check("","种子必须", "ses_invalid123")
assert.equal(calls.length,countBeforeInvalid)
await hooks.prompt({sessionID:'ses_seedzero123',prompt:{text:'#SVM#0# 第一镜2秒：湖面',files:[first]}})
assert.equal(calls.at(-1).args[calls.at(-1).args.indexOf('--seed')+1],'0')
await hooks.prompt({sessionID:'ses_reset123',prompt:{text:'#SVM#123#保持风格',files:[]}})
await hooks.prompt({sessionID:'ses_reset123',prompt:{text:'#SVM#',files:[]}})
await hooks.prompt({sessionID:'ses_reset123',prompt:{text:'第一镜2秒：山',files:[first]}})
assert.equal(calls.at(-1).args.includes('--seed'),false)

await hooks.prompt({sessionID:'ses_merge123',prompt:{text:'#SVM# 合成 012345abcdef',files:[]}})
assert.deepEqual(calls.at(-1).args.slice(2),['merge','012345abcdef'])
