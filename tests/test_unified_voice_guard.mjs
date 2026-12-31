import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

const source=readFileSync(new URL("../web/js/call.js",import.meta.url),"utf8");
function between(a,b){
    const start=source.indexOf(a),end=source.indexOf(b,start+1);
    assert.ok(start>=0&&end>start,`${a}, ${b}`);
    return source.slice(start,end);
}
const realCode=[
    between("const typedCallProviders=", "const personalVoiceThreadAllowed="),
    between("async function fetchServerTtsBlob(", "async function playTtsBlob("),
    // Use the actual new operation-scope guard, never a substitute or no-op.
    between("const mithiReadPlans=", "function selectedDeviceMithi("),
    between("async function speakCallSentence(", "function sharedTODPlaybackCurrent(")
].join("\n");
function fixture(){
    const calls={server:0,network:0,device:0};
    const voice={voiceURI:"fixture-local",lang:"en-US",localService:true};
    const linked={provider:"gemini",linked:true,revision:"fixture-tts"};
    const speech={speak:()=>{calls.device++;},cancel:()=>{}};
    const window={personalProvider:{provider:"gemini-typed",revision:"fixture-chat",unifiedSpeech:true},
        personalSpeech:{stt:{...linked,revision:"fixture-stt"},tts:null},account:{},SpeechSynthesisUtterance:function(){}};
    window.providerHeaders=()=>({"X-Oxygen-Provider":window.personalProvider.revision});
    const context=vm.createContext({window,activeCall:null,workspaceSessionContext:"fixture",workspaceSessionBlocked:false,
        speech,SpeechSynthesisUtterance:window.SpeechSynthesisUtterance,Intl,AbortController,Promise,setTimeout,clearTimeout,
        spokenText:text=>text,voicePreference:()=>voice.voiceURI,detectLanguageInfo:()=>({label:"English"}),
        OWN_TTS_LIMIT_NOTICE:"quota",OWN_TTS_CONNECTION_NOTICE:"connection",
        speakViaServerTts:async()=>{calls.server++;throw Object.assign(Error("unavailable"),{status:403});},
        workspaceFetch:async()=>{calls.network++;return {ok:true,blob:async()=>"fixture"};}});
    vm.runInContext(realCode,context);
    return {calls,window,linked,voice,context,run:code=>vm.runInContext(code,context)};
}

test("unified missing, wrong-provider or independent TTS blocks device, network and call",async()=>{
    const f=fixture();
    for(const tts of [null,{...f.linked,linked:false},{...f.linked,provider:"groq"}]){
        f.window.personalSpeech.tts=tts;
        assert.equal(f.run("eligiblePersonalVoice(selectedCallProvider())"),false);
        f.context.voice=f.voice;
        assert.equal(await f.run('speakCallSentence("fixture",voice,new AbortController().signal,()=>{})'),
            "The selected model connection has no supported spoken-reply capability.");
        await assert.rejects(f.run('fetchServerTtsBlob("fixture",new AbortController().signal)'),error=>error.status===403);
    }
    assert.deepEqual(f.calls,{server:0,network:0,device:0});
});

test("matching own-key TTS never falls back after provider rejection; call requires matching STT too",async()=>{
    const f=fixture();f.window.personalSpeech.tts=f.linked;f.context.voice=f.voice;
    assert.equal(f.run("eligiblePersonalVoice(selectedCallProvider())"),true);
    assert.equal(await f.run('speakCallSentence("fixture",voice,new AbortController().signal,()=>{})'),"connection");
    assert.deepEqual(f.calls,{server:1,network:0,device:0});
    assert.equal(await f.run('fetchServerTtsBlob("fixture",new AbortController().signal)'),"fixture");
    f.window.personalSpeech.stt={...f.linked,provider:"groq"};
    assert.equal(f.run("eligiblePersonalVoice(selectedCallProvider())"),false);
    assert.deepEqual(f.calls,{server:1,network:1,device:0});
});

test("selection becoming unified during a legacy failed server attempt denies device fallback",async()=>{
    const f=fixture();f.window.personalProvider=null;f.window.personalSpeech=null;f.context.voice=f.voice;
    f.context.voicePreference=()=>"other-local";
    f.context.speakViaServerTts=async()=>{
        f.calls.server++;
        f.window.personalProvider={provider:"gemini-typed",revision:"fixture-chat",unifiedSpeech:true};
        throw Error("legacy attempt failed");
    };
    assert.equal(await f.run('speakCallSentence("fixture",voice,new AbortController().signal,()=>{})'),"connection");
    assert.deepEqual(f.calls,{server:1,network:0,device:0});
});


function mithiFixture(){
    const f=fixture();let local=0;
    f.window.personalProvider=null;f.window.personalSpeech=null;
    f.window.prefs={speechLanguage:"en"};
    f.context.voicePreference=()=>"mithi:satvik";
    f.context.voice=f.voice;f.context.operation=new AbortController().signal;
    f.window.mithiTTS={selected:value=>value==="mithi:satvik",speak:async(text,voice,signal)=>{
        assert.equal(voice,"mithi:satvik");assert.equal(signal,f.context.operation);local++;return "";
    }};
    return {...f,local:()=>local};
}

test("Mithi operation refuses a changed language and never silently sends later text to another TTS",async()=>{
    const f=mithiFixture();
    assert.equal(await f.run('speakCallSentence("first",voice,operation,()=>{})'),"");
    f.window.prefs.speechLanguage="ta";
    assert.equal(await f.run('speakCallSentence("second",voice,operation,()=>{})'),"Device voice changed. Start speech again.");
    assert.equal(f.local(),1);assert.deepEqual(f.calls,{server:0,network:0,device:0});
});

test("Mithi operation cannot switch to own-key TTS mid-read; fresh explicit API operation keeps no-fallback guard",async()=>{
    const f=mithiFixture();
    assert.equal(await f.run('speakCallSentence("first",voice,operation,()=>{})'),"");
    f.window.personalProvider={provider:"gemini-typed",revision:"fixture-chat",unifiedSpeech:true};
    f.window.personalSpeech={stt:{...f.linked,revision:"fixture-stt"},tts:f.linked};
    assert.equal(await f.run('speakCallSentence("second",voice,operation,()=>{})'),"Device voice changed. Start speech again.");
    assert.equal(f.local(),1);assert.deepEqual(f.calls,{server:0,network:0,device:0});
    // New operation still respects a freshly selected explicit provider.
    assert.equal(await f.run('speakCallSentence("fresh",voice,new AbortController().signal,()=>{})'),"connection");
    assert.equal(f.local(),1);assert.deepEqual(f.calls,{server:1,network:0,device:0});
});
