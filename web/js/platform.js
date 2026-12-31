(() => {
    const root = document.documentElement;
    const device = navigator.userAgentData?.platform || navigator.platform || "";
    const ios = /iPhone|iPod|iPad/i.test(navigator.userAgent) || /Mac/.test(device) && navigator.maxTouchPoints > 1;
    const mac = /Mac/.test(device) && !ios;
    const android = /Android/.test(navigator.userAgent);
    root.dataset.platform = ios ? "ios" : mac ? "mac" : android ? "android" : /Win/.test(device) ? "windows" : "web";
    const standalone = matchMedia("(display-mode: standalone)");
    const sync = () => root.classList.toggle("installed", standalone.matches || Boolean(navigator.standalone));
    standalone.addEventListener("change",sync);
    sync();
    let install;
    window.addEventListener("beforeinstallprompt",event => { event.preventDefault(); install = event; });
    window.addEventListener("appinstalled",() => {install = null;});
    if (isSecureContext && "serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(()=>{});
    // A retained language enables offline decoding only in an already-open
    // app shell. Do not cache login/workspace pages or model selection state.
    window.prepareTinyAsrOfflineWorker = async(signal) => {
        if(signal?.aborted || window.prefs?.tinyAsrRememberModel!==true || !navigator.serviceWorker?.controller)return false;
        const service=navigator.serviceWorker.controller;
        return new Promise(resolve=>{
            const channel=new MessageChannel();let timer;
            const finish=ok=>{clearTimeout(timer);signal?.removeEventListener("abort",stop);channel.port1.close();resolve(ok);};
            const stop=()=>finish(false);signal?.addEventListener("abort",stop,{once:true});
            timer=setTimeout(stop,7000);
            channel.port1.onmessage=e=>finish(e.data?.ok===true);
            try{service.postMessage({type:"chattpg:retain-asr-worker"},[channel.port2]);}catch{finish(false);}
        });
    };
    let retainedAssets;
    window.addEventListener("prefchange",()=>{
        const next=window.prefs?.tinyAsrRememberModel===true;
        if(retainedAssets===true&&!next&&window.caches){
            try{navigator.serviceWorker?.controller?.postMessage({type:"chattpg:forget-asr-worker"});}catch{}
            const clear=async()=>{for(const name of await caches.keys())if(name==="chattpg-tinyasr-one-pack-v1"||name.startsWith("chattpg-tinyasr-worker-"))await caches.delete(name);};
            (navigator.locks?navigator.locks.request("chattpg-tinyasr-pack",clear):clear()).catch(()=>{});
        }
        retainedAssets=next;
    });
    window.openInstall = () => {
        const dialog = prefDialog("Install ChatTPG");
        const details = prefNode("p");
        details.textContent = root.classList.contains("installed") ? "ChatTPG is already running as an app."
            : ios ? "In Safari, tap Share, choose Add to Home Screen and turn on Open as Web App if shown."
            : android ? "In Chrome, open the menu, tap Add to Home screen and choose Install."
            : mac ? "In Safari, choose File → Add to Dock. In Chrome, use the install icon in the address bar."
            : "Open the browser menu in Edge or Chrome and choose Apps → Install ChatTPG or Install page as app.";
        dialog.append(details, prefNode("p","Chats and calls need a connection. Keep the app open for microphone access."));
        if (install) dialog.append(prefButton("Install", async () => {
            const prompt = install;
            install = null;
            await prompt?.prompt();
            dialog.close();
        }));
    };
    document.querySelector("#dot-talk").onclick = () => document.querySelector("#call-open").click();
})();
