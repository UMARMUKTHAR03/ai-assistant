// Optional, short-lived same-tab routing preference, NEVER authentication.
// No email text, identity token, credential or account lookup is persisted.
// Browser tab duplication can copy sessionStorage; this is only a UI hint
// and cannot authenticate, prove account membership or link identities.
export const rememberOptKey="chattpg.google-remember-opt.v1";
const hintKey="chattpg.google-remember-hint.v1";
const ttl=30*60*1000;
const formatEmail=email=>typeof email==="string"&&email.length<=254&&/^[\x21-\x7e]+$/.test(email)&&/^\S+@[^\s@]+\.[^\s@]+$/.test(email)?email.toLowerCase():null;
function opt(storage, now){
  try{
    const expiry=Number(storage.getItem(rememberOptKey));
    if(Number.isSafeInteger(expiry)&&expiry>now&&expiry<=now+ttl)return expiry;
    disableRememberGoogle(storage);return 0;
  }catch{return 0;}
}
export function isRememberGoogleEnabled(storage,now=Date.now()){
  return Boolean(opt(storage,now));
}
export function disableRememberGoogle(storage){
  try{storage.removeItem(rememberOptKey);storage.removeItem(hintKey);}catch{}
}
export function enableRememberGoogle(storage,now=Date.now()){
  disableRememberGoogle(storage);
  try{storage.setItem(rememberOptKey,String(now+ttl));return Boolean(opt(storage,now));}catch{return false;}
}
export function forgetRememberedGoogle(storage){
  try{storage.removeItem(hintKey);}catch{}
}
function exactHint(storage,now){
  try{
    const expiry=opt(storage,now), raw=storage.getItem(hintKey);
    if(!expiry||!raw)return null;
    const h=JSON.parse(raw);
    if(!h||Object.keys(h).sort().join(",")!=="expiresAt,hash,salt"||
       typeof h.salt!=="string"||!/^[a-f0-9]{32}$/.test(h.salt)||typeof h.hash!=="string"||!/^[a-f0-9]{64}$/.test(h.hash)||
       !Number.isSafeInteger(h.expiresAt)||h.expiresAt<=now||h.expiresAt>expiry)return null;
    return {raw, h, expiry};
  }catch{return null;}
}
const hex=bytes=>Array.from(bytes,x=>x.toString(16).padStart(2,"0")).join("");
async function digest(email,salt,crypto){
  return hex(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(salt+"\0"+email))));
}
// Called only by the bridge after a real Google SDK result AND successful
// verified own-origin server session (including completed onboarding).
export async function rememberVerifiedGoogle(storage,email,{clock=Date.now,crypto=globalThis.crypto}={}){
  const address=formatEmail(email), expiry=opt(storage,clock());
  if(!address||!expiry||!crypto?.subtle){forgetRememberedGoogle(storage);return false;}
  try{
    forgetRememberedGoogle(storage);
    const salt=hex(crypto.getRandomValues(new Uint8Array(16)));
    const hash=await digest(address,salt,crypto);
    if(opt(storage,clock())!==expiry)return false;
    storage.setItem(hintKey,JSON.stringify({salt,hash,expiresAt:expiry}));
    return Boolean(exactHint(storage,clock()));
  }catch{return false;}
}
// The proof stays in the page closure while the visibly labelled action is
// offered. Never send it to the server or provider; recheck expiry/revocation
// before a trusted click can route to the real Google authorization page.
export async function matchRememberedGoogle(storage,email,{clock=Date.now,crypto=globalThis.crypto}={}){
  const a=formatEmail(email), snapshot=exactHint(storage,clock());
  if(!a||!snapshot||!crypto?.subtle)return null;
  try{
    return await digest(a,snapshot.h.salt,crypto)===snapshot.h.hash&&hintStillCurrent(storage,snapshot.raw,clock())?snapshot.raw:null;
  }catch{return null;}
}
export function hintStillCurrent(storage,proof,now=Date.now()){
  return typeof proof==="string"&&exactHint(storage,now)?.raw===proof;
}
