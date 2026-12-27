import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
const source=fs.readFileSync(new URL("../desktop/bridge/chrome/worker.js",import.meta.url),"utf8");
const site="https://bot-assistant-umarmukthar03.onrender.com";
const event=()=>({fn:null,addListener(fn){this.fn=fn;}});
const port=()=>({onDisconnect:event(),onMessage:event(),messages:[],dead:false,postMessage(m){this.messages.push(m);},disconnect(){this.dead=true;}});
function harness(){
 const native=port();const ext=event(),click=event(),updated=event();let calls=0, time=1000;
 const chrome={action:{onClicked:click,setBadgeText:async()=>{}},runtime:{onConnectExternal:ext,connectNative(name){assert.equal(name,"com.chattpg.skydive");calls++;return native;}},tabs:{onRemoved:event(),onUpdated:updated}};
 vm.runInNewContext(source,{chrome,URL,Date:{now:()=>time},setTimeout:()=>0});
 return {arm:(id=7,url=site+"/")=>click.fn({id,url}),connect:(over={},name="skydive-v1")=>{
  const p=Object.assign(port(),{name,sender:{tab:{id:7},frameId:0,origin:site,url:site+"/",...over}});ext.fn(p);return p;
 },calls:()=>calls,native,updated,advance:()=>{time+=61_000;}};
}
test("no install or connection on load; correct tab needs a fresh physical toolbar grant",()=>{
 const h=harness();assert.equal(h.calls(),0);assert.ok(h.connect().dead);
 for(const bad of [{origin:"null"},{origin:site+".example"},{url:site+"/auth/firebase/login"},{frameId:2},{tab:{id:8}},{id:"other-extension"}]){
  h.arm();assert.ok(h.connect(bad).dead);assert.equal(h.calls(),0);
 }
 h.arm();h.advance();assert.ok(h.connect().dead);assert.equal(h.calls(),0);
 h.arm();const port=h.connect();assert.equal(port.dead,false);assert.equal(h.calls(),1);
 assert.ok(h.connect().dead);port.onMessage.fn({kind:"find",value:"fixture"});
 assert.equal(h.native.messages.length,1);h.updated.fn(7,{status:"loading"});assert.ok(h.native.dead);assert.ok(port.dead);
});
test("toolbar and explicit website Stop revoke immediately; unavailable host cannot queue controls",()=>{
 for(const how of ["toolbar","stop","disconnect"]){
  const h=harness();h.arm();const p=h.connect();
  if(how==="toolbar")h.arm();else if(how==="stop")p.onMessage.fn({stop:true});else h.native.onDisconnect.fn();
  assert.ok(h.native.dead&&p.dead);assert.ok(h.connect().dead);
 }
});
