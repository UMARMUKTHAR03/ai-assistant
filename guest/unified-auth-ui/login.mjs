import {createOxygenFirebaseBridge} from "/auth/firebase/bridge.mjs";
import {authPostReferrer,mountNativeFirebaseForm,showLoginFailure,showResetCooldown,RESET_WAIT_MS} from "/auth/firebase/flow.mjs";
// Honor explicit guest theme choices; fresh accounts start in light mode.
// Backward-compatible fallback if an older standalone fixture lacks the
// synchronous same-origin appearance bootstrap.
if(!window.chatTPGAppearance)try {
  const theme=localStorage.getItem("oxygen-preview-theme");
  if(["light","dark","black","system"].includes(theme))document.documentElement.dataset.authTheme=theme;
} catch {}
// Remember a short-lived registered connector destination only. The
// authenticated workspace consumes it once; an auth success must not clear it.
const connectorIntentKey = "oxygen:connector-intent:v1";
const connectorIntentSlugs = new Set(["google-drive","gmail","google-calendar","outlook","github"]);
function clearConnectorIntent(){try{sessionStorage.removeItem(connectorIntentKey);}catch{}}
function reviewConnectorIntent(){
  try{
    const raw=sessionStorage.getItem(connectorIntentKey);
    if(!raw)return;
    const value=JSON.parse(raw), now=Date.now();
    if(!value || Object.keys(value).sort().join(",")!=="expiresAt,provider" ||
       !connectorIntentSlugs.has(value.provider) || !Number.isSafeInteger(value.expiresAt) ||
       value.expiresAt<=now || value.expiresAt>now+30*60*1000){clearConnectorIntent();return;}
    setTimeout(()=>{
      // Don't clear a later intent in the unlikely event the same tab replaced it.
      try{if(sessionStorage.getItem(connectorIntentKey)===raw)clearConnectorIntent();}catch{}
    },value.expiresAt-now);
  }catch{clearConnectorIntent();}
}
reviewConnectorIntent();
document.querySelectorAll('a[href="/chattpg/"]').forEach(link=>link.addEventListener("click",clearConnectorIntent));
const form=document.querySelector("form"), status=document.querySelector("#status");
// Unavailable methods are informative controls, never an OAuth or OTP stub.
// Retain the same live region; only a current availability notice floats.
let unavailableTimer=null,unavailableMessage="";
function clearUnavailableNotice(){
  clearTimeout(unavailableTimer);unavailableTimer=null;unavailableMessage="";
  status.removeAttribute("data-unavailable-toast");
}
new MutationObserver(()=>{
  if(unavailableMessage && status.textContent!==unavailableMessage)clearUnavailableNotice();
}).observe(status,{childList:true,characterData:true,subtree:true});
function showUnavailableNotice(label){
  clearUnavailableNotice();
  unavailableMessage=label+" is currently unavailable. Choose another sign-in method.";
  status.textContent=unavailableMessage;status.dataset.unavailableToast="";
  unavailableTimer=setTimeout(()=>{
    if(status.textContent===unavailableMessage)status.textContent="";
    clearUnavailableNotice();
  },5000);
}
// Each mode has its own SDK form binding. Re-enter a clean document after
// changing a supported fragment rather than reuse handlers closed over the
// old signup/login mode. Never treat an arbitrary fragment as a reset or a
// provider launch, and never carry an address/password into the new mode.
const authIntentKeys=["oxygen.auth.method.v1","oxygen.auth.email-handoff.v1","oxygen.auth.google-handoff.v1","oxygen.auth.return-picker.v1"];
const validModeHashes=["","#signup","#qr-phone","#qr-phone-signup","#auth0-link","#reset"];
function clearModeHandoffs(){
  try{
    for(const key of authIntentKeys)sessionStorage.removeItem(key);
    sessionStorage.removeItem("oxygen.auth.redirect-view.v1");
    // The Firebase project ID is not fetched yet on an invalid initial
    // fragment. Clear only this app's per-project redirect marker namespace
    // in this tab. A normal, valid provider return never calls this cleanup.
    for(let i=sessionStorage.length-1;i>=0;i--){
      const key=sessionStorage.key(i);
      if(key?.startsWith("oxygen.google.redirect.v1."))sessionStorage.removeItem(key);
    }
  }catch{}
}
if(!validModeHashes.includes(location.hash)&&location.pathname==="/auth/firebase/login"&&!location.search){
  clearModeHandoffs();
  try{history.replaceState(null,"",location.pathname);}catch{}
}
const startingHash=location.hash;
const phoneModeHash=startingHash.startsWith("#qr-phone");

// The UI preference alone never launches or authorizes authentication.
let selectedMethod=startingHash==="#reset"?"reset":null,explicitGoogleHandoff=false,handedEmail=null,authEntry="protected";
try {
  const key="oxygen.auth.method.v1", raw=sessionStorage.getItem(key);
  sessionStorage.removeItem(key);
  if(raw){
    const v=JSON.parse(raw),now=Date.now();
    if(["google","qr","apple","phone","email","reset"].includes(v.method)&&typeof v.signup==="boolean"&&v.signup===(location.hash==="#signup")&&["","#signup"].includes(location.hash)&&Number.isSafeInteger(v.expiresAt)&&v.expiresAt>now&&v.expiresAt<=now+120000){selectedMethod=v.method;authEntry="guest";}
  }
 }catch{}
// Consume the address-only preference once. It is neither an identity check
// nor a permission to request verification or submit credentials.
try{
  const key="oxygen.auth.email-handoff.v1",raw=sessionStorage.getItem(key);
  sessionStorage.removeItem(key);
  if(raw){
    const v=JSON.parse(raw),age=Date.now()-v.issuedAt;
    if(selectedMethod==="email"&&location.pathname==="/auth/firebase/login"&&!location.search&&
      ["","#signup"].includes(location.hash)&&document.referrer===location.origin+"/"&&
      performance.getEntriesByType("navigation")[0]?.type==="navigate"&&Object.keys(v).sort().join(",")==="address,issuedAt,signup"&&
      typeof v.signup==="boolean"&&v.signup===(location.hash==="#signup")&&Number.isSafeInteger(v.issuedAt)&&age>=0&&age<=30000&&
      typeof v.address==="string"&&v.address.length<=254&&/^[\x21-\x7e]+$/.test(v.address)&&/^\S+@[^\s@]+\.[^\s@]+$/.test(v.address))handedEmail=v.address;
  }
}catch{}
// Independently consume a fresh, exact first-party click handoff. Neither
// marker grants an identity/session, influences the selected Google account,
// or substitutes for the Firebase SDK and the strict server verification.
try{
  const key="oxygen.auth.google-handoff.v1",raw=sessionStorage.getItem(key);
  sessionStorage.removeItem(key);
  if(raw){
    const v=JSON.parse(raw),age=Date.now()-v.issuedAt;
    explicitGoogleHandoff=selectedMethod==="google"&&location.pathname==="/auth/firebase/login"&&!location.search&&
      ["","#signup"].includes(location.hash)&&document.referrer===location.origin+"/"&&
      performance.getEntriesByType("navigation")[0]?.type==="navigate"&&Object.keys(v).sort().join(",")==="issuedAt,signup"&&
      typeof v.signup==="boolean"&&v.signup===(location.hash==="#signup")&&Number.isSafeInteger(v.issuedAt)&&age>=0&&age<=15000;
  }
}catch{}

// Preserve only the harmless view choice in this own history entry. Refresh
// and browser Back must not rehydrate the general chooser, a private address,
// or an automatic provider launch. The actual SDK/session remains authoritative.
const ownAuthViewRoute=location.pathname==="/auth/firebase/login"&&!location.search&&["","#signup"].includes(location.hash);
// One-use, bounded UI-only return notice. No account data or provider/session
// authority is carried through history or browser storage.
const returnPickerKey="oxygen.auth.return-picker.v1";
const googleReturnNotices=new Set([
  "Google sign-in was not completed. Try again or use your original sign-in method.",
  "Could not reach the sign-in service. Check your connection before trying again.",
  "Too many sign-in attempts. Wait before trying again.",
  "ChatTPG could not open your workspace right now. Try again later.",
  "ChatTPG could not confirm your workspace session. Use your original sign-in method or contact support.",
  "Google sign-in could not be confirmed. Choose a sign-in method and try again.",
  "This browser could not open Google sign-in. Open ChatTPG directly in Safari or Chrome and try there."
]);
function rememberAuthView(method){
  if(!ownAuthViewRoute||!["email","google"].includes(method))return;
  try{const old=history.state;history.replaceState({...((old&&typeof old==="object"&&!Array.isArray(old))?old:{}),
    oxygenAuthEntry:authEntry,oxygenAuthView:{method,signup:location.hash==="#signup"}},"",location.href);}catch{}
}
if(ownAuthViewRoute){
  try{
    const prior=history.state?.oxygenAuthView;
    if(!selectedMethod&&["guest","protected"].includes(history.state?.oxygenAuthEntry))authEntry=history.state.oxygenAuthEntry;
    if(!selectedMethod&&prior&&Object.keys(prior).sort().join(",")==="method,signup"&&["email","google"].includes(prior.method)&&
       typeof prior.signup==="boolean"&&prior.signup===(location.hash==="#signup"))selectedMethod=prior.method;
    if(selectedMethod)rememberAuthView(selectedMethod);
    else history.replaceState({...((history.state&&typeof history.state==="object")?history.state:{}),oxygenAuthEntry:authEntry},"",location.href);
  }catch{}
}
let standardGoogleNotice="";
if(ownAuthViewRoute&&!selectedMethod&&authEntry==="protected")try{
  const raw=sessionStorage.getItem(returnPickerKey);sessionStorage.removeItem(returnPickerKey);
  if(raw){const v=JSON.parse(raw),age=Date.now()-v.issuedAt;
    if(Object.keys(v).sort().join(",")==="issuedAt,notice,signup"&&v.signup===(location.hash==="#signup")&&
        Number.isSafeInteger(v.issuedAt)&&age>=0&&age<=30000&&googleReturnNotices.has(v.notice))standardGoogleNotice=v.notice;
  }
}catch{}


// Hash navigation and browser Back/Forward deliberately use a fresh form.
// pagehide below performs the existing verification/phone/QR cleanup. No
// new SDK calls, mail request or provider launch originate from a hash.
window.addEventListener("hashchange",()=>{
  if(location.pathname!=="/auth/firebase/login"||location.search)return;
  const next=location.hash;
  if(next===startingHash)return;
  const allowed=phoneModeHash?["#qr-phone","#qr-phone-signup"]:["","#signup","#login","#reset"];
  const target=allowed.includes(next)?(next==="#login"?"":next):(phoneModeHash?"#qr-phone":"");
  clearModeHandoffs();
  form.hidden=true;
  form.reset();
  form.elements.email.value=form.elements.password.value="";
  form.elements.password.type="password";
  document.querySelector("#profile-form").reset();
  document.querySelector("#phone-number").value=document.querySelector("#phone-code").value="";
  try{history.replaceState({oxygenAuthEntry:authEntry},"",location.pathname+target);}catch{}
  location.reload();
});

try {
  const response=await fetch("/auth/firebase/config",{credentials:"same-origin",cache:"no-store",redirect:"error"});
  if (!response.ok) throw new Error("Configuration unavailable");
  const config=await response.json(), flow=createOxygenFirebaseBridge(config);
  const emailLinkMode=location.hash==="#auth0-link"&&config.auth0EmailEnabled===true&&config.expectedOrigin===location.origin&&!location.search;
  if(location.hash==="#auth0-link"&&!emailLinkMode){history.replaceState(null,"",location.pathname);location.reload();throw new Error("Email-code sign-in disabled")}
  const qrPhone=["#qr-phone","#qr-phone-signup"].includes(location.hash);
  if(qrPhone)document.querySelector("#qr-phone-instructions").hidden=false;
  if(emailLinkMode){
    clearConnectorIntent();
    document.title="Confirm your existing ChatTPG account";
    document.querySelector("#auth-title").textContent="Confirm your existing account";
    document.querySelector("#auth0-link-instructions").hidden=false;
  }
  const signupMode=["#signup","#qr-phone-signup"].includes(location.hash) && typeof flow?.signup==="function";
  if(signupMode){document.title="Create a password · ChatTPG";document.querySelector("#auth-title").textContent="Log in or sign up to ChatTPG";
    form.querySelector("button[type=submit]").textContent="Continue";form.setAttribute("aria-label","Create your ChatTPG account");form.elements.password.autocomplete="new-password";}
  const passwordToggle=document.querySelector("#auth-password-toggle");
  const hidePassword=()=>{
    form.elements.password.type="password";
    if(passwordToggle){passwordToggle.setAttribute("aria-pressed","false");passwordToggle.setAttribute("aria-label","Show password");}
  };
  if(passwordToggle){
    passwordToggle.addEventListener("click",()=>{
      const reveal=form.elements.password.type==="password";
      form.elements.password.type=reveal?"text":"password";
      passwordToggle.setAttribute("aria-pressed",String(reveal));
      passwordToggle.setAttribute("aria-label",reveal?"Hide password":"Show password");
      // Keep the native button focus so Enter/Space can toggle repeatedly
      // without accidentally typing into the password field.
    });
  }
  form.addEventListener("submit",hidePassword,true);
  if (!mountNativeFirebaseForm({form,email:form.elements.email,password:form.elements.password,
       submit:form.querySelector("button[type=submit]"),status,flow,signupMode})) throw new Error("Sign-in disabled");
  const panel=document.querySelector("#verification-return"), check=document.querySelector("#check-verification"), cancel=document.querySelector("#cancel-verification"), send=document.querySelector("#send-verification"), instructions=document.querySelector("#verification-instructions");
  const resetPassword=document.querySelector("#reset-password"), returnHome=document.querySelector("#auth-return-home"), watchBox=document.querySelector("#watch-verification"), defaultSend=document.querySelector("#send-default-verification"), setup=document.querySelector("#first-profile"), profileForm=document.querySelector("#profile-form");
  if(qrPhone)profileForm.querySelector("button[type=submit]").textContent="Continue to QR approval";
  let pending=false, checking=false, timer=null, mailAttempted=false, setupTimer=null, autoCheck=false, resetTimer=null;
  if(watchBox)watchBox.addEventListener("change",()=>{if(pending)autoCheck=watchBox.checked;});
  const signupAvailable=typeof flow.signup==="function";
  const recoveryMode=selectedMethod==="reset"&&!signupMode&&!emailLinkMode&&!qrPhone;
  resetPassword.hidden=!recoveryMode||typeof flow.resetPassword!=="function";
  const clearResetTimer=()=>{if(resetTimer){clearTimeout(resetTimer);resetTimer=null;}};
  resetPassword.addEventListener("click",async()=>{
    if(!recoveryMode||typeof flow.resetPassword!=="function"||checking||resetPassword.disabled)return;
    const input=form.elements.email;
    hidePassword();form.elements.password.value="";
    if(!input.value.trim()||!input.validity.valid){status.textContent="Enter a valid email address to request a password reset.";input.focus();return;}
    const waitUntil=Date.now()+RESET_WAIT_MS;
    checking=true;resetPassword.disabled=true;status.textContent="Requesting password reset…";
    try{await flow.resetPassword(input.value.trim());}
    catch{/* Do not disclose account status or provider errors. */}
    finally{
      status.textContent="If an account matches, check your inbox for a reset link.";
      if(returnHome)returnHome.hidden=false;
      checking=false;clearResetTimer();
      showResetCooldown(resetPassword,waitUntil,{later:(fn,ms)=>{resetTimer=setTimeout(fn,ms);}});
    }
  });
  const showSetup=()=>{
    document.body.removeAttribute("data-link-verification");document.querySelector("#auth-title").hidden=true;
    pending=false;clearTimeout(timer);panel.hidden=true;form.hidden=true;setup.hidden=false;profileForm.reset();
    status.textContent="Complete your first-time setup.";
    setupTimer=setTimeout(()=>{flow.cancelOnboarding?.();setup.hidden=true;profileForm.reset();restore("Sign in again to continue.");},240000);
    profileForm.elements.name.focus();
  };
  form.addEventListener("oxygen:setup",showSetup);
  const showPhoneReady=()=>{
    document.body.removeAttribute("data-link-verification");document.querySelector("#auth-title").hidden=false;
    clearTimeout(timer);clearTimeout(setupTimer);pending=false;panel.hidden=setup.hidden=form.hidden=true;
    document.querySelector("#qr-phone-instructions").hidden=true;document.querySelector("#qr-phone-ready").hidden=false;
    document.querySelector("#auth-title").textContent="Return to QR approval";document.querySelector("#signup-notice").hidden=true;
    status.textContent="Phone sign-in complete. Your laptop has not been approved.";
    document.querySelector("#qr-close-tab").focus();
  };
  document.querySelector("#qr-close-tab").addEventListener("click",()=>{
    status.textContent="If this tab stays open, use your browser’s tab switcher to return to the QR approval tab.";
    window.close();
  });
  form.addEventListener("oxygen:qr-phone-ready",showPhoneReady);
  const google=document.querySelector("#google-login");
  google.hidden=typeof flow.googleLogin!=="function";
  const useRedirect=typeof flow.startGoogleRedirect==="function";
  const googleModeNote=useRedirect?"Google opens in this tab.":"Google opens in a separate window.";
  google.title=googleModeNote;google.setAttribute("aria-description",googleModeNote);
  // A cancelled navigation may restore this page from bfcache with the old tap still pending.
  window.addEventListener("pageshow",event=>{if(event.persisted && useRedirect && flow.hasGoogleRedirect?.())location.reload();});
  function finishIncompleteGoogle(error=null){
    // No credential or account result: return to the original guest landing
    // for Back/close, or the normal protected gate. Genuine failures reopen
    // the ordinary chooser with only the existing safe, concise message.
    const quiet=error===null||["auth/popup-closed-by-user","auth/cancelled-popup-request"].includes(error?.code);
    if(quiet&&authEntry==="guest")clearConnectorIntent();
    let notice="";
    if(!quiet){showLoginFailure(status,error,"google");if(googleReturnNotices.has(status.textContent))notice=status.textContent;}
    document.body.removeAttribute("data-auth-settling");
    if(ownAuthViewRoute&&!qrPhone&&!emailLinkMode){returnGuestMethods({reopen:!quiet,notice});return "returned";}
    // QR phone and explicit hosted linking have their own protected intent;
    // never turn a cancelled provider into a different sign-in or QR approval.
    form.hidden=false;status.textContent=notice;google.focus({preventScroll:false});return "stayed";
  }
  const launchGoogle=async(automatic=false)=>{
    if(checking||google.disabled||form.getAttribute("aria-busy")==="true"||typeof flow.googleLogin!=="function")return;
    // No programmatic popup. Only the reviewed, explicit guest handoff may
    // start a same-tab SDK redirect before displaying the full form again.
    if(automatic&&!useRedirect)return;
    checking=true;google.disabled=true;form.setAttribute("aria-busy","true");hidePassword();form.elements.password.value="";status.textContent=useRedirect?"Opening Google in this tab…":"Opening the Google sign-in window…";
    let failure=null;
    try{
      if(useRedirect&&ownAuthViewRoute){
        try{sessionStorage.setItem("oxygen.auth.redirect-view.v1",JSON.stringify({entry:authEntry,signup:location.hash==="#signup",issuedAt:Date.now()}));}catch{}
      }
      const result=useRedirect ? await flow.startGoogleRedirect() : await flow.googleLogin();
      if(result==="onboarding_required")showSetup();else if(result==="signed_in_for_qr")showPhoneReady();
      else if(result!=="signed_in")failure=Object.assign(Error("Provider did not navigate."),{code:useRedirect?"oxygen/redirect":"oxygen/session"});
    }
    catch(error){failure=error||Error("Google sign-in did not finish.");}
    finally{checking=false;google.disabled=false;form.removeAttribute("aria-busy");}
    if(failure){try{sessionStorage.removeItem("oxygen.auth.redirect-view.v1");}catch{}return finishIncompleteGoogle(failure);}
  };
  google.addEventListener("click",()=>launchGoogle());
  const apple=document.querySelector("#apple-login");
  apple.hidden=qrPhone||typeof flow.appleLogin!=="function";
  apple.addEventListener("click",async()=>{
    if(typeof flow.appleLogin!=="function"){status.textContent="Apple sign-in is not available yet. Choose another sign-in option.";return;}
    if(checking||apple.disabled)return;
    checking=true;apple.disabled=true;hidePassword();form.elements.password.value="";
    try{const result=await flow.appleLogin();if(result==="onboarding_required")showSetup();else if(result==="signed_in_for_qr")showPhoneReady();}
    catch(error){if(["auth/popup-closed-by-user","auth/cancelled-popup-request"].includes(error?.code))clearConnectorIntent();status.textContent="Apple sign-in was not completed. Try again or use your original sign-in method.";}
    finally{checking=false;apple.disabled=false;}
  });
  const phone=document.querySelector("#phone-login"), phonePanel=document.querySelector("#phone-panel"), codePanel=document.querySelector("#phone-code-panel"), number=document.querySelector("#phone-number"), code=document.querySelector("#phone-code"), requestCode=document.querySelector("#phone-request"), confirmCode=document.querySelector("#phone-confirm");
  phone.hidden=qrPhone||typeof flow.requestPhoneCode!=="function";
  const clearPhoneUI=()=>{flow.cancelPhone?.();phonePanel.hidden=true;codePanel.hidden=true;number.value=code.value="";};
  phone.addEventListener("click",()=>{if(typeof flow.requestPhoneCode!=="function"){status.textContent="Phone OTP is not available yet. Choose another sign-in option.";return;}if(checking||phone.hidden)return;form.hidden=true;hidePassword();form.elements.password.value="";phonePanel.hidden=false;status.textContent="Requesting a code sends your number to Google Firebase for sign-in and abuse prevention. Google may store it. Text-message rates may apply.";number.focus();});
  document.querySelector("#phone-cancel").addEventListener("click",()=>{if(checking)return;clearConnectorIntent();clearPhoneUI();restore("Phone sign-in cancelled.");});
  requestCode.addEventListener("click",async()=>{
    if(checking||requestCode.disabled)return;checking=true;requestCode.disabled=true;codePanel.hidden=true;code.value="";
    try{
      const result=await flow.requestPhoneCode(number.value.trim(),"phone-recaptcha");
      codePanel.hidden=result!=="phone_code_requested";
      status.textContent=({phone_code_requested:"Enter the verification code.",phone_invalid:"Use an international phone number.",phone_cooldown:"Wait before requesting another code.",phone_request_unknown:"Code delivery is not confirmed. Wait before trying again."})[result]||"Could not request a code.";
    }catch{status.textContent="Could not request a code. Wait before trying again.";}
    finally{checking=false;requestCode.disabled=false;}
  });
  confirmCode.addEventListener("click",async()=>{
    if(checking)return;checking=true;confirmCode.disabled=true;
    try{
      const result=await flow.confirmPhoneCode(code.value);
      if(result==="onboarding_required"){clearPhoneUI();showSetup();}
      else if(result==="phone_code_invalid")status.textContent="Check your verification code.";
      else if(result!=="signed_in"){codePanel.hidden=true;status.textContent="Code expired or sign-in incomplete. Request a new code when ready.";}
    }catch{codePanel.hidden=true;status.textContent="Phone sign-in was not completed.";}
    finally{code.value="";checking=false;confirmCode.disabled=false;}
  });
  const qr=document.querySelector("#qr-login"),qrPanel=document.querySelector("#qr-panel"),qrImage=document.querySelector("#qr-picture"),qrCode=document.querySelector("#qr-code"),qrCancel=document.querySelector("#qr-cancel");
  qr.hidden=qrPhone||emailLinkMode||config.qrEnabled!==true;
  if(emailLinkMode){apple.hidden=true;phone.hidden=true}
  // Unconfigured providers are informational only; no simulated login or OTP.
  const providerAvailability=document.querySelector("#auth-provider-availability");
  const unavailable=[];
  if(!qrPhone && !emailLinkMode && apple.hidden)unavailable.push("Apple");
  if(!qrPhone && !emailLinkMode && phone.hidden)unavailable.push("Phone");
  // The two informative controls have explicit accessible availability
  // labels and show the existing top notice when activated. Do not add an
  // extra persistent visual availability paragraph in any chooser state.
  providerAvailability.hidden=true;
  providerAvailability.textContent=unavailable.length?unavailable.join(" and ")+" sign-in unavailable.":"";
  const unavailableInfo=document.querySelector("#auth-unavailable-info");
  unavailableInfo.hidden=!unavailable.length;
  for(const [method,label] of [["apple","Apple sign-in"],["phone","Phone verification code sign-in"]]){
    const button=document.querySelector("#"+method+"-unavailable");
    button.hidden=!unavailable.includes(method==="apple"?"Apple":"Phone");
    button.onclick=()=>showUnavailableNotice(label);
  }

  for (const [button,available] of [[apple,typeof flow.appleLogin==="function"],[phone,typeof flow.requestPhoneCode==="function"],[qr,config.qrEnabled===true]]) {
    button.querySelector(".availability").hidden=available;
    if(!available)button.setAttribute("aria-label",button.querySelector("span").textContent+", unavailable");
  }
  const qrLabel=qr.querySelector(".provider-label"),qrTime=document.querySelector("#qr-time");
  let qrGrant=null,qrTimer=null,qrClock=null,qrExpiry=0,qrPolling=false;
  const showTime=()=>{const n=Math.max(0,Math.ceil((qrExpiry-Date.now())/1000));qrTime.textContent=Math.floor(n/60)+":"+String(n%60).padStart(2,"0");};
  const qrRequest=async(path,payload)=>fetch("/auth/qr/"+path,{method:"POST",credentials:"same-origin",mode:"same-origin",cache:"no-store",redirect:"error",...authPostReferrer,headers:{"Content-Type":"application/json","X-Oxygen-Auth":"1"},body:JSON.stringify(payload)});
  const clearQR=()=>{const old=qrGrant;qrGrant=null;clearInterval(qrClock);clearTimeout(qrTimer);qrTimer=null;qrPanel.hidden=true;qrImage.removeAttribute("src");qrCode.textContent="";return old;};
  const qrEnded=(message,restart=true)=>{clearQR();restore(message);qrLabel.textContent=restart?"Get a new QR code":"Continue with QR code";qr.focus();};
  const pollQR=async()=>{
    const current=qrGrant;if(!current||qrPolling)return;
    if(Date.now()>=qrExpiry){qrEnded("This QR code expired. Stay signed in on your phone and scan a new code.");return;}
    qrPolling=true;
    try{
      const response=await qrRequest("redeem",current);
      if(qrGrant!==current)return;
      const data=await response.json();
      if(response.ok&&data.state==="approved"){clearQR();try{sessionStorage.removeItem("chattpg.google-remember-hint.v1");}catch{}location.replace("/");return;}
      if(!response.ok||data.state!=="pending"){qrEnded("This QR request ended. Get a new code to start again.");return;}
      qrTimer=setTimeout(pollQR,3000);
    }catch{if(qrGrant===current){qrEnded("The QR result could not be confirmed. Check your connection before starting again.");}}
    finally{qrPolling=false;}
  };
  qr.addEventListener("click",async()=>{
    if(config.qrEnabled!==true){status.textContent="QR sign-in is not available yet.";return;}
    if(checking||qrGrant)return;checking=true;qr.disabled=true;qrLabel.textContent="Continue with QR code";
    try{
      const response=await qrRequest("create",{}),data=await response.json();
      if(!response.ok||!Number.isInteger(data.expiresIn)||data.expiresIn<1||data.expiresIn>120||!/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(data.image)||!/^\d{8}$/.test(data.code))throw Error();
      form.elements.password.value="";hidePassword();qrGrant={ticket:data.ticket,secret:data.secret};qrExpiry=Date.now()+data.expiresIn*1000;
      showTime();qrClock=setInterval(showTime,1000);qrImage.src=data.image;qrCode.textContent=data.code;form.hidden=true;qrPanel.hidden=false;status.textContent="Waiting for phone approval.";
      qrTimer=setTimeout(pollQR,3000);
    }catch{qrEnded("Could not start QR sign-in. Wait before requesting a new code.");}
    finally{checking=false;qr.disabled=false;if(!form.hidden)qr.focus();}
  });
  qrCancel.addEventListener("click",async()=>{
    // No cancel versus in-flight redeem race: disable while polling and offer a retry.
    if(qrPolling){status.textContent="Checking approval. Try cancel again in a moment.";return;}
    clearConnectorIntent();const grant=clearQR();let confirmed=false;
    if(grant){try{confirmed=(await qrRequest("cancel",grant)).ok;}catch{}}
    qrEnded(confirmed?"QR sign-in cancelled.":"Stopped watching this code. Cancellation was not confirmed; do not approve the old request.",!confirmed);
  });
  profileForm.addEventListener("submit",async event=>{
    event.preventDefault();if(checking||!profileForm.reportValidity())return;
    checking=true;
    try{
      const result=await flow.finishOnboarding({name:profileForm.elements.name.value,birthday:profileForm.elements.birthday.value,acknowledged:profileForm.elements.acknowledged.checked});
      if(result==="invalid_setup")status.textContent="Check your name, date of birth and confirmation.";
      else if(result==="sign_in_again"){setup.hidden=true;profileForm.reset();restore("Sign in again to continue.");}
      else if(result==="signed_in_for_qr"){profileForm.reset();showPhoneReady();}
      else if(result==="signed_in")profileForm.reset();
    }catch{status.textContent="Could not confirm your profile. Sign in again if needed.";}
    finally{checking=false;}
  });
  document.querySelector("#cancel-profile").addEventListener("click",()=>{
    if(checking)return;clearConnectorIntent();clearTimeout(setupTimer);flow.cancelOnboarding?.();setup.hidden=true;profileForm.reset();restore("Setup cancelled. Sign in again.");
  });
  const restore=(message)=>{document.body.removeAttribute("data-link-verification");document.querySelector("#auth-title").hidden=false;pending=false;clearTimeout(timer);panel.hidden=true;send.hidden=true;defaultSend.hidden=true;form.hidden=false;status.textContent=message;};
  function showVerification(fresh=false){
    document.querySelector("#auth-title").hidden=true;
    document.body.setAttribute("data-link-verification","");
    pending=true;mailAttempted=false;autoCheck=fresh||Boolean(watchBox?.checked);if(watchBox)watchBox.checked=autoCheck;instructions.textContent="Open your existing verification link, then return and continue. No new email was sent.";form.hidden=true;panel.hidden=false;send.hidden=typeof flow.sendVerificationEmail!=="function";send.disabled=false;defaultSend.hidden=typeof flow.sendDefaultVerification!=="function";defaultSend.disabled=false;status.textContent="Waiting for email verification.";if(!send.hidden&&!defaultSend.hidden)instructions.textContent="Choose ChatTPG or Firebase verification email, or use an existing link. Return here to check verification.";
    check.focus();
    timer=setTimeout(()=>{void flow.cancelVerification().catch(()=>{});restore("Verification window expired. Sign in again.");},240000);
    // Creating a new account explicitly requests a single verification email. Never resend on returning login or focus.
    if(fresh)queueMicrotask(()=>{if(!pending||mailAttempted)return;if(!send.hidden)send.click();else if(!defaultSend.hidden)defaultSend.click();});
  }
  form.addEventListener("oxygen:verification-pending",()=>showVerification(false));
  form.addEventListener("oxygen:signup-verification-pending",()=>showVerification(true));
  async function verify(){
    if(!pending||checking)return;
    checking=true;check.disabled=true;cancel.disabled=true;send.disabled=true;
    try{
      const result=await flow.checkVerification();
      if(result==="verification_pending")status.textContent="Email is not verified yet. Try again when ready.";
      else if(result==="onboarding_required")showSetup();
      else if(result==="signed_in_for_qr")showPhoneReady();
      else if(result!=="signed_in")restore("Sign in again to continue.");
    }catch{restore("Could not confirm this account. Sign in again.");}
    finally{checking=false;check.disabled=false;cancel.disabled=false;send.disabled=defaultSend.disabled=mailAttempted;}
  }
  send.addEventListener("click",async()=>{
    if(!pending||checking||mailAttempted||typeof flow.sendVerificationEmail!=="function")return;
    checking=true;mailAttempted=true;defaultSend.disabled=true;status.textContent="Requesting verification email…";instructions.textContent="Use your verification email, then return here. Check your inbox before requesting another email.";send.disabled=check.disabled=cancel.disabled=true;
    try{
      const result=await flow.sendVerificationEmail();
      if(!pending)return;
      status.textContent=({
        mail_accepted:"Verification email request accepted. Check your inbox, open the link, then continue.",
        mail_cooldown:"Please wait before requesting another email. You can still check verification.",
        mail_unavailable:"Custom verification email is unavailable. Use your existing verification link or sign in again.",
        mail_unknown:"Email delivery is not confirmed. Check your inbox before requesting again.",
        already_verified:"Email is already verified. Choose Check verification.",
        sign_in_again:"Verification window expired. Sign in again.",
        verification_check_failed:"Could not check your account. Use an existing verification link or sign in again."
      })[result]||"Email delivery is not confirmed. Check your inbox before requesting again.";
      if(result==="mail_unavailable"&&!defaultSend.hidden){mailAttempted=false;defaultSend.disabled=false;status.textContent="ChatTPG verification email is unavailable. You can explicitly request a Firebase email instead."; }
      if(result==="sign_in_again")restore(status.textContent);
    }catch{if(pending)status.textContent="Email delivery is not confirmed. Check your inbox before requesting again.";}
    finally{checking=false;check.disabled=cancel.disabled=false;send.disabled=true;}
  });
  defaultSend.addEventListener("click",async()=>{
    if(!pending||checking||mailAttempted||!signupAvailable)return;
    checking=true;mailAttempted=true;defaultSend.disabled=send.disabled=check.disabled=cancel.disabled=true;status.textContent="Requesting verification email…";
    instructions.textContent="Check your verification email, then return here.";
    try{
      const result=await flow.sendDefaultVerification();
      if(pending)status.textContent=result==="mail_accepted"?"Firebase verification email requested. Check your inbox.":result==="already_verified"?"Email is already verified. Choose Check verification.":"Email delivery is not confirmed. Check your inbox before requesting again.";
    }catch{if(pending)status.textContent="Email delivery is not confirmed. Check your inbox before requesting again.";}
    finally{checking=false;check.disabled=cancel.disabled=false;}
  });
  check.addEventListener("click",verify);
  cancel.addEventListener("click",async()=>{clearConnectorIntent();try{await flow.cancelVerification();}catch{}restore("Verification check cancelled. Sign in again.");});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden&&autoCheck)void verify();});
  window.addEventListener("focus",()=>{if(autoCheck)void verify();});
  window.addEventListener("pagehide",()=>{clearResetTimer();flow.cancelOnboarding?.();clearPhoneUI();clearQR();profileForm.reset();hidePassword();form.elements.password.value="";form.elements.email.value="";void flow.cancelVerification().catch(()=>{});});
  window.addEventListener("pageshow",event=>{if(event.persisted&&selectedMethod==="email")location.reload();});
  const returnGuestMethods=({reopen=true,notice=""}={})=>{
    if(checking||form.getAttribute("aria-busy")==="true")return;
    hidePassword();form.elements.password.value=form.elements.email.value="";
    const safeNotice=googleReturnNotices.has(notice)?notice:"";
    try{
      for(const key of ["oxygen.auth.method.v1","oxygen.auth.google-handoff.v1","oxygen.auth.email-handoff.v1","oxygen.auth.redirect-view.v1",returnPickerKey])sessionStorage.removeItem(key);
      if(reopen||safeNotice)sessionStorage.setItem(returnPickerKey,JSON.stringify({signup:signupMode,issuedAt:Date.now(),...(safeNotice?{notice:safeNotice}:{})}));
    }catch{}
    if(authEntry==="protected"&&ownAuthViewRoute){
      try{if(!safeNotice)sessionStorage.removeItem(returnPickerKey);history.replaceState({oxygenAuthEntry:"protected"},"",location.href);}catch{}
      location.reload();
    }else location.replace("/chattpg/");
  };
  // The existing branded Back link is the only return affordance on the
  // dedicated credential/provider page. Preserve same-popup history and
  // connector intent on an ordinary click, without another footer chooser.
  const backToMethods=()=>{
    const back=document.querySelector(".auth-brand a");
    if(!back||back.hasAttribute("data-auth-return-picker"))return;
    back.setAttribute("data-auth-return-picker","");
    back.setAttribute("aria-label","Back to sign-in options");
    back.addEventListener("click",event=>{
      if(event.defaultPrevented||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
      event.preventDefault();event.stopImmediatePropagation();returnGuestMethods();
    },true);
  };
  const returningGoogle=useRedirect&&flow.hasGoogleRedirect();
  if(returningGoogle&&!qrPhone&&ownAuthViewRoute){
    try{
      const key="oxygen.auth.redirect-view.v1",raw=sessionStorage.getItem(key);sessionStorage.removeItem(key);
      if(raw){const v=JSON.parse(raw),age=Date.now()-v.issuedAt;
        if(Object.keys(v).sort().join(",")==="entry,issuedAt,signup"&&["guest","protected"].includes(v.entry)&&
           v.signup===(location.hash==="#signup")&&Number.isSafeInteger(v.issuedAt)&&age>=0&&age<=600000)authEntry=v.entry;}
    }catch{}
    selectedMethod="google";rememberAuthView("google");
  }else{try{sessionStorage.removeItem("oxygen.auth.redirect-view.v1");}catch{}}
  const googleOnly=selectedMethod==="google"&&!google.hidden&&!qrPhone;
  if(googleOnly){
    // Keep only the intended Google action while the SDK is pending or waiting
    // for an explicit popup-only click. Cancellation returns the normal gate.
    for(const item of form.querySelectorAll(".provider-list > button:not(#google-login),.auth-divider,#auth-email-mode,.auth-field,#auth-password-help,#auth-provider-availability,#auth-unavailable-info,#signup-notice,.auth-links > *,button[type=submit]"))item.hidden=true;
    form.elements.email.disabled=form.elements.password.disabled=true;
    backToMethods();
  }
  if(returningGoogle){
    status.textContent="Checking sign-in…";
    let result,failure=null;
    try {result=await flow.finishGoogleRedirect();}
    catch(error){failure=error||Error("Google sign-in was not completed.");}
    if(result!=="signed_in")document.body.removeAttribute("data-auth-settling");
    if(failure)finishIncompleteGoogle(failure);
    else if(result==="onboarding_required")showSetup();
    else if(result==="signed_in_for_qr")showPhoneReady();
    else if(result==="no_redirect"||result==="redirect_incomplete")finishIncompleteGoogle();
    else if(result!=="signed_in")finishIncompleteGoogle(Object.assign(Error("Unconfirmed provider result."),{code:"oxygen/redirect"}));
  }else{
    // This is an interactive auth step, not a pending callback.
    document.body.removeAttribute("data-auth-settling");
    if(googleOnly){
      if(explicitGoogleHandoff&&useRedirect&&config.googleRedirectEnabled===true&&config.expectedOrigin===location.origin){
        // The guest click already selected Google. The secure auth route
        // remains in place to run Firebase's reviewed redirect implementation.
        document.title="Connecting to Google · ChatTPG";
        document.body.setAttribute("data-auth-settling","");
        let result;
        try{result=await launchGoogle(true);}finally{document.body.removeAttribute("data-auth-settling");}
        if(result!=="returned"){document.title=signupMode?"Create a password · ChatTPG":"Log in or sign up to ChatTPG";form.hidden=false;}
      }else{
        // Ready state is not an announcement: the focused Google button and
        // account heading already describe the action. Keep the live region
        // for actual provider progress and errors, as on the email step.
        form.hidden=false;status.textContent="";
      }
      google.focus({preventScroll:false});
    }else {
    form.hidden=false;status.textContent="";
    // Protected feature/direct auth is a different entry surface: display
    // genuine method options and the address first, not a raw password form.
    // A guest email selection skips those repeated provider choices.
    if(emailLinkMode||selectedMethod==="email"||selectedMethod==="reset"||(!selectedMethod&&ownAuthViewRoute&&!qrPhone)){
      const email=form.elements.email, password=form.elements.password, field=password.closest(".auth-field");
      const submit=form.querySelector("button[type=submit]");
      const passwordHelp=document.querySelector("#auth-password-help");
      let step=1;
      const change=document.createElement("button");change.type="button";change.textContent="Edit";change.setAttribute("aria-label","Edit email");change.setAttribute("aria-controls","auth-email");change.className="auth-edit-address";change.hidden=true;
      // Place the explicit edit beside the read-only address on the owned
      // password screen, not among unrelated footer actions.
      email.closest(".auth-field").insertBefore(change,email);
      const gateChoices=authEntry==="protected"&&!recoveryMode;
      const choices=[...form.querySelectorAll(".provider-list,.auth-divider:not(.auth-code-divider),#auth-provider-availability,#auth-unavailable-info")].map(node=>({node,hidden:node.hidden}));
      const toggleChoices=show=>choices.forEach(({node,hidden})=>node.hidden=!show||hidden);
      // Layout state only. The initial protected gate offers actual methods
      // and clearly labelled availability information in one readable list.
      // Keep the separate password, QR approval and provider-return screens
      // untouched; moving info controls never enables a provider.
      const mode=form.querySelector("#auth-email-mode"),appleInfo=form.querySelector("#apple-unavailable"),phoneInfo=form.querySelector("#phone-unavailable");
      const protectedChoices=show=>{
        if(!gateChoices)return;
        form.toggleAttribute("data-protected-choices",show);
        mode.hidden=true;
        if(show){
          providerAvailability.hidden=true; // only the activated top notice is visible
          if([google,apple,phone,qr].some(button=>!button.hidden)){
            apple.after(appleInfo);phone.after(phoneInfo);
            unavailableInfo.hidden=true;
          }
        }else unavailableInfo.append(appleInfo,phoneInfo);
      };
      const first=(focus=true)=>{
        step=1;form.removeAttribute("data-owned-password");email.readOnly=false;password.value="";hidePassword();password.disabled=true;field.hidden=true;
        form.toggleAttribute("data-address-step",!emailLinkMode&&!qrPhone&&selectedMethod!=="reset");
        toggleChoices(gateChoices);protectedChoices(gateChoices);change.hidden=true;
        if(!gateChoices&&!recoveryMode&&!emailLinkMode)backToMethods();
        submit.textContent="Continue";submit.hidden=recoveryMode;submit.setAttribute("aria-label","Continue with email");
        passwordHelp.hidden=true;
        mode.hidden=true;
        document.querySelector("#signup-notice").hidden=true;
        document.querySelector("#auth-title").textContent=recoveryMode?"Reset your ChatTPG password":emailLinkMode?"Confirm your existing account":"Log in or sign up to ChatTPG";
        email.removeAttribute("aria-invalid");status.textContent="";if(focus)email.focus();
      };
      // Address validation remains local. It cannot discover account
      // membership or authorize delivery. The restricted hosted pilot
      // remains available only through its separate direct entry.
      const second=()=>{
        step=2;form.removeAttribute("data-address-step");form.setAttribute("data-owned-password","");email.readOnly=true;field.hidden=false;password.disabled=false;change.hidden=false;
        passwordHelp.hidden=true;mode.hidden=true;
        if(!emailLinkMode)backToMethods();
        document.querySelector("#auth-title").textContent=emailLinkMode?"Confirm your existing account":signupMode?"Create a password":"Enter your password";
        document.querySelector("#signup-notice").hidden=true;
        protectedChoices(false);toggleChoices(false);submit.hidden=false;submit.textContent="Continue";submit.removeAttribute("aria-label");
        change.textContent="Edit";change.setAttribute("aria-label","Edit email");
        // Focus, the account-purpose heading, field label and credential
        // warning provide the instruction without a duplicate status box.
        // Real authentication errors/progress still populate the live status.
        status.textContent="";
        password.setAttribute("aria-describedby",passwordHelp.id);password.focus();
      };
      change.onclick=()=>{
        if(checking||form.getAttribute("aria-busy")==="true"||step!==2)return;
        hidePassword();password.value="";status.textContent="";
        if(email.readOnly){
          email.readOnly=false;change.textContent="Done";change.setAttribute("aria-label","Done editing email");email.focus();
        }else if(email.reportValidity()){
          email.readOnly=true;change.textContent="Edit";change.setAttribute("aria-label","Edit email");password.focus();
        }
      };
      email.addEventListener("invalid",event=>{
        if(step!==1&&email.readOnly)return;
        event.preventDefault();email.setAttribute("aria-invalid","true");
        status.textContent="Enter a valid email address";email.focus();
      });
      email.addEventListener("input",()=>{
        if(step===1||!email.readOnly){email.removeAttribute("aria-invalid");status.textContent="";if(step===2){hidePassword();password.value="";}}
      });
      form.addEventListener("submit",event=>{
        if(step===2&&!recoveryMode)return;
        event.preventDefault();event.stopImmediatePropagation();
        if(recoveryMode)return;
        if(step===1){
          if(!email.reportValidity())return;
          second();
          return;
        }
      },true);
      // Display a validated address from the immediate own navigation only;
      // the separate password submit still performs the genuine Firebase auth.
      if(handedEmail!==null&&config.expectedOrigin===location.origin){
        email.value=handedEmail;handedEmail=null;
        if(email.validity.valid)second();else{email.value="";first();}
      }else if(recoveryMode){
        first(true);
        document.title="Reset your ChatTPG password";
        status.textContent="Enter your email address, then choose Send reset link to request a reset link.";
      }else first(!gateChoices);
      if(standardGoogleNotice){status.textContent=standardGoogleNotice;standardGoogleNotice="";}
    }
    const target=selectedMethod==="google"?document.querySelector("#google-login"):selectedMethod==="qr"?document.querySelector("#qr-login"):selectedMethod==="apple"?document.querySelector("#apple-login"):selectedMethod==="phone"?document.querySelector("#phone-login"):null;
    if(target&&!target.hidden&&!target.disabled)target.focus({preventScroll:false});
    }
  }
} catch { document.body.removeAttribute("data-auth-settling");status.textContent="ChatTPG sign-in is unavailable right now."; }
