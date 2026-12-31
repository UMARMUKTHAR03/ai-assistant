/* Faithful VM regression: exact page speak() and playTtsBlob() source,
 * controlled model/HTMLAudio boundary only, no provider or microphone. */
import assert from 'node:assert/strict';
import test from 'node:test';
import fs from 'node:fs';
import vm from 'node:vm';
const mithi=fs.readFileSync(new URL('../web/js/mithi.js',import.meta.url),'utf8');
const call=fs.readFileSync(new URL('../web/js/call.js',import.meta.url),'utf8');
const between=(s,a,b)=>{const i=s.indexOf(a),j=s.indexOf(b,i);assert.ok(i>=0&&j>i);return s.slice(i,j);};
const source=between(mithi,'    async function speak(text,voice,','\n    window.addEventListener("pagehide",()=>{forgetLanguage()')+'\n'+between(call,'async function playTtsBlob','async function speakViaServerTts')+'\n'+between(call,'const mithiReadPlans=','function selectedDeviceMithi(')+'\n'+between(call,'async function speakCallSentence','function sharedTODPlaybackCurrent');
const delay=(ms=0)=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(fn){
    const end=Date.now()+2000;
    while(Date.now()<end){if(fn())return;await delay(2);}
    assert.ok(fn(),'fixture boundary was not reached');
}

function fixture(t,{language='',signedIn=false,holdClassify=false,holdSynth=false}={}){
    let calls=0,selected='mithi:satvik',background=false,mayUse=true,statusCalls=0,modelStarted=0,modelAborted=0;
    const doc=new EventTarget(),win=new EventTarget();doc.hidden=false;
    const callers=[],audio=[],routes=[],revoked=[],modelHolds=[];
    win.account=signedIn?{sessionContext:'original-context'}:null;
    win.prefs={speechLanguage:language,speaker:'fixture-output'};
    win.publisherVoice={enabled:true,status:async()=>{}};
    class MockAudio{
        constructor(){this.plays=0;this.pauses=0;this.playing=false;audio.push(this);}
        setSinkId(){return new Promise(resolve=>routes.push({audio:this,resolve}));}
        play(){this.plays++;this.playing=true;this.onplaying?.();return Promise.resolve();}
        pause(){this.pauses++;this.playing=false;}
        complete(){this.playing=false;this.onended?.();}
    }
    const held=(kind,signal,value)=>new Promise(resolve=>{
        modelStarted++;const finish=()=>{signal.removeEventListener('abort',abort);resolve(value);};
        const abort=()=>{modelAborted++;finish();};
        modelHolds.push({kind,finish});signal.addEventListener('abort',abort,{once:true});
        if(signal.aborted)abort();
    });
    const ctx=vm.createContext({
        AbortController,Blob,Event,EventTarget,document:doc,window:win,
        setTimeout,clearTimeout,setInterval,clearInterval,
        workspaceSessionBlocked:false,workspaceSessionContext:signedIn?'original-context':'',
        assistantGeneration:1,activeThreadId:'original-thread',threadEpoch:1,activeCall:null,activeSpeechAudio:null,speechOwner:null,readController:null,chatSurface:{hidden:false},spokenText:text=>text,
        Audio:MockAudio,URL:{createObjectURL:()=>`blob:fixture-${audio.length}`,revokeObjectURL:id=>revoked.push(id)},
        languages:['en','ta'],installed:()=>true,voicePreference:()=>selected,
        boundedDictationRequest:async()=>{statusCalls++;return {ok:true};},
        automaticLanguage:(_text,signal)=>holdClassify?held('classify',signal,'en'):Promise.resolve('en'),
        synth:(_text,_language,_voice,signal)=>holdSynth?held('synth',signal,new Blob(['fixture-audio'])):Promise.resolve(new Blob(['fixture-audio'])),
        parts:text=>[text]
    });
    vm.runInContext(source+'\nglobalThis.qaSpeak=speak;globalThis.qaRead=speakCallSentence;',ctx);
    win.mithiTTS={selected:v=>v?.startsWith('mithi:'),speak:ctx.qaSpeak};
    function start(){
        const c=new AbortController();callers.push(c);
        const promise=ctx.qaSpeak('A complete synthetic reply.',selected,c.signal,()=>{calls++;},()=>mayUse,()=>background,()=>mayUse);
        return {c,promise};
    }
    function startRead(){
        const c=new AbortController();callers.push(c);ctx.readController=c;
        return {c,promise:ctx.qaRead('A complete synthetic reply.',null,c.signal,()=>{calls++;})};
    }
    t.after(()=>{for(const c of callers)c.abort();for(const x of routes)x.resolve();for(const h of modelHolds)h.finish();});
    return {doc,win,ctx,routes,revoked,audio,modelHolds,start,startRead,
        get calls(){return calls;},get statuses(){return statusCalls;},get modelStarted(){return modelStarted;},get modelAborted(){return modelAborted;},
        hide(){doc.hidden=true;doc.dispatchEvent(new Event('visibilitychange'));},
        show(){doc.hidden=false;doc.dispatchEvent(new Event('visibilitychange'));},
        changeVoice(v){selected=v;win.dispatchEvent(new Event('prefchange'));},
        changeThread(){ctx.activeThreadId='other-thread';ctx.threadEpoch++;win.dispatchEvent(new Event('threadchange'));},
        authorizeBackground(v){background=v;},
        revokeScope(){mayUse=false;},
        resolveRoute(i=0){routes[i].resolve();},
        assertClean(){assert.equal(ctx.speechOwner,null);assert.equal(ctx.activeSpeechAudio,null);}
    };
}
const stopped=msg=>assert.match(msg,/Reply playback stopped.*No other speech service was used/);
test('hide before deferred output routing settles: old audio never starts; new scope survives old route',async t=>{
    const f=fixture(t),old=f.start();await until(()=>f.routes.length===1);
    f.hide();stopped(await old.promise);f.assertClean();assert.equal(old.c.signal.aborted,false);
    // A fresh explicit later operation owns its own signal/player.
    f.show();const next=f.start();await until(()=>f.routes.length===2);
    f.resolveRoute(1);await until(()=>f.audio[1].playing);
    f.resolveRoute(0);await delay(15);
    assert.equal(f.audio[0].plays,0);assert.equal(f.audio[1].playing,true);assert.equal(f.calls,1);
    f.audio[1].complete();assert.equal(await next.promise,'');f.assertClean();
    assert.equal(f.revoked.length,2);
});
test('hide after playback begins stops active automatic audio',async t=>{
    const f=fixture(t),old=f.start();await until(()=>f.routes.length===1);f.resolveRoute();await until(()=>f.audio[0].playing);
    f.hide();stopped(await old.promise);assert.equal(f.audio[0].playing,false);assert.equal(f.audio[0].pauses,1);f.assertClean();
});
test('silent account/generation change immediately before output route resolution prevents playback',async t=>{
    const f=fixture(t,{signedIn:true}),old=f.start();await until(()=>f.routes.length===1);
    const checks=f.statuses;assert.ok(checks>0);
    f.win.account={sessionContext:'next-context'};f.ctx.workspaceSessionContext='next-context';f.ctx.assistantGeneration++;
    // No event/interval: the exact player routing boundary must guard.
    f.resolveRoute();stopped(await old.promise);
    assert.equal(f.audio[0].plays,0);assert.equal(f.statuses,checks);f.assertClean();
});
test('signed-in cross-tab workspace marker immediately cancels pending or active automatic reply',async t=>{
    for(const alreadyPlaying of [false,true]){
        const f=fixture(t,{signedIn:true}),old=f.start();await until(()=>f.routes.length===1);
        if(alreadyPlaying){f.resolveRoute();await until(()=>f.audio[0].playing);}
        const checks=f.statuses;
        const event=new Event('storage');Object.defineProperty(event,'key',{value:'chattpg-workspace-changed'});Object.defineProperty(event,'newValue',{value:'logout:synthetic'});
        // The app's fresh-cookie check may still be pending; do not allow
        // old speech to continue while it is unresolved.
        f.win.dispatchEvent(event);stopped(await old.promise);
        if(!alreadyPlaying)f.resolveRoute();await delay(7);
        assert.equal(f.audio[0].plays,alreadyPlaying?1:0);assert.equal(f.audio[0].playing,false);assert.equal(f.statuses,checks);f.assertClean();
    }
});
test('voice or thread change aborts only existing automatic playback',async t=>{
    for(const type of ['voice','thread']){
        const f=fixture(t),old=f.start();await until(()=>f.routes.length===1);f.resolveRoute();await until(()=>f.audio[0].playing);
        if(type==='voice')f.changeVoice('mithi:charvi');else f.changeThread();
        stopped(await old.promise);assert.equal(f.audio[0].playing,false);f.assertClean();
        assert.equal(old.c.signal.aborted,false);
    }
});
test('scope owner change before deferred route is checked even without an event',async t=>{
    const f=fixture(t),old=f.start();await until(()=>f.routes.length===1);
    f.revokeScope();f.resolveRoute();stopped(await old.promise);assert.equal(f.audio[0].plays,0);f.assertClean();
});
test('same-thread hidden chat view stops exact Read aloud, at deferred route and active output',async t=>{
    for(const alreadyPlaying of [false,true]){
        const f=fixture(t),old=f.startRead();await until(()=>f.routes.length===1);
        if(alreadyPlaying){f.resolveRoute();await until(()=>f.audio[0].playing);}
        f.ctx.chatSurface.hidden=true;
        // Full-page view switches can omit threadchange. The pre-play guard
        // and in-memory scope monitor still stop this original Read owner.
        if(!alreadyPlaying)f.resolveRoute();
        stopped(await old.promise);
        assert.equal(f.audio[0].playing,false);assert.equal(f.audio[0].plays,alreadyPlaying?1:0);f.assertClean();
    }
});
test('automatic classifier/synthesis child aborts on scope loss before any player',async t=>{
    for(const [option,stage] of [['holdClassify','classify'],['holdSynth','synth']]){
        const f=fixture(t,{[option]:true}),old=f.start();await until(()=>f.modelHolds.some(x=>x.kind===stage));
        f.hide();stopped(await old.promise);assert.equal(f.modelStarted,1);assert.equal(f.modelAborted,1);assert.equal(f.audio.length,0);f.assertClean();
    }
});
test('exact explicitly authorized background stays playing until consent withdrawn',async t=>{
    const f=fixture(t);f.authorizeBackground(true);const old=f.start();await until(()=>f.routes.length===1);
    f.hide();f.changeThread();f.resolveRoute();await until(()=>f.audio[0].playing);
    assert.equal(f.calls,1);
    f.authorizeBackground(false);f.win.dispatchEvent(new Event('prefchange'));stopped(await old.promise);
    assert.equal(f.audio[0].playing,false);f.assertClean();
});
test('manual language retains prior playback behavior; user Stop is distinct from automatic scope loss',async t=>{
    const manual=fixture(t,{language:'en-US'}),old=manual.start();await until(()=>manual.routes.length===1);manual.hide();manual.resolveRoute();await until(()=>manual.audio[0].playing);
    assert.equal(manual.audio[0].pauses,0);manual.audio[0].complete();assert.equal(await old.promise,'');manual.assertClean();
    const auto=fixture(t),next=auto.start();await until(()=>auto.routes.length===1);
    next.c.abort();assert.equal(await next.promise,'');auto.resolveRoute();await delay(10);assert.equal(auto.audio[0].plays,0);auto.assertClean();
});
test('pagehide terminates automatic operation even if background permission was granted',async t=>{
    const f=fixture(t);f.authorizeBackground(true);const x=f.start();await until(()=>f.routes.length===1);
    f.win.dispatchEvent(new Event('pagehide'));stopped(await x.promise);f.resolveRoute();await delay(10);
    assert.equal(f.audio[0].plays,0);f.assertClean();
});
