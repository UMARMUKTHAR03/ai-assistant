import test from "node:test";
import assert from "node:assert/strict";
import {nativeFirebaseFlow} from "../guest/unified-auth-ui/native-firebase-flow.mjs";
import {webcrypto} from "node:crypto";
import {enableRememberGoogle,disableRememberGoogle,rememberVerifiedGoogle,matchRememberedGoogle,hintStillCurrent,isRememberGoogleEnabled} from "../guest/unified-auth-ui/remember-google.mjs";

const origin="https://oxygen.example", key="oxygen.google.redirect.v1.fixture-project";
function fixture(opts={}) {
  const calls=[], store=new Map(), auth={currentUser:null}, redirectAuth={}, user={emailVerified:true,email:"google-fixture@example.test"};
  const location={origin,pathname:"/auth/firebase/login",search:"",hash:"",replace:(path)=>calls.push(["replace",path]),...opts.location};
  const tab={setItem:(k,v)=>store.set(k,v),getItem:(k)=>store.get(k)??null,removeItem:(k)=>store.delete(k)};
  const sdk={
    GoogleAuthProvider:class {setCustomParameters(params){calls.push(["params",params]);}},
    signInWithRedirect:async a=>calls.push(["redirect",a]),
    signInWithPopup:async a=>{calls.push(["popup",a]);return {user};},
    getRedirectResult:async a=>{calls.push(["result",a]);if(opts.changeModeOnResult)location.hash="#signup";return opts.result===undefined?{operationType:"signIn",providerId:"google.com",user}:opts.result;},
    reload:async a=>{calls.push(["reload",a]);if(opts.unverified)a.emailVerified=false;},
    getIdTokenResult:async()=>({signInProvider:opts.provider||"google.com",token:"fixture-id-token"}),
    signOut:async a=>calls.push(["signout",a])
  };
  const request=async(path,init)=>{calls.push(["request",path,init]);return opts.denied?{ok:false,status:403}:opts.setup&&!init.body.includes("onboarding")?{ok:false,status:409,json:async()=>({next:"onboarding"})}:{ok:true,json:async()=>({ok:true})};};
  const flow=nativeFirebaseFlow({enabled:true,expectedOrigin:origin,identity:"fixture-only",location,auth,sdk,request,signupEnabled:true,googleEnabled:true,
    getRedirectAuth:opts.popupOnly?null:()=>redirectAuth,redirectProject:"fixture-project",getTabStorage:()=>tab,rememberGoogle:opts.remember?email=>{calls.push(["remember",email]);}:undefined,forgetGoogle:opts.remember?()=>{calls.push(["forget"]);}:undefined});
  return {flow,calls,store,auth,redirectAuth,user};
}
test("popup remains available without reviewed redirect mode",async()=>{
  const {flow,calls,auth}=fixture({popupOnly:true});
  assert.equal(flow.startGoogleRedirect,undefined);
  assert.equal(await flow.googleLogin(),"signed_in");
  assert.deepEqual(calls.find(c=>c[0]==="popup"),["popup",auth]);
  assert.deepEqual(calls.at(-1),["replace","/"]);
});
test("verified redirect requires one tab marker and exchanges only verified SDK token",async()=>{
  const {flow,calls,store,redirectAuth}=fixture();
  assert.equal(await flow.finishGoogleRedirect(),"no_redirect");
  assert.equal(calls.length,0);
  await flow.startGoogleRedirect();
  assert.ok(store.has(key));
  assert.deepEqual(calls[1],["redirect",redirectAuth]);
  assert.equal(await flow.finishGoogleRedirect(),"signed_in");
  assert.ok(!store.has(key));
  assert.deepEqual(calls.find(c=>c[0]==="signout"),["signout",redirectAuth]);
  const [_,path,init]=calls.find(c=>c[0]==="request");
  assert.equal(path,"/auth/firebase/session");
  assert.equal(init.mode,"same-origin");assert.equal(init.credentials,"same-origin");assert.equal(init.redirect,"error");
  assert.deepEqual(JSON.parse(init.body),{idToken:"fixture-id-token"});
  assert.deepEqual(calls.at(-1),["replace","/"]);
  assert.equal(await flow.finishGoogleRedirect(),"no_redirect");
});
test("missing SDK result consumes redirect marker without session or provider retry",async()=>{
  const {flow,store,calls}=fixture({result:null});store.set(key,String(Date.now()));
  assert.equal(await flow.finishGoogleRedirect(),"redirect_incomplete");
  assert.ok(!store.has(key));assert.equal(calls.filter(c=>["request","replace","popup","remember"].includes(c[0])).length,0);
  assert.equal(calls.filter(c=>c[0]==="signout").length,1);
});
for (const [name,opts] of [["wrong provider",{provider:"apple.com"}],["unverified email",{unverified:true}]]){
  test("redirect rejects "+name,async()=>{
    const {flow,store,calls}=fixture(opts);store.set(key,String(Date.now()));
    await assert.rejects(flow.finishGoogleRedirect());
    assert.ok(!store.has(key));
    assert.equal(calls.filter(c=>c[0]==="request"||c[0]==="replace").length,0);
  });
}
test("cross-origin, query injection and stale marker fail closed",async()=>{
  assert.equal(fixture({location:{origin:"https://incorrect.invalid"}}).flow,null);
  const bad=fixture({location:{search:"?next=https://incorrect.invalid"}});
  await assert.rejects(bad.flow.startGoogleRedirect());
  assert.equal(bad.calls.length,0);
  const stale=fixture();stale.store.set(key,String(Date.now()-11*60*1000));
  await assert.rejects(stale.flow.finishGoogleRedirect());
  assert.equal(stale.calls.length,0);
});

test("provider completion cannot exchange after auth mode changes while SDK result is pending",async()=>{
  const {flow,store,calls}=fixture({changeModeOnResult:true});
  store.set(key,String(Date.now()));
  await assert.rejects(flow.finishGoogleRedirect());
  assert.equal(calls.filter(c=>c[0]==="request"||c[0]==="replace").length,0);
  assert.ok(!store.has(key));
});

test("remembered routing preference is opt-in, local, salted, revocable and expires",async()=>{
  const raw=new Map(), tab={getItem:k=>raw.get(k)??null,setItem:(k,v)=>raw.set(k,v),removeItem:k=>raw.delete(k)};
  let now=100000, clock=()=>now, options={clock,crypto:webcrypto};
  const email="verified-fixture@example.test";
  assert.equal(await rememberVerifiedGoogle(tab,email,options),false);
  assert.equal(raw.size,0);assert.equal(await matchRememberedGoogle(tab,email,options),null);
  assert.ok(enableRememberGoogle(tab,now));assert.equal(await matchRememberedGoogle(tab,email,options),null);
  assert.ok(await rememberVerifiedGoogle(tab,email,options));
  assert.ok(!JSON.stringify([...raw]).includes(email));
  assert.ok(!JSON.stringify([...raw]).includes("fixture-id-token"));
  const proof=await matchRememberedGoogle(tab,email,options);assert.ok(proof);
  assert.equal(await matchRememberedGoogle(tab,"different@gmail.com",options),null);
  assert.equal(await matchRememberedGoogle(tab,email.toUpperCase(),options),proof);
  assert.ok(hintStillCurrent(tab,proof,now));
  assert.ok(await rememberVerifiedGoogle(tab,email,options));
  assert.notEqual(await matchRememberedGoogle(tab,email,options),proof);
  assert.equal(hintStillCurrent(tab,proof,now),false);
  disableRememberGoogle(tab);assert.equal(raw.size,0);
  assert.equal(await matchRememberedGoogle(tab,email,options),null);
  enableRememberGoogle(tab,now);assert.ok(await rememberVerifiedGoogle(tab,email,options));
  now+=30*60*1000;assert.equal(isRememberGoogleEnabled(tab,now),false);
  assert.equal(await matchRememberedGoogle(tab,email,options),null);assert.equal(raw.size,0);
});
test("remember callback follows actual accepted verified Google session only",async()=>{
  for(const opts of [{remember:true},{remember:true,popupOnly:true}]){
    const {flow,calls}=fixture(opts);
    if(!opts.popupOnly){await flow.startGoogleRedirect();await flow.finishGoogleRedirect();}
    else await flow.googleLogin();
    const requestIndex=calls.findIndex(c=>c[0]==="request");
    assert.deepEqual(calls[requestIndex+1],["remember","google-fixture@example.test"]);
    assert.deepEqual(calls.at(-1),["replace","/"]);
  }
  for(const opts of [{remember:true,denied:true},{remember:true,unverified:true},{remember:true,provider:"password"}]){
    const {flow,calls}=fixture(opts);await flow.startGoogleRedirect();
    await assert.rejects(flow.finishGoogleRedirect());
    assert.equal(calls.filter(c=>c[0]==="remember").length,0);
  }
  const qrFlow=fixture({remember:true,location:{hash:"#qr-phone"}});
  await qrFlow.flow.startGoogleRedirect();
  assert.equal(await qrFlow.flow.finishGoogleRedirect(),"signed_in_for_qr");
  assert.equal(qrFlow.calls.filter(c=>c[0]==="remember").length,0);
  assert.equal(qrFlow.calls.filter(c=>c[0]==="forget").length,1);
  const {flow,calls}=fixture({remember:true,setup:true,popupOnly:true});
  assert.equal(await flow.googleLogin(),"onboarding_required");
  assert.equal(calls.filter(c=>c[0]==="remember").length,0);
  assert.equal(await flow.finishOnboarding({name:"Fixture",birthday:"1990-01-01",acknowledged:true}),"signed_in");
  assert.deepEqual(calls.at(-2),["remember","google-fixture@example.test"]);
});
