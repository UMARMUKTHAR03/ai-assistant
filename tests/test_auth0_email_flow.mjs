// Synthetic SDK only. The native flow is tested without any network, keys,
// passwords from a real user, email delivery or external provider UI.
import test from "node:test";
import assert from "node:assert/strict";
import {nativeFirebaseFlow} from "../guest/unified-auth-ui/native-firebase-flow.mjs";

function fixture({enabled=true,hash="",changeHash=false}={}){
  const origin="https://chattpg.example",requests=[],navigations=[];
  const location={origin,pathname:"/auth/firebase/login",search:"",hash,replace:v=>navigations.push(v)};
  const user={emailVerified:true};
  const auth={currentUser:null};
  const sdk={
    async signInWithEmailAndPassword(){auth.currentUser=user;return {user}},
    async reload(){},
    async getIdTokenResult(){if(changeHash)location.hash="";return {signInProvider:"password",token:"synthetic-id-token"}},
    async signOut(){auth.currentUser=null}
  };
  const flow=nativeFirebaseFlow({enabled:true,expectedOrigin:origin,auth,sdk,location,
    auth0EmailEnabled:enabled,request:async(path,opts)=>{requests.push({path,body:JSON.parse(opts.body),headers:opts.headers});return {ok:true,json:async()=>({ok:true})}}});
  return {flow,requests,navigations};
}
test("Explicit linked reauthentication goes to fixed own confirmation route",async()=>{
  const f=fixture({hash:"#auth0-link"});
  assert.equal(await f.flow.login("fixture@example.test","fixture-password"),"signed_in");
  assert.deepEqual(f.requests[0].body,{idToken:"synthetic-id-token",emailLink:true});
  assert.equal(f.requests[0].path,"/auth/firebase/session");
  assert.deepEqual(f.navigations,["/auth/auth0/link"]);
});
test("Default-off and ordinary sign-in do not issue link proof",async()=>{
  for(const opts of [{enabled:false,hash:"#auth0-link"},{enabled:true,hash:""}]){
    const f=fixture(opts);
    await f.flow.login("fixture@example.test","fixture-password");
    assert.deepEqual(f.requests[0].body,{idToken:"synthetic-id-token"});
    assert.deepEqual(f.navigations,["/"]);
  }
});
test("Changing navigation during explicit reauthentication cannot grant link proof",async()=>{
  const f=fixture({hash:"#auth0-link",changeHash:true});
  await assert.rejects(f.flow.login("fixture@example.test","fixture-password"));
  assert.equal(f.requests.length,0);
  assert.equal(f.navigations.length,0);
});
