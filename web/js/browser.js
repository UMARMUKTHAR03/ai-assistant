"use strict";

function closeBrowserPane() {
    browserOpen = false;
    window.clearBrowserView?.();
    syncCallSurface();
    const entry = document.getElementById("browser-entry");
    const fallback = document.querySelector("#assistant-menu > summary");
    (entry.getClientRects().length ? entry : fallback)?.focus();
}

(() => {
    const el = name => document.getElementById("browser-" + name);
    const pane = el("pane"), address = el("url"), frame = el("live-img");
    const wrap = el("viewport-wrap"), status = el("status"), form = el("form");
    const button = el("takeover"), type = el("type-input");
    // The narrow pane covers the entire workspace. Native dialog modality
    // keeps background chat controls out of keyboard and assistive navigation,
    // without making the wide split view modal or changing browser ownership.
    const rail = pane.parentNode, mobileDialog = document.createElement("dialog");
    mobileDialog.id = "browser-mobile-dialog";
    mobileDialog.setAttribute("aria-labelledby", "browser-title");
    document.body.append(mobileDialog);
    window.syncBrowserModal = visible => {
        const focus = pane.contains(document.activeElement) ? document.activeElement : null;
        if (visible && mobileCall.matches) {
            if (mobileDialog.open) return;
            mobileDialog.append(pane);
            mobileDialog.showModal();
            (focus || el("close")).focus({preventScroll:true});
        } else if (pane.parentNode === mobileDialog) {
            mobileDialog.close();
            rail.append(pane);
            if (visible) (focus || el("close")).focus({preventScroll:true});
        }
    };
    mobileDialog.addEventListener("cancel", event => {
        event.preventDefault();
        closeBrowserPane(); // Hide the panel, not the managed session.
    });
    mobileDialog.addEventListener("close", () => {
        if (!mobileDialog.open && pane.parentNode === mobileDialog && browserOpen) closeBrowserPane();
    });
    const sendBrowser = (action, body = {}, signal) => request("/api/browser", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({action, ...body}), ...(signal ? {signal} : {})
    });
    let state = {}, timer, pending = false, sequence = Promise.resolve(), queued = 0;
    let lastError = "", observed = false, pollError = false, addressDirty = false, loading = false, ending = false, revision = 0, sessionEpoch = 0;
    let frameUrl = "", framePending = false, frameError = false, frameVersion = 0, paneEpoch = 0;
    let searchView = null, searching = false, submitPending = false, activeSearch = null, focusOnOpen = false;
    const cancelledSearch = Symbol("cancelled search");
    const goButton = form.querySelector('button[type="submit"]');
    let searchRetryUntil = 0, searchRetryTimer;
    const waitingForSearch = () => Date.now() < searchRetryUntil;
    const retryHint = () => {
        const seconds = Math.max(1, Math.ceil((searchRetryUntil-Date.now())/1000));
        return "Try searching again in about " + (seconds>60 ? Math.ceil(seconds/60)+" minutes" : seconds+" seconds") + ".";
    };
    const searchButton = document.createElement("button");
    searchButton.type = "submit"; searchButton.id = "browser-search-submit"; searchButton.textContent = "Search";
    form.append(searchButton);
    const stopSearchButton = document.createElement("button");
    stopSearchButton.type = "button"; stopSearchButton.id = "browser-stop-search";
    stopSearchButton.textContent = "Stop waiting";
    stopSearchButton.hidden = true;
    form.append(stopSearchButton);
    address.placeholder = "Search or enter a URL";
    const searchHelp = document.createElement("p");
    searchHelp.id = "browser-search-help";
    searchHelp.textContent = "Search sends only the typed keywords to the configured web provider, shared free web search, or Wikipedia article search when no web provider is available.";
    searchHelp.hidden = true;
    address.setAttribute("aria-describedby",searchHelp.id);
    const frameNote = document.createElement("p");
    frameNote.id = "browser-frame-note";
    frameNote.setAttribute("role", "status");
    frameNote.hidden = true;
    frame.tabIndex = 0;
    frame.alt = "Live Chromium viewport";
    frame.draggable = false;
    const keyboardHelp = document.createElement("p");
    keyboardHelp.id = "browser-keyboard-help";
    keyboardHelp.textContent = "Tab moves within the live page. Press Esc to return to browser controls.";
    keyboardHelp.hidden = true;
    frame.setAttribute("aria-describedby", keyboardHelp.id);
    wrap.after(keyboardHelp);
    address.addEventListener("input", () => { addressDirty = true; clearDirectLink(); render(); });
    el("back").insertAdjacentHTML("afterend", '<button id="browser-forward" type="button" title="Forward" aria-label="Forward" class="icon-btn">→</button>');
    el("expand").insertAdjacentHTML("beforebegin", `
        <details id="browser-options">
            <summary aria-label="Browser actions" title="Browser actions">•••</summary>
            <div>
                <button type="button" id="browser-summarize">Summarize with assistant</button>
                <button type="button" id="browser-save-frame">Save screenshot</button>
                <button type="button" id="browser-save-text">Save page text</button>
                <button type="button" id="browser-reset">End session</button>
            </div>
        </details>`);
    el("options").querySelector("div").prepend(el("external"));
    el("options").addEventListener("keydown", event => {
        if (event.key !== "Escape" || event.isComposing || !el("options").open) return;
        event.preventDefault();
        event.stopPropagation();
        el("options").open = false;
        el("options").querySelector("summary").focus();
    });
    el("options").querySelector("div").onclick = () => { el("options").open = false; };
    document.addEventListener("pointerdown", e => {
        if (!el("options").contains(e.target)) el("options").open = false;
    });
    wrap.hidden = false;
    wrap.prepend(form);
    wrap.insertAdjacentHTML("beforeend", '<div id="browser-welcome"></div>');
    wrap.after(status, frameNote);
    const welcome = el("welcome");
    const resultsPanel=document.createElement("section");
    resultsPanel.id="browser-search-results";resultsPanel.hidden=true;
    resultsPanel.setAttribute("aria-label","Web search results");
    status.setAttribute("aria-atomic", "true");
    wrap.append(resultsPanel);
    form.after(searchHelp);
    const directLinkPanel = document.createElement("section");
    directLinkPanel.id = "browser-direct-link"; directLinkPanel.hidden = true;
    directLinkPanel.setAttribute("aria-label", "Review external browser address");
    searchHelp.after(directLinkPanel);
    let directLink = null;
    function clearDirectLink() {
        directLink = null;
        directLinkPanel.replaceChildren();
        directLinkPanel.hidden = true;
    }
    function clearSearch() {searchView=null;resultsPanel.replaceChildren();}
    // External links are an explicit browser-tab action, not managed
    // navigation, and never prefetch. Revalidate the URL even though the
    // server vets the provider results: browser parsing can normalize
    // malformed addresses (including alternate IP notations).
    function externalResultURL(raw) {
        if (typeof raw !== "string" || raw.length > 2048 || raw.trim() !== raw ||
            /[\s\\\p{C}]/u.test(raw)) return null;
        try {
            const authority = /^https:\/\/([a-z0-9.-]+)(?::443)?(?:[/?#]|$)/i.exec(raw);
            if (!authority) return null;
            const parsed = new URL(raw);
            const host = parsed.hostname;
            if (authority[1].toLowerCase() !== host) return null;
            const labels = host.split(".");
            if (parsed.protocol !== "https:" || parsed.username || parsed.password || parsed.port ||
                host.length > 253 || labels.length < 2 ||
                !/^[a-z][a-z0-9-]*$/i.test(labels.at(-1)) ||
                /^0x[0-9a-f]+$/i.test(labels.at(-1)) ||
                labels.some(label => !/^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/i.test(label) || label.length > 63) ||
                /\.(?:local|localhost|internal|test|invalid|onion|home\.arpa)$/i.test(host)) return null;
            return parsed.href;
        } catch (_) { return null; }
    }
    function knownDestination(text){
        const exact=text.toLowerCase().trim().replace(/[.!?]$/u,"");
        const roots={youtube:"https://www.youtube.com/",google:"https://www.google.com/",wikipedia:"https://www.wikipedia.org/",github:"https://github.com/"};
        const name=exact.replace(/^open /,"");
        if(Object.hasOwn(roots,name))return {url:roots[name],site:name};
        const search=/^(?:search youtube for |youtube search )(.{1,160})$/iu.exec(text);
        if(search&&search[1].trim()&&!/[\p{C}]/u.test(search[1])){
            const url=new URL("https://www.youtube.com/results");
            url.searchParams.set("search_query",search[1].trim());
            return {url:url.href,site:"youtube"};
        }
        return null;
    }
    function reviewDirectAddress(raw,known=null) {
        // With no hosted browser, opening a typed URL is a separate,
        // explicit new-tab action. Bare public hostnames use HTTPS; all
        // other schemes and unsafe authorities fail closed. This performs
        // syntax validation only, never DNS resolution or a server fetch.
        const candidate = /^https:\/\//i.test(raw) ? raw :
            /^(?:[a-z0-9-]+\.)+[a-z0-9-]+(?::443)?(?:[/?#][^\s]*)?$/i.test(raw) ? "https://" + raw : null;
        const url = externalResultURL(candidate);
        clearDirectLink();
        clearSearch();
        addressDirty = true;
        if (!url) {
            lastError = "Hosted browser control is temporarily unavailable. Enter a public HTTPS address without credentials or a local/IP host, or search by keywords.";
            render(); return;
        }
        lastError = "";
        const note = document.createElement("p");
        const managed=Boolean(known&&!managedUnavailable()&&(!state.restricted||known.site!=="youtube"));
        note.textContent = managed
            ?"Review the destination and open it in the separate TOD browser. Your ChatTPG chat stays open."
            :known?.site==="youtube"&&state.restricted
                ?"The hosted TOD browser is restricted to approved public reader sites and cannot provide the interactive YouTube experience. Open YouTube in your own browser tab; ChatTPG does not control it."
                :"Hosted browser control is temporarily unavailable. Review this address before opening it in a separate browser tab. ChatTPG does not fetch it, send it to a search provider, or verify the destination.";
        const destination = document.createElement("p");
        destination.className = "browser-result-url";
        destination.textContent = url;
        destination.id = "browser-direct-destination";
        const link = document.createElement("a");
        link.textContent = "Open in your browser (new tab)";
        link.href = url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.referrerPolicy = "no-referrer";
        link.setAttribute("aria-describedby", destination.id);
        link.addEventListener("click",event=>{
            if(!event.isTrusted||directLink!==url||!browserOpen||workspaceSessionBlocked)event.preventDefault();
        });
        const stop=document.createElement("button");
        stop.type="button";stop.textContent="Cancel";stop.onclick=()=>{clearDirectLink();render();address.focus();};
        directLinkPanel.append(note,destination);
        if(managed){
            const open=document.createElement("button");
            open.type="button";open.textContent="Open in TOD browser";
            open.setAttribute("aria-describedby",destination.id);
            open.onclick=event=>{
                if(!event.isTrusted||directLink!==url||!browserOpen||workspaceSessionBlocked||managedUnavailable())return;
                address.value=url;addressDirty=false;command("navigate",{url,manual:manual()});
            };
            directLinkPanel.append(open,link,stop);directLink=url;render();open.focus();
        }else{directLinkPanel.append(link,stop);directLink=url;render();link.focus();}
    }
    function stopSearch(notify = true) {
        const ticket = activeSearch;
        if (!ticket || ticket.cancelled) return;
        ticket.cancelled = true;
        // Aborting fetch stops our wait, not necessarily a search that has
        // already reached a remote provider. The race also frees our local
        // command queue even if a transport does not honour cancellation.
        ticket.controller.abort();
        ticket.resolve(cancelledSearch);
        searching = false;
        clearSearch();
        if (notify) {
            lastError = "Stopped waiting for search results. The provider may already have received your query.";
            render();
            address.focus();
        }
    }
    stopSearchButton.onclick = () => stopSearch();
    function showResults(view) {
        const heading=document.createElement("h3");
        heading.textContent="Search results for "+view.query;
        heading.tabIndex=-1;
        const source=document.createElement("p");
        source.textContent=(typeof view.source==="string"?view.source:"Configured web search")+" · Ranked for your query; clearly mismatched writing scripts are omitted. Public results are not independently verified.";
        const back=document.createElement("button");
        back.type="button";back.textContent="Return to browser page";
        back.onclick=()=>{clearSearch();addressDirty=false;address.value=state.active?state.url:"";render();address.focus();void refreshFrame();};
        resultsPanel.replaceChildren(heading,source,back);
        if(!view.results.length) {
            const empty=document.createElement("p");
            empty.textContent="No displayable matches from this provider. Try more specific keywords.";
            resultsPanel.append(empty);
        }
        for (const result of view.results) {
            const row=document.createElement("article"),title=document.createElement("h4"),url=document.createElement("p"),detail=document.createElement("p");
            title.textContent=result.title;
            url.textContent=result.url;
            url.className="browser-result-url";
            detail.textContent=result.detail;
            if(result.publisher) {
                const publisher=document.createElement("p");
                publisher.textContent=result.publisher;
                row.append(title,publisher,url,detail);
            } else row.append(title,url,detail);
            const externalURL=externalResultURL(result.url);
            url.id="browser-result-url-"+resultsPanel.childElementCount;
            const actions=document.createElement("div");
            actions.className="browser-result-actions";
            if(!managedUnavailable() && view.managedAvailable !== false && result.browserAllowed === true && externalURL) {
                const open=document.createElement("button");
                open.type="button";open.textContent="Open in TOD browser";
                open.setAttribute("aria-describedby",url.id);
                open.onclick=()=>{address.value=result.url;addressDirty=false;command("navigate",{url:result.url,manual:manual()});};
                actions.append(open);
            } else {
                const availability=document.createElement("p");
                availability.textContent=(managedUnavailable() || view.managedAvailable === false)?"Opens in a separate tab.":"Outside the managed browser’s approved public sites.";
                row.append(availability);
            }
            if(externalURL) {
                const open=document.createElement("a");
                open.textContent="Open in your browser (new tab)";
                open.href=externalURL;
                open.target="_blank";
                open.rel="noopener noreferrer";
                open.referrerPolicy="no-referrer";
                open.setAttribute("aria-describedby",url.id);
                actions.append(open);
            }
            row.append(actions);
            resultsPanel.append(row);
        }
    }
    const retry = document.createElement("button");
    retry.type = "button"; retry.id = "browser-retry"; retry.textContent = "Retry connection"; retry.hidden = true;
    status.after(retry);
    const help = document.createElement("p");
    welcome.append(document.querySelector("#profile-avatar svg").cloneNode(true), help);
    const typeForm = el("type-form");
    el("control-bar").after(typeForm);
    const stopSession=document.createElement("button");
    stopSession.id="browser-stop-session";stopSession.type="button";stopSession.textContent="Stop";
    stopSession.title="Stop waiting and end the managed browser session";stopSession.setAttribute("aria-label","Stop browser session");
    stopSession.onclick=()=>command("close");
    el("expand").before(stopSession);
    const modeNote=document.createElement("p");modeNote.id="browser-mode-note";modeNote.hidden=true;
    modeNote.textContent="Read-only public browsing. Text entry and sign-in are unavailable.";
    el("control-bar").after(modeNote);
    type.maxLength = 900;
    type.autocomplete = "off";
    type.placeholder = "Type into focused field";
    typeForm.querySelector("button").textContent = "Insert";
    const managedUnavailable = () => state.managedAvailable === false;
    const manual = () => state.control === "user";
    function clearFrame() {
        frameVersion++;
        frame.removeAttribute("src");
        if (frameUrl) URL.revokeObjectURL(frameUrl);
        frameUrl = "";
        frameError = false;
    }
    // Use the authenticated workspace request context rather than a raw img
    // network load; a replacement cookie in another tab cannot return that
    // account's screenshot to a stale workspace.
    async function refreshFrame() {
        if (framePending || !browserOpen || workspaceSessionBlocked || managedUnavailable() || !state.active || loading || ending || pollError || searchView || searching) return;
        framePending = true;
        const version = frameVersion;
        try {
            const response = await workspaceFetch("/api/browser/frame.jpg", {cache:"no-store"});
            if (!response.ok || !/^image\/jpeg(?:;|$)/i.test(response.headers.get("Content-Type") || ""))
                throw new Error("Browser frame unavailable.");
            const blob = await response.blob();
            if (!blob.size) throw new Error("Browser frame unavailable.");
            if (version !== frameVersion || !browserOpen || workspaceSessionBlocked) return;
            const previous = frameUrl;
            frameUrl = URL.createObjectURL(blob);
            frame.src = frameUrl;
            if (previous) URL.revokeObjectURL(previous);
            frameError = false;
        } catch {
            if (version === frameVersion && browserOpen && !workspaceSessionBlocked) {
                clearFrame();
                frameError = true;
            }
        } finally {
            framePending = false;
            render();
        }
    }
    frame.onerror = () => {
        if (!frameUrl || frame.getAttribute("src") !== frameUrl) return;
        clearFrame();
        frameError = true;
        render();
    };
    function render() {
        const connecting = loading || !observed;
        const active = observed && !pollError && !ending && !managedUnavailable() && state.active && /^https?:\/\//.test(state.url);
        const user = manual();
        const resultsVisible=Boolean(searchView);
        const directVisible = Boolean(directLink && !connecting && !pollError && !ending && !searching);
        directLinkPanel.hidden = !directVisible;
        wrap.classList.toggle("browser-show-direct", directVisible);
        frame.hidden = directVisible || resultsVisible || searching || !active || connecting || !frameUrl;
        welcome.hidden = directVisible || resultsVisible || searching || !frame.hidden;
        resultsPanel.hidden = !resultsVisible;
        wrap.classList.toggle("browser-show-results",resultsVisible);
        searchHelp.hidden = connecting || ending || pollError;
        const submitBusy = searching || loading || ending || submitPending;
        form.setAttribute("aria-busy",String(submitBusy));
        searchButton.disabled = submitBusy || waitingForSearch();
        searchButton.title = waitingForSearch() ? retryHint() : "Search public sources";
        goButton.disabled=submitBusy;
        goButton.textContent=managedUnavailable() ? "Review link" : "Go";
        goButton.title=managedUnavailable() ? "Review a public HTTPS address for a separate browser tab" : "Navigate in TOD browser";
        stopSearchButton.hidden = !activeSearch || activeSearch.cancelled || ending;
        form.hidden = connecting || ending || pollError;
        frameNote.hidden = resultsVisible || searching || !active || connecting || ending || (!frameError && Boolean(frameUrl));
        frameNote.textContent = frameError ? "Browser image unavailable. Retrying while this pane is open." : "Loading browser image…";
        el("save-frame").disabled = !frameUrl || frameError || !active || connecting;
        el("expand").setAttribute("aria-pressed", String(document.body.classList.contains("rail-expanded")));
        el("control-bar").hidden = directVisible || resultsVisible || searching || !active || loading;
        typeForm.hidden = directVisible || resultsVisible || searching || !user || !active || loading || state.restricted;
        modeNote.hidden = resultsVisible || searching || !active || loading || !state.restricted;
        el("options").hidden = resultsVisible || searching || !active;
        for (const action of ["back", "forward", "reload"]) el(action).disabled = !user || searching || managedUnavailable();
        el("control-label").textContent = user ? "You have control" : "Assistant mode";
        button.textContent = user ? "Hand back to " + assistantName : "Take over";
        frame.tabIndex = user ? 0 : -1;
        keyboardHelp.hidden = !user || frame.hidden;
        if (active) {
            el("external").href = state.url;
            el("external").hidden = false;
            if (!addressDirty && !resultsVisible && !searching) address.value = state.url;
        } else { el("external").removeAttribute("href"); el("external").hidden = true; }
        const waiting = activeSearch && !activeSearch.cancelled;
        status.hidden = !ending && !connecting && !lastError && !waiting && !waitingForSearch();
        const statusText = ending ? "Ending browser session…" : searching ? "Searching…" : waiting ? "Waiting to search…" :
            (waitingForSearch() ? [lastError,retryHint()].filter(Boolean).join(" ") : lastError || "Connecting to browser…");
        if (status.textContent !== statusText) status.textContent = statusText;
        retry.hidden = !pollError || pending || ending;
        button.disabled = queued > 0 || pollError || connecting || managedUnavailable();
        stopSession.disabled = ending;
        stopSession.hidden = managedUnavailable() && !searching && !queued;
        help.textContent = loading || ending ? "" : pollError ? "The browser connection is unavailable. Retry to reconnect." : active && !frameUrl ? "Browser page opened; waiting for its image." : managedUnavailable() ? "Search here to see results in this pane. Interactive browsing is unavailable on this host." : "This separate ChatTPG browser does not control your computer or personal tabs. " + (state.restricted
            ? "Hosted mode disables scripts and sign-in."
            : "Enter an address or search above.");
        if(focusOnOpen && !connecting && !pollError && !ending && browserOpen){
            focusOnOpen=false;
            if(document.activeElement===el("close"))address.focus({preventScroll:true});
        }
        pane.classList.toggle("browser-loading", connecting && !pollError);
        pane.classList.toggle("browser-manual", user);
        frame.title = user ? state.title : "Take over to interact";
    }
    function schedule(delay) {
        clearTimeout(timer);
        if (browserOpen) timer = setTimeout(poll, delay);
    }
    async function poll() {
        if (!browserOpen || workspaceSessionBlocked) return;
        if (!pending && !queued && !document.hidden) {
            pending = true;
            const epoch = revision;
            try {
                const fresh = await request("/api/browser");
                if (epoch !== revision || ending) return;
                if (fresh.url !== state.url || !fresh.active) clearFrame();
                state = fresh;
                observed = true;
                if (pollError) lastError = "";
                pollError = false;
                render();
                if (browserOpen && state.active) void refreshFrame();
            } catch (e) {
                if (epoch !== revision || ending) return;
                clearFrame();
                lastError = "Could not connect to the ChatTPG browser. " + e.message;
                observed = true;
                pollError = true;
            } finally {
                pending = false;
                render();
            }
        }
        if (!pollError) schedule(manual() ? 420 : 1250);
    }
    function command(action, body = {}) {
        const submitted = action === "search" || action === "navigate";
        if (managedUnavailable() && !["search","close"].includes(action)) {
            lastError="Hosted browser control is temporarily unavailable. Use public search and result links.";
            render();return;
        }
        if (ending || (action !== "close" && queued >= 64) || (submitted && submitPending)) return;
        if (action === "search" && waitingForSearch()) {render();return;}
        // Fence repeated Enter/click events before the queued promise begins.
        let ticket = null;
        if (action === "search") {
            ticket = {controller:new AbortController(), cancelled:false};
            ticket.done = new Promise(resolve => { ticket.resolve = resolve; });
            activeSearch = ticket;
        }
        if (submitted) {submitPending=true;render();}
        if (["navigate","back","forward","reload","close","search"].includes(action)) clearDirectLink();
        if (["navigate","back","forward","reload","close"].includes(action)) clearSearch();
        if (action === "close") {
            stopSearch(false);
            ending = true; sessionEpoch++; type.value = ""; address.value = ""; addressDirty = false;
            clearFrame(); el("options").open = false;
            render();
        }
        const epoch = sessionEpoch, opening=paneEpoch;
        const searchStale = () => action === "search" && (
            ticket.cancelled || opening !== paneEpoch || !browserOpen || workspaceSessionBlocked
        );
        function finished() {
            if (activeSearch === ticket && ticket) activeSearch = null;
            if (submitted) submitPending = false;
            queued--;
            render();
            schedule(30);
        }
        revision++;
        queued++;
        sequence = sequence.then(async () => {
            if (epoch !== sessionEpoch || searchStale()) { finished(); return; }
            if (["navigate","back","forward","reload","close"].includes(action)) clearSearch();
            lastError = "";
            searching = action === "search";
            if (searching) {clearSearch();addressDirty=true;}
            loading = ["navigate", "reload", "back", "forward"].includes(action);
            if (loading) clearFrame();
            render();
            try {
                const response = ticket
                    ? await Promise.race([sendBrowser(action, body, ticket.controller.signal), ticket.done])
                    : await sendBrowser(action, body);
                if (response === cancelledSearch || epoch !== sessionEpoch || searchStale()) return;
                if(action==="search") {
                    const result=response?.search;
                    if (!result || typeof result.query!=="string" || !Array.isArray(result.results))
                        throw new Error("The configured search provider could not return valid results.");
                    searchView={...result,managedAvailable:response.managedAvailable};
                    showResults(searchView);
                    // Reveal the new region before moving keyboard focus.
                    render();
                    if (pane.contains(document.activeElement) || document.activeElement===document.body)
                        resultsPanel.querySelector("h3")?.focus();
                }
                state = response;
                observed = true;
                pollError = false;
                if (action === "close") {
                    address.value = "";
                    clearFrame();
                    type.value = "";
                }
            } catch (e) {
                if (epoch === sessionEpoch && !searchStale()) {
                    lastError = e.message;
                    if (action==="search" && e.status===429 && Number.isInteger(e.retryAfter) && e.retryAfter>0 && e.retryAfter<=86400) {
                        searchRetryUntil = Date.now()+e.retryAfter*1000;
                        clearTimeout(searchRetryTimer);
                        searchRetryTimer = setTimeout(()=>{
                            searchRetryUntil=0;
                            render();
                        }, Math.max(1000,searchRetryUntil-Date.now()));
                    }
                }
            } finally {
                if (action === "close") ending = false;
                loading = false;
                searching = false;
                finished();
            }
        });
        return sequence;
    }
    function show(skipInitialPoll=false) {
        paneEpoch++;
        focusOnOpen=true;
        stopSearch(false);
        clearDirectLink();
        transcriptOpen = false;
        browserOpen = true;
        syncCallSurface();
        el("title").textContent = "Your " + assistantName + "’s browser";
        clearFrame();
        clearSearch();
        lastError = "";
        observed = false; pollError = false;
        render();
        if(skipInitialPoll!==true)poll();
        el("close").focus();
    }
    // Sky Dive may request actual navigation only to these exact public roots.
    // The server still owns its existing allowlist, reader sandbox and actor check.
    // Never silently switch to an external tab on failure or override user control.
    window.openSkydiveManagedBrowser=async url=>{
        if(!["https://www.google.com/","https://www.wikipedia.org/","https://github.com/"].includes(url))return;
        const account=window.account, scope=workspaceSessionContext;
        const current=()=>Boolean(account && account===window.account && scope && scope===workspaceSessionContext &&
            account.sessionContext===scope && !workspaceSessionBlocked && !document.hidden);
        if(!current() || typeof providerWorkBusy==="function" && providerWorkBusy()){
            showTurnStatus("Finish the current call, microphone or reply before opening TOD browser.",true);return;
        }
        if(activeThreadId!=="dot")await switchThread("dot");
        if(!current() || activeThreadId!=="dot")return;
        show(true);
        const opening=paneEpoch,epoch=sessionEpoch;
        try{
            const fresh=await request("/api/browser",{cache:"no-store"});
            if(!current() || opening!==paneEpoch || epoch!==sessionEpoch || !browserOpen)return;
            state=fresh;observed=true;pollError=false;render();
            if(managedUnavailable()){reviewDirectAddress(url);return;}
            if(fresh.control!=="dot"){
                lastError="You have control. Hand back to TOD before requesting navigation.";render();return;
            }
            address.value=url;addressDirty=false;
            await command("navigate",{url,manual:false});
        }catch(error){
            if(current() && opening===paneEpoch && epoch===sessionEpoch && browserOpen){observed=true;lastError="Could not open the TOD browser. "+error.message;render();}
        }finally{if(current() && opening===paneEpoch && browserOpen)schedule(30);}
    };
    el("entry").addEventListener("click", show);
    retry.onclick = () => { if (!pending) { observed = false; pollError = false; lastError = ""; render(); poll(); } };
    const menu = document.getElementById("assistant-menu");
    const openComputer = document.createElement("button");
    openComputer.type = "button"; openComputer.id = "assistant-computer";
    openComputer.innerHTML = '<svg class="ui-icon" aria-hidden="true"><use href="#icon-site"/></svg><span>TOD browser</span>';
    openComputer.onclick = () => { menu.open = false; show(); };
    menu.querySelector(".theme-options").prepend(openComputer);
    el("close").title = "Close pane without ending the browser session";
    window.clearBrowserView = () => {
        paneEpoch++;
        clearTimeout(timer);
        if(searchView || searching || addressDirty || directLink) address.value="";
        stopSearch(false);
        clearDirectLink();
        clearSearch();
        searching=false;
        addressDirty=false;
        clearFrame();
    };
    const hidePane = closeBrowserPane;
    el("close").onclick = hidePane;
    el("expand").onclick = () => { document.body.classList.toggle("rail-expanded"); render(); };
    el("save-frame").onclick = () => {
        if (!frameUrl || frameError || workspaceSessionBlocked || !browserOpen) return;
        const link = document.createElement("a");
        link.download = "browser.jpg";
        link.href = frameUrl;
        link.click();
    };
    window.addEventListener("threadchange", () => {
        if (workspaceSessionBlocked) {
            clearTimeout(timer);
            sessionEpoch++;
            revision++;
            clearFrame();
            if (browserOpen) closeBrowserPane();
        }
    });
    el("reset").onclick = () => command("close");
    el("summarize").onclick = () => {
        if (manual()) {
            lastError = "Hand control back before sharing the page with your assistant.";
            render();
            return;
        }
        const message = document.getElementById("message");
        if (message.value.trim()) {
            lastError = "Your chat draft was kept. Send or clear it before drafting a page summary.";
            render(); return;
        }
        message.value = "Summarize the current browser page.";
        message.dispatchEvent(new Event("input", {bubbles:true}));
        if (mobileCall.matches) hidePane();
        message.focus();
    };
    el("save-text").onclick = async () => {
        try {
            const epoch = sessionEpoch, opening = paneEpoch;
            if (ending) return;
            const {text} = await sendBrowser("read");
            if (epoch !== sessionEpoch || opening !== paneEpoch || !browserOpen) return;
            const link = document.createElement("a");
            link.download = "page.txt";
            link.href = URL.createObjectURL(new Blob([text], {type:"text/plain"}));
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 1500);
        } catch (e) {
            lastError = e.message;
            render();
        }
    };
    const looksLikeAddress = url => /^[a-z][a-z0-9+.-]*:/i.test(url) || /^(?:[\w-]+\.)+[\w-]+(?::[0-9]{1,5})?(?:[/?#][^\s]*)?$/u.test(url);
    form.onsubmit = event => {
        event.preventDefault();
        const url = address.value.trim();
        if (!url || submitPending || searching || loading || ending) return;
        const known=knownDestination(url);
        if(known){reviewDirectAddress(known.url,known);return;}
        const isAddress = looksLikeAddress(url);
        if(state.restricted&&isAddress){
            const youtube=externalResultURL(/^https:\/\//i.test(url)?url:"https://"+url);
            if(youtube&&["youtube.com","www.youtube.com","m.youtube.com","youtu.be"].includes(new URL(youtube).hostname)){
                reviewDirectAddress(youtube,{site:"youtube"});return;
            }
        }
        // Never send pasted/typed addresses to either backend or search
        // provider merely because hosted browser control is unavailable.
        const unavailableAddress = isAddress || /^\/\//.test(url) ||
            /^\[[0-9a-f:.]+\](?::\d+)?(?:[/?#][^\s]*)?$/i.test(url) ||
            /^localhost(?:[/?#][^\s]*)?$/i.test(url);
        if (managedUnavailable() && unavailableAddress) {
            reviewDirectAddress(url);
            return;
        }
        if (event.submitter===searchButton || !isAddress) {
            addressDirty=true;
            if ([...url].length>160 || /[\u0000-\u001f\u007f-\u009f]/u.test(address.value)) {
                lastError="Enter a search query of 1–160 characters without control characters.";
                render();address.focus();return;
            }
            if (waitingForSearch()) {render();return;}
            command("search",{query:url,manual:manual()});
        } else {
            addressDirty=false;
            command("navigate",{url,manual:manual()});
        }
    };
    for (const action of ["back", "forward", "reload"]) {
        el(action).onclick = () => {
            addressDirty = false;
            command(action);
        };
    }
    button.onclick = () => command("control", {control:manual() ? "dot" : "user"});
    frame.onclick = e => {
        if (!manual()) {
            lastError = "Choose Take over to interact.";
            render();
            return;
        }
        const rect = frame.getBoundingClientRect();
        const scale = Math.min(rect.width / state.width, rect.height / state.height);
        const x = (e.clientX - rect.left - rect.width / 2) / scale + state.width / 2;
        const y = (e.clientY - rect.top - rect.height / 2) / scale + state.height / 2;
        if (x < 0 || y < 0 || x >= state.width || y >= state.height) return;
        frame.focus();
        command("click", {x,y});
    };
    let scrollTimer, dx = 0, dy = 0;
    function scroll(x, y) {
        dx += x;
        dy += y;
        if (!scrollTimer) scrollTimer = setTimeout(() => {
            if (manual() && browserOpen) command("scroll", {dx, dy});
            dx = dy = scrollTimer = 0;
        }, 90);
    }
    frame.addEventListener("wheel", e => {
        if (!manual()) return;
        e.preventDefault();
        scroll(e.deltaX, e.deltaY);
    }, {passive:false});
    let touchY;
    frame.ontouchstart = e => { touchY = e.touches[0].clientY; };
    frame.addEventListener("touchmove", e => {
        if (!manual()) return;
        e.preventDefault();
        scroll(0, (touchY - e.touches[0].clientY) * state.width / frame.clientWidth);
        touchY = e.touches[0].clientY;
    }, {passive:false});
    frame.onkeydown = e => {
        if (!manual() || e.isComposing || e.altKey || e.metaKey) return;
        if (e.key === "Escape" && !e.shiftKey && !e.ctrlKey) {
            e.preventDefault();
            e.stopPropagation();
            (form.hidden ? el("close") : address).focus();
            return;
        }
        if (state.restricted && (e.key.length === 1 || ["Delete","Backspace"].includes(e.key))) { e.preventDefault();return; }
        if (e.ctrlKey && e.key !== "a") return;
        const key = e.ctrlKey ? "Control+a" : e.shiftKey && e.key === "Tab" ? "Shift+Tab" : e.key;
        if (key.length !== 1 && !/^(Enter|Tab|Shift\+Tab|Arrow(Left|Right|Down|Up)|Home|End|PageUp|PageDown|Delete|Backspace|Control\+a)$/.test(key)) return;
        e.preventDefault();
        e.stopPropagation();
        if (key.length === 1) command("type", {text:key});
        else command("key", {key});
    };
    typeForm.onsubmit = event => {
        event.preventDefault();
        if (manual() && !state.restricted && type.value) {
            command("type", {text:type.value});
            type.value = "";
            frame.focus();
        }
    };
    document.getElementById("composer").addEventListener("submit", () => {
        if (/^(\/browse|browse|open in (?:the |your )?browser)\s+/i.test(document.getElementById("message").value)) show();
    }, true);
})();
