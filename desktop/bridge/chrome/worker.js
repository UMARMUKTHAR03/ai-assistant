// This browser extension has no content scripts, inject/execute API, storage or network access.
"use strict";
const SITE = "https://bot-assistant-umarmukthar03.onrender.com";
const HOST = "com.chattpg.skydive";
let armed = null, active = null;
function isWorkspace(url) {
    try { const u = new URL(url); return u.origin === SITE && u.pathname === "/" && !u.username && !u.password; }
    catch { return false; }
}
function setBadge(text) { chrome.action.setBadgeText({text}).catch(()=>{}); }
function stop() {
    armed = null;
    const old = active;
    active = null;
    setBadge("");
    if (!old) return;
    try { old.native.postMessage({stop:true}); } catch {}
    for (const p of [old.web,old.native]) { try { p.disconnect(); } catch {} }
}
chrome.action.onClicked.addListener(tab => {
    if (active) { stop(); return; }
    if (!Number.isInteger(tab.id) || !isWorkspace(tab.url)) { stop(); return; }
    const grant = armed = {tabId:tab.id, until:Date.now()+60_000};
    setBadge("ARM");
    setTimeout(()=>{ if (armed === grant) stop(); },60_001);
});
chrome.runtime.onConnectExternal.addListener(web => {
    const s = web.sender;
    if (web.name !== "skydive-v1" || !s || s.id || s.frameId !== 0 || s.origin !== SITE ||
        !isWorkspace(s.url) || !Number.isInteger(s.tab?.id) || !armed ||
        armed.tabId !== s.tab.id || Date.now() >= armed.until || active) {
        web.disconnect(); return;
    }
    armed = null;
    let native;
    try { native = chrome.runtime.connectNative(HOST); } catch { web.disconnect(); return; }
    const conn = active = {web,native,tabId:s.tab.id};
    setBadge("ON");
    const close = ()=>{ if(active===conn) stop(); };
    web.onDisconnect.addListener(close);
    native.onDisconnect.addListener(close);
    web.onMessage.addListener(m=>{
        if (active!==conn) return;
        if (m?.stop===true) { close(); return; }
        try {
            if (!m || JSON.stringify(m).length > 1000) { close(); return; }
            native.postMessage(m);
        } catch { close(); }
    });
    native.onMessage.addListener(m=>{
        if(active===conn) { try { web.postMessage(m); } catch { close(); } }
    });
    setTimeout(close,195_000);
});
chrome.tabs.onRemoved.addListener(id=>{ if(active?.tabId===id || armed?.tabId===id) stop(); });
chrome.tabs.onUpdated.addListener((id,change)=>{
    if ((active?.tabId===id || armed?.tabId===id) && (change.status==="loading" || change.url)) stop();
});
