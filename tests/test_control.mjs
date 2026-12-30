import {readFileSync} from "node:fs"
import assert from "node:assert/strict"
import {stripTypeScriptTypes} from "node:module"
const read = path => readFileSync(new URL(path,import.meta.url),"utf8")
const source = stripTypeScriptTypes(read("../opencode-plugin/index.ts")).replace("const run = promisify(execFile)", "").replace(/^import .*$/gm,"").replace("export default Plugin.define(","return (")
const hooks={}
await Function(source)().setup({session:{hook:(k,f)=>hooks[k]=f}})
async function check(text, expected){
 const e={sessionID:"test",messages:[{role:"user",content:[{text}]}],tools:{shell:{}},model:{providerID:"local"},options:{},system:[]}
 hooks.context(e)
 assert.equal("shell" in e.tools,!expected)
 assert.equal(e.options.maxTokens,expected?1:undefined)
 const r={...e,kind:"primary",response:new Response("normal",{headers:{"content-type":"text/event-stream"}})}
 await hooks["http.response"](r)
 assert.ok((await r.response.text()).includes(expected||"normal"))
}
await check("@SplitVideoMaker [分镜视频] 山间日出\n"+read("../SKILL.md"))
await check("[分镜视频] 进度 012345abcdef\n[SVM_RESULT] 已执行。仅原样展示以下结果，不再调用工具。\n查询成功","查询成功")
await check("[SVM_EVENT 012345abcdef final]\r\n这是本地视频任务通知。只转述下列结果及链接，不执行工具，不提交任务。\r\n已完成","已完成")
await check("说明 [SVM_RESULT] 示例\n普通文字")

