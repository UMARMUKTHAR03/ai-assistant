"use strict";
// The single-host guest build has one real ChatTPG auth flow and no simulated
// credentials, demo session or local copy of an identity provider’s sign-in.
const demoAccount = false; // Shared tool menu: a public guest is not authenticated.
// Returning to the guest app means the previous intended auth handoff was
// abandoned. The same-tab successful auth path goes to the signed-in receiver,
// not this guest document.
clearGuestConnectorIntent();
// Re-entering the guest document means the previous auth handoff was
// abandoned. Keep any visible draft in the page, but retire the stored copy.
function clearAbandonedGuestDraft(){try{sessionStorage.removeItem("chattpg.guest-draft.v1");}catch{}}
clearAbandonedGuestDraft();
window.addEventListener("pageshow",event=>{if(event.persisted){clearGuestConnectorIntent();clearAbandonedGuestDraft();}});
function openGuestAuth(hash) {
  const target=guestAuthTarget(hash);
  if (target) location.assign(target);
}
function paintPreviewRoute(focus=true) {
  closeSidebarResearch();
  const target=guestAuthTarget(location.hash);
  if (target) { location.replace(target); return; }
  if (modal.open) modal.close();
  if ($("reply-share").open) $("reply-share").close();
  setMenu(false);
  const panelEl=$("panel");
  const slot=panelEl.dataset.referenceDetailSlot || modal.dataset.routeSlot || document.activeElement?.closest(".directory-card")?.dataset.slot;
  const tool=panelEl.dataset.referenceDetailTool || modal.dataset.routeTool || document.activeElement?.closest(".directory-card")?.dataset.tool;
  delete modal.dataset.routeSlot;
  delete modal.dataset.routeTool;
  let panel=currentPanel();
  if(panel&&!Object.hasOwn(panels,panel)){
    // Unknown public panel names only: keep all valid feature, connector and
    // auth/deep-link paths untouched and do not add a broken history entry.
    history.replaceState(null,"","#home");panel="";
  }
  const id=new URLSearchParams(location.hash.slice(1)).get("tool");
  const ref=panel==="plugins" && currentPluginCategory().startsWith("ref:") && referenceTool(id);
  showPanel(panel,focus && !ref);
  if (panel!=="plugins") return;
  const entry=window.oxygenPluginDirectory.find(t=>t.id===id);
  if (ref) presentReferenceTool(ref);
  else if (entry) presentTool(entry);
  else if (slot) document.querySelector('[data-slot="'+CSS.escape(slot)+'"]')?.focus({preventScroll:false});
  else if (tool) document.querySelector('.directory-card[data-tool="'+CSS.escape(tool)+'"]')?.focus({preventScroll:true});
}
$("skip-preview").onclick=e=>{
  e.preventDefault();
  if(!$("panel").hidden){
    const heading=$("panel-title");
    if(heading)heading.focus();
  }else prompt.focus();
};
const originalGuestNavigate=navigate;
navigate=function(key,category="") {
  if ($("reply-share").open) $("reply-share").close();
  setMenu(false);
  originalGuestNavigate(key,category);
};
// Only account CTAs open the compact chooser. Feature gates and connector
// links keep their existing fixed auth routes and intent behavior. The chooser
// never receives credentials; its links lead to ChatTPG's actual auth page.
let authChooserTrigger = null, chooserVersion=0, guestTitleBeforeAuth="", skipAuthFocusRestore=false, authChooserNativeFocus=null;
const authMethodKey="oxygen.auth.method.v1",googleHandoffKey="oxygen.auth.google-handoff.v1",emailHandoffKey="oxygen.auth.email-handoff.v1";
function clearAuthMethod(){try{sessionStorage.removeItem(authMethodKey);sessionStorage.removeItem(googleHandoffKey);sessionStorage.removeItem(emailHandoffKey);}catch{}}
function chooserMark(){const mark=document.createElement("img");mark.src="./assets/oxygen-mark.svg";mark.alt="";mark.width=24;mark.height=24;return mark;}
let previewFeatureGate=false;
const guestAuthTitle="Log in or sign up to ChatTPG";
function guestAuthDescription(){
  return (previewFeatureGate?"Sign in to try the free demo. ":"")+"ChatTPG is independent, not an OpenAI service.";
}
function clearAuthModalExtras(){
  $("auth-modal-links")?.remove();
  $("auth-modal-footer")?.remove();
}
function paintAuthChoices(signup=false){
  if(!modal.open)authChooserNativeFocus=document.activeElement;
  skipAuthFocusRestore=false;
  $("dialog-title").removeAttribute("tabindex");
  clearAuthModalExtras();
  presentDialog({title:guestAuthTitle,
    text:guestAuthDescription(),mark:chooserMark(),requiresAccount:false});
  paintMethods(signup);
}
// Fixed, local artwork; use the existing reviewed Google mark only on the
// configured Google action and the existing official Apple button artwork.
// Neither artwork nor loading an image authorizes a provider.
const googleArtPath="/auth/firebase/art/google-g.png";
function paintGoogleMark(badge){
  // Link availability comes from the server, not from completion of an image
  // request. Until the official same-origin PNG is decoded, keep a neutral
  // sign-in arrow visible (also useful when the request is slow or fails).
  badge.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12h13m-5-5 5 5-5 5m5-15h3v20h-3"/></svg>';
  const image=new Image(20,20);image.alt="";image.src=googleArtPath;
  image.decode().then(()=>badge.replaceChildren(image)).catch(()=>{});
}
function methodContent(item, method, label, available=false, checking=false){
  delete item.dataset.appleArt;
  const badge=document.createElement("span");badge.className="auth-method-icon";badge.setAttribute("aria-hidden","true");
  if(method==="google"&&available){
    paintGoogleMark(badge);
  }else{
    const glyph={google:'<circle cx="12" cy="12" r="9"/><path d="M8 12h8m-4-4v8"/>',qr:icons.qr,
      apple:'<rect x="4" y="4.5" width="16" height="12" rx="1.5"/><path d="M2 19.5h20M9 19.5h6"/>',
      phone:'<path d="M7 3.5 4.5 5a2 2 0 0 0-.8 2.4 18 18 0 0 0 12.9 12.9 2 2 0 0 0 2.4-.8l1.5-2.5-4.5-3-1.7 1.7a12 12 0 0 1-6-6L10 8z"/>',email:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/>'}[method];
    badge.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+glyph+'</svg>';
  }
  const text=document.createElement("span");text.className="auth-method-label";text.textContent=label;
  if(method==="apple"&&available){
    // Only a real enabled sign-in can display branded button artwork.
    // The repository already contains intact official web-button assets.
    // Do not crop, recolor or trace their icon; maintain their aspect ratio.
    const art=document.createElement("span");art.className="auth-apple-art";
    art.setAttribute("aria-hidden","true");
    const images=["black","white"].map(t=>{
      const img=new Image(210,44);img.alt="";img.className="auth-apple-"+t;
      img.src="/auth/firebase/art/apple-"+t+".png";art.append(img);return img;
    });
    item.replaceChildren(text);
    Promise.all(images.map(img=>img.decode())).then(()=>{
      if(text.parentNode!==item)return;
      item.prepend(art);item.dataset.appleArt="";text.classList.add("auth-art-label");
    }).catch(()=>{});
  }else if(method==="apple")item.replaceChildren(text);
  else item.replaceChildren(badge,text);
  if(!available&&!checking){
    item.dataset.unavailable="true";
    if(method==="apple"||method==="phone"){
      // Informational buttons never begin provider authorization. Retain
      // explicit accessible status and a mouse tooltip; activation gives
      // the same concise transient notice without any credential prompt.
      const info=method==="apple"?"Continue with Apple":"Continue with phone";
      text.textContent=info;
      item.setAttribute("aria-label",info+": currently unavailable");
      item.title=info+": currently unavailable";
      item.removeAttribute("aria-disabled");
    }else{
      const note=document.createElement("small");note.className="auth-method-unavailable";note.textContent="Unavailable";note.setAttribute("aria-hidden","true");item.append(note);
      item.setAttribute("aria-label",label+", unavailable");
    }
  }
}
// Same-page, first-party QR handoff. The server creates the challenge and
// decides whether a directly authenticated phone approved it. Neither the
// QR fragment nor the redemption secret is persisted or used as a login token.
let guestQR=null;
const guestQRPost=async(op,payload)=>{
  const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),10000);
  try{
    const response=await fetch("/auth/qr/"+op,{method:"POST",mode:"same-origin",credentials:"same-origin",
      referrerPolicy:"same-origin",referrer:"/",redirect:"error",cache:"no-store",signal:controller.signal,
      headers:{"Content-Type":"application/json","X-Oxygen-Auth":"1"},body:JSON.stringify(payload)});
    return {ok:response.ok,status:response.status,data:await response.json()};
  }finally{clearTimeout(timeout);}
};
function guestQRStopClock(run){clearTimeout(run.poll);clearInterval(run.clock);run.poll=run.clock=null;}
function guestQRActive(run){return guestQR===run&&modal.open&&authChooserTrigger!==null;}
function guestQREnded(run,message){
  guestQRStopClock(run);run.grant=null;run.picture.removeAttribute("src");run.code.textContent="";run.details.hidden=true;
  if(!guestQRActive(run))return;
  run.status.textContent=message;run.restart.hidden=false;run.restart.focus();
}
function guestQRBusy(run){run.status.textContent="Checking this QR request. Try again in a moment.";}
// No visible close/back operation while approval redemption is in flight:
// a server completion may already have issued a legitimate session cookie.
async function leaveGuestQR(toMethods){
  const run=guestQR;if(!run)return;
  if(run.busy){guestQRBusy(run);return;}
  guestQRStopClock(run);
  run.busy=true;const grant=run.grant;
  if(grant){
    run.status.textContent="Cancelling QR sign-in…";
    try{
      if(!(await guestQRPost("cancel",grant)).ok)throw Error();
    }catch{
      run.busy=false;guestQREnded(run,"Stopped watching this request. Cancellation was not confirmed. Do not approve the old code; choose Back to leave this screen.");return;
    }
  }
  run.grant=null;run.picture.removeAttribute("src");run.code.textContent="";
  if(!guestQRActive(run))return;
  guestQR=null;modal.classList.remove("guest-qr-mode");
  if(toMethods){
    document.title=run.signup?"Create your ChatTPG account":"Log in to ChatTPG";
    paintMethods(run.signup);
  }else modal.close();
}
async function guestQRPoll(run){
  if(!guestQRActive(run)||!run.grant||run.busy)return;
  if(Date.now()>=run.expires){guestQREnded(run,"This QR code expired. Stay signed in on your phone and get a new code.");return;}
  run.busy=true;
  try{
    const result=await guestQRPost("redeem",run.grant);
    if(!guestQRActive(run))return;
    if(result.ok&&result.data?.state==="approved"){
      guestQRStopClock(run);run.grant=null;run.picture.removeAttribute("src");run.code.textContent="";
      // A confirmed different sign-in method retires a remembered Google match.
      try{sessionStorage.removeItem("chattpg.google-remember-hint.v1");}catch{}
      run.status.textContent="Approval confirmed. Opening ChatTPG…";location.replace("/");return;
    }
    if(!result.ok||result.data?.state!=="pending"){
      guestQREnded(run,"This QR request ended. Get a new QR code to start again.");return;
    }
    run.status.textContent="Waiting for phone approval.";
    run.poll=setTimeout(()=>guestQRPoll(run),3000);
  }catch{
    if(guestQRActive(run))guestQREnded(run,"QR approval could not be confirmed. Check your connection; do not approve the old request.");
  }finally{run.busy=false;}
}
async function guestQRCreate(run) {
  if(!guestQRActive(run)||run.busy)return;
  run.busy=true;run.restart.hidden=true;run.details.hidden=true;run.status.textContent="Creating your ChatTPG QR code…";
  try{
    const result=await guestQRPost("create",{}),d=result.data;
    if(!result.ok||!Number.isInteger(d?.expiresIn)||d.expiresIn<1||d.expiresIn>120||
      !/^[A-Za-z0-9_-]{32}$/.test(d?.ticket)||!/^[A-Za-z0-9_-]{43}$/.test(d?.secret)||
      !/^\d{8}$/.test(d?.code)||typeof d.image!=="string"||d.image.length>180000||
      !/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(d.image))throw Error();
    const grant={ticket:d.ticket,secret:d.secret};
    if(!guestQRActive(run)){void guestQRPost("cancel",grant).catch(()=>{});return;}
    run.grant=grant;run.expires=Date.now()+d.expiresIn*1000;
    const update=()=>{const remaining=Math.max(0,Math.ceil((run.expires-Date.now())/1000));run.timer.textContent=Math.floor(remaining/60)+":"+String(remaining%60).padStart(2,"0");};
    update();run.clock=setInterval(update,1000);run.picture.src=d.image;run.code.textContent=d.code;run.details.hidden=false;
    run.status.textContent="Waiting for phone approval.";
    run.poll=setTimeout(()=>guestQRPoll(run),3000);
  }catch{
    if(guestQRActive(run))guestQREnded(run,"Could not create a QR code. If already signed in on this browser, use a separate signed-out browser. Otherwise wait and try again.");
  }finally{run.busy=false;}
}
function showGuestQR(signup){
  if(guestQR||!modal.open||!authChooserTrigger)return;
  ++chooserVersion;clearAuthMethod();clearAuthModalExtras();modal.classList.add("guest-qr-mode");
  $("dialog-title").textContent="Scan to sign in to ChatTPG";
  document.title="QR sign-in · ChatTPG";
  // A QR approval signs in an existing verified account, regardless of
  // which chooser opened it. Don't carry signup/demo copy into this step.
  $("dialog-description").textContent="ChatTPG is independent, not an OpenAI service.";
  // Retain the visibly independent first-party identity above the QR panel.
  const actions=$("dialog-actions");actions.replaceChildren();
  const element=(tag,id,copy)=>{const e=document.createElement(tag);if(id)e.id=id;if(copy)e.textContent=copy;return e;};
  const explanation=element("p","guest-qr-explanation","Scan with your phone. Match the ChatTPG account and code on both devices. Approve only a request you started.");
  const details=element("section","guest-qr-details");details.hidden=true;
  const picture=element("img","guest-qr-picture");picture.alt="ChatTPG QR code for approving this sign-in";picture.width=208;picture.height=208;
  const codeLine=element("p",null,"Comparison code: "),code=element("strong","guest-qr-code");codeLine.append(code);
  const timeLine=element("p",null,"Time left: "),timer=element("span","guest-qr-time");timer.setAttribute("role","timer");timer.setAttribute("aria-live","off");timeLine.append(timer);
  const review=element("div","guest-qr-review");review.append(codeLine,timeLine);details.append(picture,review);
  const status=element("p","guest-qr-status");status.setAttribute("role","status");status.className="auth-method-status";
  const restart=element("button","guest-qr-restart","Get a new QR code");restart.type="button";restart.className="pill";restart.hidden=true;
  const back=element("button","guest-qr-back","Cancel QR sign-in");back.type="button";back.className="pill auth-method-back";
  const run={signup,details,picture,code,timer,status,restart,grant:null,busy:false,poll:null,clock:null,expires:0};
  guestQR=run;restart.onclick=()=>guestQRCreate(run);back.onclick=()=>leaveGuestQR(true);
  actions.append(explanation,details,status,restart,back);$("dialog-title").focus();void guestQRCreate(run);
}
modal.querySelector(".dialog-close").addEventListener("submit",event=>{
  if(guestQR){event.preventDefault();void leaveGuestQR(false);}
});
modal.addEventListener("cancel",event=>{
  if(guestQR){event.preventDefault();void leaveGuestQR(false);}
});
// On a page navigation, stop polling; unmatched/abandoned server grants expire.
window.addEventListener("pagehide",()=>{
  const email=document.getElementById("guest-auth-email");if(email)email.value="";
  if(guestQR){guestQRStopClock(guestQR);guestQR.picture.removeAttribute("src");guestQR.code.textContent="";guestQR=null;}
});
window.addEventListener("pageshow",event=>{
  if(event.persisted&&modal.open&&modal.classList.contains("guest-auth-chooser"))modal.close();
});
// Address-only guest form. No password, OTP, account lookup or provider call
// occurs here. The actual credential flow remains on ChatTPG's auth document.
function guestEmailEntry(signup,target,status,rememberGoogleReady=false){
  const entry=document.createElement("form");entry.className="guest-email-entry";entry.dataset.authMethod="email";
  entry.setAttribute("aria-label","Continue with your ChatTPG email");entry.noValidate=true;
  const divider=document.createElement("div");divider.className="guest-email-divider";divider.textContent="OR";
  divider.setAttribute("aria-hidden","true");
  const label=document.createElement("label");label.htmlFor="guest-auth-email";label.textContent="Email address";
  const email=document.createElement("input");email.id=label.htmlFor;email.type="email";email.required=true;
  email.maxLength=254;email.autocomplete="email";email.autocapitalize="none";email.spellcheck=false;email.placeholder=" ";
  const emailField=document.createElement("div");emailField.className="guest-email-field";emailField.append(label,email);
  // No field name: even if script handling failed, there is no address to serialize.
  const send=document.createElement("button");send.type="submit";send.className="pill primary guest-email-continue";
  send.textContent="Continue";send.setAttribute("aria-label","Continue with email");
  entry.append(divider,emailField,send);
  let checkVersion=0, pendingRememberCheck=0, remembered=null;
  const resetRemembered=()=>{
    remembered=null;send.textContent="Continue";send.setAttribute("aria-label","Continue with email");
  };
  email.addEventListener("input",async()=>{
    email.removeAttribute("aria-invalid");status.textContent="";delete status.dataset.emailValidation;
    const version=++checkVersion,address=email.value.trim();resetRemembered();pendingRememberCheck=0;send.disabled=false;
    if(signup||!rememberGoogleReady||!address||!email.validity.valid)return;
    try{
      // Do not load the optional module or inspect a hint before opt-in.
      const expiry=Number(sessionStorage.getItem("chattpg.google-remember-opt.v1"));
      if(!Number.isSafeInteger(expiry)||expiry<=Date.now()||expiry>Date.now()+30*60*1000){
        sessionStorage.removeItem("chattpg.google-remember-opt.v1");sessionStorage.removeItem("chattpg.google-remember-hint.v1");return;
      }
      pendingRememberCheck=version;send.disabled=true;
      const m=await import("/auth/firebase/remember-google.mjs");
      const proof=await m.matchRememberedGoogle(sessionStorage,address);
      if(!proof||version!==checkVersion||!entry.isConnected||!modal.open||email.value.trim()!==address)return;
      remembered={address,proof,m};
      send.textContent="Continue with Google";send.setAttribute("aria-label","Continue with Google for this email");
    }catch{/* Explicit Google and password paths remain unchanged. */}
    finally{if(pendingRememberCheck===version){pendingRememberCheck=0;send.disabled=false;}}
  });
  entry.addEventListener("submit",event=>{
    event.preventDefault();
    if(pendingRememberCheck)return;
    const address=email.value.trim();
    if(!address||address.length>254||!/^[\x21-\x7e]+$/.test(address)||!/^\S+@[^\s@]+\.[^\s@]+$/.test(address)||!email.validity.valid){
      email.setAttribute("aria-invalid","true");status.dataset.emailValidation="true";
      status.textContent="Enter a valid email address";email.focus();return;
    }
    const dest=new URL(target,location.origin);
    if(dest.origin!==location.origin||dest.pathname!=="/auth/firebase/login"||dest.search||dest.hash!==(signup?"#signup":"")){
      status.textContent="This sign-in route is unavailable.";return;
    }
    clearAuthMethod();
    // A remembered match is only a routing hint and the visible button
    // explicitly names Google. Never launch from a stale/forged synthetic
    // action, guess from the email suffix, or convert a signup to Google.
    if(remembered){
      try{
        if(!event.isTrusted||signup||remembered.address!==address||!remembered.m.hintStillCurrent(sessionStorage,remembered.proof))throw Error();
        sessionStorage.setItem(authMethodKey,JSON.stringify({method:"google",signup:false,expiresAt:Date.now()+120000}));
        sessionStorage.setItem(googleHandoffKey,JSON.stringify({issuedAt:Date.now(),signup:false}));
      }catch{
        clearAuthMethod();resetRemembered();status.textContent="Remembered sign-in expired. Choose Google or continue with email.";return;
      }
    }else try{
      sessionStorage.setItem(authMethodKey,JSON.stringify({method:"email",signup,expiresAt:Date.now()+120000}));
      if(event.isTrusted){
        const value=JSON.stringify({address,signup,issuedAt:Date.now()});
        sessionStorage.setItem(emailHandoffKey,value);
        setTimeout(()=>{try{if(sessionStorage.getItem(emailHandoffKey)===value)sessionStorage.removeItem(emailHandoffKey);}catch{}},30000);
      }
    }catch{}
    // Forward only an origin referrer to the exact first-party auth route;
    // the address is never a navigation parameter or a form submission.
    email.value="";send.disabled=true;
    const next=document.createElement("a");next.href=dest.href;next.referrerPolicy="origin";next.hidden=true;
    document.body.append(next);next.click();next.remove();
  });
  return {entry,input:email};
}
const googleReturnNotices=new Set([
  "Google sign-in was not completed. Try again or use your original sign-in method.",
  "Could not reach the sign-in service. Check your connection before trying again.",
  "Too many sign-in attempts. Wait before trying again.",
  "ChatTPG could not open your workspace right now. Try again later.",
  "ChatTPG could not confirm your workspace session. Use your original sign-in method or contact support.",
  "Google sign-in could not be confirmed. Choose a sign-in method and try again.",
  "This browser could not open Google sign-in. Open ChatTPG directly in Safari or Chrome and try there."
]);
let nextGoogleReturnNotice="";
async function paintMethods(signup){
  const returnNotice=nextGoogleReturnNotice;nextGoogleReturnNotice="";
  const version=++chooserVersion;clearAuthMethod();
  const actions=$("dialog-actions"), title=$("dialog-title"), description=$("dialog-description");
  title.textContent=guestAuthTitle;
  description.textContent=guestAuthDescription();
  actions.replaceChildren();
  const status=document.createElement("p");status.className="auth-method-status";status.setAttribute("role","status");
  status.textContent="Checking available sign-in methods…";
  // Availability feedback is a short, non-blocking top notice. Keep the
  // existing live region and let genuine sign-in/validation errors stay inline.
  let unavailableTimer=null,unavailableMessage="";
  const stopUnavailable=()=>{
    clearTimeout(unavailableTimer);unavailableTimer=null;unavailableMessage="";
    status.removeAttribute("data-unavailable-toast");
  };
  const statusObserver=new MutationObserver(()=>{
    if(unavailableMessage && status.textContent!==unavailableMessage)stopUnavailable();
  });
  statusObserver.observe(status,{childList:true,characterData:true,subtree:true});
  const unavailableToast=method=>{
    stopUnavailable();
    unavailableMessage=(method==="apple"?"Apple sign-in":"Phone verification code sign-in")+
      " — Service unavailable right now. Choose another sign-in method.";
    status.textContent=unavailableMessage;status.dataset.unavailableToast="";
    unavailableTimer=setTimeout(()=>{
      if(status.textContent===unavailableMessage)status.textContent="";
      stopUnavailable();
    },5000);
  };
  const methodLinks={},labels={google:"Continue with Google",apple:"Continue with Apple",phone:"Continue with phone",qr:"Continue with QR code",email:"Continue with email"};
  for(const [method,label] of Object.entries(labels)){
    const item=document.createElement("button");item.type="button";item.className="pill";item.dataset.authMethod=method;
    methodContent(item,method,label,false,true);
    item.setAttribute("aria-disabled","true");
    item.onclick=()=>{
      if(item.dataset.unavailable==="true"&&(method==="apple"||method==="phone")){
        unavailableToast(method);return;
      }
      stopUnavailable();
      status.textContent=item.dataset.unavailable==="true"
        ? labels[method]+" — Service unavailable right now. Choose another sign-in method."
        : "Checking available sign-in methods…";
    };
    actions.append(item);methodLinks[method]=item;
  }
  actions.append(status);
  // The native close control and Escape return to the original site
  // launcher, whose footer exposes Terms, Privacy and Data use. Keep the
  // selected login/signup intent for the first-party auth handoff only.
  clearAuthModalExtras();
  title.tabIndex=-1;
  // Start with the safe dismissal control, not a provider. Availability
  // hydration must not steal focus or trigger any authentication.
  modal.querySelector(".dialog-close button").focus({preventScroll:true});
  try{
    const res=await fetch("/auth/firebase/config",{credentials:"same-origin",cache:"no-store",redirect:"error"});
    if(!res.ok)throw new Error();
    const config=await res.json();
    if(version!==chooserVersion||!modal.open||!authChooserTrigger)return;
    const enabled=config.expectedOrigin===location.origin&&config.enabled===true&&(!signup||config.signupEnabled===true);
    const available={google:enabled&&config.googleEnabled===true,qr:enabled&&config.qrEnabled===true,apple:enabled&&config.appleEnabled===true,phone:enabled&&config.phoneEnabled===true,email:enabled};
    const target=guestAuthTarget(signup?"#signup":"#login");
    for(const method of Object.keys(labels)){
      if(!available[method]||!target)continue;
      if(method==="qr"){
        const item=methodLinks[method];item.removeAttribute("aria-disabled");delete item.dataset.unavailable;
        methodContent(item,method,labels[method],true);item.onclick=()=>showGuestQR(signup);
        continue;
      }
      if(method==="email"){
        const {entry,input}=guestEmailEntry(signup,target,status,enabled&&config.googleEnabled===true&&config.googleRedirectEnabled===true);
        const focused=document.activeElement===methodLinks[method];
        methodLinks[method].replaceWith(entry);
        if(focused)input.focus({preventScroll:true});
        continue;
      }
      const link=document.createElement("a");link.className="pill";link.href=target;link.dataset.authMethod=method;
      methodContent(link,method,labels[method],true);
      // The auth document may run the already-reviewed redirect mode only
      // after a trusted click on this exact first-party Google action. Share
      // origin, never the referring page path, with this one own-route handoff.
      const reviewedGoogle=method==="google"&&enabled&&config.googleRedirectEnabled===true;
      if(reviewedGoogle)link.referrerPolicy="origin";
      link.addEventListener("click",event=>{
        if(!inPage(event)||event.defaultPrevented)return;
        try{
          sessionStorage.removeItem(googleHandoffKey);sessionStorage.removeItem(emailHandoffKey);
          sessionStorage.setItem(authMethodKey,JSON.stringify({method,signup,expiresAt:Date.now()+120000}));
          if(reviewedGoogle&&event.isTrusted&&(!navigator.userActivation||navigator.userActivation.isActive))
            sessionStorage.setItem(googleHandoffKey,JSON.stringify({issuedAt:Date.now(),signup}));
        }catch{}
      });
      const focused=document.activeElement===methodLinks[method];
      methodLinks[method].replaceWith(link);
      if(focused)link.focus({preventScroll:true});
    }
    for(const method of Object.keys(methodLinks)){
      if(methodLinks[method].isConnected&&!(method==="qr"&&available.qr&&target))methodContent(methodLinks[method],method,labels[method]);
    }
    status.textContent=enabled?returnNotice:"Sign-in is currently unavailable.";
  }catch{if(version===chooserVersion&&modal.open){
    for(const method of Object.keys(methodLinks))methodContent(methodLinks[method],method,labels[method]);
    status.textContent="Sign-in availability could not be checked. Try again.";
  }}
}
for (const link of document.querySelectorAll("#demo-account-actions a[href], #demo-sidebar-account a.pill[href]")) {
  link.setAttribute("aria-haspopup","dialog");
  link.setAttribute("aria-controls","info");
  link.addEventListener("click",event=>{
    if (!inPage(event) || event.defaultPrevented || link.hidden || !document.body.dataset.guestAuth) return;
    event.preventDefault();
    if(!authChooserTrigger||!guestTitleBeforeAuth)guestTitleBeforeAuth=document.title;
    authChooserTrigger=link;
    modal.classList.add("guest-auth-chooser");
    modal.setAttribute("aria-describedby","dialog-description");
    const signup=link.hash==="#signup" || link.hasAttribute("data-signup-gate");
    document.title=signup?"Create your ChatTPG account":"Log in to ChatTPG";
    paintAuthChoices(signup);
  });
}
// Hosted before-login is a visual preview only. Keep the composer draft
// visible, never invoke live adapters or a file chooser from feature buttons.
const guestDraftKey="chattpg.guest-draft.v1";
function gatePreviewFeature(trigger){
  if(document.body.dataset.guestSigninRequired!=="1")return false;
  if(modal.open&&authChooserTrigger)return true;
  const restoreTrigger=trigger?.closest?.("#tools-menu")?$("more"):trigger;
  previewFeatureGate=true;setMenu(false);
  const text=prompt.value.trim();
  try{
    sessionStorage.removeItem(guestDraftKey);
    if(text&&text.length<=500&&!/(?:AIza[A-Za-z0-9_-]{20,}|(?:sk-|gsk_|ghp_|github_pat_)[A-Za-z0-9_-]{15,}|PRIVATE KEY)/i.test(text))
      sessionStorage.setItem(guestDraftKey,JSON.stringify({text,issuedAt:Date.now()}));
  }catch{}
  const login=document.querySelector("#demo-account-actions a[href='/auth/firebase/login']:not([hidden]), #demo-sidebar-account a.pill[href='/auth/firebase/login']:not([hidden])");
  if(login){login.click();if(modal.open&&restoreTrigger?.isConnected)authChooserTrigger=restoreTrigger;}
  else location.assign("/auth/firebase/login");
  return true;
}
if(document.body.dataset.guestSigninRequired==="1"){
  // Buttons remain recognisable previews; their actual actions request sign-in.
  for(const id of ["dictate","voice"]){
    const b=$(id);b.disabled=false;b.title=id==="dictate"?"Start dictation":"Start Voice";b.setAttribute("aria-label",b.title);
  }
  $("conversation-disclosure").textContent="Sign in to try the free demo. No messages or audio are sent.";
  $("conversation-disclosure").dataset.oxygenText=$("conversation-disclosure").textContent;
  panels.plans.cards=[["Free demo","Sign in to try the limited free demo.","home"]];
  panels.help.cards[0]=["Try the composer","Type a draft and press Send to open sign-in. Nothing is sent before sign-in.","home"];
  panels.privacy.cards[0]=["Guest draft","Preview only. No guest message, recording or file is sent to an AI provider. A short unsent draft can be restored after sign-in in this tab."];
  panels["data-use"].intro="Before sign-in this is a preview only; no AI model receives your content.";
  panels["data-use"].cards=[["Drafts","Only your text draft stays in this browser until you explicitly sign in and choose to restore it."],["Microphone and files","No capture or upload starts before sign-in."]];
  panels.terms.intro="Explore the public preview. Sign in to try the free demo; no AI answers are generated before sign-in.";
  sendMessage=()=>gatePreviewFeature($("send"));
  document.addEventListener("submit",e=>{
    if(e.target===$("composer")||e.target.matches?.("form.image-composer")){
      e.preventDefault();e.stopImmediatePropagation();gatePreviewFeature(e.submitter||prompt);
    }
  },true);
  document.addEventListener("click",e=>{
    const b=e.target.closest?.("#dictate,#voice,#send,#starter,#attach,#search-mode,#tools-menu button,#image-tools button,#image-send,#image-dictate");
    if(!b||b.closest("[hidden],[inert]"))return;
    e.preventDefault();e.stopImmediatePropagation();gatePreviewFeature(b);
  },true);
  for(const kind of ["drop","paste"]){
    document.addEventListener(kind,e=>{
      const files=Array.from((e.dataTransfer||e.clipboardData)?.files||[]);
      if(files.length){e.preventDefault();e.stopImmediatePropagation();gatePreviewFeature(prompt);}
    },true);
  }
  // Existing feature-only sign-in links use the same compact chooser.
  const originalFeatureAuth=openGuestAuth;
  openGuestAuth=function(hash,trigger){
    if(hash==="#login"||hash==="#login?view=images"){gatePreviewFeature(trigger||prompt);return;}
    return originalFeatureAuth(hash);
  };
}

modal.addEventListener("close",()=>{
  if(!authChooserTrigger||modal.open)return;
  previewFeatureGate=false;
  try{sessionStorage.removeItem("chattpg.guest-draft.v1");}catch{}

  // Closing the chooser discards the address immediately, even while the
  // closed dialog's DOM remains present until its next render.
  const email=document.getElementById("guest-auth-email");if(email)email.value="";
  if(guestQR){const run=guestQR;guestQR=null;guestQRStopClock(run);run.picture.removeAttribute("src");run.code.textContent="";
    if(run.grant&&!run.busy)void guestQRPost("cancel",run.grant).catch(()=>{});
  }
  modal.classList.remove("guest-qr-mode");
  clearAuthModalExtras();
  const skipRestore=skipAuthFocusRestore;skipAuthFocusRestore=false;
  const nativeFocus=authChooserNativeFocus;authChooserNativeFocus=null;
  ++chooserVersion;clearAuthMethod();const previous=authChooserTrigger;authChooserTrigger=null;
  if(!skipRestore && guestTitleBeforeAuth)document.title=guestTitleBeforeAuth;guestTitleBeforeAuth="";
  modal.classList.remove("guest-auth-chooser");
  modal.removeAttribute("aria-describedby");
  if(skipRestore)return;
  // Native dialog dismissal restores its previous focus synchronously,
  // but delivery of the close event is queued. A following user action
  // may already have opened another menu or moved to another control.
  // Finish all chooser cleanup without stealing that newer valid focus.
  const active=document.activeElement;
  if(active&&active!==nativeFocus&&active!==previous&&active!==document.body&&
     active!==document.documentElement&&!modal.contains(active)&&active.isConnected&&
     active.getClientRects().length&&!active.closest("[hidden],[inert]"))return;
  if(previous.isConnected && previous.getClientRects().length) previous.focus({preventScroll:true});
  else {
    const fallback=document.querySelector("#demo-account-actions a[href='/auth/firebase/login']:not([hidden]), #open-sidebar:not([hidden])");
    if(fallback && fallback.getClientRects().length) fallback.focus({preventScroll:true});
  }
});
window.addEventListener("hashchange",()=>paintPreviewRoute());
applyOxygenLocale();
paintPreviewRoute(false);
controls();
// The early head listener holds only a deliberate guest account CTA click,
// not credentials or provider authority. Once the real chooser is ready,
// prefer the most recent explicit choice over an older return hint.
const earlyAccountChoice=window.chatTPGGuestAuthStartup?.take();
let returnSignup=null,returnNotice="";
try{
  const key="oxygen.auth.return-picker.v1",raw=sessionStorage.getItem(key);sessionStorage.removeItem(key);
  if(raw){
    const v=JSON.parse(raw),age=Date.now()-v.issuedAt,keys=Object.keys(v).sort().join(",");
    if(["issuedAt,signup","issuedAt,notice,signup"].includes(keys)&&typeof v.signup==="boolean"&&Number.isSafeInteger(v.issuedAt)&&age>=0&&age<=30000&&
        (keys==="issuedAt,signup"||googleReturnNotices.has(v.notice))){returnSignup=v.signup;returnNotice=v.notice||"";}
  }
}catch{}
if(!earlyAccountChoice?.cancelled&&(earlyAccountChoice||returnSignup!==null)){
  if(earlyAccountChoice?.feature){gatePreviewFeature(earlyAccountChoice.feature);}
  else {
  const signup=(earlyAccountChoice?.signup??returnSignup)&&document.body.dataset.guestAuth==="signup";
  const visibleLink=earlyAccountChoice?.link;
  const trigger=visibleLink?.isConnected&&!visibleLink.closest("[hidden],[inert]")&&visibleLink.getClientRects().length
    ?visibleLink:document.querySelector(signup?"#demo-account-actions a[href$='#signup']:not([hidden])":"#demo-account-actions a[href='/auth/firebase/login']:not([hidden])");
  if(!earlyAccountChoice&&returnSignup!==null)nextGoogleReturnNotice=returnNotice;
  trigger?.click(); // opens own methods only; never launches a provider
  nextGoogleReturnNotice="";
  }
}
