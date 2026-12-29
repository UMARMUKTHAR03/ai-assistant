"use strict";
// During guest boot, normal header/sidebar account clicks should queue the
// choice of our own modal, not navigate because its controller is still
// loading. Keep actual first-party hrefs for modified clicks or no JS.
(()=>{
  const selector="#demo-account-actions a[href], #demo-sidebar-account a.pill[href]";
  let ready=false,fallback=false,cancelled=false,pending=null,timer=null,feedback=null;
  const clearPending=()=>{
    clearTimeout(timer);timer=null;
    if(pending){pending.link.removeAttribute("aria-busy");pending.link.removeAttribute("data-auth-pending");}
    const choice=pending;pending=null;return choice;
  };
  const clearFeedback=()=>{feedback?.remove();feedback=null;};
  const announce=(message,timeout=false)=>{
    if(!feedback){
      feedback=document.createElement("p");feedback.id="guest-auth-start-feedback";feedback.setAttribute("role","status");document.body.append(feedback);
    }
    feedback.toggleAttribute("data-timeout",timeout);feedback.textContent=message;
  };
  const entryClick=event=>{
    if(ready||event.defaultPrevented)return;
    const feature=!!document.body?.dataset.guestSigninRequired && (
      event.type==="submit" && event.target.matches?.("#composer,.image-composer") ? event.submitter||event.target :
      event.type==="click" ? event.target.closest?.("#send,#dictate,#voice,#starter,#attach,#search-mode,#tools-menu button,#image-tools button,#image-send,#image-dictate") :
      Array.from((event.dataTransfer||event.clipboardData)?.files||[]).length ? event.target : null);
    if(!feature&&(fallback||event.button!==0||event.ctrlKey||event.shiftKey||event.metaKey||event.altKey))return;
    const link=feature?document.querySelector("#demo-account-actions a[href='/auth/firebase/login']:not([hidden]), #demo-sidebar-account a.pill[href='/auth/firebase/login']:not([hidden])"):event.target.closest?.(selector);
    if(feature){event.preventDefault();event.stopImmediatePropagation();if(fallback){location.assign("/auth/firebase/login");return;}}
    if(!link||link.hidden||link.closest("[hidden],[inert]")||!document.body?.dataset.guestAuth)return;
    let target;
    try{target=new URL(link.href,location.origin);}catch{return;}
    if(target.origin!==location.origin||target.pathname!=="/auth/firebase/login"||target.search||!["","#signup"].includes(target.hash))return;
    event.preventDefault();clearPending();clearFeedback();cancelled=false;
    pending={link,signup:!feature&&(target.hash==="#signup"||link.hasAttribute("data-signup-gate")),feature:feature||null};
    link.setAttribute("aria-busy","true");link.setAttribute("data-auth-pending","");
    announce("Opening sign-in…");
    // A broken/blocked guest script must not trap the user. After a bounded
    // wait a second explicit click may use the normal own secure fallback.
    timer=setTimeout(()=>{
      if(!ready&&pending){clearPending();fallback=true;cancelled=true;
        announce("Sign-in is still loading. Select the account button again to open the secure sign-in page.",true);}
    },12000);
  };
  for(const kind of ["click","submit","drop","paste"])document.addEventListener(kind,entryClick,true);
  const cancelQueued=event=>{
    if(!ready&&pending&&event.isTrusted&&event.key==="Escape"&&!event.defaultPrevented){
      event.preventDefault();clearPending();cancelled=true;fallback=false;
      announce("Sign-in canceled.");
    }
  };
  document.addEventListener("keydown",cancelQueued,true);
  const abandon=()=>{if(pending)cancelled=true;clearPending();clearFeedback();fallback=false;};
  window.addEventListener("hashchange",abandon);
  window.addEventListener("pagehide",abandon);
  window.chatTPGGuestAuthStartup=Object.freeze({
    take:()=>{
      const choice=clearPending();clearFeedback();ready=true;fallback=false;
      for(const kind of ["click","submit","drop","paste"])document.removeEventListener(kind,entryClick,true);
      document.removeEventListener("keydown",cancelQueued,true);
      window.removeEventListener("hashchange",abandon);
      window.removeEventListener("pagehide",abandon);
      return choice||(cancelled?{cancelled:true}:null);
    }
  });
})();
