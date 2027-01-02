"use strict";

const conversation = document.querySelector("#conversation");
const messageList = document.querySelector("#messages");
const empty = document.querySelector("#empty");
const form = document.querySelector("#composer");
const input = document.querySelector("#message");
const send = document.querySelector("#send");
const sendIcon = document.querySelector("#send-icon");
const modelStatus = document.querySelector("#model-status");
const download = document.querySelector("#ollama-download");
const turnStatus = document.querySelector("#turn-status");
const speech = window.speechSynthesis;
const attach = document.querySelector("#attach");
const attachmentControl = document.querySelector("#attachment-control");
const attachmentMenu = document.querySelector("#attachment-menu");
const attachFiles = document.querySelector("#attach-files");
const attachmentPicker = document.querySelector("#attachments");
const attachmentArea = document.querySelector("#attachment-area");
const attachmentList = document.querySelector("#selected-files");
const ALLOWED_REACTIONS = ["👍", "👎", "❤️", "😂", "🎉", "🤔"];
const shareDialog = document.querySelector("#share-dialog");
const shareText = document.querySelector("#share-text");
const shareCopy = document.querySelector("#share-copy");
const shareDownload = document.querySelector("#share-download");
const shareNative = document.querySelector("#share-native");
const shareStatus = document.querySelector("#share-status");
const ATTACHMENT_LIMIT = 5;
// The authenticated account bootstrap publishes the actual durable storage
// cap. Legacy local mode retains its existing limit; server checks remain authoritative.
const ATTACHMENT_UPLOAD_BYTES = Number.isSafeInteger(window.account?.workspaceUploadMaxBytes)&&
    window.account.workspaceUploadMaxBytes>0?Math.min(25*1024*1024,window.account.workspaceUploadMaxBytes):25*1024*1024;
const workspaceUploadLimitText=()=>`${ATTACHMENT_UPLOAD_BYTES/(1024*1024)} MiB per file`;
if(attachFiles){
    attachFiles.title="Upload up to "+workspaceUploadLimitText();
    attachFiles.setAttribute("aria-description",attachFiles.title);
}
const SUPPORTED_ATTACHMENT_EXT = /\.(txt|md|markdown|csv|tsv|json|log|ya?ml|xml|html?|pdf|docx|xlsx|pptx|png|jpe?g|webp|bmp|gif|wav|mp3|m4a|ogg|flac|aac|wma|mp4|mov|avi|mkv|webm)$/i;
const TEXT_REPLY_TIMEOUT = 600_000;
let selectedFiles = [];
let readingFiles = false;
let activeDraftRead = null;
// Memory-only acknowledgement of an existing explicit reviewed Add action.
// It is NOT source authority, consent or an executable route.
let privateReviewedDraft=null;
function clearPrivateReviewedDraft(){privateReviewedDraft=null;}


// Invalidate ownership before aborting: even a delivered response or late
// body completion must not unlock, refocus or report into a successor draft.
function retireDraftRead() {
    clearPrivateReviewedDraft();
    if (!activeDraftRead) return;
    const previous = activeDraftRead;
    activeDraftRead = null;
    previous.abort();
    readingFiles = false;
    input.readOnly = false;
    renderAttachments();
}
let chatReady = false;
// Route rendering may precede provider status; a visible TOD or chat is not
// permission to start capture under an unresolved host/personal selection.
let workspaceStatusResolved=false, workspaceModelEpoch=0, workspaceModelPendingEpoch=null;
// Boot and menu snapshots are read-only observations from a specific model
// generation. A newer explicit choice or uncertain mutation retires them.
function beginWorkspaceModelMutation(){
    retireSharedTextRecheck();
    ++workspaceModelEpoch;
    workspaceModelPendingEpoch=workspaceModelEpoch;
    workspaceStatusResolved=false;
    chatReady=false;
    syncLockState();
    return workspaceModelEpoch;
}
function currentWorkspaceModelEpoch(epoch){return !workspaceSessionBlocked&&epoch===workspaceModelEpoch;}
function settleWorkspaceModelMutation(epoch){if(workspaceModelPendingEpoch===epoch)workspaceModelPendingEpoch=null;}
function invalidateWorkspaceModelStatus(){settleWorkspaceModelMutation(beginWorkspaceModelMutation());}
function canStartWorkspaceCapture(){return workspaceStatusResolved&&workspaceModelPendingEpoch===null&&!workspaceSessionBlocked&&!workspaceThreadHistoryBlocked();}

let composing = false;
let handleCallText;
let chatTail = Promise.resolve();
let assistantPaused = false;
let assistantName = "TOD";
let assistantGeneration = 0;
let workspaceSessionBlocked = false;
const workspaceSessionAbort = new AbortController();
const workspaceSessionContext = window.account?.sessionContext;
// The verified Auth0/phone account bootstrap is a different actual sign-in
// method. Retire the prior optional Google match only after that session
// exists, never on a failed/cancelled provider attempt.
if(workspaceSessionContext&&["email-code","phone"].includes(window.account?.signInMethod)){
    try{sessionStorage.removeItem("chattpg.google-remember-hint.v1");}catch{}
}
// Only explicitly submitted plain text in a normal saved/draft thread can
// have a short-lived, same-tab recovery offer. Never store provider tokens,
// file bytes, quotes, call context, or Temporary Chat in it.
const SEND_RECOVERY_KEY="chattpg.send-recovery.v1", SEND_RECOVERY_TTL=30*60*1000;
function recoveryOwner(){return window.account?.storageKey||window.account?.email||null;}
// Only known, validated generic held-edit receipt metadata survives a
// temporary browser-storage read denial in this live page. No edit text,
// unrelated recovery record or other owner/session is cached here.
let observedHeldDraftRecovery=null;
function observeHeldDraftRecoveries(records){
    const owner=recoveryOwner(),context=workspaceSessionContext;
    observedHeldDraftRecovery=owner&&context?{owner,context,records:records.slice(-5).filter(r=>
        r.owner===owner&&r.context===context&&r.thread==="__draft__"&&r.project===null&&r.heldEdit&&
        !r.heldEditPendingPromotion&&savedRouteId(r.id)&&Number.isFinite(r.at)).map(r=>({id:r.id,at:r.at}))}:null;
}
function writeSendRecoveries(records){
    try{
        if(records.length)sessionStorage.setItem(SEND_RECOVERY_KEY,JSON.stringify(records.slice(-5)));
        else sessionStorage.removeItem(SEND_RECOVERY_KEY);
        observeHeldDraftRecoveries(records);
        return true;
    }catch{return false;}
}
function readSendRecoveries(requireAccessible=false){
    // Unreadable storage is not malformed storage. In particular do not
    // erase a previously secured, quarantined held edit on access denial.
    let raw;
    try{raw=sessionStorage.getItem(SEND_RECOVERY_KEY);}
    catch{return requireAccessible?null:[];}
    try{
        if(!raw){observeHeldDraftRecoveries([]);return [];}
        const list=JSON.parse(raw),now=Date.now(),owner=recoveryOwner();
        // Validate every field and supported saved-thread/project combination.
        const records=Array.isArray(list)&&owner&&workspaceSessionContext?list.filter(r=>r&&r.owner===owner&&r.context===workspaceSessionContext&&
            savedRouteId(r.id)&&(r.thread==="__draft__"||r.thread==="dot"||savedRouteId(r.thread))&&
            (r.project===null||r.thread==="__draft__"&&savedRouteId(r.project))&&
            typeof r.text==="string"&&r.text.trim()&&r.text.length<=20000&&
            (!Object.hasOwn(r,"heldEdit")||typeof r.heldEdit==="string"&&r.heldEdit.trim()&&r.heldEdit.length<=20000)&&
            (!Object.hasOwn(r,"heldEditPendingPromotion")||r.heldEditPendingPromotion===true&&Boolean(r.heldEdit)&&r.thread==="__draft__"&&r.project===null)&&
            Number.isFinite(r.at)&&now-r.at>=0&&now-r.at<=SEND_RECOVERY_TTL).slice(-5):[];
        observeHeldDraftRecoveries(records);
        if(!Array.isArray(list)||records.length!==list.length)writeSendRecoveries(records);
        return records;
    }catch{writeSendRecoveries([]);return [];}
}
function rememberSendRecovery(turn,text,replaceId=null){
    if(!recoveryOwner()||!workspaceSessionContext||workspaceSessionBlocked||turn.threadId==="__temp__"||
        typeof text!=="string"||!text.trim()||text.length>20000||!savedRouteId(turn.id))return false;
    const existing=readSendRecoveries(true);if(!existing)return false;
    const records=existing.filter(r=>r.id!==turn.id&&r.id!==replaceId);
    return writeSendRecoveries([...records,{owner:recoveryOwner(),context:workspaceSessionContext,id:turn.id,
        thread:turn.threadId,project:turn.threadId==="__draft__"?turn.projectId||null:null,text,at:Date.now()}]);
}
function clearSendRecovery(id,preserveHeldEdit=false){
    const records=readSendRecoveries(true);
    if(records)writeSendRecoveries(records.filter(r=>r.id!==id||preserveHeldEdit&&Boolean(r.heldEdit)));
}
function rememberHeldSharedEdit(turn,text){
    // This is unsent text attached to the real failed card's existing local
    // recovery record, never a changed request under its original receipt.
    if(!recoveryOwner()||!workspaceSessionContext||workspaceSessionBlocked||turn.threadId!==activeThreadId||
        turn.threadId==="__temp__"||!savedRouteId(turn.id)||!["failed","stopped"].includes(turn.state)||
        typeof text!=="string"||!text.trim()||text.length>20000||typeof turn.message!=="string"||
        !turn.message.trim()||turn.message.length>20000)return false;
    // If browser storage cannot even be read, keep the exact edit on
    // its live failed card. Never mistake an unreadable held record for
    // no held edit and allow an unsecured draft retry.
    turn.heldCapacityEdit=text;
    const records=readSendRecoveries(true);if(!records)return false;
    const previous=records.find(r=>r.id===turn.id);
    const project=turn.threadId==="__draft__"?turn.projectId||null:null;
    if(previous&&(previous.thread!==turn.threadId||previous.project!==project))return false;
    const record=previous||{owner:recoveryOwner(),context:workspaceSessionContext,id:turn.id,
        thread:turn.threadId,project,text:turn.message};
    return writeSendRecoveries([...records.filter(r=>r.id!==turn.id),{...record,heldEdit:text,at:Date.now()}]);
}
function forgetHeldSharedEdit(id){
    const records=readSendRecoveries(true);if(!records)return false;
    const record=records.find(r=>r.id===id&&r.heldEdit);
    if(record){
        const {heldEdit,heldEditPendingPromotion,...original}=record;
        if(!writeSendRecoveries(records.map(r=>r===record?original:r)))return false;
    }
    const turn=pendingTextTurns.get(id);if(turn)delete turn.heldCapacityEdit;
    return true;
}
function heldEditForOriginalTurn(turn){
    if(workspaceSessionBlocked||turn.threadId!==activeThreadId)return null;
    const project=turn.threadId==="__draft__"?turn.projectId||null:null;
    const record=readSendRecoveries().find(r=>r.id===turn.id&&r.heldEdit);
    return record&&record.thread===turn.threadId&&record.project===project&&record.text.trim()===turn.message?record:null;
}
// The generic New Chat route is not a persistent conversation identity.
// Do not let a different new request promote it while an earlier failed
// card's explicitly retained edit still belongs to that same draft.
function genericHeldDraftScope(thread=activeThreadId){
    return thread==="__draft__"&&activeThreadId==="__draft__"&&Boolean(recoveryOwner())&&
        Boolean(workspaceSessionContext)&&!workspaceSessionBlocked&&!window.draftProjectId&&!projectDraftBlocked()&&
        (!window.draftProject||window.draftProject==="General");
}
function actualFailedDraftCard(turn){
    return turn&&genericHeldDraftScope(turn.threadId)&&turn.threadId==="__draft__"&&!turn.projectId&&
        (!turn.project||turn.project==="General")&&["failed","stopped"].includes(turn.state)&&
        pendingTextTurns.get(turn.id)===turn;
}
function unresolvedHeldDraftPromotion(candidate=null,replacing=null){
    if(!genericHeldDraftScope(candidate?.threadId??activeThreadId))return false;
    const exempt=new Set([candidate,replacing].filter(actualFailedDraftCard).map(turn=>turn.id));
    if([...pendingTextTurns.values()].some(turn=>actualFailedDraftCard(turn)&&!exempt.has(turn.id)&&Boolean(turn.heldCapacityEdit)))return true;
    const records=readSendRecoveries(true);
    if(records)return records.some(r=>r.thread==="__draft__"&&r.project===null&&r.heldEdit&&
        !r.heldEditPendingPromotion&&!exempt.has(r.id));
    // Navigation may have retired the old live card. If a previously
    // observed same-scope held edit is now unreadable, do not mistake that
    // denial for an explicit discard. Unknown storage alone is not a hold.
    const known=observedHeldDraftRecovery,now=Date.now();
    return Boolean(known&&known.owner===recoveryOwner()&&known.context===workspaceSessionContext&&
        known.records.some(r=>now-r.at>=0&&now-r.at<=SEND_RECOVERY_TTL&&!exempt.has(r.id)));
}
function showUnresolvedHeldDraft(){
    showTurnStatus("An unsent edit belongs to an earlier failed message in this new chat. Review or discard that edit first: use Edit / Resubmit or Cancel, or Recover edited text / Discard. No request was sent.",true);
}
function secureExplicitHeldDraftReplacement(turn,replacing,raw){
    if(!actualFailedDraftCard(replacing))return true;
    const records=readSendRecoveries(true),record=records?.find(r=>r.id===replacing.id&&r.heldEdit);
    if(!record&&!replacing.heldCapacityEdit)return true;
    if(!records||!record||!heldEditForOriginalTurn(replacing)||
        (replacing.heldCapacityEdit&&replacing.heldCapacityEdit!==record.heldEdit)||
        typeof raw!=="string"||raw.trim()!==turn.message||turn.threadId!=="__draft__"||turn.projectId||
        turn.attachments?.length||turn.files?.length)return false;
    // This explicitly admitted new ID replaces only the exact old card.
    // Secure the replacement before promotion; never leave its old held
    // record under generic New Chat if storage rejects the change.
    return rememberSendRecovery(turn,raw,replacing.id);
}
function quarantineHeldEditForDraftRetry(turn){
    if(turn.threadId!=="__draft__"||!["failed","stopped"].includes(turn.state))return true;
    const records=readSendRecoveries(true);
    if(!records)return !turn.heldCapacityEdit;
    const record=records.find(r=>r.id===turn.id&&r.heldEdit);
    if(!record)return !turn.heldCapacityEdit;
    if(turn.heldCapacityEdit&&turn.heldCapacityEdit!==record.heldEdit)return false;
    if(!heldEditForOriginalTurn(turn)||record.project!==null||window.draftProjectId||
        (window.draftProject&&window.draftProject!=="General"))return false;
    // Secure the unsent edit before the real old-ID retry can create
    // a saved conversation. If storage fails, do not dispatch the retry.
    return record.heldEditPendingPromotion===true||writeSendRecoveries(records.map(r=>r===record?{...r,heldEditPendingPromotion:true}:r));
}
function verifiedHeldEditDestination(record,thread,messages,meta){
    if(!record?.heldEdit||!savedRouteId(thread)||!Array.isArray(messages)||
        meta?.id!==thread||meta.mode!=="chat"||meta.space!=="General"||meta.locked!==false||meta.archived!==false||meta.studyMode!==false)return false;
    const matching=messages.map((m,i)=>m?.requestId===record.id?i:-1).filter(i=>i>=0);
    if(matching.length!==1)return false;
    const user=messages[matching[0]],assistant=messages[matching[0]+1];
    return user.role==="user"&&user.content===record.text.trim()&&Number.isSafeInteger(user.id)&&user.id>0&&
        assistant?.role==="assistant"&&Number.isSafeInteger(assistant.id)&&assistant.id>user.id;
}
function rebindHeldEditAfterPromotion(turn,data,origin){
    if(turn.threadId!=="__draft__")return true;
    const records=readSendRecoveries(true);
    if(!records)return !turn.heldCapacityEdit;
    const record=records.find(r=>r.id===turn.id&&r.heldEdit);
    if(!record)return !turn.heldCapacityEdit;
    // The existing send path has verified its real committed request ID.
    // Bind only this unsent edit to the exact proven promoted conversation.
    const matches=Array.isArray(data.conversations)?data.conversations.filter(c=>c?.id===data.threadId):[];
    if(!origin||workspaceSessionBlocked||window.account!==origin.account||workspaceSessionContext!==origin.context||
        threadEpoch!==origin.epoch||activeThreadId!=="__draft__"||origin.thread!=="__draft__"||
        origin.project!==null||window.draftProjectId||turn.projectId||record.thread!=="__draft__"||
        record.project!==null||record.heldEditPendingPromotion!==true||record.text.trim()!==turn.message||
        matches.length!==1||!verifiedHeldEditDestination(record,data.threadId,data.messages,matches[0]))return false;
    const {heldEditPendingPromotion,...safe}=record;
    return writeSendRecoveries(records.map(r=>r===record?{...safe,thread:data.threadId}:r));
}
function clearProjectSendRecoveries(projectId){const records=readSendRecoveries(true);if(records)writeSendRecoveries(records.filter(r=>r.project!==projectId));}
function clearSendRecoveries(){writeSendRecoveries([]);}
function currentSendRecovery(){
    if(workspaceSessionBlocked||activeThreadId==="__temp__"||savedRouteBlocked()||
        activeThreadId==="dot"&&dotHistoryState!=="confirmed"||activeSendingTurn()||activeCall)return null;
    const project=activeThreadId==="__draft__"?window.draftProjectId||null:null;
    const records=readSendRecoveries();
    const committed=new Set(visibleMessages.filter(m=>m.role==="user"&&m.requestId).map(m=>m.requestId));
    // A delivered original request does not prove that a later held edit
    // was sent. Keep that explicit unsent text independently recoverable.
    const completed=r=>r.thread===activeThreadId&&committed.has(r.id)&&!r.heldEdit;
    if(committed.size&&records.some(completed))writeSendRecoveries(records.filter(r=>!completed(r)));
    const meta=routeConversationMeta?.id===activeThreadId?routeConversationMeta:threadListData.find(c=>c.id===activeThreadId);
    const eligible=records.filter(r=>!pendingTextTurns.has(r.id)&&!completed(r)&&
        (r.heldEditPendingPromotion
            ? savedHistoryState==="confirmed"&&verifiedHeldEditDestination(r,activeThreadId,visibleMessages,meta)
            : r.thread===activeThreadId&&r.project===project));
    return (genericHeldDraftScope()?eligible.filter(r=>r.heldEdit).at(-1):null)||eligible.at(-1)||null;
}
function syncSendRecovery(){
    const panel=document.querySelector("#send-recovery");
    if(!panel)return;
    const record=currentSendRecovery();
    panel.hidden=!record;
    if(record){
        panel.querySelector("span").textContent=record.heldEdit?"Recover your unsent edited text? Nothing was sent for that edit.":"Recover recent message text? The earlier send may have completed. Check your chat history first.";
        const recover=panel.querySelector("[data-recover-send]");
        recover.textContent=record.heldEdit?"Recover edited text":"Recover text";
        recover.disabled=Boolean(input.value.trim())||input.disabled;
    }
}
const sendRecoveryPanel=document.querySelector("#send-recovery");
sendRecoveryPanel?.querySelector("[data-recover-send]").addEventListener("click",()=>{
    const record=currentSendRecovery();
    if(!record||input.value.trim()||input.disabled)return;
    // Reviewing recovered text is not a Send or a retry; all model and
    // recipient checks run again only on an explicit later Send.
    input.value=record.heldEdit||record.text;
    input.dispatchEvent(new Event("input",{bubbles:true}));
    clearSendRecovery(record.id);syncSendRecovery();input.focus();
});
sendRecoveryPanel?.querySelector("[data-discard-send]").addEventListener("click",()=>{
    const record=currentSendRecovery();if(!record)return;
    clearSendRecovery(record.id);syncSendRecovery();
});
let pendingReply = null;
let savedCallCards = [];
let visibleMessages = [];
const pendingTextTurns = new Map();
const callCardNodes = new Map();
let pollingCallRecaps = false;
let editingKey = null;
let lastTextTiming = null;
let activeThreadId = "__draft__";
let threadEpoch = 0;
// A cleared message list is not evidence of an empty TOD history.
let dotHistoryState = "unconfirmed";
let deferredWorkspaceHistory = null;
let savedHistoryState = "confirmed";
let routeConversationMeta = null;
let projectDraftRouteId = null, projectDraftState = "confirmed";
const savedRouteId = id => typeof id === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id);
function readWorkspaceRoute(){
    const params=new URLSearchParams(location.search);
    const view=params.get("view");
    const section=params.get("section");
    const thread=params.get("thread"), project=params.get("project");
    const allowed=["chat","new","work","space","plugins","settings","coding"];
    const saved=thread==="dot"||savedRouteId(thread)?thread:null;
    return {view:allowed.includes(view)?view:null,section:section&&/^[A-Za-z][A-Za-z0-9-]{0,36}$/.test(section)?section:null,
        thread:saved,project:!saved&&savedRouteId(project)?project:null};
}
window.writeWorkspaceRoute=(view="chat",section=null)=>{
    if(workspaceSessionBlocked)return;
    const url=new URL(location.href);
    url.searchParams.delete("view");url.searchParams.delete("section");url.searchParams.delete("thread");url.searchParams.delete("project");
    if(activeThreadId==="dot"||savedRouteId(activeThreadId))url.searchParams.set("thread",activeThreadId);
    else if(activeThreadId==="__draft__"&&savedRouteId(projectDraftRouteId))url.searchParams.set("project",projectDraftRouteId);
    if(["work","space","plugins","settings","coding"].includes(view))url.searchParams.set("view",view);
    else if(view==="chat"&&activeThreadId==="__draft__"&&window.prefs?.workspace!=="Chat")url.searchParams.set("view","chat");
    if(["space","plugins","settings"].includes(view)&&section&&/^[A-Za-z][A-Za-z0-9-]{0,36}$/.test(section))url.searchParams.set("section",section);
    history.replaceState(null,"",url);
};
function currentWorkspaceRoute(){
    if(!document.querySelector("#plugins-view")?.hidden)return ["plugins",document.querySelector("[data-plugin-tab].is-active")?.dataset.pluginTab];
    if(!document.querySelector("#space-view")?.hidden)return ["space",window.spaceRouteCategory?.()];
    if(!document.querySelector("#full-settings-view")?.hidden)return ["settings",document.querySelector("[data-settings-cat].is-active")?.dataset.settingsCat];
    if(!document.querySelector("#coding-view")?.hidden)return ["coding"];
    return [activeThreadId==="__draft__"&&typeof workMode!=="undefined"&&workMode==="work"?"work":"chat"];
}
window.syncWorkspaceRoute=()=>window.writeWorkspaceRoute(...currentWorkspaceRoute());
function projectDraftBlocked(){return activeThreadId==="__draft__"&&Boolean(projectDraftRouteId)&&projectDraftState!=="confirmed";}
function savedRouteBlocked(){return projectDraftBlocked()||savedRouteId(activeThreadId)&&savedHistoryState!=="confirmed";}
function workspaceThreadHistoryBlocked(){return savedRouteBlocked()||activeThreadId==="dot"&&dotHistoryState==="loading";}
const routeRead=(path)=>request(path,{signal:AbortSignal.timeout(15000)});
// Full-page navigation is independent of the selected conversation. A view
// chosen while the initial requests load must win over startup preferences.
let workspaceViewEpoch = 0;
// History may settle after the user has already operated another control
// inside the same view. Track intent, not key values or event targets.
let focusIntentEpoch = 0;
const noteFocusIntent = () => { ++focusIntentEpoch; };
for (const event of ["pointerdown", "keydown", "click", "focusin"]) {
    document.addEventListener(event, noteFocusIntent, {capture:true, passive:true});
}
let threadListData = [];
let activeSpeechAudio = null;

const sidebarToggle = document.querySelector("#sidebar-toggle");
const sidebarCloseBtn = document.querySelector("#sidebar-close-btn");
const sidebarBackdrop = document.querySelector("#sidebar-backdrop");
const sidebarSearchBtn = document.querySelector("#sidebar-search-btn");
const sidebarSearchWrap = document.querySelector("#sidebar-search-wrap");
const sidebarSearchInput = document.querySelector("#sidebar-search-input");
const sidebarSpaceBtn = document.querySelector("#sidebar-space-btn");
const sidebarPluginsBtn = document.querySelector("#sidebar-plugins-btn");
const sidebarMoreBtn = document.querySelector("#sidebar-more-btn");
const sidebarMoreMenu = document.querySelector("#sidebar-more-menu");
const recentsToggleBtn = document.querySelector("#recents-toggle-btn");
const recentsOrganizeBtn = document.querySelector("#recents-organize-btn");
const recentsNewBtn = document.querySelector("#recents-new-btn");
const organizeMenu = document.querySelector("#organize-menu");
const filterArchivedBtn = document.querySelector("#filter-archived-btn");
const threadContextMenu = document.querySelector("#thread-context-menu");
const threadListEl = document.querySelector("#thread-list");
const newChatBtn = document.querySelector("#new-chat-btn");
const dotModeBtn = document.querySelector("#dot-mode-btn");
const threadHeaderTitle = document.querySelector("#thread-header-title");
const threadHeaderTitleText = threadHeaderTitle?.querySelector(".thread-header-text");
function setThreadHeaderTitle(text) {
    if (threadHeaderTitleText) threadHeaderTitleText.textContent = text;
}
const scrollBottomBtn = document.querySelector("#scroll-bottom");

let sidebarSort = "newest";
let sidebarFilter = "all";
let showArchivedThreads = false;
let contextTargetConv = null;
let contextTargetRow = null;

function activeSendingTurn() {
    if (handleCallText) {
        return null;
    }
    for (const turn of pendingTextTurns.values()) {
        if (turn.state === "queued" || turn.state === "sending") {
            return turn;
        }
    }
    return null;
}

// A failed/stopped card is local retry history, not active work. Keep it
// visible when the user changes models. In-flight and queued sends, recordings
// and calls still prevent a provider mutation.
function providerWorkBusy() {
    return Boolean(readingFiles || activeCall || capture || pendingCallSetup ||
        window.sharedVoiceBusy?.() || window.skydiveMicActive?.() ||
        [...pendingTextTurns.values()].some(turn =>
            turn.state === "queued" || turn.state === "sending"));
}

// Explicit mode is latched independently of availability. Keep only a tab's
// session and expected connection revision, never a credential or message.
const sharedSelectionKey="chattpg.shared-main-selection.v1";
const sharedDisclosureKey="chattpg.shared-recipient-reviewed.v1";
const sharedDisclosure="Text replies use Groq. Live questions may use public sources if research is on. Only this message, no chat history or files. Shared limits apply; no paid fallback.";
let sharedConsentMemory="",sharedReview=null;
const sharedConsentIdentity=()=>window.sharedDemoReady()?JSON.stringify([modeAccount(),modeRevision()]):"";
function sharedDisclosureAccepted(){
    const scope=sharedConsentIdentity();
    if(!scope)return false;
    if(scope===sharedConsentMemory)return true;
    try{return sessionStorage.getItem(sharedDisclosureKey)===scope;}catch{return false;}
}
function acceptSharedDisclosure(){
    const scope=sharedConsentIdentity();
    if(!scope)return false;
    sharedConsentMemory=scope;
    try{sessionStorage.setItem(sharedDisclosureKey,scope);}catch{}
    return true;
}
function requestSharedRecipientReview(){
    if(sharedReview?.open)return;
    if(sharedTextAttemptScope(composerCommand())&&!sharedTextCanSend()){showSharedTextHold(composerCommand(),activeThreadId);return;}
    const snapshot={scope:sharedConsentIdentity(),thread:threadEpoch,view:workspaceViewEpoch,
        generation:assistantGeneration,text:input.value};
    if(!snapshot.scope)return;
    const dlg=prefDialog("Free demo");dlg.id="shared-recipient-review";sharedReview=dlg;
    dlg.append(prefNode("p",sharedDisclosure));
    dlg.append(prefButton("Cancel",()=>dlg.close()),
        prefButton("Send message",event=>{
            if(!event.isTrusted||!dlg.open||workspaceSessionBlocked||snapshot.scope!==sharedConsentIdentity()||
                snapshot.thread!==threadEpoch||snapshot.view!==workspaceViewEpoch||
                snapshot.generation!==assistantGeneration||snapshot.text!==input.value||
                selectedFiles.length||activeReplyQuote||send.disabled){
                dlg.close();showTurnStatus("The selected chat or model changed. Review and send again.",true);return;
            }
            if(sharedTextAttemptScope(composerCommand())&&!sharedTextCanSend()){dlg.close();showSharedTextHold(composerCommand(),activeThreadId);return;}
            if(!acceptSharedDisclosure()){dlg.close();return;}
            dlg.close();form.requestSubmit();
        },"primary"));
    dlg.addEventListener("close",()=>{if(sharedReview===dlg)sharedReview=null;});
    dlg.querySelector("button:not([aria-label])")?.focus();
}
window.addEventListener("threadchange",()=>{if(sharedReview?.open)sharedReview.close();});
let sharedModeScope=null,selectionLoaded=false;
// Ordinary text capacity is advisory app-ledger evidence, not the legacy
// shared identity/audio policy or a guarantee of upstream/provider quota.
let sharedTextCapacity={kind:"unavailable",resetAt:null},sharedTextStatusVersion=0;
let sharedTextRecheck=null,sharedTextHoldAction=null,sharedTextDraftEpoch=0;
const SHARED_TEXT_STATUS_VERSION="shared-text-status-v1";
const SHARED_TEXT_CHECK_TIMEOUT=8000;
const SHARED_TEXT_CHECKING="Checking shared text app availability… Your draft is retained.";

const modeAccount=()=>window.account?.sessionContext||"";
const modeRevision=()=>window.personalProvider?.revision||"";
function storeSharedMode(scope){
    sharedModeScope=scope;
    try{if(scope)sessionStorage.setItem(sharedSelectionKey,JSON.stringify(scope));else sessionStorage.removeItem(sharedSelectionKey);}catch{}
}
function ensureSharedMode(status){
    if(!selectionLoaded && modeAccount()){
        selectionLoaded=true;
        try{const saved=JSON.parse(sessionStorage.getItem(sharedSelectionKey));if(saved?.account===modeAccount()&&typeof saved.revision==="string")sharedModeScope=saved;}catch{}
    }
    if(!sharedModeScope&&!window.personalProvider&&(status?.sharedMain||status?.sharedMainConfigured))storeSharedMode({account:modeAccount(),revision:""});
}
window.sharedDemoSelected=()=>Boolean(sharedModeScope);
window.sharedDemoReady=()=>Boolean(sharedModeScope&&window.sharedMain&&Number.isInteger(window.sharedMain.dailyRemaining)&&sharedModeScope.account===modeAccount()&&sharedModeScope.revision===modeRevision()&&!workspaceSessionBlocked);
window.sharedDemoRetained=()=>window.sharedDemoSelected()&&Boolean(window.personalProvider);
function sharedTextProject(snapshot){
    const unknown={kind:"unknown",resetAt:null};
    if(snapshot===null||snapshot===undefined)return {kind:"unavailable",resetAt:null};
    if(typeof snapshot!=="object"||Array.isArray(snapshot)||snapshot.providerQuotaKnown!==false||
        typeof snapshot.available!=="boolean"||snapshot.maxChars!==500||
        !Number.isSafeInteger(snapshot.dailyRemaining)||snapshot.dailyRemaining<0||snapshot.dailyRemaining>24)return unknown;
    const remaining=snapshot.dailyRemaining,reset=snapshot.resetAt;
    let kind;
    if(snapshot.available&&remaining>0&&reset===null)kind="available";
    else if(!snapshot.available&&Number.isSafeInteger(reset)&&reset>0&&reset<=253402300799)kind=remaining===0?"daily_limit":"cooldown";
    else return unknown;
    return snapshot.appQuotaStatus===kind?{kind,resetAt:reset}:unknown;
}
function sharedTextIdentityCurrent(){
    return Boolean(window.sharedDemoSelected()&&sharedModeScope?.account===modeAccount()&&modeAccount()&&
        sharedModeScope?.revision===modeRevision()&&!workspaceSessionBlocked);
}
function sharedTextDisplay(){
    if(window.sharedDemoSelected()&&!sharedTextIdentityCurrent())return {kind:"connection",resetAt:null};
    if(window.sharedDemoSelected()&&sharedTextCapacity.kind==="available"&&!window.sharedDemoReady())return {kind:"connection",resetAt:null};
    return sharedTextCapacity;
}
function sharedTextWindow(state){
    if(!state.resetAt)return "";
    // A server-ledger timestamp is advisory, not a live countdown or
    // promise of a provider reply after the window.
    try{return " Next app window: "+new Date(state.resetAt*1000).toLocaleString()+".";}catch{return "";}
}
window.sharedTextCapacityLabel=()=>{
    const s=sharedTextDisplay();
    return {available:"App quota available at last check; provider capacity not verified.",
        cooldown:"App quota temporarily limited.",daily_limit:"App daily limit reached.",
        unknown:"App quota could not be verified.",unavailable:"Shared text unavailable for this sign-in.",
        connection:sharedTextCapacity.kind==="available"?"App quota available; refresh the model connection.":"Shared text connection needs refresh."}[s.kind]+sharedTextWindow(s);
};
function sharedTextCanSend(){return sharedTextIdentityCurrent()&&window.sharedDemoReady()&&sharedTextCapacity.kind==="available";}
function sharedTextOrdinaryScope(thread=activeThreadId){
    return thread!=="__temp__"&&thread!=="dot"&&currentClockScope(thread)&&currentWorkspaceRoute()[0]==="chat"&&
        !document.querySelector(".chat")?.hidden&&!handleCallText&&!activeCall&&!capture;
}
function sharedTextAttemptScope(message,thread=activeThreadId,files=selectedFiles,quote=activeReplyQuote){
    return window.sharedDemoSelected()&&sharedTextOrdinaryScope(thread)&&typeof message==="string"&&
        !!message.trim()&&message.trim().length<=500&&!files?.length&&!quote;
}
function sharedTextHoldDraft(){
    return sharedTextAttemptScope(composerCommand())&&!sharedTextCanSend();
}
function canRecheckSharedText(){
    return sharedTextIdentityCurrent()&&sharedTextAttemptScope(composerCommand())&&!document.hidden&&
        workspaceStatusResolved&&workspaceModelPendingEpoch===null&&!providerWorkBusy()&&!window.providerMutationBusy?.()&&
        !composing&&!readingFiles&&!input.disabled&&!input.readOnly;
}
function captureSharedTextScope(){
    return {account:window.account,context:workspaceSessionContext,revision:modeRevision(),scope:sharedModeScope,
        modelEpoch:workspaceModelEpoch,statusVersion:sharedTextStatusVersion,draftEpoch:sharedTextDraftEpoch,
        thread:activeThreadId,epoch:threadEpoch,view:workspaceViewEpoch,generation:assistantGeneration,
        text:input.value,files:[...selectedFiles],quote:activeReplyQuote};
}
function sharedTextScopeCurrent(snapshot){
    return canRecheckSharedText()&&window.account===snapshot.account&&
        workspaceSessionContext===snapshot.context&&modeRevision()===snapshot.revision&&sharedModeScope===snapshot.scope&&
        workspaceModelEpoch===snapshot.modelEpoch&&sharedTextStatusVersion===snapshot.statusVersion&&sharedTextDraftEpoch===snapshot.draftEpoch&&
        activeThreadId===snapshot.thread&&threadEpoch===snapshot.epoch&&workspaceViewEpoch===snapshot.view&&assistantGeneration===snapshot.generation&&
        input.value===snapshot.text&&activeReplyQuote===snapshot.quote&&selectedFiles.length===snapshot.files.length&&snapshot.files.every((f,i)=>f===selectedFiles[i]);
}
function sharedTextHoldCurrent(action){
    return Boolean(action&&sharedTextHoldAction===action&&action.button.parentNode===turnStatus&&sharedTextScopeCurrent(action.snapshot));
}
function retireSharedTextHold(){
    const action=sharedTextHoldAction;sharedTextHoldAction=null;
    if(action?.button.parentNode===turnStatus){
        // Own only the exact status/action created for this held ordinary
        // draft, not a later unrelated calculator, file or model notice.
        if(turnStatus.textContent===action.renderedText)showTurnStatus("");
        else action.button.remove();
    }
}
function retireSharedTextRecheck(){
    retireSharedTextHold();
    const attempt=sharedTextRecheck;if(!attempt)return;
    sharedTextRecheck=null;attempt.controller.abort();clearTimeout(attempt.timer);
    if(turnStatus.textContent===SHARED_TEXT_CHECKING)showTurnStatus("");
}
function showSharedTextHold(heldMessage,heldThread,editNotice=""){
    retireSharedTextHold();
    const label=window.sharedTextCapacityLabel();
    // A prior failed card can be retried while a completely different
    // calculator/file draft is visible. Hold that card, but only offer
    // a composer recheck when the held turn is the actual current draft.
    const sameComposer=heldMessage===composerCommand()&&heldThread===activeThreadId&&canRecheckSharedText();
    if(sharedTextRecheck&&sharedTextScopeCurrent(sharedTextRecheck)&&sameComposer)return;
    showTurnStatus(label+" No model request was sent; your draft is retained."+
        (sameComposer?"":" Recheck from a current ordinary typed draft.")+editNotice,true);
    if(sameComposer){
        const button=document.createElement("button"),action={button,snapshot:captureSharedTextScope(),renderedText:""};
        button.type="button";button.className="turn-model-action";button.textContent="Recheck availability";
        button.addEventListener("click",event=>{if(event.isTrusted)void recheckSharedText(action);});
        turnStatus.append(" ",button);action.renderedText=turnStatus.textContent;sharedTextHoldAction=action;
    }
}
async function recheckSharedText(action){
    if(sharedTextRecheck||!sharedTextHoldCurrent(action)){
        if(sharedTextHoldAction===action)retireSharedTextHold();
        return;
    }
    // The button can only check the exact ordinary draft which previously
    // received the hold, never a newly typed local calculator/file command.
    const controller=new AbortController(),attempt={controller,timer:0,...action.snapshot};
    const same=()=>sharedTextRecheck===attempt&&sharedTextScopeCurrent(attempt);
    retireSharedTextHold();
    sharedTextRecheck=attempt;showTurnStatus(SHARED_TEXT_CHECKING);
    attempt.timer=setTimeout(()=>controller.abort(),SHARED_TEXT_CHECK_TIMEOUT);
    const check=async mode=>{
        const response=await workspaceFetch("/api/status",{method:"GET",cache:"no-store",mode:"same-origin",credentials:"same-origin",redirect:"error",
            headers:{"X-Oxygen-Shared-Text-Status":mode,"X-Oxygen-Provider":attempt.revision},signal:controller.signal});
        if(!response.ok){const error=Error("Shared text availability could not be confirmed.");error.connectionChanged=response.status===409;throw error;}
        if(!same()||controller.signal.aborted)throw Error("Shared text check stopped.");
        const data=await response.json();
        if(!same()||controller.signal.aborted)throw Error("Shared text check stopped.");
        return data;
    };
    try{
        const snapshot=await check("recheck-v1");
        if(snapshot?.version!==SHARED_TEXT_STATUS_VERSION||snapshot.personalRevision!==attempt.revision||
            typeof snapshot.configured!=="boolean"||!Object.hasOwn(snapshot,"sharedMain"))throw Error("Invalid shared text availability response.");
        const projected=sharedTextProject(snapshot.sharedMain);
        const confirmation=await check("confirm-v1");
        if(!same()||controller.signal.aborted)return;
        if(confirmation?.version!==SHARED_TEXT_STATUS_VERSION||confirmation.current!==true||typeof confirmation.eligible!=="boolean")
            throw Error("Invalid shared text confirmation.");
        if(snapshot.sharedMain!==null&&!confirmation.eligible){
            const error=Error("Shared text eligibility changed.");error.connectionChanged=true;throw error;
        }
        // Do not mutate window.sharedMain, selected model/provider, chatReady,
        // consent, pending turns or audio. Only publish this advisory status.
        sharedTextCapacity=projected;++sharedTextStatusVersion;
        sharedTextRecheck=null;clearTimeout(attempt.timer);
        window.syncSharedTextCapacityPill?.();
        modelStatus.textContent="Qwen · "+window.sharedTextCapacityLabel();
        syncSendButton();
        if(sharedTextCanSend())showTurnStatus(window.sharedTextCapacityLabel()+" Send your draft explicitly when ready.");
        else showSharedTextHold(attempt.text.trim(),attempt.thread);
    }catch(error){
        if(same()){
            sharedTextCapacity={kind:error?.connectionChanged?"connection":"unknown",resetAt:null};++sharedTextStatusVersion;
            sharedTextRecheck=null;clearTimeout(attempt.timer);window.syncSharedTextCapacityPill?.();
            modelStatus.textContent="Qwen · "+window.sharedTextCapacityLabel();
            syncSendButton();showSharedTextHold(attempt.text.trim(),attempt.thread);
        }
    }finally{
        if(sharedTextRecheck===attempt)retireSharedTextRecheck();
        clearTimeout(attempt.timer);
    }
}

window.sharedDemoAudioLocked=()=>window.sharedDemoSelected()&&(!window.sharedDemoReady()||Boolean(window.personalProvider||window.personalSpeech?.stt||window.personalSpeech?.tts));
// Only confirmed intentional Connect or model-choice actions clear the latch.
window.confirmPersonalProviderSelection=revision=>{if(revision&&revision===modeRevision())storeSharedMode(null);};
window.confirmProviderDisconnect=()=>{if(sharedModeScope)storeSharedMode({account:modeAccount(),revision:""});};
window.selectSharedDemoMode=enabled=>{
    if(workspaceModelPendingEpoch!==null)throw Error("Wait for the current model change.");
    if((typeof providerWorkBusy==="function"&&providerWorkBusy()) || readingFiles || activeCall || capture || activeSendingTurn())throw Error("Finish the current reply, recording, attachment or call before switching models.");
    if(enabled && !window.sharedMain)throw Error("Shared demo is not available for this login.");
    if(!enabled&&!window.personalProvider)throw Error("Connect a personal provider first.");
    retireSharedTextRecheck();
    ++workspaceModelEpoch;
    storeSharedMode(enabled?{account:modeAccount(),revision:modeRevision()}:null);
    refreshPendingTextRetryLabels();syncSharedDemoNotice();window.syncSearch?.();
};
// Recipient information belongs to the explicit model selection and the first
// shared send, never to a banner that reappears with every keystroke.
const sharedRecipientDesc=document.createElement("span");
sharedRecipientDesc.id="shared-recipient-description";
sharedRecipientDesc.className="sr-only";
sharedRecipientDesc.textContent=sharedDisclosure;
form.append(sharedRecipientDesc);
const clockRecipientDesc=document.createElement("span");
clockRecipientDesc.id="clock-recipient-description";
clockRecipientDesc.className="sr-only";
clockRecipientDesc.textContent="Current time only. No model or Internet lookup.";
form.append(clockRecipientDesc);
const mathRecipientDesc=document.createElement("span");
mathRecipientDesc.id="math-recipient-description";
mathRecipientDesc.className="sr-only";
mathRecipientDesc.textContent="Built-in algebra calculator. No model or external Internet lookup.";
form.append(mathRecipientDesc);
const derivativeRecipientDesc=document.createElement("span");
derivativeRecipientDesc.id="derivative-recipient-description";
derivativeRecipientDesc.className="sr-only";
form.append(derivativeRecipientDesc);
const integralRecipientDesc=document.createElement("span");
integralRecipientDesc.id="integral-recipient-description";
integralRecipientDesc.className="sr-only";
form.append(integralRecipientDesc);
const unitRecipientDesc=document.createElement("span");
unitRecipientDesc.id="unit-recipient-description";
unitRecipientDesc.className="sr-only";
form.append(unitRecipientDesc);
const systemRecipientDesc=document.createElement("span");
systemRecipientDesc.id="system-recipient-description";
systemRecipientDesc.className="sr-only";
form.append(systemRecipientDesc);
const matrixRecipientDesc=document.createElement("span");
matrixRecipientDesc.id="matrix-recipient-description";
matrixRecipientDesc.className="sr-only";
form.append(matrixRecipientDesc);
const statsRecipientDesc=document.createElement("span");
statsRecipientDesc.id="stats-recipient-description";
statsRecipientDesc.className="sr-only";
form.append(statsRecipientDesc);
const probabilityRecipientDesc=document.createElement("span");
probabilityRecipientDesc.id="probability-recipient-description";
probabilityRecipientDesc.className="sr-only";
form.append(probabilityRecipientDesc);
const polynomialPlotRecipientDesc=document.createElement("span");
polynomialPlotRecipientDesc.id="polynomial-plot-recipient-description";
polynomialPlotRecipientDesc.className="sr-only";
form.append(polynomialPlotRecipientDesc);
const unitCompoundNotice="Use one supported calculation at a time in an ordinary typed chat. Compound requests are not supported. Nothing uploaded or sent to a model; your draft is retained.";
const tableRecipientDesc=document.createElement("span");
tableRecipientDesc.id="table-recipient-description";
tableRecipientDesc.className="sr-only";
tableRecipientDesc.textContent="Open private table analysis. The selected CSV or TSV stays on this device.";
form.append(tableRecipientDesc);
const compareRecipientDesc=document.createElement("span");
compareRecipientDesc.id="compare-recipient-description";
compareRecipientDesc.className="sr-only";
compareRecipientDesc.textContent="Open private file comparison. Both selected files stay on this device.";
form.append(compareRecipientDesc);
const docxRecipientDesc=document.createElement("span");
docxRecipientDesc.id="docx-recipient-description";
docxRecipientDesc.className="sr-only";
docxRecipientDesc.textContent="Open private Word main-body review. The selected DOCX stays on this device.";
form.append(docxRecipientDesc);
const pptxRecipientDesc=document.createElement("span");
pptxRecipientDesc.id="pptx-recipient-description";
pptxRecipientDesc.className="sr-only";
pptxRecipientDesc.textContent="Open private PowerPoint slide review. The selected PPTX stays on this device.";
form.append(pptxRecipientDesc);
// Show only for a claimed local image command, not ordinary chat/provider
// turns. Keep independent from the transient send/error status.
const imageRecipientDesc=document.createElement("p");
imageRecipientDesc.id="image-recipient-description";
imageRecipientDesc.className="turn-status";
imageRecipientDesc.hidden=true;
imageRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(imageRecipientDesc);
const pdfRecipientDesc=document.createElement("p");
pdfRecipientDesc.id="pdf-recipient-description";
pdfRecipientDesc.className="turn-status";
pdfRecipientDesc.hidden=true;
pdfRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(pdfRecipientDesc);
const combineRecipientDesc=document.createElement("p");
combineRecipientDesc.id="table-combine-recipient-description";
combineRecipientDesc.className="turn-status";
combineRecipientDesc.hidden=true;
combineRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(combineRecipientDesc);
const imagePdfRecipientDesc=document.createElement("p");
imagePdfRecipientDesc.id="image-pdf-recipient-description";
imagePdfRecipientDesc.className="turn-status";
imagePdfRecipientDesc.hidden=true;
imagePdfRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(imagePdfRecipientDesc);
const csvXlsxRecipientDesc=document.createElement("p");
csvXlsxRecipientDesc.id="csv-xlsx-recipient-description";
csvXlsxRecipientDesc.className="turn-status";
csvXlsxRecipientDesc.hidden=true;
csvXlsxRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(csvXlsxRecipientDesc);
const speechFileRecipientDesc=document.createElement("p");
speechFileRecipientDesc.id="speech-file-recipient-description";
speechFileRecipientDesc.className="turn-status";
speechFileRecipientDesc.hidden=true;
speechFileRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(speechFileRecipientDesc);
const textDocxRecipientDesc=document.createElement("p");
textDocxRecipientDesc.id="text-docx-recipient-description";
textDocxRecipientDesc.className="turn-status";
textDocxRecipientDesc.hidden=true;
textDocxRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(textDocxRecipientDesc);
const lineChartRecipientDesc=document.createElement("p");
lineChartRecipientDesc.id="line-chart-recipient-description";
lineChartRecipientDesc.className="turn-status";
lineChartRecipientDesc.hidden=true;
lineChartRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(lineChartRecipientDesc);
const tableDedupRecipientDesc=document.createElement("p");
tableDedupRecipientDesc.id="table-dedup-recipient-description";
tableDedupRecipientDesc.className="turn-status";
tableDedupRecipientDesc.hidden=true;
tableDedupRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(tableDedupRecipientDesc);
const tableTransformRecipientDesc=document.createElement("p");
tableTransformRecipientDesc.id="table-transform-recipient-description";
tableTransformRecipientDesc.className="turn-status";
tableTransformRecipientDesc.hidden=true;
tableTransformRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(tableTransformRecipientDesc);
const outlinePptxRecipientDesc=document.createElement("p");
outlinePptxRecipientDesc.id="outline-pptx-recipient-description";
outlinePptxRecipientDesc.className="turn-status";
outlinePptxRecipientDesc.hidden=true;
outlinePptxRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(outlinePptxRecipientDesc);
const documentSearchRecipientDesc=document.createElement("p");
documentSearchRecipientDesc.id="document-search-recipient-description";
documentSearchRecipientDesc.className="turn-status";
documentSearchRecipientDesc.hidden=true;
documentSearchRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(documentSearchRecipientDesc);
const zipRecipientDesc=document.createElement("p");
zipRecipientDesc.id="zip-recipient-description";
zipRecipientDesc.className="turn-status";
zipRecipientDesc.hidden=true;
zipRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(zipRecipientDesc);
const docxParagraphRecipientDesc=document.createElement("p");
docxParagraphRecipientDesc.id="docx-paragraph-edit-recipient-description";
docxParagraphRecipientDesc.className="turn-status";
docxParagraphRecipientDesc.hidden=true;
docxParagraphRecipientDesc.setAttribute("aria-live","polite");
turnStatus.before(docxParagraphRecipientDesc);
const privateFileRecipientDesc=document.createElement("p");
privateFileRecipientDesc.id="private-file-refusal-description";
privateFileRecipientDesc.className="turn-status";
privateFileRecipientDesc.hidden=true;
privateFileRecipientDesc.setAttribute("aria-live","polite");
privateFileRecipientDesc.textContent="This local file action is not supported. Nothing uploaded or sent to a model.";
turnStatus.before(privateFileRecipientDesc);
const delegatedTaskRecipientDesc=document.createElement("span");
delegatedTaskRecipientDesc.id="delegated-task-recipient-description";
delegatedTaskRecipientDesc.className="sr-only";
delegatedTaskRecipientDesc.textContent="Review a separate private algebra task. No model or file upload.";
form.append(delegatedTaskRecipientDesc);
function syncSharedDemoNotice(){
    // Also retire changed file/quote/scope snapshots whose selection can
    // change without a textarea input event.
    if(sharedTextHoldAction&&!sharedTextHoldCurrent(sharedTextHoldAction))retireSharedTextHold();
    if(sharedTextRecheck&&!sharedTextScopeCurrent(sharedTextRecheck))retireSharedTextRecheck();
    const delegated=Boolean(window.delegatedTaskMatches?.(composerCommand())&&!activeSendingTurn());
    const clock=Boolean(currentClockDraft()&&!activeSendingTurn());
    const math=Boolean(localMathDraft()&&!activeSendingTurn());
    const derivative=!activeSendingTurn()&&localDerivativeDraft();
    const integral=!activeSendingTurn()&&localIntegralDraft();
    const unit=!activeSendingTurn()&&localUnitDraft();
    const system=!activeSendingTurn()&&localSystemDraft();
    const matrix=!activeSendingTurn()&&localMatrixDraft();
    const stats=!activeSendingTurn()&&localStatsDraft();
    const probability=!activeSendingTurn()&&localProbabilityDraft();
    const polynomialPlot=!activeSendingTurn()&&localPolynomialPlotDraft();
    const unitMixed=unit==="refuse"&&!selectedFiles.length&&!activeReplyQuote&&unitCompound(composerCommand());
    unitRecipientDesc.textContent=unitMixed?unitCompoundNotice:unit==="refuse"?"Use one supported unit conversion without files or quotes. Nothing uploaded.":"Built-in exact unit converter. No model or external Internet lookup.";
    systemRecipientDesc.textContent=system==="unavailable"?"Simultaneous equations calculator unavailable. Reload before using it. Nothing uploaded.":system==="refuse"?"Use two bounded linear equations in an ordinary typed chat without files or quotes. Nothing uploaded.":"Built-in simultaneous equations calculator. No model or external Internet lookup.";
    matrixRecipientDesc.textContent=matrix==="unavailable"?"Matrix calculator unavailable. Reload before using it. Nothing uploaded.":matrix==="refuse"?"Use one bounded literal square matrix in an ordinary typed chat without files or quotes. Nothing uploaded.":"Built-in exact matrix calculator. No model or external Internet lookup.";
    statsRecipientDesc.textContent=stats==="unavailable"?"Descriptive statistics calculator unavailable. Reload before using it. Nothing uploaded.":stats==="refuse"?"Use one bounded literal number list in an ordinary typed chat without files or quotes. Nothing uploaded.":"Built-in exact descriptive statistics. No model or external Internet lookup.";
    probabilityRecipientDesc.textContent=probability==="unavailable"?"Combinatorial probability calculator unavailable. Reload before using it. Nothing uploaded.":probability==="refuse"?"Use one bounded typed count or binomial probability in an ordinary typed chat without files or quotes. Nothing uploaded.":"Built-in exact combinatorics and binomial probability. No model or external Internet lookup.";
    polynomialPlotRecipientDesc.textContent=polynomialPlot==="unavailable"?"Private polynomial plot unavailable. Reload before using it. Nothing uploaded.":polynomialPlot==="refuse"?"Use one bounded literal polynomial and explicit interval in ordinary typed chat without files or quotes. Nothing uploaded.":"Review a sampled polynomial plot with exact points on this device. No model or upload.";
    integralRecipientDesc.textContent=integral==="refuse"?"Use one bounded typed polynomial in the ordinary chat. Nothing uploaded.":"Built-in polynomial integral calculator. No model or external Internet lookup.";
    derivativeRecipientDesc.textContent=derivative==="refuse"?"Use one bounded typed polynomial in the ordinary chat. Nothing uploaded.":"Built-in polynomial derivative calculator. No model or external Internet lookup.";
    const table=Boolean(localTableDraft()&&!activeSendingTurn());
    const compare=Boolean(localCompareDraft()&&!activeSendingTurn());
    const docx=Boolean(localDocxDraft()&&!activeSendingTurn());
    const pptx=Boolean(localPptxDraft()&&!activeSendingTurn());
    const imagePdf=!activeSendingTurn()&&localImagePdfDraft();
    const image=!imagePdf&&!activeSendingTurn()&&localImageDraft();
    const pdf=!activeSendingTurn()&&localPdfDraft();
    const combine=!activeSendingTurn()&&localCombineDraft();
    const csvXlsx=!activeSendingTurn()&&localCsvXlsxDraft();
    const speechFile=!activeSendingTurn()&&localSpeechFileDraft();
    const textDocx=!activeSendingTurn()&&localTextDocxDraft();
    const lineChart=!activeSendingTurn()&&localLineChartDraft();
    const tableDedup=!activeSendingTurn()&&localTableDedupDraft();
    const tableTransform=!tableDedup&&!activeSendingTurn()&&localTableTransformDraft();
    const outlinePptx=!activeSendingTurn()&&localOutlinePptxDraft();
    const documentSearch=!activeSendingTurn()&&localDocumentSearchDraft();
    const zip=!activeSendingTurn()&&!delegated&&!derivative&&!integral&&!system&&!matrix&&!stats&&!probability&&!polynomialPlot&&!speechFile&&!textDocx&&!outlinePptx&&!documentSearch&&
        !imagePdf&&!image&&!pdf&&!csvXlsx&&!lineChart&&!tableDedup&&!tableTransform&&!combine&&!table&&!compare&&!docx&&!pptx&&localZipDraft();
    const docxParagraphEdit=!activeSendingTurn()&&!delegated&&!clock&&!math&&!derivative&&!integral&&!system&&!matrix&&!stats&&!probability&&!polynomialPlot&&!speechFile&&!textDocx&&!outlinePptx&&!documentSearch&&
        !imagePdf&&!image&&!pdf&&!csvXlsx&&!lineChart&&!tableDedup&&!tableTransform&&!combine&&!table&&!compare&&!docx&&!pptx&&!zip&&localDocxParagraphEditDraft();
    const docxParagraphHint=docxParagraphEdit==="cell-edit"?"Review a private Word cell value copy on this device. No model or upload.":docxParagraphEdit==="cell-missing"?"Choose one local DOCX to fill or clear a table cell. No model needed.":docxParagraphEdit==="cell-refuse"?"Use one exact Word Set cell or Clear cell command and one local DOCX. Nothing uploaded.":docxParagraphEdit==="direct-edit"?"Review private direct Word formatting on this device. No model or upload.":docxParagraphEdit==="direct-missing"?"Choose one local DOCX for direct paragraph formatting. No model needed.":docxParagraphEdit==="direct-refuse"?"Use one exact Word bold/italic on/off command and one local DOCX. Nothing uploaded.":docxParagraphEdit==="literal-edit"?"Review a private Word literal text copy on this device. No model or upload.":docxParagraphEdit==="literal-missing"?"Choose one local DOCX for literal text replacement. No model needed.":docxParagraphEdit==="literal-refuse"?"Use one exact Word literal text replacement and one local DOCX. Nothing uploaded.":docxParagraphEdit==="edit"?"Review a private Word paragraph copy on this device. No model or upload.":docxParagraphEdit==="missing"?"Choose one local plain DOCX. No model needed.":docxParagraphEdit==="refuse"?"Use one supported exact DOCX paragraph command and one local DOCX. Nothing uploaded.":"";
    const docxParagraphHintChanged=docxParagraphRecipientDesc.textContent!==docxParagraphHint||docxParagraphRecipientDesc.hidden===Boolean(docxParagraphHint);
    if(docxParagraphHintChanged){docxParagraphRecipientDesc.textContent=docxParagraphHint;docxParagraphRecipientDesc.hidden=!docxParagraphHint;}

    // Phase A: only the last, refusal-only fallback, never override any
    // existing private or exact recipient (including an existing refusal).
    const privateFileDecision=window.fileEditCopyAllowed?.()&&!workspaceSessionBlocked&&workspaceStatusResolved&&
        !input.disabled&&!input.readOnly&&!assistantPaused&&!readingFiles&&!composing&&!capture&&!handleCallText&&!activeCall&&
        (chatReady||activeThreadId!=="__temp__"&&currentClockScope()&&currentWorkspaceRoute()[0]==="chat")&&
        !window.docxDeviceIntent?.(composerCommand())&&!window.pptxDeviceIntent?.(composerCommand())&&!window.textCompareIntent?.(composerCommand())&&
        !window.delegatedTaskPending?.()&&!activeSendingTurn()&&
        !delegated&&!clock&&!math&&!derivative&&!integral&&!unit&&!system&&!matrix&&!stats&&!probability&&!polynomialPlot&&!table&&!compare&&!docx&&!pptx&&!image&&!pdf&&!combine&&!imagePdf&&
        !csvXlsx&&!speechFile&&!textDocx&&!lineChart&&!tableDedup&&!tableTransform&&!outlinePptx&&!documentSearch&&!zip&&!docxParagraphEdit&&
        privateFileFallback(composerCommand(),selectedFiles);
    const privateFileHold=Boolean(privateFileDecision);
    const privateFileHint=privateFileDecision==="group-unavailable"?"Group summary unavailable. Reload before preparing this local table. Nothing uploaded or sent to a model.":privateFileDecision==="unavailable"?"File safety check unavailable. Reload before sending selected files. Nothing uploaded or sent to a model.":"This local file action is not supported. Nothing uploaded or sent to a model.";
    const privateFileHintChanged=privateFileRecipientDesc.hidden===privateFileHold||privateFileRecipientDesc.textContent!==privateFileHint;
    if(privateFileHintChanged){privateFileRecipientDesc.hidden=!privateFileHold;privateFileRecipientDesc.textContent=privateFileHint;}


    const imageHint=image==="edit"?"On-device image edit. No model or upload.":image==="missing"?"Choose one PNG, JPEG or WebP image. No model needed.":image==="refuse"?"This edit needs a supported on-device image operation. Nothing uploaded.":"";
    const imageHintChanged=imageRecipientDesc.textContent!==imageHint||imageRecipientDesc.hidden===Boolean(imageHint);
    if(imageHintChanged){imageRecipientDesc.textContent=imageHint;imageRecipientDesc.hidden=!imageHint;}
    const pdfHint=pdf==="image-jpegs"?"Review original embedded JPEGs on this device. No model or upload.":pdf==="image-jpegs-missing"?"Choose one local supported image PDF to export JPEGs. No model needed.":pdf==="image-jpegs-refuse"?"Use one exact embedded JPEG Export command. Nothing uploaded.":pdf==="image-pages"?"Review selected supported image PDF pages on this device. No model or upload.":pdf==="image-pages-missing"?"Choose one local supported image PDF. No model needed.":pdf==="image-pages-refuse"?"Use one exact supported image PDF page Extract or Reorder command. Nothing uploaded.":pdf==="read"?"On-device PDF text extraction. No model or upload.":pdf==="missing"?"Choose one PDF. No model needed.":pdf==="refuse"?"Choose one supported PDF for private extraction. Nothing uploaded.":"";
    const pdfHintChanged=pdfRecipientDesc.textContent!==pdfHint||pdfRecipientDesc.hidden===Boolean(pdfHint);
    if(pdfHintChanged){pdfRecipientDesc.textContent=pdfHint;pdfRecipientDesc.hidden=!pdfHint;}
    const combineHint=combine==="join"?"On-device unique-key table join. No model or upload.":combine==="join-missing"?"Choose two local CSV or two TSV files for a unique-key join. No model needed.":combine==="join-refuse"?"Use one exact left or inner join with a quoted key and two same-format tables. Nothing uploaded.":combine==="combine"?"On-device table combination. No model or upload.":combine==="missing"?"Choose two CSV or two TSV files. No model needed.":combine==="refuse"?"Choose two distinct same-format tables. Nothing uploaded.":"";
    const combineHintChanged=combineRecipientDesc.textContent!==combineHint||combineRecipientDesc.hidden===Boolean(combineHint);
    if(combineHintChanged){combineRecipientDesc.textContent=combineHint;combineRecipientDesc.hidden=!combineHint;}
    const imagePdfHint=imagePdf==="create"?"Create PDF on this device. No model or upload.":imagePdf==="missing"?"Choose local PNG, JPEG or WebP images. No model needed.":imagePdf==="refuse"?"Choose supported local images for private PDF creation. Nothing uploaded.":"";
    const imagePdfHintChanged=imagePdfRecipientDesc.textContent!==imagePdfHint||imagePdfRecipientDesc.hidden===Boolean(imagePdfHint);
    if(imagePdfHintChanged){imagePdfRecipientDesc.textContent=imagePdfHint;imagePdfRecipientDesc.hidden=!imagePdfHint;}
    const csvXlsxHint=csvXlsx==="sheet-cell"?"Review a private Excel cell copy on this device. No model or upload.":csvXlsx==="sheet-cell-missing"?"Choose one local XLSX to edit an existing inline text cell. No model needed.":csvXlsx==="sheet-cell-refuse"?"Use one exact Excel Set cell or Clear cell command and one local XLSX. Nothing uploaded.":csvXlsx==="sheet-csv"?"Review a selected Excel worksheet CSV on this device. No model or upload.":csvXlsx==="sheet-csv-missing"?"Choose one local XLSX for worksheet CSV export. No model needed.":csvXlsx==="sheet-csv-refuse"?"Choose one genuine supported local XLSX. Nothing uploaded.":csvXlsx==="convert"?"Create text-only XLSX on this device. No model or upload.":csvXlsx==="missing"?"Choose one local CSV or TSV. No model needed.":csvXlsx==="refuse"?"Choose one supported local table for private XLSX conversion. Nothing uploaded.":"";
    const csvXlsxHintChanged=csvXlsxRecipientDesc.textContent!==csvXlsxHint||csvXlsxRecipientDesc.hidden===Boolean(csvXlsxHint);
    if(csvXlsxHintChanged){csvXlsxRecipientDesc.textContent=csvXlsxHint;csvXlsxRecipientDesc.hidden=!csvXlsxHint;}
    const speechFileHint=speechFile==="transcribe"?"Transcribe WAV on this device. No chat model or audio upload.":speechFile==="missing"?"Choose one local PCM WAV recording. No chat model needed.":speechFile==="setup"?"Choose TinyASR and a language in Voice settings. Nothing uploaded.":speechFile==="refuse"?"Choose one supported local PCM WAV. Nothing uploaded.":"";
    const speechFileHintChanged=speechFileRecipientDesc.textContent!==speechFileHint||speechFileRecipientDesc.hidden===Boolean(speechFileHint);
    if(speechFileHintChanged){speechFileRecipientDesc.textContent=speechFileHint;speechFileRecipientDesc.hidden=!speechFileHint;}
    const textDocxHint=textDocx==="convert"?"Create literal DOCX on this device. No model or upload.":textDocx==="missing"?"Choose one local TXT or Markdown. No model needed.":textDocx==="refuse"?"Choose one supported local text file for private Word conversion. Nothing uploaded.":"";
    const textDocxHintChanged=textDocxRecipientDesc.textContent!==textDocxHint||textDocxRecipientDesc.hidden===Boolean(textDocxHint);
    if(textDocxHintChanged){textDocxRecipientDesc.textContent=textDocxHint;textDocxRecipientDesc.hidden=!textDocxHint;}
    const lineChartHint=lineChart==="chart"?"Create ordered line chart on this device. No model or upload.":lineChart==="missing"?"Choose one local CSV or TSV. No model needed.":lineChart==="refuse"?"Use the exact two-column line-chart command and one supported local table. Nothing uploaded.":"";
    const lineChartHintChanged=lineChartRecipientDesc.textContent!==lineChartHint||lineChartRecipientDesc.hidden===Boolean(lineChartHint);
    if(lineChartHintChanged){lineChartRecipientDesc.textContent=lineChartHint;lineChartRecipientDesc.hidden=!lineChartHint;}
    const tableDedupHint=tableDedup==="dedup"?"Review exact duplicate rows on this device. No model or upload.":tableDedup==="missing"?"Choose one local CSV or TSV. No model needed.":tableDedup==="refuse"?"Use the exact duplicate-row command and one supported local table. Nothing uploaded.":"";
    const tableDedupHintChanged=tableDedupRecipientDesc.textContent!==tableDedupHint||tableDedupRecipientDesc.hidden===Boolean(tableDedupHint);
    if(tableDedupHintChanged){tableDedupRecipientDesc.textContent=tableDedupHint;tableDedupRecipientDesc.hidden=!tableDedupHint;}
    const tableTransformHint=tableTransform==="group-summary"?"Review the complete grouped table on this device. No model or upload.":tableTransform==="group-missing"?"Choose one local CSV or TSV for a grouped report. No model needed.":tableTransform==="group-refuse"?"Use one exact private group-summary command. Nothing uploaded.":tableTransform==="transform"?"Transform the local table on this device. No model or upload.":tableTransform==="missing"?"Choose one local CSV or TSV. No model needed.":tableTransform==="refuse"?"Use one exact supported table transformation. Nothing uploaded.":"";
    const tableTransformHintChanged=tableTransformRecipientDesc.textContent!==tableTransformHint||tableTransformRecipientDesc.hidden===Boolean(tableTransformHint);
    if(tableTransformHintChanged){tableTransformRecipientDesc.textContent=tableTransformHint;tableTransformRecipientDesc.hidden=!tableTransformHint;}
    const outlinePptxHint=outlinePptx==="pptx-cell"?"Review a private PowerPoint table cell copy on this device. No model or upload.":outlinePptx==="pptx-cell-missing"?"Choose one local PPTX to fill or clear a simple table cell. No model needed.":outlinePptx==="pptx-cell-refuse"?"Use one exact PowerPoint table Set cell or Clear cell command and one local PPTX. Nothing uploaded.":outlinePptx==="pptx-literal"?"Review a private PowerPoint text copy on this device. No model or upload.":outlinePptx==="pptx-literal-missing"?"Choose one local PPTX for an addressed literal text edit. No model needed.":outlinePptx==="pptx-literal-refuse"?"Use one exact addressed PowerPoint literal Replace command and one local PPTX. Nothing uploaded.":outlinePptx==="convert"?"Create editable outline PPTX on this device. No model or upload.":outlinePptx==="missing"?"Choose one local TXT or Markdown outline. No model needed.":outlinePptx==="refuse"?"Use the exact outline-to-PowerPoint command and one supported local text file. Nothing uploaded.":"";
    const outlinePptxHintChanged=outlinePptxRecipientDesc.textContent!==outlinePptxHint||outlinePptxRecipientDesc.hidden===Boolean(outlinePptxHint);
    if(outlinePptxHintChanged){outlinePptxRecipientDesc.textContent=outlinePptxHint;outlinePptxRecipientDesc.hidden=!outlinePptxHint;}
    const documentSearchHint=documentSearch==="search"?"Find exact text on this device. No model or upload.":documentSearch==="missing"?"Choose one local TXT, Markdown, DOCX or PDF. No model needed.":documentSearch==="refuse"?"Use the exact quoted document-search command and one supported local file. Nothing uploaded.":"";
    const documentSearchHintChanged=documentSearchRecipientDesc.textContent!==documentSearchHint||documentSearchRecipientDesc.hidden===Boolean(documentSearchHint);
    if(documentSearchHintChanged){documentSearchRecipientDesc.textContent=documentSearchHint;documentSearchRecipientDesc.hidden=!documentSearchHint;}
    const zipHint=zip==="pack"?"Create a verified ZIP on this device. No model or upload.":zip==="missing"?"Choose 2–8 local files. No model needed.":zip==="refuse"?"Use one supported private ZIP request and safe local files. Nothing uploaded.":"";
    const zipHintChanged=zipRecipientDesc.textContent!==zipHint||zipRecipientDesc.hidden===Boolean(zipHint);
    if(zipHintChanged){zipRecipientDesc.textContent=zipHint;zipRecipientDesc.hidden=!zipHint;}
    const active=window.sharedDemoSelected()&&!activeSendingTurn()&&!clock&&!math&&!derivative&&!integral&&!unit&&!system&&!matrix&&!stats&&!probability&&!polynomialPlot&&!table&&!compare&&!docx&&!pptx&&!image&&!pdf&&!combine&&!imagePdf&&!csvXlsx&&!delegated&&!speechFile&&!textDocx&&!lineChart&&!tableDedup&&!tableTransform&&!outlinePptx&&!documentSearch&&!zip&&!docxParagraphEdit&&!privateFileHold;
    clockRecipientDesc.hidden=!clock||unitMixed;
    mathRecipientDesc.hidden=!math||unitMixed;
    derivativeRecipientDesc.hidden=!derivative||unitMixed;
    integralRecipientDesc.hidden=!integral||unitMixed;
    unitRecipientDesc.hidden=!unit;
    systemRecipientDesc.hidden=!system||unitMixed;
    matrixRecipientDesc.hidden=!matrix||unitMixed;
    statsRecipientDesc.hidden=!stats||unitMixed;
    probabilityRecipientDesc.hidden=!probability||unitMixed;
    polynomialPlotRecipientDesc.hidden=!polynomialPlot;
    tableRecipientDesc.hidden=!table;
    compareRecipientDesc.hidden=!compare;
    docxRecipientDesc.hidden=!docx;
    pptxRecipientDesc.hidden=!pptx;
    sharedRecipientDesc.hidden=!active;
    if(delegated)send.setAttribute("aria-describedby",delegatedTaskRecipientDesc.id);
    else if(system&&!unitMixed)send.setAttribute("aria-describedby",systemRecipientDesc.id);
    else if(matrix&&!unitMixed)send.setAttribute("aria-describedby",matrixRecipientDesc.id);
    else if(stats&&!unitMixed)send.setAttribute("aria-describedby",statsRecipientDesc.id);
    else if(probability&&!unitMixed)send.setAttribute("aria-describedby",probabilityRecipientDesc.id);
    else if(polynomialPlot)send.setAttribute("aria-describedby",polynomialPlotRecipientDesc.id);
    else if(speechFile)send.setAttribute("aria-describedby",speechFileRecipientDesc.id);
    else if(textDocx)send.setAttribute("aria-describedby",textDocxRecipientDesc.id);
    else if(outlinePptx)send.setAttribute("aria-describedby",outlinePptxRecipientDesc.id);
    else if(documentSearch)send.setAttribute("aria-describedby",documentSearchRecipientDesc.id);
    else if(imagePdf)send.setAttribute("aria-describedby",imagePdfRecipientDesc.id);
    else if(image)send.setAttribute("aria-describedby",imageRecipientDesc.id);
    else if(pdf)send.setAttribute("aria-describedby",pdfRecipientDesc.id);
    else if(csvXlsx)send.setAttribute("aria-describedby",csvXlsxRecipientDesc.id);
    else if(lineChart)send.setAttribute("aria-describedby",lineChartRecipientDesc.id);
    else if(tableDedup)send.setAttribute("aria-describedby",tableDedupRecipientDesc.id);
    else if(tableTransform)send.setAttribute("aria-describedby",tableTransformRecipientDesc.id);
    else if(combine)send.setAttribute("aria-describedby",combineRecipientDesc.id);
    else if(unitMixed)send.setAttribute("aria-describedby",unitRecipientDesc.id);
    else if(derivative)send.setAttribute("aria-describedby",derivativeRecipientDesc.id);
    else if(integral)send.setAttribute("aria-describedby",integralRecipientDesc.id);
    else if(clock)send.setAttribute("aria-describedby",clockRecipientDesc.id);
    else if(math)send.setAttribute("aria-describedby",mathRecipientDesc.id);
    else if(table)send.setAttribute("aria-describedby",tableRecipientDesc.id);
    else if(compare)send.setAttribute("aria-describedby",compareRecipientDesc.id);
    else if(docx)send.setAttribute("aria-describedby",docxRecipientDesc.id);
    else if(pptx)send.setAttribute("aria-describedby",pptxRecipientDesc.id);
    else if(zip)send.setAttribute("aria-describedby",zipRecipientDesc.id);
    else if(docxParagraphEdit)send.setAttribute("aria-describedby",docxParagraphRecipientDesc.id);
    else if(unit)send.setAttribute("aria-describedby",unitRecipientDesc.id);
    else if(privateFileHold)send.setAttribute("aria-describedby",privateFileRecipientDesc.id);
    else if(active)send.setAttribute("aria-describedby",sharedRecipientDesc.id);
    else if([sharedRecipientDesc.id,clockRecipientDesc.id,mathRecipientDesc.id,derivativeRecipientDesc.id,integralRecipientDesc.id,unitRecipientDesc.id,systemRecipientDesc.id,matrixRecipientDesc.id,statsRecipientDesc.id,probabilityRecipientDesc.id,polynomialPlotRecipientDesc.id,tableRecipientDesc.id,compareRecipientDesc.id,docxRecipientDesc.id,pptxRecipientDesc.id,imageRecipientDesc.id,pdfRecipientDesc.id,combineRecipientDesc.id,imagePdfRecipientDesc.id,csvXlsxRecipientDesc.id,delegatedTaskRecipientDesc.id,speechFileRecipientDesc.id,textDocxRecipientDesc.id,lineChartRecipientDesc.id,tableDedupRecipientDesc.id,tableTransformRecipientDesc.id,outlinePptxRecipientDesc.id,documentSearchRecipientDesc.id,zipRecipientDesc.id,docxParagraphRecipientDesc.id,privateFileRecipientDesc.id].includes(send.getAttribute("aria-describedby")))send.removeAttribute("aria-describedby");
    if(imageHintChanged||pdfHintChanged||combineHintChanged||imagePdfHintChanged||csvXlsxHintChanged||speechFileHintChanged||textDocxHintChanged||lineChartHintChanged||tableDedupHintChanged||tableTransformHintChanged||outlinePptxHintChanged||documentSearchHintChanged||zipHintChanged||docxParagraphHintChanged||privateFileHintChanged)resizeComposer();
    return privateFileHold;
}
window.updateSharedDemoStatus=status=>{
    retireSharedTextRecheck();
    ensureSharedMode(status);window.sharedMain=status?.sharedMain||null;
    sharedTextCapacity=sharedTextProject(window.sharedMain);++sharedTextStatusVersion;
    syncSharedDemoNotice();syncGeminiContextControl();window.syncSearch?.();
};
function textProviderRevision() {
    return window.sharedDemoSelected()?"shared:"+(sharedModeScope?.revision||""):(window.personalProvider?.revision || "");
}

// User-controlled, session-memory-only scope. Never infer consent from a
// provider connection, existing chat history, attachment or another tab.
const geminiContextLabel=document.createElement("label");
geminiContextLabel.className="gemini-context-consent";
geminiContextLabel.hidden=true;
const geminiContextCheck=document.createElement("input");
geminiContextCheck.type="checkbox";
geminiContextCheck.setAttribute("aria-label","Share recent chat and selected file excerpts with Gemini");
const geminiContextCopy=document.createElement("span");
geminiContextCopy.textContent="Share recent chat + selected file excerpts with Gemini";
geminiContextLabel.title="Only this chat, exact account and provider connection: bounded recent messages and current selected file text. No other chats, raw files, personal memory or web tools. Eligible free project only; quota not verified.";
geminiContextLabel.append(geminiContextCheck,geminiContextCopy);
// The optional consent belongs with the tools it enables, not above every chat.
const contextSharingActive = document.createElement("button");
contextSharingActive.type="button";contextSharingActive.className="context-sharing-active";
contextSharingActive.hidden=true;
contextSharingActive.addEventListener("click",()=>{
    geminiContextCheck.checked=false;geminiContextCheck.dispatchEvent(new Event("change"));input.focus();
});
document.querySelector("#attachment-area").after(contextSharingActive);
let geminiContextScope="";
function syncGeminiContextControl(){
    const provider=window.personalProvider?.provider;
    const name=({deepseek:"DeepSeek",anthropic:"Claude",groq:"Groq","openai-typed":"OpenAI","gemini-typed":"Gemini","openrouter-free-key":"OpenRouter free"})[provider];
    const eligible=Boolean(!window.sharedDemoSelected() && name && window.personalProvider?.contextFiles===true &&
        (window.account?.hostedOwnerRouterKey || window.account?.localTextBYOK ||
        (provider==="gemini-typed"?window.account?.publicGeminiContext:window.account?.publicTypedContext)));
    if(name){
        geminiContextCheck.setAttribute("aria-label","Share recent chat and selected file excerpts with "+name);
        geminiContextCopy.textContent="Share recent chat + selected file excerpts with "+name;
    }
    const accountScope=window.account?.sessionContext || "";
    const scope=eligible && accountScope&&!projectDraftBlocked()?JSON.stringify([accountScope,textProviderRevision(),activeThreadId,
        activeThreadId==="__draft__"?window.draftProjectId||null:null]):"";
    if(scope!==geminiContextScope){geminiContextCheck.checked=false;geminiContextScope=scope;}
    geminiContextLabel.hidden=!scope || ["dot","__temp__"].includes(activeThreadId);
    contextSharingActive.hidden=geminiContextLabel.hidden || !geminiContextCheck.checked;
    contextSharingActive.textContent="Context sharing with "+(name||"provider")+" on · Turn off";
}
function geminiContextForThread(thread){
    syncGeminiContextControl();
    return !geminiContextLabel.hidden && geminiContextCheck.checked && thread===activeThreadId;
}
window.addEventListener("threadchange",syncGeminiContextControl);
geminiContextCheck.addEventListener("change",()=>{
    syncGeminiContextControl();
    if(!geminiContextCheck.checked && activeSendingTurn()?.geminiContextConsent)stopPendingTurn();
});
function pendingTextRetryLabel(turn) {
    if(turn.localClock)return "Retry current time";
    if(turn.localMath)return "Retry algebra";
    if(turn.localDerivative)return "Retry polynomial derivative";
    if(turn.localIntegral)return "Retry polynomial integral";
    if(turn.localUnit)return "Retry unit conversion";
    if(turn.localSystem)return "Retry simultaneous equations";
    if(turn.localMatrix)return "Retry matrix calculation";
    if(turn.localStats)return "Retry descriptive statistics";
    if(turn.localProbability)return "Retry combinatorial probability";
    return (turn.providerRevision || "") === textProviderRevision()
        ? "Retry" : "Retry with " + (window.sharedDemoSelected()?"Qwen":window.personalProvider?.model || "host model");
}

function refreshPendingTextRetryLabels() {
    syncGeminiContextControl();
    for (const row of messageList.querySelectorAll("[data-pending-turn]")) {
        const turn = pendingTextTurns.get(row.dataset.pendingTurn);
        const retry = row.querySelector("[data-provider-retry]");
        if (turn && retry) retry.textContent = pendingTextRetryLabel(turn);
    }
}

// Client preflight mirror of backend/tool_registry.py. This is a closed
// dispatch table, not an authority, provider/tool discovery, or executable plan.
// Existing endpoint payload and receipt/kind flags remain stable.
const exactToolRegistry=Object.freeze([
    Object.freeze({id:"local.current_clock",endpoint:"/api/current-clock",label:"Current time",kind:"localClock",revision:"local-clock",intent:message=>window.currentClockIntent?.(message)===true}),
    Object.freeze({id:"local.exact_algebra",endpoint:"/api/math-solve",label:"Algebra",kind:"localMath",revision:"local-math",intent:message=>window.localMathIntent?.(message)===true}),
    Object.freeze({id:"local.polynomial_derivative",endpoint:"/api/math-derivative",label:"Polynomial derivative",kind:"localDerivative",revision:"local-derivative",intent:message=>window.localDerivativeIntent?.(message)===true}),
    Object.freeze({id:"local.polynomial_integral",endpoint:"/api/math-integral",label:"Polynomial integral",kind:"localIntegral",revision:"local-integral",intent:message=>window.localIntegralIntent?.(message)===true}),
    Object.freeze({id:"local.unit_conversion",endpoint:"/api/unit-convert",label:"Unit conversion",kind:"localUnit",revision:"local-unit",intent:message=>unitDecision(message)?.intent===true}),
    Object.freeze({id:"local.linear_system",endpoint:"/api/math-system",label:"Simultaneous equations",kind:"localSystem",revision:"local-system",intent:message=>systemDecision(message)?.intent===true}),
    Object.freeze({id:"local.matrix_operations",endpoint:"/api/math-matrix",label:"Matrix determinant and inverse",kind:"localMatrix",revision:"local-matrix",intent:message=>matrixDecision(message)?.intent===true}),
    Object.freeze({id:"local.descriptive_statistics",endpoint:"/api/math-statistics",label:"Descriptive statistics",kind:"localStats",revision:"local-stats",intent:message=>statsDecision(message)?.intent===true}),
    Object.freeze({id:"local.combinatorial_probability",endpoint:"/api/math-probability",label:"Combinations and binomial probability",kind:"localProbability",revision:"local-probability",intent:message=>probabilityDecision(message)?.intent===true}),
]);
function selectExactTool(message){
    return exactToolRegistry.find(tool=>tool.intent(message));
}
function turnExactTool(turn){
    return exactToolRegistry.find(tool=>turn[tool.kind]);
}
function currentClockScope(thread=activeThreadId) {
    if(workspaceSessionBlocked||!workspaceStatusResolved||workspaceModelPendingEpoch!==null||
       workspaceThreadHistoryBlocked()||assistantPaused||thread!==activeThreadId||window.delegatedTaskPending?.()||
       thread==="dot"||window.studyForThisTurn?.()||window.planForThisTurn?.())return false;
    if(thread==="__temp__")return true;
    if(thread==="__draft__")return !window.draftProjectId&&(!window.draftProject||window.draftProject==="General");
    const meta=threadListData.find(c=>c.id===thread)||(routeConversationMeta?.id===thread?routeConversationMeta:null);
    return Boolean(meta&&!meta.locked&&!meta.archived&&(!meta.space||meta.space==="General")&&(!meta.mode||meta.mode==="chat")&&!meta.study);
}
// Normalize only the candidate command, exactly as existing form submission.
// Leave the editable draft, interior text, classifier bounds and history intact.
function composerCommand(message=input.value){
    return typeof message==="string"?message.trim():message;
}
function exactToolDraft(message=input.value){
    if(!currentClockScope()||selectedFiles.length||activeReplyQuote||readingFiles||composing||handleCallText||capture||activeCall)return undefined;
    return selectExactTool(composerCommand(message));
}
function currentClockDraft(message=input.value){return exactToolDraft(message)?.kind==="localClock";}
function localMathDraft(message=input.value){return exactToolDraft(message)?.kind==="localMath";}
function derivativeScope(thread=activeThreadId){
    return currentClockScope(thread)&&currentWorkspaceRoute()[0]==="chat"&&!document.querySelector(".chat")?.hidden;
}
function localDerivativeDraft(message=input.value){
    const command=composerCommand(message);
    if(!window.localDerivativeIntent?.(command))return null;
    return window.localDerivativeBounded?.(command)&&derivativeScope()&&!selectedFiles.length&&!activeReplyQuote&&!readingFiles&&!composing&&!handleCallText&&!capture&&!activeCall?"derive":"refuse";
}
function localIntegralDraft(message=input.value){
    const command=composerCommand(message);
    if(!window.localIntegralIntent?.(command))return null;
    return window.localIntegralBounded?.(command)&&derivativeScope()&&!selectedFiles.length&&!activeReplyQuote&&!readingFiles&&!composing&&!handleCallText&&!capture&&!activeCall?"integrate":"refuse";
}
// A missing/malformed unit preflight cannot throw through composer sync or
// silently permit a selected file to reach the ordinary upload path. False
// is a valid ordinary decision; null is a distinct unavailable decision.
function unitDecision(message){
    try{
        const intent=window.localUnitIntent,bounded=window.localUnitBounded;
        if(typeof intent!=="function"||typeof bounded!=="function")return null;
        const candidate=intent(message),valid=bounded(message);
        if(typeof candidate!=="boolean"||typeof valid!=="boolean"||valid&&!candidate)return null;
        return {intent:candidate,bounded:valid};
    }catch{return null;}
}
function systemDecision(message){
    const unavailable=()=>({intent:typeof message==="string"&&/^(?:solve (?:the|this) system(?: of (?:linear )?equations)? *:|solve (?:(?:these )?simultaneous(?: linear)? equations|(?:two-variable|two variable) linear equations) *:|சமன்பாட்டுத் தொகுப்பைத் தீர்க்கவும்:)/i.test(message.trim()),bounded:false,unavailable:true});
    try{
        const intent=window.localSystemIntent,bounded=window.localSystemBounded;
        if(typeof intent!=="function"||typeof bounded!=="function")return unavailable();
        const candidate=intent(message),valid=bounded(message);
        if(typeof candidate!=="boolean"||typeof valid!=="boolean"||valid&&!candidate)return unavailable();
        return {intent:candidate,bounded:valid,unavailable:false};
    }catch{return unavailable();}
}
function localSystemDraft(message=input.value){
    const decision=systemDecision(composerCommand(message));
    if(!decision.intent)return null;
    if(decision.unavailable)return "unavailable";
    return decision.bounded&&derivativeScope()&&!selectedFiles.length&&!activeReplyQuote&&!readingFiles&&!composing&&!handleCallText&&!capture&&!activeCall?"solve":"refuse";
}
function showSystemRefusal(decision){
    showTurnStatus(decision.unavailable?"Simultaneous equations calculator unavailable. Reload before using it. No file or chat sent; your draft is retained.":"Use two bounded typed linear equations in ordinary chat, without files or quotes. Nothing uploaded or sent to a model; your draft is retained.",true);
}
function matrixDecision(message){
    const unavailable=()=>({intent:typeof message==="string"&&/^(?:find (?:the )?(?:determinant|inverse) of (?:\[|(?:(?:the|this|that) )?(?:(?:attached|selected) )?matrix(?: *[:\[]|$))|அணிக்கோவையைக் கணக்கிடு:|தலைகீழ் அணியைக் கணக்கிடு:)/i.test(message.trim()),bounded:false,unavailable:true});
    try{
        const intent=window.localMatrixIntent,bounded=window.localMatrixBounded;
        if(typeof intent!=="function"||typeof bounded!=="function")return unavailable();
        const candidate=intent(message),valid=bounded(message);
        if(typeof candidate!=="boolean"||typeof valid!=="boolean"||valid&&!candidate)return unavailable();
        return {intent:candidate,bounded:valid,unavailable:false};
    }catch{return unavailable();}
}
function localMatrixDraft(message=input.value){
    const decision=matrixDecision(composerCommand(message));
    if(!decision.intent)return null;
    if(decision.unavailable)return "unavailable";
    return decision.bounded&&derivativeScope()&&!selectedFiles.length&&!activeReplyQuote&&!readingFiles&&!composing&&!handleCallText&&!capture&&!activeCall?"solve":"refuse";
}
function showMatrixRefusal(decision){
    showTurnStatus(decision.unavailable?"Matrix calculator unavailable. Reload before using it. No file or chat sent; your draft is retained.":"Use one bounded literal 2×2 or 3×3 square matrix in ordinary chat, without files or quotes. Nothing uploaded or sent to a model; your draft is retained.",true);
}
function statsDecision(message){
    const unavailable=()=>{
        const prefix=typeof message==="string"?[...message.trimStart()].slice(0,181).join("").trim().replace(/\s+/gu," "):"";
        // Refusal-only mirror for the finite documented list/explicit local
        // reference when the optional controller is unavailable. Ordinary
        // software-method or unrelated data questions still do not match.
        const intent=/^(?:calculate (?:the )?descriptive statistics for(?:$| +(?!$)(?:\[|(?:(?:this|the|these|my) )?(?:(?:attached|selected) )?(?:data(?:set)?|numbers|values|list|file|table|csv|tsv|xlsx)(?:$|[.!?]$| *[:\[]| +(?:from|in) +(?:this|the|my) +(?:file|document|sheet|attachment|csv|tsv|xlsx)\b)))|விளக்கப் புள்ளியியலைக் கணக்கிடு:)/i.test(prefix);
        return {intent,bounded:false,unavailable:true};
    };
    try{
        const intent=window.localStatsIntent,bounded=window.localStatsBounded;
        if(typeof intent!=="function"||typeof bounded!=="function")return unavailable();
        const candidate=intent(message),valid=bounded(message);
        if(typeof candidate!=="boolean"||typeof valid!=="boolean"||valid&&!candidate)return unavailable();
        return {intent:candidate,bounded:valid,unavailable:false};
    }catch{return unavailable();}
}
function localStatsDraft(message=input.value){
    const decision=statsDecision(composerCommand(message));
    if(!decision.intent)return null;
    if(decision.unavailable)return "unavailable";
    return decision.bounded&&derivativeScope()&&!selectedFiles.length&&!activeReplyQuote&&!readingFiles&&!composing&&!handleCallText&&!capture&&!activeCall?"solve":"refuse";
}
function showStatsRefusal(decision){
    showTurnStatus(decision.unavailable?"Descriptive statistics calculator unavailable. Reload before using it. No file or chat sent; your draft is retained.":"Use one bounded literal list of numbers in ordinary chat, without files or quotes. Nothing uploaded or sent to a model; your draft is retained.",true);
}
function probabilityDecision(message){
    const unavailable=()=>{
        const prefix=typeof message==="string"?[...message.trimStart()].slice(0,181).join("").trim().replace(/\s+/gu," "):"";
        const m=/^calculate (?:the )?(?:combinations|permutations|binomial probability)(?=$|[ :])/i.exec(prefix);
        const rest=m?prefix.slice(m[0].length).trim():null;
        const ref=rest===null?null:/^(?:for|from|with) +(?:(?:this|the|my) +(?:(?:attached|selected|local) +)?|(?:attached|selected|local) +)(?:file|data|table|spreadsheet|csv|tsv|xlsx|numbers)(?=$|[ ,.!?])/i.exec(rest);
        const typed=rest!==null&&(!rest||rest.startsWith(":")||/^(?:(?:for|with) +)?(?=n *[=])/i.test(rest)||
          Boolean(ref&&!/^(?:using|in|with) +(?:python|numpy|sympy|excel|r|matlab|code)\b/i.test(rest.slice(ref[0].length).trim())));
        const intent=typed||/^(?:சேர்வுகளைக் கணக்கிடு:|வரிசைமாற்றங்களைக் கணக்கிடு:|இருறுப்புப் பரவல் நிகழ்தகவைக் கணக்கிடு:)/u.test(prefix);
        return {intent,bounded:false,unavailable:true};
    };
    try{
        const intent=window.localProbabilityIntent,bounded=window.localProbabilityBounded;
        if(typeof intent!=="function"||typeof bounded!=="function")return unavailable();
        const candidate=intent(message),valid=bounded(message);
        if(typeof candidate!=="boolean"||typeof valid!=="boolean"||valid&&!candidate)return unavailable();
        return {intent:candidate,bounded:valid,unavailable:false};
    }catch{return unavailable();}
}
function localProbabilityDraft(message=input.value){
    const decision=probabilityDecision(composerCommand(message));
    if(!decision.intent)return null;
    if(decision.unavailable)return "unavailable";
    return decision.bounded&&derivativeScope()&&!selectedFiles.length&&!activeReplyQuote&&!readingFiles&&!composing&&!handleCallText&&!capture&&!activeCall?"solve":"refuse";
}
function showProbabilityRefusal(decision){
    showTurnStatus(decision.unavailable?"Combinatorial probability calculator unavailable. Reload before using it. No file or chat sent; your draft is retained.":"Use one bounded typed count or binomial probability in ordinary chat, without files or quotes. Nothing uploaded or sent to a model; your draft is retained.",true);
}
function unitCompound(message,decision=unitDecision(message)){
    if(!decision?.intent||decision.bounded)return false;
    const prior=selectExactTool(message);
    return Boolean(prior&&prior.kind!=="localUnit");
}
function localUnitDraft(message=input.value){
    const decision=unitDecision(composerCommand(message));
    if(!decision?.intent)return null;
    return decision.bounded&&derivativeScope()&&!selectedFiles.length&&!activeReplyQuote&&!readingFiles&&!composing&&!handleCallText&&!capture&&!activeCall?"convert":"refuse";
}
function localPolynomialPlotDraft(message=input.value){
    const raw=composerCommand(message);
    const unavailable=()=>{
        const prefix=typeof raw==="string"?[...raw.trimStart()].slice(0,181).join("").trim().replace(/\s+/gu," "):"";
        return [""," "].some(r=>{const t=prefix.replace(/\p{C}/gu,r).trim();return /^plot +y(?: *=|$)/i.test(t)||t.startsWith("வரைபடம் வரையவும்:");})?"unavailable":null;
    };
    try{
        if(typeof window.polynomialPlotDraftRoute!=="function"||typeof window.routePolynomialPlot!=="function")return unavailable();
        const decision=window.polynomialPlotDraftRoute(raw,selectedFiles);
        return ["plot","refuse","unavailable"].includes(decision)?decision:unavailable();
    }catch{return unavailable();}
}
function localImagePdfDraft(message=input.value){return window.imagePdfDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function localSpeechFileDraft(message=input.value){return window.speechFileDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function localDocumentSearchDraft(message=input.value){return window.documentSearchDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function localOutlinePptxDraft(message=input.value){return window.pptxCellDraftRoute?.(composerCommand(message),selectedFiles)||window.pptxLiteralDraftRoute?.(composerCommand(message),selectedFiles)||window.outlinePptxDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function localLineChartDraft(message=input.value){return window.lineChartDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function localTableDedupDraft(message=input.value){return window.tableDedupDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function groupControllerAvailable(){
    return typeof window.tableGroupDraftRoute==="function"&&typeof window.routeDeviceTableGroup==="function";
}
function localTableTransformDraft(message=input.value){return (groupControllerAvailable()&&window.tableGroupDraftRoute(composerCommand(message),selectedFiles))||window.tableTransformDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function localZipDraft(message=input.value){return window.zipDeviceDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function localDocxParagraphEditDraft(message=input.value){return window.docxParagraphEditDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function localTextDocxDraft(message=input.value){return window.textDocxDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function localCsvXlsxDraft(message=input.value){return window.xlsxCellDraftRoute?.(composerCommand(message),selectedFiles)||window.xlsxCsvDraftRoute?.(composerCommand(message),selectedFiles)||window.csvXlsxDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function localCombineDraft(message=input.value){return window.tableJoinDraftRoute?.(composerCommand(message),selectedFiles)||window.tableCombineDraftRoute?.(composerCommand(message),selectedFiles)||null;}
function localTableDraft(message=input.value){
    return currentClockScope()&&activeThreadId!=="__temp__"&&window.tableDeviceAllowed?.()&&selectedFiles.length===1&&window.tableDeviceMatches?.(composerCommand(message),selectedFiles[0].name)&&!activeReplyQuote&&!readingFiles&&!composing&&!handleCallText&&!capture&&!activeCall;
}
function localCompareDraft(message=input.value){
    return window.textCompareAllowed?.()&&window.textCompareMatches?.(composerCommand(message),selectedFiles);
}
function localDocxDraft(message=input.value){
    return window.docxDeviceAllowed?.()&&window.docxDeviceIntent?.(composerCommand(message))&&selectedFiles.length===1&&window.docxDeviceLocal?.(selectedFiles[0]);
}
function localPptxDraft(message=input.value){
    return window.pptxDeviceAllowed?.()&&window.pptxDeviceIntent?.(composerCommand(message))&&selectedFiles.length===1&&window.pptxDeviceLocal?.(selectedFiles[0]);
}
function localPdfDraft(message=input.value){
    return window.imagePdfJpegsDraftRoute?.(composerCommand(message),selectedFiles)||window.imagePdfPagesDraftRoute?.(composerCommand(message),selectedFiles)||window.pdfDeviceDraftRoute?.(composerCommand(message),selectedFiles)||null;
}
function localImageDraft(message=input.value){
    // Use the same outer-whitespace normalization as the form submit path.
    // The image grammar still rejects internal line breaks/extra text.
    return window.imageDeviceDraftRoute?.(composerCommand(message),selectedFiles)||null;
}
// The reusable classifier sees only a bounded command and filename strings,
// never a File object, its contents, a permission or a callable tool.
function notePrivateReviewedDraft(value,expectedSpace=null){
    clearPrivateReviewedDraft();
    // A saved-file Add already authoritatively checked the source and
    // captured Space scope. Only its single synchronous, expected return
    // to chat may establish the marker after that view change. No later
    // navigation is permitted to transplant it to another scope.
    if(expectedSpace&&(
        window.account!==expectedSpace.owner||workspaceSessionContext!==expectedSpace.context||
        activeThreadId!==expectedSpace.thread||threadEpoch!==expectedSpace.epoch||
        assistantGeneration!==expectedSpace.generation||workspaceViewEpoch!==expectedSpace.view+1||
        currentWorkspaceRoute()[0]!=="chat"||document.querySelector(".chat")?.hidden!==false||
        document.querySelector("#space-view")?.hidden!==true))return;
    // Only called immediately after the existing, verified explicit Add
    // buttons set this exact edited draft. No selected attachment survives.
    // A matching text header or a later copy/paste is never a marker.
    if(typeof value!=="string"||input.value!==value||selectedFiles.length||workspaceSessionBlocked||
       !window.fileEditCopyAllowed?.()||activeReplyQuote||activeCall||handleCallText||capture||window.delegatedTaskPending?.())return;
    privateReviewedDraft={text:value,owner:window.account,context:workspaceSessionContext,thread:activeThreadId,
        epoch:threadEpoch,generation:assistantGeneration,view:workspaceViewEpoch,route:currentWorkspaceRoute()[0],initial:true};
}
function privateReviewedTextOnly(raw,files){
    const m=privateReviewedDraft;
    if(!m)return false;
    const same=Array.isArray(files)&&files.length===0&&selectedFiles.length===0&&!activeReplyQuote&&
        !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&input.value===m.text&&composerCommand(m.text)===raw&&
        window.account===m.owner&&workspaceSessionContext===m.context&&activeThreadId===m.thread&&
        threadEpoch===m.epoch&&assistantGeneration===m.generation&&workspaceViewEpoch===m.view&&currentWorkspaceRoute()[0]===m.route;
    if(!same)clearPrivateReviewedDraft();
    return same;
}
function privateFileFallback(raw,files){
    // Preserve the previous typed-only reviewed Add path (model readiness
    // and ordinary recipient/consent still decide Send). Never exempt a file.
    if(privateReviewedTextOnly(raw,files))return null;
    const selected=Array.isArray(files)&&files.length>0;
    // Failure of this required safety module cannot silently send selected
    // file bytes. Keep unrelated no-source chat available; earlier exact
    // private operations still retain their own independent checks.
    const unavailable=()=>selected?"unavailable":null;
    try{
        // The unit lane also has a refusal-only selected-file boundary.
        // If its classifier is unavailable, decline only the later ordinary
        // selected-file route; earlier independently verified tools remain.
        if(selected&&unitDecision(raw)===null)return unavailable();
        const classify=window.privateFileMustHold;
        if(typeof classify!=="function")return unavailable();
        const names=selected?files.slice(0,8).map(f=>f?.name):[],hold=classify(raw,names);
        if(typeof hold!=="boolean")return unavailable();
        if(hold&&selected&&!groupControllerAvailable()&&window.privateFileGroupSummaryRequest?.(raw,names)===true)return "group-unavailable";
        return hold?"hold":null;
    }catch{return unavailable();}
}
function syncSendButton() {
    const privateFileHold=syncSharedDemoNotice();
    window.syncVoiceButton?.();
    window.syncStudyMode?.();
    window.syncPlanMode?.();
    const generating = Boolean(activeSendingTurn());
    const inDictation = typeof capture !== "undefined" && capture !== null;
    if (generating && !inDictation) {
        send.type = "button";
        send.classList.add("is-stop");
        send.setAttribute("aria-label", "Stop");
        send.title = "Stop";
        sendIcon.setAttribute("href", "#icon-stop");
        send.disabled = false;
    } else {
        send.type = "submit";
        send.classList.remove("is-stop");
        send.setAttribute("aria-label", "Send message");
        send.title = "Send message";
        sendIcon.setAttribute("href", "#icon-send");
        send.disabled = (!chatReady&&!currentClockDraft()&&!localMathDraft()&&!localDerivativeDraft()&&!localIntegralDraft()&&!localUnitDraft()&&!localSystemDraft()&&!localMatrixDraft()&&!localStatsDraft()&&!localProbabilityDraft()&&!localPolynomialPlotDraft()&&!localTableDraft()&&!localCompareDraft()&&!localDocxDraft()&&!localPptxDraft()&&!localImageDraft()&&!localPdfDraft()&&!localCombineDraft()&&!localImagePdfDraft()&&!localCsvXlsxDraft()&&!localSpeechFileDraft()&&!localTextDocxDraft()&&!localLineChartDraft()&&!localTableDedupDraft()&&!localTableTransformDraft()&&!localOutlinePptxDraft()&&!localDocumentSearchDraft()&&!localZipDraft()&&!localDocxParagraphEditDraft()&&!privateFileHold&&!sharedTextHoldDraft()&&!(window.delegatedTaskMatches?.(composerCommand())&&window.delegatedTaskAllowed?.())) || Boolean(window.delegatedTaskPending?.()) || workspaceThreadHistoryBlocked() || assistantPaused || readingFiles || inDictation || Boolean(window.providerMutationBusy?.());
    }
}

const composerWrapEl = document.querySelector(".composer-wrap");
const chatRootEl = document.querySelector(".chat");
function syncChatRegionLabel() {
    // The profile can refresh while the user is in a normal/temporary chat.
    // Changing the assistant name must not mislabel those unrelated regions.
    chatRootEl?.setAttribute("aria-label", activeThreadId === "dot" ? `${assistantName} chat`
        : activeThreadId === "__temp__" ? "Temporary chat" : "ChatTPG chat");
}

const replyPreviewEl = document.querySelector("#reply-preview");
const replyPreviewText = document.querySelector("#reply-preview-text");
const replyPreviewClose = document.querySelector("#reply-preview-close");
let activeReplyQuote = "";
let lastComposerPad = 104;

function resizeComposer() {
    syncSharedDemoNotice();
    if (!input) {
        return;
    }
    input.closest(".composer-stack").classList.toggle("expanded", input.value.includes("\n") || input.value.length > 45);
    input.style.height = "auto";
    const styles = getComputedStyle(input);
    const lineHeight = parseFloat(styles.lineHeight) || 23;
    const pad = (parseFloat(styles.paddingTop) || 0) + (parseFloat(styles.paddingBottom) || 0);
    const tenLineHeight = Math.ceil(lineHeight * 10 + pad);
    const viewportHeight = window.visualViewport?.height || window.innerHeight || 720;
    const headerHeight = document.querySelector(".chat-header")?.getBoundingClientRect().height || 64;
    const attachmentsHeight = attachmentArea.hidden ? 0 : attachmentArea.getBoundingClientRect().height + 8;
    const replyHeight = (!replyPreviewEl || replyPreviewEl.hidden) ? 0 : replyPreviewEl.getBoundingClientRect().height + 8;
    const statusHeight = (turnStatus.textContent ? 28 : 0) + (imageRecipientDesc.hidden ? 0 : imageRecipientDesc.getBoundingClientRect().height + 8) + (combineRecipientDesc.hidden ? 0 : combineRecipientDesc.getBoundingClientRect().height + 8) + (imagePdfRecipientDesc.hidden ? 0 : imagePdfRecipientDesc.getBoundingClientRect().height + 8) + (csvXlsxRecipientDesc.hidden ? 0 : csvXlsxRecipientDesc.getBoundingClientRect().height + 8) + (speechFileRecipientDesc.hidden ? 0 : speechFileRecipientDesc.getBoundingClientRect().height + 8) + (textDocxRecipientDesc.hidden ? 0 : textDocxRecipientDesc.getBoundingClientRect().height + 8) + (lineChartRecipientDesc.hidden ? 0 : lineChartRecipientDesc.getBoundingClientRect().height + 8) + (tableDedupRecipientDesc.hidden ? 0 : tableDedupRecipientDesc.getBoundingClientRect().height + 8) + (tableTransformRecipientDesc.hidden ? 0 : tableTransformRecipientDesc.getBoundingClientRect().height + 8) + (outlinePptxRecipientDesc.hidden ? 0 : outlinePptxRecipientDesc.getBoundingClientRect().height + 8) + (documentSearchRecipientDesc.hidden ? 0 : documentSearchRecipientDesc.getBoundingClientRect().height + 8) + (zipRecipientDesc.hidden ? 0 : zipRecipientDesc.getBoundingClientRect().height + 8) + (docxParagraphRecipientDesc.hidden ? 0 : docxParagraphRecipientDesc.getBoundingClientRect().height + 8) + (privateFileRecipientDesc.hidden ? 0 : privateFileRecipientDesc.getBoundingClientRect().height + 8);
    const availableMax = Math.max(Math.ceil(lineHeight * 3 + pad), viewportHeight - headerHeight - attachmentsHeight - replyHeight - statusHeight - 130);
    const maxHeight = Math.min(tenLineHeight, availableMax);
    input.style.maxHeight = `${maxHeight}px`;
    const target = Math.min(input.scrollHeight, maxHeight);
    const compact = matchMedia("(min-width:42.01rem)").matches &&
        document.body.classList.contains("phone-home") && document.body.classList.contains("is-empty-home") &&
        !input.closest(".composer-stack").classList.contains("expanded");
    input.style.height = `${Math.max(compact ? 26 : 34, target)}px`;
    input.style.overflowY = input.scrollHeight > maxHeight + 1 ? "auto" : "hidden";

    if (composerWrapEl && chatRootEl && conversation) {
        const nextPad = Math.ceil(composerWrapEl.getBoundingClientRect().height + 16);
        const delta = nextPad - lastComposerPad;
        chatRootEl.style.setProperty("--composer-pad", `${nextPad}px`);
        if (delta !== 0) {
            conversation.scrollTop = Math.max(0, conversation.scrollTop + delta);
        }
        lastComposerPad = nextPad;
        syncScrollBottom();
    }
}

function syncThinking() {
    const thinking = pendingReply && !assistantPaused && !workspaceSessionBlocked &&
        pendingReply.generation === assistantGeneration && pendingReply.shouldSend() && pendingReply.visible();
    const heading = document.querySelector(".assistant-heading");
    const foregroundTOD = activeThreadId === "dot" && !assistantPaused && !workspaceSessionBlocked &&
        !document.hidden && !document.querySelector(".chat").hidden;
    const call = typeof activeCall !== "undefined" ? activeCall : null;
    const callActivity = call?.mode === "dot" && call.work && !call.suspended &&
        call.owner === window.account?.storageKey && call.context === window.account?.sessionContext &&
        call.generation === assistantGeneration && call.threadId === activeThreadId ?
        ({Searching:"searching", "Search requested":"requested", Thinking:"working",
          Transcribing:"working", "Looking…":"working", Speaking:"responding"}[call.phase] || "") : "";
    // Text replies carry more precise streamed event state. Voice requests
    // use their real call phase; neither state is inferred from timers.
    const activity = foregroundTOD ? (thinking ? pendingReply.activity || "working" : callActivity) : "";
    const searching = activity === "searching" || activity === "requested";
    const label = {searching:"Searching…",requested:"Search requested…",working:"Work in progress…",responding:"Responding…"}[activity] || "";
    if (heading) heading.dataset.todActivity = activity;
    for (const indicator of document.querySelectorAll(".assistant-thinking")) {
        const center=heading?.contains(indicator);
        indicator.hidden = center ? !activity : !(activity || thinking);
        const text=label || "Thinking…";
        if (indicator.lastChild?.nodeType === Node.TEXT_NODE && indicator.lastChild.textContent !== text) indicator.lastChild.textContent=text;
        indicator.querySelector("use")?.setAttribute("href", searching ? "#icon-search" : "#icon-bulb");
        if(center)indicator.setAttribute("role","status");
    }
    for (const node of document.querySelectorAll("[data-profile-status]")) {
        const text=label || node.dataset.idleStatus || "No recent activity";
        if (node.textContent !== text) node.textContent=text;
    }
}
function noteReplyActivity(event) {
    if (!pendingReply || !pendingReply.shouldSend() || pendingReply.generation !== assistantGeneration) return;
    if (event.searchActivity === "lookup") pendingReply.activity = "searching";
    else if (event.searchActivity === "requested" || event.searching === true) pendingReply.activity = "requested";
    else if (typeof event.fragment === "string" && event.fragment) pendingReply.activity = "responding";
    else if (event.searching === false) pendingReply.activity = "working";
    else return;
    syncThinking();
}

function requireWorkspaceSignIn(signIn) {
    if (workspaceSessionBlocked) return;
    workspaceSessionBlocked = true;
    retireDraftRead();
    clearSendRecoveries();
    // Retire this document rather than changing its account identity. Delayed
    // work must not update the new account if another tab signs in meanwhile.
    document.documentElement.classList.add("workspace-session-required");
    workspaceSessionAbort.abort();
    assistantGeneration++;
    threadEpoch++;
    chatReady = false;
    for (const turn of pendingTextTurns.values()) turn.controller?.abort();
    // Stop media without saving an ended-call record under a different session.
    const cleanup = [() => cancelMic(), () => endCall(false, false),
        () => stopReading(), () => window.closeSkydive?.(), () => window.closeSharedVoice?.(), () => window.closeOwnerSharedText?.(false),
        () => window.dispatchEvent(new Event("threadchange"))];
    for (const stop of cleanup) { try { stop(); } catch {} }
    for (const modal of document.querySelectorAll("dialog[open]")) modal.close();
    const panel = document.createElement("main");
    panel.id = "workspace-session-recovery";
    panel.setAttribute("aria-labelledby", "workspace-session-title");
    const title = document.createElement("h1");
    title.id = "workspace-session-title";
    title.textContent = "Sign in to ChatTPG again";
    const explanation = document.createElement("p");
    explanation.textContent = "Your workspace session expired or changed. This page is locked. Sign in again to continue, or reload if you already signed in in another tab. Unsaved work may be lost.";
    const login = document.createElement("a");
    login.href = signIn === "/auth/firebase/login" ? signIn : "/";
    login.textContent = "Sign in again";
    const reload = document.createElement("a");
    reload.href = "/";
    reload.textContent = "Reload workspace";
    for (const link of [login, reload]) link.addEventListener("click", event => {
        event.preventDefault();
        location.replace(link.href);
    });
    panel.append(title, explanation, login, reload);
    document.body.append(panel);
    document.title = "Sign in to ChatTPG again";
    login.focus();
}

// A no-referrer document policy can serialize Origin as null for non-GET
// same-origin Fetch (WHATWG Fetch §3.2). Keep the exact server origin gate;
// send only the origin root as referrer, never a thread or credential URL.
async function workspaceFetch(path, options={}) {
    if (workspaceSessionBlocked) throw new Error("Sign in again to continue.");
    const method=String(options.method || "GET").toUpperCase();
    if(method==="POST"&&window.sharedDemoSelected?.()&&path==="/api/chat"){
        let marker=false;try{marker=JSON.parse(options.body).sharedDemoCurrentTurn===true;}catch{}
        if(!marker||!window.sharedDemoReady())throw Error("Qwen shared demo is unavailable or not explicitly selected for this send. No automatic fallback.");
    }
    if(method==="POST"&&window.sharedDemoSelected?.()&&["/api/tts","/api/transcribe","/api/transcribe/preview","/api/skydive"].includes(path))throw Error("Choose your connected model for its voice or visual tools. Shared demo text does not use your key.");
    if(new URL(path,location.href).origin!==location.origin) throw Error("Workspace requests must stay on the ChatTPG origin.");
    const opts={...options};
    if (workspaceSessionContext) {
        opts.headers = new Headers(options.headers);
        opts.headers.set("X-Oxygen-Workspace-Context",workspaceSessionContext);
    }
    const speechSlot = path === "/api/tts" ? "tts" : (path === "/api/transcribe" || path === "/api/transcribe/preview") ? "stt" : null;
    if (method==="POST" && speechSlot && window.personalSpeech?.[speechSlot]?.revision) {
        opts.headers=new Headers(opts.headers);
        const marker="X-Oxygen-Audio-"+speechSlot.toUpperCase();
        if (!opts.headers.has(marker)) opts.headers.set(marker,window.personalSpeech[speechSlot].revision);
    }
    // A shared abort cancels any old response stream when one request proves
    // that the session has ended. Preserve caller cancellation too.
    if (!opts.signal) opts.signal = workspaceSessionAbort.signal;
    else if (typeof AbortSignal.any === "function") opts.signal = AbortSignal.any([opts.signal, workspaceSessionAbort.signal]);
    if (method!=="GET" && method!=="HEAD") Object.assign(opts,{mode:"same-origin",credentials:"same-origin",redirect:"error",
        referrerPolicy:"same-origin",referrer:location.origin+"/"});
    const response = await fetch(path,opts);
    if (path === "/auth/logout" && method === "POST" && response.ok) {
        clearSendRecoveries();
        // Retire media before navigation and notify other same-origin tabs;
        // send no credentials, account IDs or call contents over storage.
        try { window.closeSharedVoice?.(false,false); window.closeOwnerSharedText?.(false); endCall(false,false); } catch {}
        signalWorkspaceSessionChange("logout");
    }
    if (response.status === 401 && response.headers.has("X-Oxygen-Sign-In")) {
        requireWorkspaceSignIn(response.headers.get("X-Oxygen-Sign-In"));
    }
    if (workspaceSessionBlocked) throw new Error("Sign in again to continue.");
    return response;
}

// Catch a stale document even when the user has left it on an idle screen.
// Do not treat ordinary offline/unavailable/provider responses as logout.
function signalWorkspaceSessionChange(reason = "check") {
    try { localStorage.setItem("chattpg-workspace-changed", reason + ":" + crypto.randomUUID()); } catch {}
}
if (workspaceSessionContext) {
    let checkingWorkspaceSession = false, repeatSessionCheck = false;
    const checkWorkspaceSession = async (force = false) => {
        if (workspaceSessionBlocked || (force !== true && document.hidden && !window.todBackgroundAudioActive?.())) return;
        if (checkingWorkspaceSession) {
            if (force === true) repeatSessionCheck = true;
            return;
        }
        checkingWorkspaceSession = true;
        try { await workspaceFetch("/api/session", {cache:"no-store"}); }
        catch {} finally {
            checkingWorkspaceSession = false;
            if (repeatSessionCheck) { repeatSessionCheck = false; void checkWorkspaceSession(true); }
        }
    };
    window.addEventListener("storage", e => {
        if (e.key !== "chattpg-workspace-changed") return;
        // On a completed logout, stop local media immediately, even if a
        // previous session probe is in flight. Only the server may lock auth.
        if (e.newValue?.startsWith("logout:") && typeof endCall === "function") endCall(false,false);
        void checkWorkspaceSession(true);
    });
    signalWorkspaceSessionChange(); // A new signed-in document may have replaced this tab's account.
    window.addEventListener("pageshow", checkWorkspaceSession);
    window.addEventListener("focus", checkWorkspaceSession);
    document.addEventListener("visibilitychange", checkWorkspaceSession);
    setInterval(checkWorkspaceSession, 30_000);
}
async function request(path, options) {
    const response = await workspaceFetch(path, options);
    const data = await response.json();
    if (!response.ok) {
        const error = new Error(data.error || "The local server could not complete this request.");
        error.status = response.status;
        // The shared free search service may supply a bounded retry hint.
        // Preserve it for the explicit browser search UI, never auto-retry.
        if (response.status === 429 && Number.isInteger(data.retryAfter) && data.retryAfter > 0 && data.retryAfter <= 86400)
            error.retryAfter = data.retryAfter;
        throw error;
    }
    return data;
}

function queueReply(send, shouldSend = () => true, visible = () => true) {
    const generation = assistantGeneration;
    const turn = chatTail.then(async () => {
        if (!shouldSend() || assistantPaused || generation !== assistantGeneration) {
            return;
        }
        pendingReply = {generation, shouldSend, visible, activity:"working"};
        syncThinking();
        try {
            return await send(generation);
        } finally {
            pendingReply = null;
            syncThinking();
        }
    });
    chatTail = turn.catch(() => {});
    return turn;
}

function submitTextTurn(turn,onSharedHold=null,replacing=null,replacementRaw=null) {
    if(activeCall?.localToolPilot || pendingCallSetup?.localId){showTurnStatus("End the private calculator call before sending typed chat or files. Your draft is unchanged.",true);return false;}
    const exactCandidate=!turn.attachments?.length&&!turn.files?.length&&!turn.reuseAttachmentsFrom&&!turn.editMessageId&&!turn.planOnly&&!window.studyForThisTurn?.()&&!handleCallText&&!activeCall&&!capture;
    const selected=exactCandidate&&selectExactTool(turn.message);
    if(window.localDerivativeIntent?.(turn.message)&&(!exactCandidate||!window.localDerivativeBounded?.(turn.message)||!derivativeScope(turn.threadId??activeThreadId)||selectedFiles.length||activeReplyQuote||window.planForThisTurn?.())){
        showTurnStatus("Use one bounded typed polynomial in an ordinary chat, without files or quotes. Nothing sent to a model.",true);return false;
    }
    if(window.localIntegralIntent?.(turn.message)&&(!exactCandidate||!window.localIntegralBounded?.(turn.message)||!derivativeScope(turn.threadId??activeThreadId)||selectedFiles.length||activeReplyQuote||window.planForThisTurn?.())){
        showTurnStatus("Use one bounded typed polynomial in an ordinary chat, without files or quotes. Nothing sent to a model.",true);return false;
    }
    const system=systemDecision(turn.message);
    if(system.intent&&(!exactCandidate||!system.bounded||!derivativeScope(turn.threadId??activeThreadId)||selectedFiles.length||activeReplyQuote||window.planForThisTurn?.())){
        showSystemRefusal(system);return false;
    }
    const matrix=matrixDecision(turn.message);
    if(matrix.intent&&(!exactCandidate||!matrix.bounded||!derivativeScope(turn.threadId??activeThreadId)||selectedFiles.length||activeReplyQuote||window.planForThisTurn?.())){
        showMatrixRefusal(matrix);return false;
    }
    const stats=statsDecision(turn.message);
    if(stats.intent&&(!exactCandidate||!stats.bounded||!derivativeScope(turn.threadId??activeThreadId)||selectedFiles.length||activeReplyQuote||window.planForThisTurn?.())){
        showStatsRefusal(stats);return false;
    }
    const probability=probabilityDecision(turn.message);
    if(probability.intent&&(!exactCandidate||!probability.bounded||!derivativeScope(turn.threadId??activeThreadId)||selectedFiles.length||activeReplyQuote||window.planForThisTurn?.())){
        showProbabilityRefusal(probability);return false;
    }
    if(localPolynomialPlotDraft(turn.message)){
        showTurnStatus("Prepare the private polynomial plot from the current ordinary composer. No file or chat sent; your draft is retained.",true);return false;
    }
    const unit=unitDecision(turn.message);
    if(unitCompound(turn.message,unit)&&!turn.files?.length&&!turn.attachments?.length&&!selectedFiles.length&&!activeReplyQuote){
        showTurnStatus(unitCompoundNotice,true);return false;
    }
    if(unit?.intent&&(!exactCandidate||!unit.bounded||!derivativeScope(turn.threadId??activeThreadId)||selectedFiles.length||activeReplyQuote||window.planForThisTurn?.())){
        showTurnStatus("Use one supported unit conversion in an ordinary typed chat, without files or quotes. Nothing sent to a model.",true);return false;
    }
    const bound=turnExactTool(turn);
    if(bound||selected){
        const tool=bound||selected;
        if(!selected||tool!==selected||[turn.localClock,turn.localMath,turn.localDerivative,turn.localIntegral,turn.localUnit,turn.localSystem,turn.localMatrix,turn.localStats,turn.localProbability].filter(Boolean).length>1||!currentClockScope(turn.threadId??activeThreadId)){
            showTurnStatus(tool.label+" is available in an ordinary typed chat. No provider was used.",true);return false;
        }
        turn.localClock=tool.kind==="localClock";turn.localMath=tool.kind==="localMath";turn.localDerivative=tool.kind==="localDerivative";turn.localIntegral=tool.kind==="localIntegral";turn.localUnit=tool.kind==="localUnit";turn.localSystem=tool.kind==="localSystem";turn.localMatrix=tool.kind==="localMatrix";turn.localStats=tool.kind==="localStats";turn.localProbability=tool.kind==="localProbability";
    }
    const localExact=turn.localClock||turn.localMath||turn.localDerivative||turn.localIntegral||turn.localUnit||turn.localSystem||turn.localMatrix||turn.localStats||turn.localProbability;
    if(unresolvedHeldDraftPromotion(turn,replacing)){showUnresolvedHeldDraft();return false;}
    if(!localExact&&!turn.reuseAttachmentsFrom&&!turn.editMessageId&&!turn.planOnly&&!turn.studyMode&&
        sharedTextAttemptScope(turn.message,turn.threadId??activeThreadId,
            [...(turn.files||[]),...(turn.attachments||[])],null)&&!sharedTextCanSend()){
        // The failed card's own source/scope decides the quota hold, not
        // unrelated unsent composer files or quote. No action is attached
        // to that unrelated draft and no old turn is silently dispatched.
        const editNotice=typeof onSharedHold==="function"?onSharedHold():"";
        showSharedTextHold(turn.message,turn.threadId??activeThreadId,editNotice);return false;
    }
    // Retry/edit controls also enter here; a disabled composer alone does not
    // protect a direct retry after an uncertain or unfinished model change.
    if(workspaceSessionBlocked||!workspaceStatusResolved||workspaceModelPendingEpoch!==null||(!chatReady&&!handleCallText&&!localExact)){
        showTurnStatus("Confirm the current model connection before sending.",true);return false;
    }
    if(!localExact&&window.sharedDemoSelected()&&!sharedDisclosureAccepted()){showTurnStatus("Review the free demo recipient before sending.",true);return false;}
    if(workspaceThreadHistoryBlocked()){showTurnStatus("Load this conversation before sending. Retry the conversation.",true);return false;}
    if(window.providerMutationBusy?.()){showTurnStatus("Wait for the model connection to finish changing.",true);return false;}
    if (assistantPaused) {
        showTurnStatus("Resume the assistant before sending.", true);
        return false;
    }
    if (!handleCallText && activeSendingTurn()) {
        showTurnStatus("Wait for the reply or press Stop first.");
        return false;
    }
    if (window.studyChanging?.()) {showTurnStatus("Wait for the Study setting to finish saving.");return false;}
    turn.studyMode = window.studyForThisTurn?.();
    turn.threadId ??= activeThreadId;
    turn.sharedDemo=!localExact&&window.sharedDemoSelected();
    if(turn.sharedDemo){
        if(!window.sharedDemoReady()){showTurnStatus("Qwen shared demo is unavailable. Recheck the model or explicitly choose your connected provider.",true);return false;}
        if(turn.threadId==="dot"){showSharedTodChoice();return false;}
        if(turn.message.trim().length>500 || !turn.message.trim() || turn.attachments?.length || turn.reuseAttachmentsFrom || turn.editMessageId || turn.studyMode || turn.planOnly || ["dot","__temp__"].includes(turn.threadId) || window.draftProject && window.draftProject!=="General"){
            showTurnStatus("Qwen free demo supports short typed messages in an ordinary chat only (500 characters).",true);return false;
        }
        turn.work=false;
    }
    turn.geminiContextConsent=!localExact&&geminiContextForThread(turn.threadId);
    if(!localExact&&!turn.sharedDemo && window.personalProvider?.contextFiles===true && turn.attachments?.length && !turn.geminiContextConsent){
        showTurnStatus("Select Share recent chat + selected file excerpts before sending files.",true);return false;
    }
    turn.project ??= window.draftProject;
    if (turn.projectId === undefined) turn.projectId = window.draftProjectId || null;
    if(localExact)turn.work=false;
    turn.work ??= !turn.studyMode && !turn.planOnly && !["dot", "__temp__"].includes(turn.threadId) &&
        (workMode === "work" || Boolean(turn.project || turn.attachments?.length) ||
         /^(deep research|search online|create |generate |build |make |write a )/i.test(turn.message));
    if(!quarantineHeldEditForDraftRetry(turn)){
        showTurnStatus("Could not secure the unsent edit before retrying. The original card and edit are retained; review them before retrying.",true);
        return false;
    }
    if(!secureExplicitHeldDraftReplacement(turn,replacing,replacementRaw)){
        showTurnStatus("Could not secure the edited replacement. The original card and edit are retained; review them before resubmitting.",true);
        return false;
    }
    if (turn.work) window.recordWork(turn, "Queued");
    const previous = turn.state;
    // Bind each explicitly submitted attempt to the provider selected now,
    // including a retry after a model switch. Never silently reroute a queued
    // attempt if the selected connection changes before dispatch.
    turn.providerRevision = turnExactTool(turn)?.revision || textProviderRevision();
    retireSharedTextRecheck();
    if(turn.sharedDemo)++sharedTextStatusVersion;
    turn.state = "queued";
    turn.error = "";
    turn.streamingText = "";
    pendingTextTurns.set(turn.id, turn);
    if (handleCallText) {
        if (!handleCallText(turn)) {
            if (previous) {
                turn.state = previous;
            } else {
                pendingTextTurns.delete(turn.id);
            }
            return false;
        }
        if (turn.state === "queued") {
            showHistory(visibleMessages);
        }
    } else {
        void sendChatMessage(turn);
    }
    showTurnStatus("");
    syncSendButton();
    return true;
}

function stopPendingTurn() {
    const turn = activeSendingTurn();
    if (!turn) {
        return;
    }
    turn.controller?.abort();
    if (turn.work) window.recordWork(turn, "Cancelled");
    turn.controller = null;
    turn.state = "stopped";
    turn.error = "Stopped.";
    turn.streamingText = "";
    syncThinking();
    showHistory(visibleMessages);
    syncSendButton();
}

function formatTextError(error) {
    if (error.name === "TimeoutError") {
        return "Timed out. Retry or edit.";
    }
    // Preserve the server’s actual provider or quota error in hosted and local mode.
    return error.message || "Send failed. Retry or edit.";
}

async function sendChatMessage(turn) {
    const controller = new AbortController();
    const generation = assistantGeneration;
    const draftOrigin=turn.threadId==="__draft__"?{account:window.account,context:workspaceSessionContext,
        epoch:threadEpoch,thread:activeThreadId,project:window.draftProjectId||null}:null;
    const current = () => pendingTextTurns.get(turn.id) === turn && turn.controller === controller &&
        turn.state === "sending" && generation === assistantGeneration;
    turn.controller = controller;
    turn.state = "sending";
    turn.error = "";
    turn.streamingText = "";
    const startedAt = performance.now();
    showHistory(visibleMessages);
    syncSendButton();
    try {
        const data = await queueReply(async () => {
            const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(turn.sharedDemo ? 60_000 : TEXT_REPLY_TIMEOUT)]);
            const exactTool=turnExactTool(turn);
            if(exactTool){
                const label=exactTool.label;
                if(!currentClockScope(turn.threadId)||(exactTool.kind==="localDerivative"||exactTool.kind==="localIntegral"||exactTool.kind==="localUnit"||exactTool.kind==="localSystem"||exactTool.kind==="localMatrix"||exactTool.kind==="localStats"||exactTool.kind==="localProbability")&&!derivativeScope(turn.threadId)||selectExactTool(turn.message)!==exactTool||turn.providerRevision!==exactTool.revision)throw Error(label+" request stopped. No provider was used.");
                // Authenticated deterministic route. No provider revision,
                // sharing envelope or temporary history is transmitted.
                const response=await workspaceFetch(exactTool.endpoint,{
                    method:"POST",headers:{"Content-Type":"application/json"},
                    body:JSON.stringify({message:turn.message,requestId:turn.id,generation,threadId:turn.threadId}),signal
                });
                signal.throwIfAborted();
                const result=await response.json();
                if(!response.ok)throw Error(result.error||"Could not complete "+label.toLowerCase()+". No provider was used.");
                return result;
            }
            if (turn.providerRevision !== textProviderRevision() || turn.sharedDemo && !window.sharedDemoReady())
                throw new Error("Model connection changed. Retry using the selected model.");
            if(turn.geminiContextConsent && !geminiContextForThread(turn.threadId))
                throw new Error("Provider sharing consent or current chat changed. Review and send again.");
            const openRouter=!turn.sharedDemo&&window.personalProvider?.provider==="openrouter";
            const pilotProvider=turn.sharedDemo?null:window.personalProvider?.provider;
            const pilotName=({deepseek:"DeepSeek",anthropic:"Claude",groq:"Groq","openai-typed":"OpenAI","gemini-typed":"Google Gemini","openrouter-free-key":"OpenRouter free",agentrouter:"AgentRouter"})[pilotProvider];
            const textOnly=turn.sharedDemo||openRouter||Boolean(pilotName);
            if(textOnly && ((turn.attachments?.length && !(window.personalProvider?.contextFiles===true && turn.geminiContextConsent)) || turn.reuseAttachmentsFrom || turn.editMessageId || turn.studyMode || turn.planOnly))
                throw new Error((pilotName?pilotName+" pilot":"OpenRouter free")+" sends only the current typed message. Disconnect for files, editing, Study or Plan.");
            const payload = turn.sharedDemo?{message:turn.message,sharedDemoCurrentTurn:true,attachments:[],requestId:turn.id,generation,threadId:turn.threadId,stream:true}:{
                message: turn.message,
                ownKeyCurrentTurn: window.personalProvider ? true : undefined,
                openRouterCurrentTurn: openRouter ? true : undefined,
                deepSeekCurrentTurn: pilotProvider==="deepseek" ? true : undefined,
                anthropicCurrentTurn: pilotProvider==="anthropic" ? true : undefined,
                groqCurrentTurn: pilotProvider==="groq" ? true : undefined,
                openAITextCurrentTurn: pilotProvider==="openai-typed" ? true : undefined,
                geminiTextCurrentTurn: pilotProvider==="gemini-typed" ? true : undefined,
                typedContextConsent: window.personalProvider?.contextFiles===true && turn.geminiContextConsent ? true : undefined,
                openRouterFreeKeyCurrentTurn: pilotProvider==="openrouter-free-key" ? true : undefined,
                agentRouterCurrentTurn: pilotProvider==="agentrouter" ? true : undefined,
                attachments: turn.attachments,
                requestId: turn.id,
                generation,
                threadId: turn.threadId,
                draftProject: turn.threadId === "__draft__" ? (turn.project || "General") : undefined,
                draftProjectId: turn.threadId === "__draft__" ? turn.projectId : undefined,
                personalized: !textOnly && turn.threadId === "__temp__" && window.tempPersonalized === true,
                temporaryContext: !textOnly && turn.threadId === "__temp__" ? visibleMessages.slice(-12).map(({role,content}) => ({role,content})) : undefined,
                studyMode:turn.studyMode,
                planOnly:turn.planOnly === true,
                stream: true,
            };
            if (turn.reuseAttachmentsFrom) {
                payload.reuseAttachmentsFrom = turn.reuseAttachmentsFrom;
            }
            if (turn.editMessageId) {
                payload.editMessageId = turn.editMessageId;
            }
            if (turn.work) window.recordWork(turn, "Running");
            const dispatchMs = Math.round(performance.now() - startedAt);
            const response = await workspaceFetch("/api/chat", {
                method: "POST",
                headers: { ...window.providerHeaders(), "Content-Type": "application/json" },
                body: JSON.stringify(payload),
                signal,
            });
            signal.throwIfAborted();
            if (!response.ok) {
                const errData = await response.json().catch(() => ({}));
                throw new Error(errData.error || "Send failed. Retry.");
            }
            const contentType = response.headers.get("Content-Type") || "";
            if (!contentType.includes("application/x-ndjson")) {
                return await response.json();
            }
            const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
            let buffer = "";
            let finalResult = null;
            let firstVisibleMs = null;
            try {
                while (current()) {
                    const { value, done } = await reader.read();
                    if (done || !current()) {
                        break;
                    }
                    const lines = (buffer + value).split("\n");
                    buffer = lines.pop();
                    for (const line of lines) {
                        if (!line.trim()) {
                            continue;
                        }
                        const event = JSON.parse(line);
                        if (event.error) {
                            throw new Error(event.error);
                        }
                        noteReplyActivity(event);
                        if (event.searching !== undefined || event.effort && event.effort !== "fast") {
                            const status = document.querySelector('[data-pending-turn="' + turn.id + '"] .turn-status');
                            if (status) status.textContent = event.searching ? (event.searchActivity === "lookup" ? "Checking sources…" : "Search requested…") : event.effort && event.effort !== "fast" ? (event.effort === "thinking" ? "Thinking…" : "Working · " + event.effort) : "Working…";
                        }
                        if (typeof event.fragment === "string") {
                            turn.streamingText += event.fragment;
                            if (firstVisibleMs === null) {
                                if (turn.work) window.recordWork(turn, "Receiving output");
                                firstVisibleMs = Math.round(performance.now() - startedAt);
                            }
                            updateStreamingBubble(turn);
                        }
                        if (Array.isArray(event.messages)) {
                            const completeMs = Math.round(performance.now() - startedAt);
                            lastTextTiming = {
                                dispatchMs,
                                firstVisibleMs: firstVisibleMs ?? completeMs,
                                completeMs,
                            };
                            const textTimingEl = document.querySelector("#text-timing");
                            if (textTimingEl) {
                                textTimingEl.textContent =
                                    `Dispatch ${lastTextTiming.dispatchMs} ms · ` +
                                    `First visible reply ${lastTextTiming.firstVisibleMs} ms · ` +
                                    `Complete ${lastTextTiming.completeMs} ms`;
                            }
                            finalResult = event;
                        }
                    }
                }
            } finally {
                reader.releaseLock();
            }
            return finalResult;
        }, current, () => activeThreadId === turn.threadId && !document.querySelector(".chat").hidden);
        if (!current()) {
            return false;
        }
        if (!Array.isArray(data?.messages) || (!turn.editMessageId && !data.messages.some(({requestId}) => requestId === turn.id))) {
            throw new Error("Could not confirm send. Retry.");
        }
        const heldEditRebound=rebindHeldEditAfterPromotion(turn,data,draftOrigin);
        if (data.threadId && activeThreadId === "__draft__") {
            activeThreadId = data.threadId;
            window.migrateDraft?.(turn.threadId,turn.projectId);
            window.draftProject = "";
            window.draftProjectId = null;
            projectDraftRouteId=null;projectDraftState="confirmed";
            window.dispatchEvent(new Event("threadchange"));
            // A promoted draft is now a saved conversation, even when a full
            // workspace view is open. Publish its durable route.
            window.syncWorkspaceRoute();
            if (Array.isArray(data.conversations)) {
                threadListData = data.conversations;
                renderFilteredConversations();
            }
            const meta = threadListData.find((c) => c.id === activeThreadId);
            if (threadHeaderTitle) {
                setThreadHeaderTitle(meta?.title || turn.message.slice(0, 44) || "Chat");
                threadHeaderTitle.hidden = false;
            }
        }
        if (turn.work) window.recordWork(turn, "Completed", data.threadId);
        pendingTextTurns.delete(turn.id);
        if(heldEditRebound)clearSendRecovery(turn.id,true);
        showHistory(activeThreadId === "__temp__" ? [...visibleMessages, ...data.messages] : data.messages);
        if(!heldEditRebound)showTurnStatus("The original reply completed. Your unsent edit is held privately; open its confirmed saved conversation to recover it. Nothing was resent.",true);
        void loadConversations();
        void refreshProfile();
        return true;
    } catch (error) {
        if (current()) {
            turn.controller = null;
            turn.streamingText = "";
            if (turn.work) window.recordWork(turn, error.name === "AbortError" ? "Cancelled" : "Failed");
            turn.state = error.name === "AbortError" ? "stopped" : "failed";
            turn.error = error.name === "AbortError" ? "Stopped." :
                turn.sharedDemo && error.name === "TimeoutError" ? "Timed out waiting for the shared reply. An attempt may already have been reserved. No automatic retry." : formatTextError(error);
            showHistory(visibleMessages);
            void refreshProfile();
        }
        return false;
    } finally {
        syncSendButton();
        if(turn.sharedDemo && !workspaceSessionBlocked){
            void request("/api/status",{cache:"no-store"}).then(status=>{
                if(!workspaceSessionBlocked)window.updateSharedDemoStatus((status.personal?.revision||"")===(window.personalProvider?.revision||"")?status:{});
            }).catch(()=>window.updateSharedDemoStatus({}));
        }
    }
}

function isSafeUrl(raw) {
    if (typeof raw !== "string") {
        return false;
    }
    const trimmed = raw.trim();
    if (!trimmed || /[\u0000-\u001f\u007f]/.test(trimmed)) {
        return false;
    }
    return /^(?:https?:\/\/|mailto:)/i.test(trimmed);
}

const INLINE_TOKEN_RE = /`([^`\n]+)`|\[([^\]]+)\]\(([^)\s]+)\)|(https?:\/\/[^\s<>()]+)|\*\*([^*\n](?:[\s\S]*?[^*\n])?)\*\*|__([^_\n](?:[\s\S]*?[^_\n])?)__|~~([^~\n]+)~~|(?<!\*)\*([^*\n]+)\*(?!\*)|(?<!\w)_([^_\n]+)_(?!\w)/;

function renderInlineMarkdown(text, depth = 0) {
    const fragment = document.createDocumentFragment();
    if (!text) {
        return fragment;
    }
    if (depth > 4) {
        fragment.append(document.createTextNode(text));
        return fragment;
    }
    let rest = text;
    while (rest) {
        const match = INLINE_TOKEN_RE.exec(rest);
        if (!match) {
            fragment.append(document.createTextNode(rest));
            break;
        }
        if (match.index > 0) {
            fragment.append(document.createTextNode(rest.slice(0, match.index)));
        }
        const [full, code, linkLabel, linkUrl, bareUrl, boldStar, boldUnder, strike, emStar, emUnder] = match;
        if (code !== undefined) {
            const el = document.createElement("code");
            el.textContent = code;
            fragment.append(el);
        } else if (linkLabel !== undefined) {
            if (isSafeUrl(linkUrl)) {
                const a = document.createElement("a");
                a.href = linkUrl.trim();
                a.target = "_blank";
                a.rel = "noopener noreferrer";
                a.append(renderInlineMarkdown(linkLabel, depth + 1));
                fragment.append(a);
            } else {
                fragment.append(document.createTextNode(full));
            }
        } else if (bareUrl !== undefined) {
            const cleaned = bareUrl.replace(/[.,;:!?]+$/, "");
            const trailing = bareUrl.slice(cleaned.length);
            if (isSafeUrl(cleaned)) {
                const a = document.createElement("a");
                a.href = cleaned;
                a.target = "_blank";
                a.rel = "noopener noreferrer";
                a.textContent = cleaned;
                fragment.append(a);
                if (trailing) {
                    fragment.append(document.createTextNode(trailing));
                }
            } else {
                fragment.append(document.createTextNode(bareUrl));
            }
        } else if (boldStar !== undefined || boldUnder !== undefined) {
            const el = document.createElement("strong");
            el.append(renderInlineMarkdown(boldStar ?? boldUnder, depth + 1));
            fragment.append(el);
        } else if (strike !== undefined) {
            const el = document.createElement("del");
            el.append(renderInlineMarkdown(strike, depth + 1));
            fragment.append(el);
        } else if (emStar !== undefined || emUnder !== undefined) {
            const el = document.createElement("em");
            el.append(renderInlineMarkdown(emStar ?? emUnder, depth + 1));
            fragment.append(el);
        }
        rest = rest.slice(match.index + full.length);
    }
    return fragment;
}

function appendInlineLines(container, lines) {
    lines.forEach((line, index) => {
        if (index > 0) {
            container.append(document.createElement("br"));
        }
        container.append(renderInlineMarkdown(line));
    });
}

// These controls operate on rendered cells, never execute model-supplied HTML/code.
function tableRows(table) {
    return Array.from(table.rows, row => Array.from(row.cells, cell => cell.textContent.trim()));
}

function tableTSV(rows) {
    return rows.map(row => row.map(value => {
        const clean = value.replace(/[\t\r\n]/g, " ").trim();
        // Spreadsheet paste should not turn an untrusted answer into a formula.
        const numeric = /^[+-]?\d+(?:\.\d+)?$/.test(clean);
        return /^[=+\-@]/.test(clean) && !numeric ? "'" + clean : clean;
    }).join("\t")).join("\n");
}

function tableButton(text, action) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = text;
    button.className = "md-table-btn";
    button.addEventListener("click", action);
    return button;
}

async function copyTable(rows, button) {
    const text = tableTSV(rows);
    let copied = false;
    try {
        if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(text);
            copied = true;
        }
    } catch {}
    if (!copied) {
        const helper = document.createElement("textarea");
        helper.value = text; helper.readOnly = true;
        helper.style.position = "fixed"; helper.style.opacity = "0";
        (button.closest("dialog") || document.body).append(helper);
        helper.select();
        try { copied = document.execCommand("copy"); } catch {}
        helper.remove();
        if (button.isConnected) button.focus();
    }
    const status = button.parentElement?.querySelector("[role=status]");
    if (status) status.textContent = copied ? "Table copied" : "Copy unavailable; select the table text.";
}

function expandTable(table, opener) {
    const dialog = document.createElement("dialog");
    dialog.className = "settings-dialog md-table-dialog";
    dialog.setAttribute("aria-label", "Expanded table");
    const header = document.createElement("div");
    header.className = "dialog-header-row";
    const title = document.createElement("h2"); title.textContent = "Table";
    const close = tableButton("Close", () => dialog.close());
    header.append(title,close);
    const controls = document.createElement("div"); controls.className = "md-table-actions";
    const status = document.createElement("span"); status.setAttribute("role","status");
    const rows = tableRows(table);
    const copy = tableButton("Copy table", () => void copyTable(rows, copy));
    controls.append(copy,status);
    const scroller = document.createElement("div"); scroller.className = "md-table";
    const clone = table.cloneNode(true);
    scroller.append(clone);
    dialog.append(header,controls,scroller);
    const leave = () => { if (dialog.open) dialog.close(); };
    window.addEventListener("threadchange",leave);
    dialog.addEventListener("close", () => {
        window.removeEventListener("threadchange",leave);
        dialog.remove();
        if (opener.isConnected) opener.focus({preventScroll:true});
    },{once:true});
    document.body.append(dialog); dialog.showModal(); close.focus();
}

function numericTableColumns(rows) {
    if (rows.length < 3 || rows.length > 41 || rows[0].length < 2 || rows[0].length > 12) return [];
    const width = rows[0].length;
    if (rows.some(row => row.length !== width)) return [];
    const strict = /^[+-]?\d+(?:\.\d+)?$/;
    return rows[0].map((name,index) => ({name,index})).slice(1).filter(({index}) =>
        rows.slice(1).every(row => strict.test(row[index]) && Number.isFinite(Number(row[index])) && Math.abs(Number(row[index])) <= 1e12));
}

function addTableControls(scroller, table) {
    const wrapper = document.createElement("div"); wrapper.className = "md-table-card";
    const controls = document.createElement("div"); controls.className = "md-table-actions";
    const status = document.createElement("span"); status.setAttribute("role","status");
    const rows = tableRows(table);
    const copy = tableButton("Copy table", () => void copyTable(rows,copy));
    const expand = tableButton("Expand table", () => expandTable(table,expand));
    controls.append(expand,copy);
    const columns = numericTableColumns(rows);
    if (columns.length) {
        const panel = document.createElement("section"); panel.className = "md-table-chart";
        panel.hidden = true;
        const label = document.createElement("label"); label.textContent = "Chart column ";
        const select = document.createElement("select"); select.setAttribute("aria-label","Chart column");
        for (const col of columns) {
            const option = document.createElement("option"); option.value = String(col.index);
            option.textContent = col.name || "Column " + (col.index+1); select.append(option);
        }
        label.append(select);
        const chart = document.createElement("div"); chart.className = "md-chart-bars";
        chart.setAttribute("aria-label","Bar chart based on this table");
        const render = () => {
            chart.replaceChildren();
            const index = Number(select.value), values = rows.slice(1).map(r => Number(r[index]));
            const max = Math.max(1,...values.map(Math.abs));
            rows.slice(1).forEach((row,i) => {
                const line = document.createElement("div"); line.className = "md-chart-row";
                const name = document.createElement("span"); name.textContent = row[0];
                const meter = document.createElement("div"); meter.className = "md-chart-meter"; meter.setAttribute("aria-hidden","true");
                const bar = document.createElement("span"); bar.className = "md-chart-bar";
                bar.style.width = (Math.abs(values[i])/max*50) + "%";
                bar.style.left = values[i] < 0 ? (50-Math.abs(values[i])/max*50)+"%" : "50%";
                bar.classList.toggle("negative",values[i]<0);
                meter.append(bar);
                const amount = document.createElement("span"); amount.textContent = row[index];
                line.append(name,meter,amount); chart.append(line);
            });
        };
        select.addEventListener("change",render);
        panel.append(label,chart);
        const toggle = tableButton("Chart", () => {
            panel.hidden = !panel.hidden;
            toggle.setAttribute("aria-expanded",String(!panel.hidden));
            if (!panel.hidden) render();
        });
        toggle.setAttribute("aria-expanded","false");
        controls.append(toggle);
        wrapper.append(controls,scroller,panel);
    } else wrapper.append(controls,scroller);
    controls.append(status);
    return wrapper;
}

function renderMarkdown(source, depth = 0) {
    const fragment = document.createDocumentFragment();
    if (!source) {
        return fragment;
    }
    const lines = source.replace(/\r\n?/g, "\n").split("\n");
    const isFence = (line) => /^\s*```/.test(line);
    const isHeading = (line) => /^(#{1,6})\s+(.+)$/.test(line);
    const isHr = (line) => /^\s*(?:---+|\*\*\*+|___+)\s*$/.test(line);
    const isQuote = (line) => /^\s*>\s?(.*)$/.test(line);
    const listMatch = (line) => /^(\s*)(?:([-*+])|(\d+)[.)])\s+(.*)$/.exec(line);

    let i = 0;
    while (i < lines.length) {
        const line = lines[i];
        if (!line.trim()) {
            i++;
            continue;
        }
        if (line.includes("|") && /^\s*\|?\s*:?-{3,}:?\s*\|(?:\s*:?-{3,}:?\s*\|?)+\s*$/.test(lines[i+1] || "")) {
            const scroller = document.createElement("div");
            scroller.className = "md-table";
            const table = document.createElement("table");
            const addRow = (text, tag) => {
                const row = table.insertRow();
                for (const value of text.trim().replace(/^\||\|$/g, "").split("|")) {
                    const cell = document.createElement(tag);
                    cell.append(renderInlineMarkdown(value.trim()));
                    row.append(cell);
                }
            };
            addRow(line, "th");
            i += 2;
            while (i < lines.length && lines[i].includes("|")) addRow(lines[i++], "td");
            scroller.append(table);
            fragment.append(addTableControls(scroller,table));
            continue;
        }
        if (isFence(line)) {
            const fenceLang = line.replace(/^\s*```+/, "").trim() || "Plain text";
            i++;
            const codeLines = [];
            while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) {
                codeLines.push(lines[i]);
                i++;
            }
            if (i < lines.length) {
                i++;
            }
            const codeText = codeLines.join("\n");
            const card = document.createElement("div");
            card.className = "code-block-card";
            const header = document.createElement("div");
            header.className = "code-block-header";
            const langLabel = document.createElement("span");
            langLabel.textContent = `</> ${fenceLang}`;
            const headerBtns = document.createElement("div");
            headerBtns.className = "code-block-actions";
            const wrapBtn = document.createElement("button");
            wrapBtn.type = "button";
            wrapBtn.className = "code-block-btn";
            wrapBtn.textContent = "Wrap";
            const copyCodeBtn = document.createElement("button");
            copyCodeBtn.type = "button";
            copyCodeBtn.className = "code-block-btn";
            copyCodeBtn.textContent = "Copy";
            const pre = document.createElement("pre");
            const code = document.createElement("code");
            code.textContent = codeText;
            window.highlightCode?.(code, codeText, fenceLang);
            pre.append(code);
            wrapBtn.addEventListener("click", () => {
                pre.classList.toggle("is-wrapped");
                wrapBtn.textContent = pre.classList.contains("is-wrapped") ? "Unwrap" : "Wrap";
            });
            copyCodeBtn.addEventListener("click", () => {
                void copyMessageText(codeText, copyCodeBtn);
            });
            copyCodeBtn.dataset.copyFencedCode = "";
            const expandBtn = document.createElement("button");
            expandBtn.type = "button";
            expandBtn.className = "code-block-btn";
            expandBtn.textContent = "Expand";
            expandBtn.setAttribute("aria-label","Expand code");
            expandBtn.setAttribute("aria-haspopup","dialog");
            expandBtn.addEventListener("click", () => window.oxygenReplyTools?.openCodeReader(codeText,fenceLang,expandBtn));
            headerBtns.append(wrapBtn, copyCodeBtn, expandBtn);
            header.append(langLabel, headerBtns);
            card.append(header, pre);
            fragment.append(card);
            continue;
        }
        const heading = /^(#{1,6})\s+(.+)$/.exec(line);
        if (heading) {
            const level = Math.min(6, heading[1].length);
            const h = document.createElement(`h${level}`);
            h.append(renderInlineMarkdown(heading[2].replace(/\s+#+\s*$/, "")));
            fragment.append(h);
            i++;
            continue;
        }
        if (isHr(line)) {
            fragment.append(document.createElement("hr"));
            i++;
            continue;
        }
        if (isQuote(line)) {
            const quoteLines = [];
            while (i < lines.length) {
                const qm = /^\s*>\s?(.*)$/.exec(lines[i]);
                if (!qm) {
                    break;
                }
                quoteLines.push(qm[1]);
                i++;
            }
            const bq = document.createElement("blockquote");
            bq.append(depth < 4 ? renderMarkdown(quoteLines.join("\n"), depth + 1) : document.createTextNode(quoteLines.join("\n")));
            fragment.append(bq);
            continue;
        }
        const firstList = listMatch(line);
        if (firstList) {
            const ordered = Boolean(firstList[3]);
            const baseIndent = firstList[1].length;
            const list = document.createElement(ordered ? "ol" : "ul");
            if (ordered && firstList[3] !== "1") {
                list.start = Number(firstList[3]);
            }
            while (i < lines.length) {
                const itemMatch = listMatch(lines[i]);
                if (!itemMatch) {
                    break;
                }
                const indent = itemMatch[1].length;
                const itemOrdered = Boolean(itemMatch[3]);
                if (indent < baseIndent || (indent === baseIndent && itemOrdered !== ordered)) {
                    break;
                }
                if (indent > baseIndent && list.lastElementChild && depth < 4) {
                    const nestedLines = [];
                    while (i < lines.length) {
                        const nm = listMatch(lines[i]);
                        if (nm && nm[1].length >= indent) {
                            nestedLines.push(lines[i].slice(indent));
                            i++;
                        } else if (!lines[i].trim()) {
                            break;
                        } else {
                            break;
                        }
                    }
                    list.lastElementChild.append(renderMarkdown(nestedLines.join("\n"), depth + 1));
                    continue;
                }
                const li = document.createElement("li");
                const itemLines = [itemMatch[4]];
                i++;
                while (i < lines.length) {
                    const next = lines[i];
                    if (!next.trim() || isFence(next) || isHeading(next) || isHr(next) || isQuote(next) || listMatch(next)) {
                        break;
                    }
                    itemLines.push(next.trim());
                    i++;
                }
                appendInlineLines(li, itemLines);
                list.append(li);
            }
            fragment.append(list);
            continue;
        }
        const paraLines = [line];
        i++;
        while (i < lines.length) {
            const next = lines[i];
            if (!next.trim() || isFence(next) || isHeading(next) || isHr(next) || isQuote(next) || listMatch(next)) {
                break;
            }
            paraLines.push(next);
            i++;
        }
        const p = document.createElement("p");
        appendInlineLines(p, paraLines);
        fragment.append(p);
    }
    return fragment;
}

function updateStreamingBubble(turn) {
    const node = messageList.querySelector(`[data-streaming-turn="${turn.id}"] .message-body`);
    if (node) {
        if (turn.streamingText) {
            node.replaceChildren(renderMarkdown(turn.streamingText));
        } else {
            const p = document.createElement("p");
            p.textContent = "Thinking…";
            node.replaceChildren(p);
        }
        conversation.scrollTop = conversation.scrollHeight;
    }
}

function interruptTextSends(clear = false) {
    retireDraftRead();
    if (!pendingTextTurns.size) {
        return;
    }
    for (const turn of pendingTextTurns.values()) {
        turn.controller?.abort();
        turn.controller = null;
        turn.streamingText = "";
        if (turn.state !== "failed" && turn.state !== "stopped") {
            if (turn.work) window.recordWork(turn, "Cancelled");
            turn.state = "stopped";
            turn.error = "Stopped. Retry when ready.";
        }
    }
    if (clear) {
        pendingTextTurns.clear();
    }
    showHistory(visibleMessages);
    syncSendButton();
}

function sendVoiceReply(message, voice, signal, current, onProgress) {
    return queueReply(async (generation) => {
        if (!current() || activeCall?.id !== voice.session || signal.aborted) return;
        const call=activeCall;
        const personalVoice=call.personalVoice===true;
        const response = await workspaceFetch("/api/chat", {
            method: "POST",
            headers: { ...window.providerHeaders(), "Content-Type": "application/json",
                ...(personalVoice?{"X-Oxygen-Audio-STT":call.sttRevision,"X-Oxygen-Audio-TTS":call.ttsRevision}:{}) },
            body: JSON.stringify({ message, voice, ownKeyCurrentTurn:window.personalProvider?true:undefined, ...(personalVoice?{personalVoice:true}:{
                frame:callViewVisible(call) && !document.hidden ? window.callFrame?.() : undefined}),
                threadId: call.threadId }),
            signal,
        });
        if (!response.ok) {
            const body=await response.json().catch(()=>({}));
            throw Object.assign(new Error(body.error || "Could not start the voice reply."),{status:response.status});
        }
        const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
        let buffer = "";
        let reply;
        try {
            while (current()) {
                const { value, done } = await reader.read();
                if (done || !current()) {
                    break;
                }
                const lines = (buffer + value).split("\n");
                buffer = lines.pop();
                for (const line of lines) {
                    const event = JSON.parse(line);
                    if (event.error) {
                        throw new Error(event.error);
                    }
                    noteReplyActivity(event);
                    if (typeof event.reply === "string") {
                        reply = event.reply;
                        onProgress({sources:event.sources || []});
                    } else {
                        onProgress(event);
                    }
                }
            }
        } finally {
            reader.releaseLock();
        }
        if (!current() || generation !== assistantGeneration) {
            return;
        }
        if (!reply) {
            throw new Error("The model did not finish the voice reply.");
        }
        void refreshProfile();
        return reply;
    }, current, () => callViewVisible(activeCall) && activeCall?.id === voice.session);
}

let readController;
function stopReading() {
    readController?.abort();
    readController = null;
    speech?.cancel();
    if (activeSpeechAudio) {
        try {
            activeSpeechAudio.pause();
            activeSpeechAudio.src = "";
        } catch {
            // Ignore audio teardown errors.
        }
        activeSpeechAudio = null;
    }
}

async function copyMessageText(text, button) {
    let copied = false;
    try {
        if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(text);
            copied = true;
        }
    } catch {
        // Fallback below.
    }
    if (!copied) {
        const helper = document.createElement("textarea");
        helper.value = text;
        helper.setAttribute("readonly", "");
        helper.style.position = "fixed";
        helper.style.opacity = "0";
        // A modal makes the body inert. Put fallback selection inside the active dialog.
        const focused = document.activeElement;
        (button.closest("dialog[open]") || document.body).append(helper);
        helper.select();
        try {
            copied = document.execCommand("copy");
        } catch {
            copied = false;
        }
        helper.remove();
        if (focused?.isConnected) focused.focus({preventScroll:true});
    }
    const label = button.querySelector("span") || button;
    const original = label.dataset.originalCopyLabel ??= label.textContent;
    label.textContent = copied ? "Copied" : "Select text";
    setTimeout(() => {
        if (button.isConnected) {
            label.textContent = original;
        }
    }, 1800);
    return copied;
}

function makeActionButton(iconHref, label, onClick) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "message-action";
    button.title = label;
    button.setAttribute("aria-label", label);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "ui-icon");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", iconHref);
    svg.append(use);
    const span = document.createElement("span");
    span.textContent = label;
    button.append(svg, span);
    button.addEventListener("click", onClick);
    return button;
}

// Ordinary chat replies expose common actions first. Secondary actions remain
// real, reachable controls with their original callbacks and permission guards.
function closeResponseActions(except = null) {
    for (const group of document.querySelectorAll(".response-more-group.is-open")) {
        if (group === except) continue;
        group.classList.remove("is-open");
        group.querySelector(".response-more-panel").hidden = true;
        group.querySelector(".response-more-trigger").setAttribute("aria-expanded","false");
    }
}
function messageActionDisclosure(label,icon,controls,timestamp=""){
    const group=document.createElement("div");group.className="response-more-group";
    const panel=document.createElement("div");panel.className="response-more-panel";
    panel.setAttribute("role","group");panel.setAttribute("aria-label",label);
    panel.hidden=true;
    const trigger=makeActionButton(icon,label,()=>{
        const opening=panel.hidden;closeResponseActions();
        if(opening){
            group.classList.add("is-open");panel.hidden=false;
            trigger.setAttribute("aria-expanded","true");
            // Keep a desktop popover above the trigger if its lower edge
            // would enter the viewport's fixed composer or off-screen area.
            const r=trigger.getBoundingClientRect(), bottom=document.querySelector(".composer-wrap")?.getBoundingClientRect().top||innerHeight;
            group.classList.toggle("open-above",innerWidth>672 && bottom-r.bottom<panel.offsetHeight+12 && r.top>panel.offsetHeight+12);
        }
    });
    trigger.classList.add("response-more-trigger");trigger.setAttribute("aria-expanded","false");
    if(timestamp){const t=document.createElement("small");t.className="response-menu-time";t.textContent=timestamp;panel.append(t);}
    panel.append(...controls);
    group.append(trigger,panel);
    group.addEventListener("keydown",event=>{
        if(event.key==="Escape"&&!panel.hidden){event.preventDefault();event.stopPropagation();closeResponseActions();trigger.focus();}
    });
    return group;
}

function groupResponseActions(actions,message) {
    const buttons=[...actions.children], byLabel=label=>buttons.find(b=>b.getAttribute("aria-label")===label);
    const votes=["Good response","Bad response"].map(byLabel).filter(Boolean);
    const primary=["Copy","Read aloud","Share"].map(byLabel).filter(Boolean);
    const secondary=buttons.filter(b=>!primary.includes(b)&&!votes.includes(b));
    const order=[], copy=byLabel("Copy"),read=byLabel("Read aloud"),share=byLabel("Share");
    if(copy)order.push(copy);
    if(votes.length)order.push(messageActionDisclosure("Feedback","#icon-up",votes));
    if(read)order.push(read);
    if(share)order.push(share);
    if(secondary.length)order.push(messageActionDisclosure("More response actions","#icon-settings",secondary,formatChatTimestamp(message?.createdAt)));
    actions.replaceChildren(...order);
    actions.classList.add("response-actions-compact");
}
function groupUserMessageActions(actions) {
    const buttons=[...actions.children];
    const copy=buttons.find(b=>b.getAttribute("aria-label")==="Copy");
    const share=buttons.find(b=>b.getAttribute("aria-label")==="Share");
    const edit=buttons.find(b=>b.getAttribute("aria-label")==="Edit");
    for(const [button,label] of [[copy,"Copy message"],[share,"Share prompt"]]){
        if(button){button.setAttribute("aria-label",label);button.title=label;button.querySelector("span").textContent=label;}
    }
    const versions=buttons.find(b=>b.getAttribute("aria-label")==="See versions");
    const primary=[copy,share,edit,versions].filter(Boolean);
    const extras=buttons.filter(b=>!primary.includes(b));
    if(extras.length)primary.push(messageActionDisclosure("More message actions","#icon-settings",extras));
    actions.replaceChildren(...primary);
    actions.classList.add("response-actions-compact");
}
document.addEventListener("pointerdown",event=>{
    if(!event.target.closest(".response-more-group")&&!document.querySelector("dialog[open]"))closeResponseActions();
});

function formatFileSize(bytes) {
    if (typeof bytes !== "number" || bytes < 0) {
        return "";
    }
    if (bytes < 1024) {
        return `${bytes} B`;
    }
    if (bytes < 1024 * 1024) {
        return `${(bytes / 1024).toFixed(1)} KB`;
    }
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function setShareStatus(message, error = false) {
    if (!shareStatus) {
        return;
    }
    shareStatus.textContent = message;
    shareStatus.classList.toggle("error", error);
}

function openShareDialog(text) {
    if (!shareDialog || !shareText) {
        return;
    }
    shareText.value = text;
    setShareStatus("");
    if (shareNative) {
        shareNative.hidden = typeof navigator.share !== "function";
    }
    if (!shareDialog.open) {
        shareDialog.showModal();
    }
    shareText.focus();
    shareText.setSelectionRange(0, 0);
}

shareDialog?.addEventListener("click", (event) => {
    if (event.target === shareDialog) {
        shareDialog.close();
    }
});

shareCopy?.addEventListener("click", async () => {
    const text = shareText?.value || "";
    try {
        if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(text);
        } else {
            shareText.select();
            document.execCommand("copy");
        }
        setShareStatus("Copied selected message text.");
    } catch {
        shareText.select();
        setShareStatus("Press Ctrl+C to copy the selected text.", true);
    }
});

shareDownload?.addEventListener("click", () => {
    const text = shareText?.value || "";
    const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "message.txt";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setShareStatus("Exported selected text as message.txt.");
});

shareNative?.addEventListener("click", async () => {
    if (typeof navigator.share !== "function") {
        return;
    }
    try {
        await navigator.share({ text: shareText?.value || "" });
        setShareStatus("Shared selected message text.");
    } catch (error) {
        if (error?.name !== "AbortError") {
            setShareStatus("System share is unavailable; use Copy text or Download .txt.", true);
        }
    }
});

function clearReplyQuote() {
    activeReplyQuote = "";
    if (replyPreviewEl) {
        replyPreviewEl.hidden = true;
    }
    if (replyPreviewText) {
        replyPreviewText.textContent = "";
    }
    resizeComposer();
}

replyPreviewClose?.addEventListener("click", () => {
    clearReplyQuote();
    input?.focus();
});

function replyToMessage(text, selected = false) {
    const snippetLines = String(text || "")
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean)
        .slice(0, 2);
    if (!snippetLines.length) {
        return;
    }
    let snippet = selected ? String(text).trim().replace(/\s+/g, " ") : snippetLines.join(" ");
    if (!selected && snippet.length > 160) {
        snippet = `${snippet.slice(0, 157).trimEnd()}…`;
    }
    activeReplyQuote = snippet;
    if (replyPreviewEl && replyPreviewText) {
        replyPreviewText.textContent = snippet;
        replyPreviewEl.hidden = false;
    } else {
        const quoteBlock = `> ${snippet}\n\n`;
        const existing = input.value;
        if (!existing.startsWith(quoteBlock)) {
            input.value = existing ? `${quoteBlock}${existing}` : quoteBlock;
        }
    }
    resizeComposer();
    input.focus();
}

function addImageDeviceControl(parent,file) {
    if(activeThreadId==="__temp__"||!window.imageDeviceSupported?.(file))return;
    const button=document.createElement("button");button.type="button";button.textContent="Edit image on device";
    button.setAttribute("aria-label","Edit image on device: "+file.name);
    button.addEventListener("click",()=>window.openImageDevice?.(file));parent.append(button);
}
function addPdfDeviceControl(parent,file) {
    if(activeThreadId==="__temp__"||!window.pdfDeviceSupported?.(file))return;
    const button=document.createElement("button");button.type="button";button.textContent="Read PDF on device";
    button.setAttribute("aria-label","Read PDF on device: "+file.name);
    button.addEventListener("click",()=>window.openPdfDevice?.(file));parent.append(button);
}
function addFileEditControl(parent,file) {
    if(activeThreadId==="__temp__"||!window.fileEditCopySupported?.(file))return;
    const button=document.createElement("button");
    button.type="button";button.textContent="Edit copy";
    button.setAttribute("aria-label","Edit copy of "+file.name);
    button.addEventListener("click",()=>window.openFileEditCopy?.(file));
    parent.append(button);
}
document.querySelector("#menu-edit-file")?.addEventListener("click",()=>{
    setAttachmentMenu(false);
    if(window.fileEditCopyAllowed?.() && activeThreadId!=="__temp__")void window.uploadFileForEdit?.();
});
function renderGeneratedFiles(files) {
    const container = document.createElement("div");
    container.className = "generated-files";
    container.setAttribute("aria-label", "Generated files");
    for (const file of files) {
        const card = document.createElement("div");
        card.className = "generated-file-card";
        const header = document.createElement("div");
        header.className = "generated-file-header";

        const meta = document.createElement("div");
        meta.className = "generated-file-meta";
        const name = document.createElement("span");
        name.className = "generated-file-name";
        name.textContent = file.name;
        const size = document.createElement("span");
        size.className = "generated-file-size";
        size.textContent = formatFileSize(file.size);
        meta.append(name, size);

        const link = document.createElement("a");
        link.className = "generated-file-download";
        link.href = `/api/files/${encodeURIComponent(file.id)}`;
        link.download = file.name;
        link.setAttribute("aria-label", `Download ${file.name}`);
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("class", "ui-icon");
        svg.setAttribute("aria-hidden", "true");
        const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
        use.setAttribute("href", "#icon-download");
        svg.append(use);
        const dlLabel = document.createElement("span");
        dlLabel.textContent = "Download";
        link.append(svg, dlLabel);

        header.append(meta, link);
        addFileEditControl(header,{...file,source:"generated"});
        addPdfDeviceControl(header,{...file,source:"generated"});
        addImageDeviceControl(header,{...file,source:"generated"});
        card.append(header);

        if (file.mime?.startsWith("audio/")) {
            const audio = document.createElement("audio");
            audio.className = "file-audio";
            audio.controls = true;
            audio.preload = "metadata";
            audio.src = `/api/files/${encodeURIComponent(file.id)}?inline=1`;
            card.append(audio);
        } else if (file.mime?.startsWith("image/")) {
            const img = document.createElement("img");
            img.className = "file-preview";
            img.src = `/api/files/${encodeURIComponent(file.id)}?inline=1`;
            img.alt = file.name;
            img.loading = "lazy";
            card.append(img);
        }
        container.append(card);
    }
    return container;
}

function updateReactionsDisplay(message, bar, picker) {
    const reactions = Array.isArray(message.reactions) ? message.reactions : [];
    bar.replaceChildren(...reactions.map((emoji) => {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "reaction-chip is-active";
        chip.setAttribute("aria-label", `Remove ${emoji} reaction`);
        chip.textContent = emoji;
        chip.addEventListener("click", () => {
            void toggleReaction(message, emoji, bar, picker);
        });
        return chip;
    }));
    bar.hidden = reactions.length === 0;
    for (const vote of bar.parentNode?.querySelectorAll("[data-vote]") || []) {
        vote.setAttribute("aria-pressed", String(reactions.includes(vote.dataset.vote)));
    }
    if (picker) {
        for (const option of picker.querySelectorAll(".reaction-option")) {
            option.classList.toggle("is-active", reactions.includes(option.dataset.emoji));
        }
    }
}

async function toggleReaction(message, emoji, bar, picker) {
    try {
        const data = await request("/api/reactions", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ messageId: message.id, emoji }),
        });
        message.reactions = Array.isArray(data.reactions) ? data.reactions : [];
        updateReactionsDisplay(message, bar, picker);
    } catch (error) {
        showTurnStatus(error.message || "Could not update reaction.", true);
    }
}

function openInlineEdit(item, { key, initialText, attachments, onSubmit, retainOnRefusal=false, onCancel=null }) {
    editingKey = key;
    const existing = item.querySelector(".message-edit-form");
    if (existing) {
        existing.querySelector("textarea")?.focus();
        return;
    }
    const textNode = item.querySelector(":scope > p:not(.turn-status)");
    const actionsNode = item.querySelector(":scope > .message-actions");
    if (textNode) {
        textNode.hidden = true;
    }
    if (actionsNode) {
        actionsNode.hidden = true;
    }
    const editForm = document.createElement("form");
    editForm.className = "message-edit-form";
    const field = document.createElement("textarea");
    field.className = "message-edit-input";
    field.maxLength = input.maxLength;
    field.value = initialText;
    field.setAttribute("aria-label", "Edit message");
    const controls = document.createElement("div");
    controls.className = "message-edit-actions";
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "message-edit-cancel";
    cancelBtn.textContent = "Cancel";
    const submitBtn = document.createElement("button");
    submitBtn.type = "submit";
    submitBtn.textContent = "Resubmit";
    controls.append(cancelBtn, submitBtn);
    editForm.append(field, controls);
    cancelBtn.addEventListener("click", () => {
        onCancel?.();
        editingKey = null;
        showHistory(visibleMessages);
    });
    editForm.addEventListener("submit", (event) => {
        event.preventDefault();
        const nextText = field.value.trim();
        if (!nextText && !attachments?.length) {
            showTurnStatus("Enter a message to resubmit.", true);
            field.focus();
            return;
        }
        if(retainOnRefusal){
            // The old failed card and its live editor are retired only if
            // the replacement passed the normal synchronous admission.
            if(onSubmit(nextText,field.value)===false){field.focus();return;}
            editingKey=null;
        }else{
            editingKey=null;
            onSubmit(nextText);
        }
    });
    item.append(editForm);
    field.focus();
    field.setSelectionRange(field.value.length, field.value.length);
}

// Build source rows solely from the answer's saved metadata. Never fetch a preview.
function answerSources(records) {
    const sources = [], seen = new Set();
    for (const raw of (Array.isArray(records) ? records : [])) {
        if (!raw || typeof raw.url !== "string" || !/^https?:\/\//i.test(raw.url.trim()) ||
            /[\u0000-\u001f\u007f\\]/.test(raw.url)) continue;
        let url;
        try { url = new URL(raw.url.trim()); } catch { continue; }
        if (!url.host || url.username || url.password || seen.has(url.href)) continue;
        seen.add(url.href);
        const title = typeof raw.title === "string" && raw.title.trim() || url.host;
        const publisher = typeof raw.publisher === "string" ? raw.publisher.trim() : "";
        const published = raw.dateType !== "retrieved" && typeof raw.published === "string" &&
            Number.isFinite(Date.parse(raw.published)) ? raw.published : "";
        const checked = typeof raw.retrieved === "string" && Number.isFinite(Date.parse(raw.retrieved)) ? raw.retrieved : "";
        sources.push({href:url.href, host:url.host, title, publisher, date:published || checked,
            dateLabel:published ? "Published" : "Checked"});
    }
    return sources;
}
function answerSourcesList(sources) {
    const list = document.createElement("ul");
    list.className = "message-sources";
    list.setAttribute("aria-label", "Sources for this answer");
    for (const source of sources) {
        const row = document.createElement("li"), link = document.createElement("a");
        link.textContent = source.title; link.href = source.href;
        link.target = "_blank"; link.rel = "noopener noreferrer";
        const detail = document.createElement("small");
        detail.className = "answer-source-meta";
        detail.textContent = source.publisher && source.publisher !== source.host ?
            source.publisher + " · " + source.host : source.host;
        if (source.date) {
            const date = document.createElement("time");
            date.dateTime = source.date;
            const formatted = new Intl.DateTimeFormat(undefined,{dateStyle:"medium",timeZone:"UTC"}).format(new Date(source.date));
            date.textContent = source.dateLabel + " " + formatted;
            detail.append(" · ", date);
        }
        row.append(link,detail); list.append(row);
    }
    return list;
}
function openAnswerSources(sources, opener) {
    const dialog = document.createElement("dialog");
    dialog.className = "settings-dialog answer-sources-dialog";
    dialog.setAttribute("aria-label","Sources for this answer");
    const heading = document.createElement("h2"); heading.textContent = "Sources for this answer";
    const header = document.createElement("div"); header.className = "dialog-header-row";
    const close = tableButton("Close", () => dialog.close()); header.append(heading,close);
    const note = document.createElement("p");
    note.textContent = "These links were returned with this answer. Opening one takes you to the publisher in a new tab.";
    dialog.append(header,note,answerSourcesList(sources));
    const leave = () => { if (dialog.open) dialog.close(); };
    window.addEventListener("threadchange",leave);
    dialog.addEventListener("close", () => {
        window.removeEventListener("threadchange",leave); dialog.remove();
        if (opener.isConnected) opener.focus({preventScroll:true});
    },{once:true});
    document.body.append(dialog); dialog.showModal(); close.focus();
}

function messageElement(message, index) {
    const { id, role, content, attachments, sources, files } = message;
    const item = document.createElement("li");
    item.classList.add("message", role);
    if (id != null) item.dataset.savedMessageId = String(id);

    const author = document.createElement("strong");
    author.textContent = role === "user" ? "You" : assistantName;
    item.append(author);
    if (content) {
        if (role === "assistant") {
            const body = document.createElement("div");
            body.className = "message-body";
            body.append(renderMarkdown(content));
            item.append(body);
        } else {
            const quoteMatch = content.match(/^>\s*([^\n]+)\n\n([\s\S]*)$/);
            if (quoteMatch) {
                const quote = document.createElement("div");
                quote.className = "user-reply-quote";
                quote.textContent = quoteMatch[1];
                item.append(quote);
                const text = document.createElement("p");
                text.textContent = quoteMatch[2];
                item.append(text);
            } else {
                const text = document.createElement("p");
                text.textContent = content;
                item.append(text);
            }
        }
    }
    if (attachments?.length) {
        const list = document.createElement("ul");
        list.className = "sent-attachments";
        list.setAttribute("aria-label", "Sent attachments");
        list.replaceChildren(...attachments.map(({ name, blobId }, attachmentIndex) => {
            const file = document.createElement("li");
            file.textContent = name;
            if(id!=null && blobId){addFileEditControl(file,{name,id:blobId,source:"uploaded"});addPdfDeviceControl(file,{name,id:blobId,source:"uploaded"});}
            // Public history stays name-only. An explicit image action resolves
            // the saved message slot server-side, never a guessed file name.
            if(role==="user"&&Number.isSafeInteger(id)&&id>0&&savedRouteId(activeThreadId))
                addImageDeviceControl(file,{name,id,source:"message-image",thread:activeThreadId,index:attachmentIndex});
            return file;
        }));
        item.append(list);
    }
    if (files?.length) {
        item.append(renderGeneratedFiles(files));
    }
    const returnedSources = answerSources(sources);
    if (returnedSources.length) {
        const open = tableButton("View sources (" + returnedSources.length + ")", () => openAnswerSources(returnedSources, open));
        open.classList.add("answer-sources-open");
        open.setAttribute("aria-haspopup","dialog");
        item.append(open, answerSourcesList(returnedSources));
    }
    if (typeof index === "number") {
        let reactionBar = null;
        let reactionPicker = null;
        if (typeof id === "number") {
            reactionBar = document.createElement("div");
            reactionBar.className = "message-reactions";
            reactionBar.setAttribute("aria-label", "Reactions");
            reactionPicker = document.createElement("div");
            reactionPicker.className = "reaction-picker";
            reactionPicker.hidden = true;
            reactionPicker.setAttribute("role", "group");
            reactionPicker.setAttribute("aria-label", "Choose a reaction");
            for (const emoji of ALLOWED_REACTIONS) {
                const option = document.createElement("button");
                option.type = "button";
                option.className = "reaction-option";
                option.dataset.emoji = emoji;
                option.setAttribute("aria-label", `React with ${emoji}`);
                option.textContent = emoji;
                option.addEventListener("click", () => {
                    reactionPicker.hidden = true;
                    void toggleReaction(message, emoji, reactionBar, reactionPicker);
                });
                reactionPicker.append(option);
            }
            updateReactionsDisplay(message, reactionBar, reactionPicker);
            item.append(reactionBar);
        }
        const actions = document.createElement("div");
        actions.className = "message-actions";
        if (content) {
            actions.append(makeActionButton("#icon-reply", "Reply", () => {
                replyToMessage(content);
            }));
            if (role === "assistant" && id && window.oxygenReplyTools?.validSource()) {
                const saveNote = makeActionButton("#icon-sidebar-space-stack", "Save reply to Space", event => {
                    window.oxygenReplyTools.reviewNote(content, event.currentTarget);
                });
                saveNote.dataset.saveNote = "";
                actions.append(saveNote);
            }
            actions.append(makeActionButton("#icon-copy", "Copy", (event) => {
                void copyMessageText(content, event.currentTarget);
            }));
            actions.append(makeActionButton("#icon-share", "Share", () => {
                openShareDialog(content);
            }));
        }
        if (typeof id === "number" && reactionPicker) {
            if (role === "assistant") {
                for (const [emoji,icon,label] of [["👍","up","Good response"],["👎","down","Bad response"]]) {
                    const vote = makeActionButton("#icon-"+icon, label, () =>
                        toggleReaction(message, emoji, reactionBar, reactionPicker));
                    vote.dataset.vote = emoji;
                    vote.setAttribute("aria-pressed", String(Boolean(message.reactions?.includes(emoji))));
                    actions.append(vote);
                }
            }
            const reactBtn = makeActionButton("#icon-react", "React", () => {
                const open = !reactionPicker.hidden;
                reactionPicker.hidden = open;
                reactBtn.setAttribute("aria-expanded", String(!open));
            });
            reactBtn.setAttribute("aria-expanded", "false");
            actions.append(reactBtn);
        }
        if (role === "user") {
            if ((message.versionCount || 1) > 1 && id) {
                const versions = document.createElement("button");
                versions.type = "button";
                versions.className = "message-version-nav";
                versions.dataset.promptVersions = String(id);
                versions.setAttribute("aria-label", "See versions");
                versions.textContent = "Versions " + (message.activeVersion || 1) + " / " + message.versionCount;
                versions.addEventListener("click", () => window.oxygenReplyTools?.previewVersions(message,versions));
                actions.append(versions);
            }
            const key = id ?? `idx-${index}`;
            actions.append(makeActionButton("#icon-edit", "Edit", () => {
                openInlineEdit(item, {
                    key,
                    initialText: content,
                    attachments,
                    onSubmit: (nextText) => {
                        submitTextTurn({
                            id: crypto.randomUUID(),
                            message: nextText,
                            attachments: [],
                            files: [],
                            displayAttachments: attachments || [],
                            reuseAttachmentsFrom: id ?? null,
                            editMessageId: id ?? null,
                        });
                    },
                });
            }));
        }
        if (role === "assistant") {
            window.assistantActions?.(actions, content, index);
            if (activeThreadId !== "dot") groupResponseActions(actions,message);
        }
        if (role==="user" && activeThreadId!=="dot") groupUserMessageActions(actions);
        if (actions.children.length) {
            item.append(actions);
        }
        if (reactionPicker) {
            item.append(reactionPicker);
        }
    }
    return item;
}

function formatChatTimestamp(iso) {
    if (!iso) {
        return "";
    }
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) {
        return "";
    }
    const now = new Date();
    const todayKey = now.toDateString();
    const yest = new Date(now);
    yest.setDate(now.getDate() - 1);
    const timePart = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(date);
    if (date.toDateString() === todayKey) {
        return `Today ${timePart}`;
    }
    if (date.toDateString() === yest.toDateString()) {
        return `Yesterday ${timePart}`;
    }
    const dayPart = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(date);
    return `${dayPart}, ${timePart}`;
}

function showHistory(messages) {
    visibleMessages = messages;
    for (const {requestId} of messages) {
        if (requestId) {
            pendingTextTurns.delete(requestId);
        }
    }
    const rendered = messages.map(messageElement);
    const byPosition = new Map();
    for (const card of savedCallCards) {
        const position = Math.min(card.after, rendered.length);
        if (!byPosition.has(position)) {
            byPosition.set(position, []);
        }
        byPosition.get(position).push(callEndedCard(card));
    }
    const items = [...(byPosition.get(0) || [])];
    let lastStampMs = 0;
    rendered.forEach((item, index) => {
        const msg = messages[index];
        if (msg?.role === "user" && msg.createdAt) {
            const ms = Date.parse(msg.createdAt);
            if (Number.isFinite(ms) && (!lastStampMs || ms - lastStampMs >= 15 * 60 * 1000)) {
                const stampLabel = formatChatTimestamp(msg.createdAt);
                if (stampLabel) {
                    const tsEl = document.createElement("li");
                    tsEl.className = "message-timestamp";
                    tsEl.textContent = stampLabel;
                    items.push(tsEl);
                    lastStampMs = ms;
                }
            }
        }
        items.push(item, ...(byPosition.get(index + 1) || []));
    });
    for (const turn of pendingTextTurns.values()) {
        items.push(pendingMessage(turn));
        if (turn.state === "sending" || turn.state === "queued") {
            const preview = document.createElement("li");
            preview.className = "message assistant";
            preview.dataset.streamingTurn = turn.id;
            const author = document.createElement("strong");
            author.textContent = assistantName;
            const body = document.createElement("div");
            body.className = "message-body";
            if (turn.streamingText) {
                body.append(renderMarkdown(turn.streamingText));
            } else {
                const thinking = document.createElement("p");
                thinking.textContent = "Thinking…";
                body.append(thinking);
            }
            preview.append(author, body);
            items.push(preview);
        }
    }
    messageList.replaceChildren(...items);
    window.oxygenReplyTools?.refresh(messages, rendered);
    const lastVisible = rendered[rendered.length - 1];
    if (lastVisible && lastVisible.classList.contains("user") && !pendingTextTurns.size) {
        const delivered = document.createElement("li");
        delivered.className = "delivered-note";
        delivered.textContent = "Delivered";
        messageList.append(delivered);
    }
    const isEmptyOxygenHome = items.length === 0 && !projectDraftBlocked() && (activeThreadId === "__draft__" || activeThreadId === "__temp__");
    document.body.classList.toggle("is-empty-home", isEmptyOxygenHome);
    const homeHero = document.querySelector("#home-hero");
    const homeHeroTitle = document.querySelector("#home-hero-title");
    const homeHeroSub = document.querySelector("#home-hero-sub");
    const homeSuggest = document.querySelector("#home-suggestions");
    if (homeHero) {
        homeHero.hidden = !isEmptyOxygenHome;
    }
    if (homeSuggest) {
        homeSuggest.hidden = !isEmptyOxygenHome;
    }
    if (isEmptyOxygenHome && homeHeroTitle) {
        if (activeThreadId === "__temp__") {
            homeHeroTitle.textContent = "Temporary chat";
            if (homeHeroSub) {
                homeHeroSub.textContent = "Messages here stay private and are not saved to history or memory.";
                homeHeroSub.hidden = false;
            }
        } else {
            homeHeroTitle.textContent = (typeof workMode !== "undefined" && workMode === "work")
                ? "What should we work on?"
                : "Where should we begin?";
            if (homeHeroSub) {
                homeHeroSub.hidden = true;
            }
        }
    }
    const dotIntro = document.querySelector("#dot-intro");
    const isDot = activeThreadId === "dot";
    const dotHistoryMessage = document.querySelector("#dot-history-message");
    const awaitingDotHistory = isDot && items.length === 0 && dotHistoryState !== "confirmed";
    dotHistoryMessage.hidden = !awaitingDotHistory;
    dotHistoryMessage.textContent = dotHistoryMessage.hidden ? "" : dotHistoryState === "unavailable"
        ? "Could not load your TOD conversation. Reopen TOD to try again." : "Loading conversation…";
    dotIntro.hidden = items.length > 0 || !isDot || dotHistoryState !== "confirmed";
    empty.hidden = items.length > 0 || isEmptyOxygenHome || isDot || savedRouteBlocked();
    const savedStatus=document.querySelector("#saved-history-status");
    savedStatus.hidden=!savedRouteBlocked();
    const awaitingProject=projectDraftBlocked();
    savedStatus.querySelector("span").textContent=awaitingProject?(projectDraftState==="unavailable"?
        "Could not open this project. Retry or start a new chat.":"Loading project…"):
        savedHistoryState==="unavailable"?"Could not load this conversation.":"Loading chat…";
    savedStatus.querySelector("button").hidden=awaitingProject?projectDraftState!=="unavailable":savedHistoryState!=="unavailable";
    window.syncShell?.();
    conversation.scrollTop = conversation.scrollHeight;
    syncScrollBottom();
    syncSendButton();
    syncSendRecovery();
}

function syncScrollBottom() {
    if (!scrollBottomBtn) {
        return;
    }
    const distance = conversation.scrollHeight - conversation.scrollTop - conversation.clientHeight;
    scrollBottomBtn.hidden = distance < 72;
}

conversation?.addEventListener("scroll", syncScrollBottom);
scrollBottomBtn?.addEventListener("click", () => {
    conversation.scrollTo({ top: conversation.scrollHeight, behavior: "smooth" });
});

function pendingMessage(turn) {
    const shownAttachments = turn.attachments?.length ? turn.attachments : (turn.displayAttachments || []);
    const item = messageElement({role: "user", content: turn.message, attachments: shownAttachments});
    item.dataset.pendingTurn = turn.id;
    const status = document.createElement("p");
    status.className = "turn-status";
    status.setAttribute("role", "status");
    if (turn.state === "queued") {
        status.textContent = "Queued";
    } else if (turn.state === "sending") {
        status.textContent = turn.work ? (turn.workStatus || "Queued") : "Sending…";
    } else if (turn.state === "stopped") {
        status.textContent = turn.error || "Stopped.";
    } else {
        status.classList.add("error");
        status.textContent = turn.error || "Send failed.";
    }
    item.append(status);
    if (turn.state === "failed" || turn.state === "stopped") {
        const actions = document.createElement("div");
        actions.className = "reply-actions";
        const retry = document.createElement("button");
        retry.type = "button";
        retry.dataset.providerRetry = "";
        retry.textContent = pendingTextRetryLabel(turn);
        retry.addEventListener("click", () => {
            if (activeSendingTurn() || readingFiles) {
                showTurnStatus("Wait for the current turn or press Stop first.");
            } else if (turn.state === "failed" || turn.state === "stopped") {
                submitTextTurn(turn);
            }
        });
        const edit = document.createElement("button");
        edit.type = "button";
        edit.textContent = "Edit";
        edit.addEventListener("click", () => {
            openInlineEdit(item, {
                key: `pending-${turn.id}`,
                initialText: turn.heldCapacityEdit||heldEditForOriginalTurn(turn)?.heldEdit||turn.message,
                attachments: shownAttachments,
                retainOnRefusal:true,
                onCancel:()=>forgetHeldSharedEdit(turn.id),
                onSubmit: (nextText,rawText) => {
                    const replacement={...turn,id:crypto.randomUUID(),message:nextText,
                        state:undefined,error:"",controller:null,heldCapacityEdit:undefined};
                    const admitted=submitTextTurn(replacement,()=>rememberHeldSharedEdit(turn,rawText)
                        ?" Your unsent edited text can also be recovered when you return to this chat."
                        :" Your edited text is still here; browser recovery could not be saved.",turn,rawText);
                    if(!admitted)return false;
                    // Admission has succeeded: only now retire the original
                    // card and its local draft. A genuine new shared attempt
                    // gets its own existing recovery ID, not the old receipt.
                    pendingTextTurns.delete(turn.id);
                    if(replacement.sharedDemo){
                        // Replace the old recovery atomically in the same
                        // bounded browser record write after admission.
                        if(!rememberSendRecovery(replacement,rawText,turn.id))forgetHeldSharedEdit(turn.id);
                    }else forgetHeldSharedEdit(turn.id);
                    showHistory(visibleMessages);
                    return true;
                },
            });
        });
        actions.append(retry, edit);
        if (turn.message) {
            const copy = document.createElement("button");
            copy.type = "button";
            copy.textContent = "Copy";
            copy.addEventListener("click", (event) => {
                void copyMessageText(turn.message, event.currentTarget);
            });
            actions.append(copy);
        }
        item.append(actions);
    }
    return item;
}

function formatCallDuration(seconds) {
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

// The existing server returns null both when no recap could be generated
// and when there were no completed exchanges. Do not silently hide a missing
// recap after a completed voice turn or claim a specific provider failure.
function callRecapStatus({voice, recap, recapPending}) {
    if (recap) return recap;
    if (recapPending) return "Summarizing…";
    return voice > 0 ? "Call summary unavailable. Open the transcript to review saved turns." : "";
}

function renderCallRecap(element, card) {
    const status = callRecapStatus(card);
    element.hidden = !status;
    element.textContent = status;
}

function callEndedCard({session, duration, voice, typed, recap, recapPending}) {
    if (callCardNodes.has(session)) {
        return callCardNodes.get(session);
    }
    const card = document.createElement("li");
    card.className = "call-ended";
    card.dataset.callSession = session;
    card.tabIndex = 0;
    card.setAttribute("role", "button");
    card.setAttribute("aria-label", `Call ended, ${formatCallDuration(duration)}, open transcript`);

    const head = document.createElement("div");
    head.className = "call-ended-head";
    const phoneSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    phoneSvg.setAttribute("class", "ui-icon");
    phoneSvg.setAttribute("aria-hidden", "true");
    const phoneUse = document.createElementNS("http://www.w3.org/2000/svg", "use");
    phoneUse.setAttribute("href", "#icon-phone");
    phoneSvg.append(phoneUse);

    const elapsed = document.createElement("time");
    elapsed.dateTime = `PT${duration}S`;
    elapsed.textContent = formatCallDuration(duration);
    const label = document.createElement("strong");
    label.textContent = "Call ended";
    head.append(phoneSvg, label, " · ", elapsed);

    const chevSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    chevSvg.setAttribute("class", "ui-icon call-ended-chevron");
    chevSvg.setAttribute("aria-hidden", "true");
    const chevUse = document.createElementNS("http://www.w3.org/2000/svg", "use");
    chevUse.setAttribute("href", "#icon-chevron-right");
    chevSvg.append(chevUse);

    const recapText = document.createElement("p");
    recapText.className = "call-recap";
    recapText.dir = "auto";
    recapText.setAttribute("aria-label", "Call recap");
    recapText.setAttribute("aria-live", "polite");
    renderCallRecap(recapText, {voice, recap, recapPending});

    card.append(head, chevSvg, recapText);
    const open = () => {
        if (typeof openCallTranscript === "function") {
            void openCallTranscript(session);
        }
    };
    card.addEventListener("click", open);
    card.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            open();
        }
    });
    callCardNodes.set(session, card);
    return card;
}

function setCallCards(cards) {
    const bySession = new Map(savedCallCards.map((card) => [card.session, card]));
    let added = false;
    for (const card of cards) {
        const previous = bySession.get(card.session);
        if (previous && !previous.recapPending && card.recapPending) {
            continue;
        }
        added ||= !previous;
        bySession.set(card.session, card);
        const recap = callCardNodes.get(card.session)?.querySelector(".call-recap");
        if (recap && callRecapStatus(card) !== callRecapStatus(previous || {})) {
            renderCallRecap(recap, card);
        }
    }
    savedCallCards = [...bySession.values()].sort((left, right) => left.order - right.order);
    if (added) {
        showHistory(visibleMessages);
    }
    scheduleRecapPoll();
}

function scheduleRecapPoll() {
    if (pollingCallRecaps || !savedCallCards.some((card) => card.recapPending)) {
        return;
    }
    pollingCallRecaps = true;
    setTimeout(async () => {
        const generation = assistantGeneration;
        try {
            if (savedCallCards.some((card) => card.recapPending)) {
                const thread = activeThreadId, epoch = threadEpoch;
                const owner = window.account?.storageKey, context = window.account?.sessionContext;
                const data = await request(`/api/calls?thread=${encodeURIComponent(thread)}`);
                if (thread === activeThreadId && epoch === threadEpoch && generation === assistantGeneration &&
                    owner === window.account?.storageKey && context === window.account?.sessionContext && !workspaceSessionBlocked) {
                    setCallCards(data.calls);
                }
            }
        } catch {
            // The saved card stays visible if a status check fails.
        } finally {
            pollingCallRecaps = false;
            scheduleRecapPoll();
        }
    }, 1500);
}
function showTurnStatus(message, error = false) {
    turnStatus.textContent = message;
    turnStatus.classList.toggle("error", error);
}
function showSharedTodChoice() {
    // The already-reviewed shared demo is ordinary-chat only. Do not
    // send the current draft to a different recipient or auto-select a key.
    showTurnStatus("Qwen’s shared free demo is for ordinary chat. For TOD, explicitly select a compatible connected model. Free access depends on its provider limits.",true);
    const picker=document.querySelector("#composer-model-pill");
    if(!picker||picker.disabled||picker.hidden)return;
    const action=document.createElement("button");
    action.type="button";action.className="turn-model-action";action.textContent="Choose model";
    action.addEventListener("click",event=>{if(!event.isTrusted||picker.disabled||picker.hidden)return;picker.click();});
    turnStatus.append(" ",action);
}

// Clipboard content stays in-memory with this draft until the normal Send path.
const pastedFiles = new WeakMap();
const PASTE_LIMIT = 10000, PASTE_CONTEXT_LIMIT = 16000;
input.addEventListener("paste", event => {
    const clip = event.clipboardData;
    if (event.defaultPrevented || !clip || clip.files.length || !clip.types.includes("text/plain") ||
        composing || event.isComposing || readingFiles || !chatReady || input.readOnly || input.disabled) return;
    const raw = clip.getData("text/plain");
    if (raw.length <= PASTE_LIMIT) return;
    // The composer limit is in UTF-16 units, as enforced by textarea.maxLength.
    // Check before allocating a File or walking an unbounded paste.
    const tooLarge=()=>{
        event.preventDefault();
        showTurnStatus("This paste will not fit back in the message. Paste a smaller section or attach a text file instead. Your draft was not changed.",true);
    };
    if (raw.length > input.maxLength * 2) return tooLarge();
    const text = raw.replace(/\r\n?/g,"\n");
    const points = Array.from(text).length;
    if (points <= PASTE_LIMIT) return;
    const start = input.selectionStart, end = input.selectionEnd;
    if (input.value.length - (end-start) + text.length > input.maxLength) return tooLarge();
    // Preserve native direct paste when otherwise a single extracted file would
    // clip text. Never silently discard the suffix or bypass the server limits.
    if (points > PASTE_CONTEXT_LIMIT || new TextEncoder().encode(text).length > 48*1024) {
        showTurnStatus("Using the text field to keep this entire paste; it exceeds the automatic attachment limit.");
        return;
    }
    event.preventDefault();
    let n=1, filename="Pasted text.txt";
    while(selectedFiles.some(f=>f.name===filename))filename="Pasted text ("+(++n)+").txt";
    const file=new File([text],filename,{type:"text/plain;charset=utf-8"});
    try{validateFiles([...selectedFiles,file]);}catch(error){return showTurnStatus(error.message+" Your draft was not changed.",true);}
    pastedFiles.set(file,{thread:activeThreadId,epoch:threadEpoch,before:input.value,start,end});
    selectedFiles=[...selectedFiles,file];
    renderAttachments();syncSendButton();
    showTurnStatus("Pasted text attached in this draft only. Nothing is uploaded until Send.");
});

function addPasteRestore(item, file) {
    const saved=pastedFiles.get(file);
    if(!saved || saved.epoch!==threadEpoch || saved.thread!==activeThreadId)return;
    const undo=document.createElement("button");
    undo.type="button";undo.className="restore-paste";undo.textContent="Show in text field";
    undo.setAttribute("aria-label","Show "+file.name+" in text field");
    undo.disabled=readingFiles;
    undo.onclick=async()=>{
        undo.disabled=true;
        try{
            const text=await file.text();
            if(saved.epoch!==threadEpoch || saved.thread!==activeThreadId || !selectedFiles.includes(file) ||
               readingFiles || !chatReady || input.readOnly || input.disabled || composing)return;
            // Unchanged draft: replace the original highlighted range. With
            // intervening edits, keep all existing text and insert at the caret.
            const same=input.value===saved.before;
            const start=same?saved.start:input.selectionEnd,end=same?saved.end:start;
            if(input.value.length-(end-start)+text.length>input.maxLength){
                showTurnStatus("Make room in the message first. The full paste is still attached.",true);
                return;
            }
            selectedFiles=selectedFiles.filter(f=>f!==file);pastedFiles.delete(file);
            input.setRangeText(text,start,end,"end");
            input.dispatchEvent(new Event("input",{bubbles:true}));
            renderAttachments();syncSendButton();input.focus();
            showTurnStatus("The paste is back in the text field.");
        }catch{showTurnStatus("Could not restore the paste. It is still attached.",true);}
        finally{if(undo.isConnected)undo.disabled=readingFiles;}
    };
    item.append(undo);
}

function renderAttachments() {
    if(selectedFiles.length)clearPrivateReviewedDraft();
    attach.disabled = readingFiles;
    attachmentArea.hidden = selectedFiles.length === 0;
    if (readingFiles) {
        setAttachmentMenu(false);
    }
    attachmentList.replaceChildren(...selectedFiles.map((file, index) => {
        const item = document.createElement("li");
        const name = document.createElement("span");
        name.textContent = file.name;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "×";
        remove.setAttribute("aria-label", `Remove ${file.name}`);
        remove.title = `Remove ${file.name}`;
        remove.disabled = readingFiles;
        remove.addEventListener("click", () => {
            selectedFiles.splice(index, 1);
            renderAttachments();
            syncSendButton();
            (attachmentList.children[index]?.querySelector("button") || attach).focus();
        });
        if (/^image\/(png|jpeg|gif|webp|bmp)$/.test(file.type)) {
            // Never decode unchecked local image bytes implicitly at selection.
            // A private image preview is created only after the device worker
            // validates its container, dimensions and frame count.
            const badge=document.createElement("span");badge.className="draft-image-badge";
            badge.textContent="Image";badge.setAttribute("aria-hidden","true");item.append(badge);
        }
        item.append(name);
        addPasteRestore(item,file);
        item.append(remove);
        return item;
    }));
    resizeComposer();
}

function validateFiles(files) {
    if (files.length > ATTACHMENT_LIMIT) {
        throw new Error(`Attach up to ${ATTACHMENT_LIMIT} files per message.`);
    }
    for (const file of files) {
        if (!file.name || file.name.length > 160 || /[\\/:\u0000-\u001f\u007f-\u009f]/.test(file.name)) {
            throw new Error("Use a short filename without path characters.");
        }
        if (/\.(doc|xls|ppt)$/i.test(file.name)) {
            throw new Error(`Legacy ${file.name.slice(file.name.lastIndexOf("."))} files are not supported. Save as .docx, .xlsx, .pptx, or .pdf.`);
        }
        if (!SUPPORTED_ATTACHMENT_EXT.test(file.name)) {
            throw new Error(`Unsupported file format for ${file.name}.`);
        }
        if (file.size <= 0) {
            throw new Error(`${file.name} is empty.`);
        }
        if (file.size > ATTACHMENT_UPLOAD_BYTES) {
            throw new Error(`${file.name} exceeds the ${workspaceUploadLimitText()} limit.`);
        }
    }
}

async function loadAttachments(files, signal) {
    const temporary = activeThreadId === "__temp__";
    validateFiles(files);
    const extracted = [];
    for (const file of files) {
        if (signal.aborted) throw new DOMException("Read cancelled", "AbortError");
        const response = await workspaceFetch("/api/attachments", {
            signal,
            method: "POST",
            headers: {
                "Content-Type": "application/octet-stream",
                "X-File-Name": encodeURIComponent(file.name),
                ...(!temporary ? {"X-Chat-Upload":"1"} : {}),
                ...(temporary ? {"X-Temporary": "1"} : {}),
            },
            body: file,
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(data.error || `Could not read ${file.name}.`);
        }
        extracted.push({
            name: data.name,
            content: data.content,
            ...(data.blobId ? { blobId: data.blobId } : {}),
        });
    }
    return extracted;
}

function clearAttachments() {
    selectedFiles = [];
    renderAttachments();
}

function restoreChatDraft({ message, files }) {
    if (message) {
        input.value = input.value ? `${message}\n${input.value}` : message;
    }
    if (files.length) {
        selectedFiles = [...files, ...selectedFiles];
        renderAttachments();
    }
    resizeComposer();
}

function setAttachmentMenu(open) {
    attachmentMenu.hidden = !open;
    attach.setAttribute("aria-expanded", String(open));
    if (!open) window.resetAdditionalTools?.();
    if (open) {
        window.resetAdditionalTools?.();
        window.syncAttachmentChoices?.();
        const editRow=document.querySelector("#menu-edit-file");
        if(editRow)editRow.hidden=!window.fileEditCopyAllowed?.()||activeThreadId==="__temp__";
        window.syncComposerConnectorRows?.();
        window.fitTools?.(attachmentMenu);
        attachmentMenu.scrollTop = 0;
        attachmentMenu.querySelector("button:not([hidden]):not(:disabled)")?.focus({preventScroll:true});
    }
}

// Explicit on-device audio-file transcription. Never routes an existing
// attachment through a different processor or sends raw audio to this server.
function pcmWaveTo16k(buffer,metadata=null) {
    const v = new DataView(buffer), n = v.byteLength;
    const tag = off => String.fromCharCode(...new Uint8Array(buffer, off, 4));
    const bad = () => { throw Error("Choose an uncompressed 16-bit PCM WAV, mono or stereo, 8–48 kHz and up to 60 seconds."); };
    if (n < 44 || n > 12*1024*1024 || tag(0)!=="RIFF" || tag(8)!=="WAVE" || v.getUint32(4,true)!==n-8) bad();
    let fmt=null,data=null,off=12,chunks=0;
    while (off+8<=n && ++chunks<=64) {
        const kind=tag(off), len=v.getUint32(off+4,true), start=off+8,end=start+len;
        if(end>n || end+(len&1)>n)bad();
        if(kind==="fmt "){
            if(fmt||len!==16||v.getUint16(start,true)!==1||v.getUint16(start+14,true)!==16)bad();
            const ch=v.getUint16(start+2,true),rate=v.getUint32(start+4,true);
            if(![1,2].includes(ch)||rate<8000||rate>48000||v.getUint16(start+12,true)!==ch*2||v.getUint32(start+8,true)!==rate*ch*2)bad();
            fmt={ch,rate};
        }else if(kind==="data"){
            if(data||!len)bad();data={start,len};
        }
        off=end+(len&1);
    }
    if(off!==n||!fmt||!data||data.len%(2*fmt.ch)!==0)bad();
    const frames=data.len/(fmt.ch*2), ratio=fmt.rate/16000;
    if(frames>60*fmt.rate||frames<fmt.rate*.1)bad();
    const pcm=new Float32Array(Math.floor(frames/ratio));
    const value=i=>{let total=0;for(let c=0;c<fmt.ch;c++)total+=v.getInt16(data.start+(i*fmt.ch+c)*2,true);return total/(32768*fmt.ch);};
    // Downsample by a bounded weighted box for alias reduction; interpolate
    // the slower rates. Memory stays below 60s mono float32 output.
    for(let j=0;j<pcm.length;j++){
        const lo=j*ratio;
        if(ratio<=1){const a=Math.floor(lo),b=Math.min(frames-1,a+1),f=lo-a;pcm[j]=(1-f)*value(a)+f*value(b);}
        else{
            const hi=Math.min(frames,(j+1)*ratio);let sum=0;
            for(let i=Math.floor(lo);i<Math.ceil(hi);i++){
                if(i>=frames)break;sum+=value(i)*Math.max(0,Math.min(hi,i+1)-Math.max(lo,i));
            }
            pcm[j]=Math.max(-1,Math.min(1,sum/(hi-lo)));
        }
    }
    if(metadata&&typeof metadata==="object"){metadata.rate=fmt.rate;metadata.channels=fmt.ch;metadata.frames=frames;metadata.duration=frames/fmt.rate;}
    return pcm;
}
// Explicit direct CSV/TSV/JSON/XLSX conversion, independent of chat inference.
window.openTableConverter=()=> {
    if (!(window.account?.hostedOwnerRouterKey===true || window.account?.publicLocalTableTools===true ||
        (!window.account?.referenceCatalog && window.account?.localTextBYOK===true))) return;
        setAttachmentMenu(false);
        const dlg=document.createElement("dialog");
        dlg.className="settings-dialog";
        dlg.setAttribute("aria-label","Convert table file");
        const title=document.createElement("h2");
        title.textContent="Convert table file";
        const note=document.createElement("p");
        note.textContent="Select one CSV, TSV, JSON record array or single-sheet XLSX (up to 2 MiB). This sends the selected file to your workspace server for conversion, not to any AI provider. Formula cells and external workbook links are unsupported.";
        const file=document.createElement("input");
        file.type="file"; file.accept=".csv,.tsv,.json,.xlsx"; file.setAttribute("aria-label","Choose table file");
        const target=document.createElement("select");
        target.setAttribute("aria-label","Output format");
        for(const [value,label] of [["xlsx","Excel (.xlsx)"],["csv","CSV"],["tsv","TSV"],["json","JSON records"],["summary","Summary (.json)"]]){
            const option=document.createElement("option");option.value=value;option.textContent=label;target.append(option);
        }
        const status=document.createElement("p");status.setAttribute("role","status");
        const approve=document.createElement("button");approve.type="button";approve.textContent="Convert and download";
        const close=document.createElement("button");close.type="button";close.textContent="Close";
        const abort=new AbortController();
        close.addEventListener("click",()=>dlg.close());
        dlg.addEventListener("close",()=>{abort.abort();dlg.remove();attach.focus();},{once:true});
        approve.addEventListener("click",async()=>{
            const selected=file.files?.[0], source=selected?.name.split(".").pop().toLowerCase(), dest=target.value;
            if(!selected || !["xlsx","csv","tsv","json"].includes(source) || selected.size<1 || selected.size>2*1024*1024 || source===dest){
                status.textContent="Choose one valid file up to 2 MiB and a different output.";return;
            }
            approve.disabled=file.disabled=target.disabled=true;status.textContent="Converting…";
            try{
                const response=await workspaceFetch("/api/table/convert",{method:"POST",body:selected,signal:abort.signal,headers:{
                    "Content-Type":"application/octet-stream","X-Oxygen-Table-Consent":"1",
                    "X-Oxygen-Table-Source":source,"X-Oxygen-Table-Target":dest}});
                if(!response.ok){let payload={};try{payload=await response.json();}catch{}throw new Error(payload.error || "Conversion unavailable.");}
                const data=await response.blob();
                if(!data.size || data.size>2*1024*1024 || abort.signal.aborted)throw new Error("No valid conversion output.");
                const url=URL.createObjectURL(data),link=document.createElement("a");
                link.href=url;link.download=dest==="summary"?"table-summary.json":"converted-table."+dest;
                link.hidden=true;dlg.append(link);link.click();link.remove();
                setTimeout(()=>URL.revokeObjectURL(url),30000);
                status.textContent="Download started.";
            }catch(exc){if(!abort.signal.aborted)status.textContent=exc.message || "Conversion unavailable.";}
            finally{approve.disabled=file.disabled=target.disabled=false;}
        });
        dlg.append(title,note,file,target,status,approve,close);document.body.append(dlg);dlg.showModal();file.focus();
};

attach.addEventListener("click", () => setAttachmentMenu(attachmentMenu.hidden));
attachFiles.addEventListener("click", () => {
    setAttachmentMenu(false);
    attach.focus();
    attachmentPicker.click();
});
attachmentControl.addEventListener("keydown", (event) => {
    if (event.target === attach && event.key === "ArrowDown" && attachmentMenu.hidden) {
        event.preventDefault();
        setAttachmentMenu(true);
        return;
    }
    if (!attachmentMenu.hidden && ["ArrowDown","ArrowUp","Home","End"].includes(event.key)) {
        const items = [...attachmentMenu.querySelectorAll("button:not(:disabled):not([hidden])")].filter(item=>!item.closest("[hidden]"));
        if (!items.length) return;
        event.preventDefault();
        const i = items.indexOf(document.activeElement);
        const to = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 :
            (i + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        items[to].focus({preventScroll:true});
        items[to].scrollIntoView({block:"nearest",inline:"nearest"});
        return;
    }
    if (event.key === "Escape" && !attachmentMenu.hidden) {
        event.preventDefault();
        setAttachmentMenu(false);
        attach.focus();
    }
});
attachmentControl.addEventListener("focusout", (event) => {
    if (!attachmentControl.contains(event.relatedTarget)) {
        setAttachmentMenu(false);
    }
});
document.addEventListener("pointerdown", (event) => {
    if (!attachmentControl.contains(event.target)) {
        setAttachmentMenu(false);
    }
});
function appendDraftFiles(chosen) {
    // Without a model, only bounded local tool selections are allowed.
    // Ordinary provider-backed attachment sends remain disabled.
    const localTable=!chatReady&&currentClockScope()&&activeThreadId!=="__temp__"&&window.tableDeviceAllowed?.()&&
        !selectedFiles.length&&chosen.length===1&&window.tableDeviceName?.(chosen[0].name);
    const pair=[...selectedFiles,...chosen];
    const localCompare=!chatReady&&window.textCompareAllowed?.()&&window.textCompareSelection?.(pair);
    const localDocx=!chatReady&&window.docxDeviceAllowed?.()&&pair.length===1&&window.docxDeviceLocal?.(pair[0]);
    const localPptx=!chatReady&&window.pptxDeviceAllowed?.()&&pair.length===1&&window.pptxDeviceLocal?.(pair[0]);
    const localImage=!chatReady&&window.keylessImageSelection?.(pair);
    const localPdf=!chatReady&&window.keylessPdfSelection?.(pair);
    const localCombine=!chatReady&&window.tableCombineSelection?.(pair);
    const localImagePdf=!chatReady&&window.imagePdfComposerSelection?.(pair,composerCommand());
    const localSpeechFile=!chatReady&&window.speechFileSelection?.(pair);
    const localTextDocx=!chatReady&&window.textDocxSelection?.(pair);
    const localZip=!chatReady&&window.zipComposerSelection?.(pair,composerCommand());
    if (!chosen.length || assistantPaused || readingFiles || input.readOnly || input.disabled || window.delegatedTaskPending?.()) return;
    if(!chatReady&&!localTable&&!localCompare&&!localDocx&&!localPptx&&!localImage&&!localPdf&&!localCombine&&!localImagePdf&&!localSpeechFile&&!localTextDocx&&!localZip){
        if(window.keylessPdfSelectionIssue?.(pair))showTurnStatus("For private PDF extraction, choose exactly one nonempty PDF within the 5 MiB and current attachment limit. Your draft is retained.",true);
        else if(window.keylessImageSelectionIssue?.(pair))showTurnStatus("For on-device image edits, choose exactly one nonempty PNG, JPEG or WebP within the 8 MiB and current attachment limit. Your draft is retained.",true);
        return;
    }
    const files = [...selectedFiles, ...chosen];
    try {
        validateFiles(files);
        selectedFiles = files;
        renderAttachments();
        syncSendButton();
        showTurnStatus("");
    } catch (error) {
        showTurnStatus(error.message, true);
    }
}

// A file chooser is an asynchronous operation; the result belongs to the
// draft that actually opened it, never to whichever thread is later visible.
const draftPickerOrigin = () => ({thread:activeThreadId, epoch:threadEpoch, generation:assistantGeneration, paused:assistantPaused});
const matchesDraftPicker = origin => !origin.paused && !assistantPaused
    && origin.thread === activeThreadId && origin.epoch === threadEpoch
    && origin.generation === assistantGeneration;
let attachmentPickerOrigin = null;
attachmentPicker.addEventListener("click", () => {
    attachmentPickerOrigin = draftPickerOrigin();
});
attachmentPicker.addEventListener("cancel", () => {
    attachmentPickerOrigin = null;
});
attachmentPicker.addEventListener("change", () => {
    const chosen = [...attachmentPicker.files];
    attachmentPicker.value = "";
    const origin = attachmentPickerOrigin;
    attachmentPickerOrigin = null;
    if (origin && !matchesDraftPicker(origin)) return;
    window.noteTableCombineLocalFiles?.(chosen);
    window.noteTableJoinLocalFiles?.(chosen);
    window.noteImagePdfLocalFiles?.(chosen);
    window.noteImagePdfPagesLocalFiles?.(chosen);
    window.noteImagePdfJpegsLocalFiles?.(chosen);
    window.noteCsvXlsxLocalFiles?.(chosen);
    window.noteXlsxCsvLocalFiles?.(chosen);
    window.noteXlsxCellLocalFiles?.(chosen);
    window.noteSpeechFileLocalFiles?.(chosen);
    window.noteTextDocxLocalFiles?.(chosen);
    window.noteLineChartLocalFiles?.(chosen);
    window.noteTableDedupLocalFiles?.(chosen);
    window.noteTableTransformLocalFiles?.(chosen);
    window.noteTableGroupLocalFiles?.(chosen);
    window.noteOutlinePptxLocalFiles?.(chosen);
    window.notePptxLiteralLocalFiles?.(chosen);
    window.notePptxCellLocalFiles?.(chosen);
    window.noteDocumentSearchLocalFiles?.(chosen);
    window.noteZipLocalFiles?.(chosen);
    window.noteDocxParagraphEditLocalFiles?.(chosen);
    appendDraftFiles(chosen);
});

let quickPicker = null;
function chooseQuickAttachment(kind) {
    setAttachmentMenu(false);
    attach.focus({preventScroll:true});
    quickPicker?.remove();
    const picker = quickPicker = document.createElement("input");
    picker.type = "file";
    picker.hidden = true;
    picker.accept = "image/jpeg,image/png,image/webp,image/gif,image/bmp,.jpg,.jpeg,.png,.webp,.gif,.bmp";
    if (kind === "camera") picker.setAttribute("capture", "environment");
    else picker.multiple = true;
    const origin = draftPickerOrigin();
    const current = () => quickPicker === picker && matchesDraftPicker(origin);
    const remove = () => {
        if (quickPicker === picker) quickPicker = null;
        picker.remove();
    };
    picker.addEventListener("change", () => {
        const files = current() ? [...picker.files] : [];
        remove();
        appendDraftFiles(files);
    }, {once:true});
    picker.addEventListener("cancel", remove, {once:true});
    form.append(picker);
    try { picker.click(); }
    catch (error) {remove();showTurnStatus(error.message,true);}
}
window.addEventListener("threadchange", () => {
    const picker = quickPicker;
    quickPicker = null;
    picker?.remove();
    setAttachmentMenu(false);
});

function fitComposerToViewport() {
    const viewport = window.visualViewport;
    const root = document.documentElement;
    const narrow = matchMedia("(max-width: 42rem)").matches;
    const fitted = root.classList.contains("composer-viewport-fit");
    // iOS can pan the *visual* viewport while the layout viewport remains
    // full size. Keep the workspace aligned to both its height and its top,
    // including the brief period after blur before the keyboard slides away.
    const keyboardStillVisible = viewport && (innerHeight - viewport.height > 1 || viewport.offsetTop > 1);
    const shouldFit = narrow && !workspaceSessionBlocked && !chatRootEl.hidden &&
        viewport?.scale === 1 && Number.isFinite(viewport.height) && viewport.height > 0 &&
        Number.isFinite(viewport.offsetTop) &&
        (form.contains(document.activeElement) || (fitted && keyboardStillVisible));
    root.classList.toggle("composer-viewport-fit", Boolean(shouldFit));
    if (shouldFit) {
        root.style.setProperty("--chat-viewport", `${viewport.height}px`);
        root.style.setProperty("--chat-viewport-top", `${Math.max(0, viewport.offsetTop)}px`);
    } else {
        root.style.removeProperty("--chat-viewport");
        root.style.removeProperty("--chat-viewport-top");
    }
    resizeComposer();
}

window.visualViewport?.addEventListener("resize", fitComposerToViewport);
// The keyboard pan can occur in a scroll-only visualViewport event.
window.visualViewport?.addEventListener("scroll", () => {
    if (document.documentElement.classList.contains("composer-viewport-fit")) fitComposerToViewport();
});
window.addEventListener("resize", fitComposerToViewport);
form.addEventListener("focusin", fitComposerToViewport);
form.addEventListener("focusout", () => requestAnimationFrame(fitComposerToViewport));

// The one synthetic input event immediately emitted by explicit Add retains
// its exact marker. Every later edit, even one restoring identical bytes,
// revokes it. Capture runs before any recipient/Send preflight.
input.addEventListener("input",event=>{
    const m=privateReviewedDraft;if(!m)return;
    if(m.initial&&!event.isTrusted&&input.value===m.text&&!selectedFiles.length){m.initial=false;return;}
    clearPrivateReviewedDraft();
},true);
window.addEventListener("threadchange",clearPrivateReviewedDraft);
window.addEventListener("workspacecontextchange",clearPrivateReviewedDraft);
input.addEventListener("input",()=>{++sharedTextDraftEpoch;retireSharedTextRecheck();},true);
window.addEventListener("threadchange",retireSharedTextRecheck);
window.addEventListener("workspacecontextchange",retireSharedTextRecheck);
window.addEventListener("pagehide",retireSharedTextRecheck);
document.addEventListener("visibilitychange",()=>{if(document.hidden)retireSharedTextRecheck();});
input.addEventListener("input", resizeComposer);
input.addEventListener("input",syncSendButton);
input.addEventListener("input",syncSendRecovery);
input.addEventListener("compositionstart", () => {
    composing = true;
});

input.addEventListener("compositionend", () => {
    composing = false;
});

input.addEventListener("keydown", (event) => {
    // Some IMEs report 229 on the Enter that commits a composition.
    if (event.key !== "Enter" || (window.prefs?.sendShortcut === "Ctrl + Enter" && !event.ctrlKey && !event.metaKey) || event.shiftKey || composing || event.isComposing || event.keyCode === 229) {
        return;
    }
    event.preventDefault();
    if (activeSendingTurn()) {
        showTurnStatus("Wait for the reply or press Stop first.");
        return;
    }
    if (!event.repeat && !send.disabled) {
        form.requestSubmit();
    }
});

send.addEventListener("click", (event) => {
    if (activeSendingTurn()) {
        event.preventDefault();
        stopPendingTurn();
    }
});

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (activeSendingTurn()) {
        stopPendingTurn();
        return;
    }
    // Every ordinary/local send must wait for this reviewed task target,
    // including programmatic submission; task controls remain independent.
    if(window.delegatedTaskPending?.()){
        showTurnStatus("Wait for the separate task or cancel it first.",true);return;
    }
    if(activeCall?.localToolPilot || pendingCallSetup?.localId){
        showTurnStatus("End the private calculator call before sending typed chat or files. Your draft is unchanged.",true);return;
    }
    const epoch = threadEpoch;
    const rawMessage = composerCommand();
    const files = [...selectedFiles];
    // Explicit supported image imperatives remain local, even when the
    // currently selected chat model cannot receive files. Never run them
    // through provider consent, extraction or asset upload as a fallback.
    if(window.routeDelegatedTask?.(rawMessage,files))return;
    // An explicit mathematical derivative must never fall through to file
    // upload, provider sharing, voice or ordinary model execution on refusal.
    if(window.localDerivativeIntent?.(rawMessage)&&(localDerivativeDraft(rawMessage)!=="derive"||input.disabled||input.readOnly)){
        showTurnStatus("Use one bounded typed polynomial in an ordinary chat, without files or quotes. Nothing uploaded or sent to a model; your draft is retained.",true);return;
    }
    if(window.localIntegralIntent?.(rawMessage)&&(localIntegralDraft(rawMessage)!=="integrate"||input.disabled||input.readOnly)){
        showTurnStatus("Use one bounded typed polynomial in an ordinary chat, without files or quotes. Nothing uploaded or sent to a model; your draft is retained.",true);return;
    }
    const system=systemDecision(rawMessage);
    if(system.intent&&(localSystemDraft(rawMessage)!=="solve"||input.disabled||input.readOnly)){
        showSystemRefusal(system);return;
    }
    const matrix=matrixDecision(rawMessage);
    if(matrix.intent&&(localMatrixDraft(rawMessage)!=="solve"||input.disabled||input.readOnly)){
        showMatrixRefusal(matrix);return;
    }
    const stats=statsDecision(rawMessage);
    if(stats.intent&&(localStatsDraft(rawMessage)!=="solve"||input.disabled||input.readOnly)){
        showStatsRefusal(stats);return;
    }
    const probability=probabilityDecision(rawMessage);
    if(probability.intent&&(localProbabilityDraft(rawMessage)!=="solve"||input.disabled||input.readOnly)){
        showProbabilityRefusal(probability);return;
    }
    const polynomialPlot=localPolynomialPlotDraft(rawMessage);
    if(polynomialPlot){
        try{if(polynomialPlot!=="unavailable"&&window.routePolynomialPlot?.(rawMessage,files)===true)return;}catch{}
        showTurnStatus("Private polynomial plot unavailable. Reload before using it. No file or chat sent; your draft is retained.",true);return;
    }
    if(window.routeDeviceSpeechFile?.(rawMessage,files))return;
    if(window.routeDeviceTextDocx?.(rawMessage,files))return;
    if(window.routeDevicePptxCell?.(rawMessage,files))return;
    if(window.routeDevicePptxLiteral?.(rawMessage,files))return;
    if(window.routeDeviceOutlinePptx?.(rawMessage,files))return;
    if(window.routeDeviceDocumentSearch?.(rawMessage,files))return;
    if(window.routeDeviceImagePdf?.(rawMessage,files))return;
    if(window.routeDeviceImageEdit?.(rawMessage,files))return;
    if(window.routeDeviceImagePdfJpegs?.(rawMessage,files))return;
    if(window.routeDeviceImagePdfPages?.(rawMessage,files))return;
    if(window.routeDevicePdf?.(rawMessage,files))return;
    if(window.routeDeviceXlsxCell?.(rawMessage,files))return;
    if(window.routeDeviceXlsxCsv?.(rawMessage,files))return;
    if(window.routeDeviceCsvXlsx?.(rawMessage,files))return;
    if(window.routeDeviceLineChart?.(rawMessage,files))return;
    if(window.routeDeviceTableDedup?.(rawMessage,files))return;
    if(groupControllerAvailable()&&window.routeDeviceTableGroup(rawMessage,files))return;
    if(window.routeDeviceTableTransform?.(rawMessage,files))return;
    if(window.routeDeviceTableJoin?.(rawMessage,files))return;
    if(window.routeDeviceTableCombine?.(rawMessage,files))return;
    if(window.routeDeviceTableAnalysis?.(rawMessage,files))return;
    if(window.routeDeviceTextCompare?.(rawMessage,files))return;
    if(window.routeDeviceDocx?.(rawMessage,files))return;
    if(window.routeDevicePptx?.(rawMessage,files))return;
    if(window.routeDeviceZip?.(rawMessage,files))return;
    if(window.routeDeviceDocxParagraphEdit?.(rawMessage,files))return;
    // Unsupported explicit measurement requests must not fall through to
    // ordinary file reading, provider consent or a hidden model retry.
    const unit=unitDecision(rawMessage);
    if(unitCompound(rawMessage,unit)&&!files.length&&!activeReplyQuote){
        showTurnStatus(unitCompoundNotice,true);return;
    }
    if(unit?.intent&&(localUnitDraft(rawMessage)!=="convert"||input.disabled||input.readOnly)){
        showTurnStatus("Use one supported unit conversion in an ordinary typed chat, without files or quotes. Nothing uploaded or sent to a model; your draft is retained.",true);return;
    }
    // Recognize plain current-time/date before any model readiness, recipient
    // disclosure, provider context or upload path. No retry/fallback to model.
    const exactTool=selectExactTool(rawMessage);
    if(exactTool&&!files.length&&!activeReplyQuote&&
       !window.studyForThisTurn?.()&&!window.planForThisTurn?.()&&!handleCallText&&!activeCall&&!capture){
        if(!currentClockScope()||input.disabled||input.readOnly||readingFiles||composing){
            showTurnStatus(exactTool.label+" is available in an ordinary typed chat. No provider was used.",true);return;
        }
        const turn={id:crypto.randomUUID(),message:rawMessage,attachments:[],files:[],localClock:exactTool.kind==="localClock",localMath:exactTool.kind==="localMath",localDerivative:exactTool.kind==="localDerivative",localIntegral:exactTool.kind==="localIntegral",localUnit:exactTool.kind==="localUnit",localSystem:exactTool.kind==="localSystem",localMatrix:exactTool.kind==="localMatrix",localStats:exactTool.kind==="localStats",localProbability:exactTool.kind==="localProbability"};
        if(submitTextTurn(turn)){
            rememberSendRecovery(turn,rawMessage);
            window.clearPlanSelection?.();window.clearSentDraft?.();
            input.value="";clearReplyQuote();clearAttachments();resizeComposer();syncSendButton();
        }
        return;
    }
    // Only after every existing exact/private handler declines. A refusal
    // never authorizes reading attachments, offering provider consent,
    // creating a task, or executing another tool. Keep the original draft.
    const privateFileDecision=privateFileFallback(rawMessage,files);
    if(privateFileDecision){
        showTurnStatus(privateFileDecision==="group-unavailable"?
            "Group summary unavailable. Reload before preparing this local table. No file or chat sent; your draft and files are retained.":privateFileDecision==="unavailable"?
            "File safety check unavailable. Reload before sending selected files. No file or chat sent; your draft and files are retained.":
            "This local file action is not supported by the private tools. No file or chat sent; your draft and files are retained.",true);
        return;
    }
    if(unresolvedHeldDraftPromotion()){showUnresolvedHeldDraft();return;}
    // Reject before quote concatenation, task offers or attachment extraction/upload.
    if(sharedTextAttemptScope(rawMessage,activeThreadId,files,activeReplyQuote)&&!sharedTextCanSend()){
        showSharedTextHold(rawMessage,activeThreadId);return;
    }
    if(window.sharedDemoSelected()){
        if(!window.sharedDemoReady()){showTurnStatus("Qwen shared demo unavailable. Choose a model explicitly; your draft is retained.",true);return;}
        if(activeThreadId==="dot"){showSharedTodChoice();return;}
        if(!rawMessage || rawMessage.length>500 || files.length || activeReplyQuote || ["dot","__temp__"].includes(activeThreadId) ||
                (window.draftProject&&window.draftProject!=="General") || window.studyForThisTurn?.() || window.planForThisTurn?.()){
            showTurnStatus("Qwen free demo accepts only your current typed message (500 characters) in an ordinary chat. Remove files/quotes or choose another model.",true);return;
        }
    }
    const openRouter=window.personalProvider?.provider==="openrouter";
    const pilotName=({deepseek:"DeepSeek",anthropic:"Claude",groq:"Groq","openai-typed":"OpenAI","gemini-typed":"Google Gemini","openrouter-free-key":"OpenRouter free",agentrouter:"AgentRouter"})[window.personalProvider?.provider];
    const textOnly=window.sharedDemoSelected()||openRouter||Boolean(pilotName);
    const geminiContext=geminiContextForThread(activeThreadId);
    const providerAtUpload=textProviderRevision();
    if(geminiContext && files.some(file=>!/\.(txt|md|markdown|csv|tsv|json|log|pdf|docx|xlsx|pptx)$/i.test(file.name))){
        showTurnStatus("Document context supports readable text, PDF, Word, Excel and PowerPoint files only.",true);return;
    }
    if(textOnly && (activeReplyQuote || (files.length && !geminiContext) || window.planForThisTurn?.() === true)){
        showTurnStatus((pilotName?pilotName+" pilot":"OpenRouter free")+" sends only your current typed text. For file sharing, open + → More tools. Otherwise remove the quote/files or turn off Plan.",true);
        return;
    }
    if(geminiContext && !rawMessage){showTurnStatus("Enter a question about the selected document.",true);return;}
    if ((!rawMessage && !files.length) || send.disabled || composing) {
        return;
    }
    if (window.studyChanging?.()) {showTurnStatus("Wait for the Study setting to finish saving.");return;}
    if(window.sharedDemoSelected()&&!sharedDisclosureAccepted()){
        requestSharedRecipientReview();return;
    }
    const message = activeReplyQuote ? `> ${activeReplyQuote}\n\n${rawMessage}` : rawMessage;
    if (assistantPaused) {
        showTurnStatus("The assistant is paused. Choose Resume in Assistant actions.", true);
        return;
    }
    if (!textOnly && activeThreadId === "dot" && !files.length && !activeReplyQuote && window.offerDotTask?.(rawMessage)) return;
    const generation = assistantGeneration;
    const planOnly = window.planForThisTurn?.() === true;
    const owner = new AbortController();
    const viewAtRead = workspaceViewEpoch;
    const focusAtRead = focusIntentEpoch;
    activeDraftRead = owner;
    input.readOnly = true;
    readingFiles = true;
    if (files.length) {
        showTurnStatus("Reading attachments…");
    }
    syncSendButton();
    renderAttachments();
    try {
        const attachments = files.length ? await loadAttachments(files, owner.signal) : [];
        if (activeDraftRead !== owner || epoch !== threadEpoch || generation !== assistantGeneration || assistantPaused) {
            return;
        }
        if(providerAtUpload!==textProviderRevision() || geminiContext!==geminiContextForThread(activeThreadId)){
            showTurnStatus("Model connection or sharing consent changed. Review and send again.",true);return;
        }
        const turn={id:crypto.randomUUID(),message,attachments,files,planOnly};
        if (submitTextTurn(turn)) {
            if(!files.length&&!activeReplyQuote&&!handleCallText&&!activeCall)rememberSendRecovery(turn,rawMessage);
            window.clearPlanSelection?.();
            window.clearSentDraft?.();
            input.value = "";
            clearReplyQuote();
            clearAttachments();
            resizeComposer();
        }
    } catch (error) {
        if (activeDraftRead === owner) showTurnStatus(error.message, true);
    } finally {
        if (activeDraftRead === owner) {
            activeDraftRead = null;
            readingFiles = false;
            input.readOnly = false;
            renderAttachments();
            syncSendButton();
            // A slow read must not steal focus from another control or view.
            if (!files.length || (viewAtRead === workspaceViewEpoch && focusAtRead === focusIntentEpoch &&
                !document.hidden && !chatRootEl.hidden && !input.disabled)) input.focus();
        }
    }
});

function closeSidebarPopovers() {
    if (sidebarMoreMenu) {
        sidebarMoreMenu.hidden = true;
        sidebarMoreBtn?.setAttribute("aria-expanded", "false");
    }
    if (organizeMenu) {
        organizeMenu.hidden = true;
        recentsOrganizeBtn?.setAttribute("aria-expanded", "false");
        window.resetOrganizeSubmenu?.();
    }
    window.closeProjectSort?.();
    if (threadContextMenu) {
        threadContextMenu.hidden = true;
        contextTargetRow?.querySelector?.(".thread-more-btn")?.setAttribute("aria-expanded","false");
        document.querySelector("#phone-chat-more")?.setAttribute("aria-expanded","false");
        threadHeaderTitle?.setAttribute("aria-expanded","false");
        contextTargetConv = null;
        contextTargetRow = null;
    }
}

function renderThreadRow(conv) {
    const row = document.createElement("li");
    row.className = "thread-row" + (conv.id === activeThreadId ? " is-active" : "");
    row.dataset.threadId = conv.id;
    const selectBtn = document.createElement("button");
    selectBtn.type = "button";
    selectBtn.className = "thread-select";
    const titleSpan = document.createElement("span");
    titleSpan.className = "thread-title-text";
    titleSpan.textContent = (conv.space && conv.space !== "General") ? `${conv.title} · ${conv.space}` : conv.title;
    selectBtn.append(titleSpan);
    if (conv.locked) {
        const badges = document.createElement("span");
        badges.className = "thread-badges";
        if (conv.locked) {
            badges.innerHTML += '<svg class="ui-icon" aria-label="Locked"><use href="#icon-lock"/></svg>';
        }
        selectBtn.append(badges);
    }
    selectBtn.addEventListener("click", () => {
        closeSidebarPopovers();
        void switchThread(conv.id);
    });
    const moreBtn = document.createElement("button");
    moreBtn.type = "button";
    moreBtn.className = "thread-more-btn";
    moreBtn.setAttribute("aria-label", `Actions for ${conv.title}`);
    moreBtn.title = "More actions";
    moreBtn.innerHTML = '<svg class="ui-icon" aria-hidden="true"><use href="#icon-settings"/></svg>';
    moreBtn.setAttribute("aria-haspopup","true");moreBtn.setAttribute("aria-controls","thread-context-menu");moreBtn.setAttribute("aria-expanded","false");
    moreBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        openThreadContextMenu(conv, row);
    });
    const pinBtn = document.createElement("button");
    pinBtn.type="button";pinBtn.className="thread-pin-btn";
    pinBtn.dataset.threadId=conv.id;
    pinBtn.title=conv.pinned?"Unpin chat":"Pin chat";
    pinBtn.setAttribute("aria-label",conv.pinned?"Pinned":"Pin "+conv.title);
    pinBtn.setAttribute("aria-pressed",String(Boolean(conv.pinned)));
    pinBtn.innerHTML='<svg class="ui-icon" aria-hidden="true"><use href="#icon-pin"/></svg>';
    pinBtn.addEventListener("click",async event=>{
        event.stopPropagation();closeSidebarPopovers();
        try {
            await runThreadAction("pin",conv,{pinned:!conv.pinned});
            if(event.detail===0)[...threadListEl.querySelectorAll(".thread-pin-btn")].find(b=>b.dataset.threadId===conv.id)?.focus({preventScroll:true});
        }catch(error){showTurnStatus(error.message,true);}
    });
    row.append(selectBtn,pinBtn,moreBtn);
    return row;
}

// Rename within a recents row without opening a second modal.
function openInlineThreadTitle(conv, row) {
    const original = row.querySelector(".thread-select");
    const more = row.querySelector(".thread-more-btn");
    if (!original || !more) return;
    const form = document.createElement("form");
    form.className = "thread-rename-form";
    const field = document.createElement("input");
    field.type = "text";
    field.setAttribute("aria-label", "Chat title");
    field.value = conv.title || "";
    field.maxLength = 120;
    const save = document.createElement("button");
    save.type = "submit"; save.textContent = "✓"; save.setAttribute("aria-label", "Save chat title");
    const cancel = document.createElement("button");
    cancel.type = "button"; cancel.textContent = "×"; cancel.setAttribute("aria-label", "Cancel chat rename");
    form.append(field, save, cancel);
    original.hidden = more.hidden = true;
    row.prepend(form);
    const close = () => {
        form.remove();
        original.hidden = more.hidden = false;
        if (original.isConnected) more.focus();
    };
    cancel.addEventListener("click", close);
    form.addEventListener("keydown", event => {
        if (event.key === "Escape") {event.preventDefault(); event.stopPropagation(); close();}
    });
    let saving = false;
    form.addEventListener("submit", async event => {
        event.preventDefault();
        const title = field.value.trim();
        if (!title || saving) return;
        if (title === conv.title) {close(); return;}
        saving = true;
        field.disabled = save.disabled = cancel.disabled = true;
        try {
            await runThreadAction("rename", conv, {title});
            if (activeThreadId === conv.id && threadHeaderTitle) setThreadHeaderTitle(title);
        } catch(error) {
            showTurnStatus(error.message || "Could not rename chat.", true);
            saving = false;
            field.disabled = save.disabled = cancel.disabled = false;
            field.focus();
        }
    });
    field.focus();
    field.select();
}

function openThreadContextMenu(conv, anchorRow) {
    if (!threadContextMenu) {
        return;
    }
    const alreadySame = !threadContextMenu.hidden && contextTargetConv?.id === conv.id;
    closeSidebarPopovers();
    if (alreadySame) {
        return;
    }
    contextTargetConv = conv;
    contextTargetRow = anchorRow;
    const pinLabel = threadContextMenu.querySelector("[data-ctx-pin-label]");
    const lockLabel = threadContextMenu.querySelector("[data-ctx-lock-label]");
    if (pinLabel) {
        pinLabel.textContent = conv.pinned ? "Unpin" : "Pin";
        threadContextMenu.querySelector('[data-ctx="pin"] use')?.setAttribute("href",conv.pinned?"#icon-unpin":"#icon-pin");
    }
    if (lockLabel) {
        lockLabel.textContent = conv.locked ? "Unlock" : "Lock";
        threadContextMenu.querySelector('[data-ctx="lock"] use')?.setAttribute("href",conv.locked?"#icon-chat-unlock":"#icon-lock");
    }
    const delBtn = threadContextMenu.querySelector('[data-ctx="delete"]');
    if (delBtn) {
        delBtn.disabled = Boolean(conv.locked);
    }
    threadContextMenu.querySelector('[data-ctx="archive"] span').textContent = conv.archived ? "Restore" : "Archive";
    const isCurrentHeader = conv.id === activeThreadId && (anchorRow === threadHeaderTitle || anchorRow?.id === "phone-chat-more");
    for (const action of threadContextMenu.querySelectorAll("[data-current-chat]")) action.hidden = !isCurrentHeader;
    const trigger = anchorRow.querySelector?.(".thread-more-btn") || anchorRow;
    const rect = trigger.getBoundingClientRect();
    threadContextMenu.hidden = false;
    trigger.setAttribute("aria-expanded","true");
    if(anchorRow?.id==="phone-chat-more")anchorRow.setAttribute("aria-expanded","true");
    threadContextMenu.querySelector("button:not([hidden]):not(:disabled)")?.focus({preventScroll:true});
    const menuRect = threadContextMenu.getBoundingClientRect();
    const viewportW = window.visualViewport?.width || innerWidth;
    const viewportH = window.visualViewport?.height || innerHeight;
    threadContextMenu.style.top = Math.max(6, Math.min(viewportH - menuRect.height - 6, rect.bottom + 4)) + "px";
    threadContextMenu.style.left = Math.max(6, Math.min(viewportW - menuRect.width - 6, anchorRow === threadHeaderTitle ? rect.left : anchorRow?.id === "phone-chat-more" ? rect.right-menuRect.width : rect.right - 24)) + "px";
}

threadContextMenu?.addEventListener("keydown",event=>{
    if(event.key==="Escape"){
        const trigger=contextTargetRow?.querySelector?.(".thread-more-btn") || contextTargetRow;
        event.preventDefault();event.stopPropagation();closeSidebarPopovers();trigger?.focus({preventScroll:true});return;
    }
    if(!["ArrowDown","ArrowUp","Home","End"].includes(event.key))return;
    const rows=[...threadContextMenu.querySelectorAll("button:not([hidden]):not(:disabled)")];
    if(!rows.length)return;
    event.preventDefault();event.stopPropagation();
    const i=rows.indexOf(document.activeElement);
    const next=event.key==="Home"?0:event.key==="End"?rows.length-1:(i+(event.key==="ArrowDown"?1:-1)+rows.length)%rows.length;
    rows[next].focus({preventScroll:true});rows[next].scrollIntoView({block:"nearest"});
});

function confirmChatDeletion(conv) {
    return new Promise(resolve => {
        const dialog = document.createElement("dialog");
        dialog.className = "shell-dialog chat-delete-dialog";
        dialog.setAttribute("aria-label", "Delete chat?");
        const title = document.createElement("h2");
        title.textContent = "Delete chat?";
        const notice = document.createElement("p");
        notice.textContent = `This permanently deletes “${conv.title}”. It cannot be undone. Scheduled Dot tasks are separate and will not change.`;
        const option = document.createElement("label");
        const check = document.createElement("input");
        check.type = "checkbox";
        option.append(check, document.createTextNode(" Also move eligible files created or uploaded in this chat to Trash"));
        const detail = document.createElement("p");
        detail.textContent = "Project files, reused files and unknown origins are kept. Eligible files can be recovered from Trash.";
        const footer = document.createElement("footer");
        const cancel = document.createElement("button");
        cancel.textContent = "Cancel";
        cancel.onclick = () => dialog.close("cancel");
        const accept = document.createElement("button");
        accept.className = "destructive";
        accept.textContent = "Delete chat";
        accept.onclick = () => dialog.close("confirm");
        footer.append(cancel, accept);
        dialog.append(title, notice, option, detail, footer);
        dialog.addEventListener("close", () => {
            const result = dialog.returnValue === "confirm" ? {trashOriginFiles: check.checked} : null;
            dialog.remove();
            resolve(result);
        }, {once:true});
        document.body.append(dialog);
        dialog.showModal();
        cancel.focus();
    });
}

async function runThreadAction(action, conv, extra = {}) {
    if (!conv) {
        return;
    }
    const data = await request("/api/conversations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, id: conv.id, ...extra }),
    });
    threadListData = data.conversations || threadListData;
    if (action === "move") await loadConversations();
    if (action === "delete") window.forgetDraft?.(conv.id);
    if (action === "delete" && activeThreadId === conv.id) {
        await switchThread("__draft__");
    } else if (action === "archive" && extra.archived && activeThreadId === conv.id) {
        await switchThread("__draft__");
    } else {
        renderFilteredConversations();
        syncLockState();
    }
}

function syncLockState() {
    const activeMeta = threadListData.find((c) => c.id === activeThreadId) || (routeConversationMeta?.id===activeThreadId?routeConversationMeta:null);
    const locked = Boolean(activeMeta?.locked);
    if (input) {
        input.disabled = (!chatReady&&!currentClockScope()) || workspaceThreadHistoryBlocked() || locked || assistantPaused || Boolean(window.delegatedTaskPending?.());
        input.placeholder = locked ? "Read-only chat. Unlock to reply or retrieve hidden chat files." : window.delegatedTaskPending?.() ? "Wait for the separate task or cancel it first" : "Send a message";
    }
    document.body.classList.toggle("assistant-paused",assistantPaused);
    document.querySelector("#assistant-paused-badge").hidden = !assistantPaused;
    document.querySelector("#paused-composer").hidden = !assistantPaused;
    window.syncShell?.();
    window.syncAttachmentChoices?.();
    if(typeof syncDictationUI==="function")syncDictationUI();
    syncSendButton();
    syncSendRecovery();
}

function renderFilteredConversations() {
    if (!threadListEl) {
        return;
    }
    const query = (sidebarSearchInput?.value || "").trim().toLowerCase();
    let chats = threadListData.filter((item) => item.id !== "dot");
    if (!showArchivedThreads) {
        chats = chats.filter((item) => !item.archived);
    }
    // Limit only the default Recents list. Explicit searches and filters still
    // work across the owner's chats; pinning a project chat keeps it in view.
    if (window.prefs?.hideProjectRecents && !query && sidebarFilter === "all" && !showArchivedThreads) {
        chats = chats.filter(item => item.pinned || !item.space || item.space === "General");
    }
    if (sidebarFilter === "pinned") {
        chats = chats.filter((item) => item.pinned);
    } else if (sidebarFilter === "locked") {
        chats = chats.filter((item) => item.locked);
    }
    if (query) {
        chats = chats.filter((item) =>
            (item.title || "").toLowerCase().includes(query) ||
            (item.space || "").toLowerCase().includes(query));
    }
    if (sidebarSort === "name") {
        chats.sort((a, b) => (b.pinned - a.pinned) || (a.title || "").localeCompare(b.title || ""));
    }
    threadListEl.replaceChildren(...chats.map(renderThreadRow));
    window.syncWorkspaceTitle?.();
    window.renderProjects?.();
}

let lastHideProjectRecents = false;
window.addEventListener("prefchange", () => {
    const hide = window.prefs?.hideProjectRecents === true;
    if (hide !== lastHideProjectRecents) {
        lastHideProjectRecents = hide;
        renderFilteredConversations();
    }
});

async function loadConversations() {
    if (!threadListEl) {
        return;
    }
    try {
        const data = await routeRead("/api/conversations");
        if(workspaceSessionBlocked)return;
        threadListData = data.conversations || [];
        if(routeConversationMeta)routeConversationMeta=threadListData.find(c=>c.id===routeConversationMeta.id)||routeConversationMeta;
        window.projectCatalog = data.projects || [];
        renderFilteredConversations();
        syncLockState();
        return true;
    } catch {
        // Keep ordinary chat operational if sidebar fails to refresh.
        return false;
    }
}

// A project URL is validated against the owner's existing conversation list.
// An absent/failed result must never silently select General.
async function restoreProjectDraft(id,epoch,listRequest){
    if(epoch!==threadEpoch||workspaceSessionBlocked||activeThreadId!=="__draft__"||projectDraftRouteId!==id)return;
    projectDraftState="loading";showHistory(visibleMessages);syncLockState();
    const loaded=await listRequest;
    if(epoch!==threadEpoch||workspaceSessionBlocked||activeThreadId!=="__draft__"||projectDraftRouteId!==id)return;
    const project=loaded&&(window.projectCatalog||[]).find(p=>p.id===id);
    if(project){
        window.draftProject=project.name;window.draftProjectId=project.id;
        projectDraftState="confirmed";
        window.changeDraft?.("__draft__",project.id);
        syncGeminiContextControl();
    }else projectDraftState="unavailable";
    showHistory(visibleMessages);syncLockState();window.syncWorkspaceRoute();
}

async function switchThread(threadId, {preserveView = false, boot=false, retry=false, draftProject=null, pendingProjectId=null, deferHistory=false} = {}) {
    if (workspaceSessionBlocked) return;
    const epoch = ++threadEpoch;
    deferredWorkspaceHistory = null;
    document.body.classList.add("workspace-route-loading");
    interruptTextSends(true);
    if (!activeCall) stopReading();
    clearReplyQuote();
    clearAttachments();
    showTurnStatus("");
    // Do not save provisional dictation into another chat or draft.
    if (typeof capture !== "undefined" && capture) cancelMic("", false);
    const project=threadId==="__draft__"&&draftProject&&savedRouteId(draftProject.id)?draftProject:null;
    projectDraftRouteId=project?.id||(threadId==="__draft__"&&savedRouteId(pendingProjectId)?pendingProjectId:null);
    projectDraftState=projectDraftRouteId&&!project?"loading":"confirmed";
    window.draftProject=project?.name||"";
    window.draftProjectId=project?.id||null;
    window.changeDraft?.(threadId,window.draftProjectId,projectDraftState==="confirmed");
    if (activeThreadId !== threadId) {
        window.tempPersonalized = threadId === "__temp__" && window.prefs?.temporaryPersonalized === true;
    }
    activeThreadId = threadId || "dot";
    routeConversationMeta = null;
    savedHistoryState=savedRouteId(activeThreadId)?"loading":"confirmed";
    syncChatRegionLabel();
    dotHistoryState = activeThreadId === "dot" ? "loading" : "unconfirmed";
    window.dispatchEvent(new Event("threadchange"));
    const isDot = activeThreadId === "dot";
    const isDraft = activeThreadId === "__draft__";
    const isTemp = activeThreadId === "__temp__";
    document.body.classList.toggle("chat-thread-mode", !isDot);
    const modeSwitch = document.querySelector("#mode-switch");
    const tempBtn = document.querySelector("#temp-chat-btn");
    if (modeSwitch) {
        modeSwitch.hidden = isDot;
    }
    if (tempBtn) {
        tempBtn.hidden = isDot;
        tempBtn.setAttribute("aria-pressed", String(isTemp));
    }
    const meta = threadListData.find((c) => c.id === activeThreadId);
    if (threadHeaderTitle) {
        setThreadHeaderTitle(isDot ? "" : (isTemp ? "Temporary chat" : (isDraft ? "New chat" : (meta?.title || "New chat"))));
        threadHeaderTitle.hidden = isDot;
    }
    if (empty) {
        empty.textContent = isTemp
            ? "Temporary chat — messages here are not saved to history or memory."
            : `Your conversation with ${isDot ? assistantName : "ChatTPG"} will appear here.`;
    }
    if (typeof syncCallSurface === "function") {
        syncCallSurface();
    }
    if (!preserveView) closeMobileSidebar();
    callCardNodes.clear();
    savedCallCards = [];
    showHistory([]);
    if (!preserveView && typeof closeSpaceView === "function") closeSpaceView();
    const viewEpoch = workspaceViewEpoch;
    document.body.classList.remove("workspace-route-loading");
    delete document.documentElement.dataset.bootView;
    if (!preserveView)window.syncWorkspaceRoute();
    syncLockState();
    if (isDraft || isTemp) {
        syncLockState();
        renderFilteredConversations();
        if (!preserveView) {
            if (!matchMedia("(max-width:42rem)").matches) input?.focus();
            else input?.blur();
        }
        return;
    }
    if(deferHistory){
        // Full pages restore the previous thread identity without fetching its
        // private history. Until the user returns to chat, the hidden thread
        // is only a loading route, never an authorized composer/capture target.
        deferredWorkspaceHistory={epoch,thread:activeThreadId};
        return;
    }
    return loadThreadHistory(epoch,viewEpoch,{preserveView,boot});
}
window.resumeDeferredWorkspaceHistory=()=>{
    const pending=deferredWorkspaceHistory;
    if(!pending||workspaceSessionBlocked||chatRootEl.hidden||
        pending.epoch!==threadEpoch||pending.thread!==activeThreadId)return;
    deferredWorkspaceHistory=null;
    return loadThreadHistory(pending.epoch,workspaceViewEpoch,{preserveView:false,boot:true});
};
async function loadThreadHistory(epoch,viewEpoch,{preserveView=false,boot=false}={}){
    if(epoch!==threadEpoch||workspaceSessionBlocked)return;
    const isDot=activeThreadId==="dot";
    const focusOnEntry = focusIntentEpoch;
    try {
        const data = await routeRead(`/api/history?thread=${encodeURIComponent(activeThreadId)}${savedRouteId(activeThreadId)?"&route=1":""}`);
        if (epoch !== threadEpoch || workspaceSessionBlocked) return;
        if (!Array.isArray(data.messages)) throw new Error("Invalid conversation history response.");
        if(savedRouteId(activeThreadId)){
            if(data.conversationMeta?.id!==activeThreadId)throw Error("Conversation metadata unavailable.");
            routeConversationMeta=data.conversationMeta;
            savedHistoryState="confirmed";
            if(threadHeaderTitle)setThreadHeaderTitle(routeConversationMeta.title);
        }
        savedCallCards = data.calls || [];
        if (isDot) dotHistoryState = "confirmed";
        showHistory(data.messages || []);
        window.syncDelegatedTask?.(routeConversationMeta);
        scheduleRecapPoll();
    } catch(error) {
        if (epoch === threadEpoch && !workspaceSessionBlocked) {
            if(savedRouteId(activeThreadId)&&error.status===404){
                // The owner-scoped history endpoint confirmed a missing link;
                // network failures must not silently discard the original URL.
                await switchThread("__draft__", {preserveView:workspaceViewEpoch!==viewEpoch||preserveView,boot});
                window.syncWorkspaceRoute();
                showTurnStatus("Conversation is unavailable.",true);
                return;
            }
            if (isDot) dotHistoryState = "unavailable";
            else if(savedRouteId(activeThreadId))savedHistoryState="unavailable";
            showHistory(visibleMessages);
            showTurnStatus("Could not switch conversation.", true);
        }
    }
    if (epoch !== threadEpoch || workspaceSessionBlocked) return;
    syncLockState();
    if (!boot)await loadConversations();
    if (!preserveView && epoch === threadEpoch && viewEpoch === workspaceViewEpoch &&
        focusOnEntry === focusIntentEpoch && !workspaceSessionBlocked && !matchMedia("(max-width:42rem)").matches) input?.focus();
}

document.querySelector("#saved-history-status button")?.addEventListener("click",()=>{
    if(projectDraftBlocked())void restoreProjectDraft(projectDraftRouteId,threadEpoch,loadConversations());
    else if(savedRouteBlocked())void switchThread(activeThreadId);
});
function closeMobileSidebar() {
    document.body.classList.remove("mobile-sidebar-open");
    sidebarToggle?.setAttribute("aria-expanded","false");
    if (sidebarBackdrop) {
        sidebarBackdrop.hidden = true;
    }
    closeSidebarPopovers();
}

function toggleSidebar() {
    closeSidebarPopovers();
    if (matchMedia("(max-width: 42rem)").matches) {
        const nextOpen = !document.body.classList.contains("mobile-sidebar-open");
        document.body.classList.toggle("mobile-sidebar-open", nextOpen);
        sidebarToggle?.setAttribute("aria-expanded",String(nextOpen));
        if (sidebarBackdrop) {
            sidebarBackdrop.hidden = !nextOpen;
        }
        (nextOpen ? sidebarCloseBtn : sidebarToggle)?.focus({preventScroll:true});
    } else {
        document.body.classList.toggle("sidebar-collapsed");
        window.saveSidebar?.();
    }
}

sidebarToggle?.addEventListener("click", toggleSidebar);
sidebarCloseBtn?.addEventListener("click", toggleSidebar);
sidebarBackdrop?.addEventListener("click", () => {
    closeMobileSidebar();
    if (matchMedia("(max-width: 42rem)").matches) sidebarToggle?.focus({preventScroll:true});
});
// Never let a mobile drawer/backdrop remain over the desktop rail on resize.
matchMedia("(max-width: 42rem)").addEventListener("change", closeMobileSidebar);

sidebarSearchBtn?.addEventListener("click", () => {
    if (!sidebarSearchWrap) {
        return;
    }
    const open = sidebarSearchWrap.hidden;
    sidebarSearchWrap.hidden = !open;
    if (open) {
        sidebarSearchInput?.focus();
    } else if (sidebarSearchInput) {
        sidebarSearchInput.value = "";
        renderFilteredConversations();
    }
});

sidebarSearchInput?.addEventListener("input", renderFilteredConversations);

// More's desktop hover and touch/keyboard disclosure are handled in shell.js.

document.querySelector("#more-contact-btn")?.addEventListener("click", () => {
    closeSidebarPopovers();
    closeMobileSidebar();
    document.querySelector("#contact-dialog")?.showModal();
});

recentsToggleBtn?.addEventListener("click", () => {
    if (threadListEl) {
        threadListEl.hidden = !threadListEl.hidden;
        recentsToggleBtn.setAttribute("aria-expanded", String(!threadListEl.hidden));
    }
});

recentsOrganizeBtn?.addEventListener("click", (event) => {
    event.stopPropagation();
    const willOpen = organizeMenu?.hidden;
    closeSidebarPopovers();
    if (organizeMenu && willOpen) {
        organizeMenu.hidden = false;
        recentsOrganizeBtn.setAttribute("aria-expanded", "true");
        for(const option of organizeMenu.querySelectorAll("[data-sort],[data-filter]")){
            let selected=option.dataset.sort?option.dataset.sort===sidebarSort:option.dataset.filter===sidebarFilter;
            option.classList.toggle("is-selected",selected);option.setAttribute("aria-pressed",String(selected));
        }
        window.positionOrganizeMenu?.();
        if(event.detail===0) organizeMenu.querySelector("button")?.focus({preventScroll:true});
    }
});

organizeMenu?.addEventListener("click", (event) => {
    const btn = event.target.closest("button");
    if (!btn) {
        return;
    }
    if (btn.dataset.organizeGroup) return;
    if (btn.dataset.sort) {
        sidebarSort = btn.dataset.sort;
    } else if (btn.dataset.filter) {
        sidebarFilter = btn.dataset.filter;
    } else if (btn.id === "filter-archived-btn") {
        showArchivedThreads = !showArchivedThreads;
        btn.classList.toggle("is-selected", showArchivedThreads);
        btn.textContent = showArchivedThreads ? "Hide archived" : "Show archived";
    }
    for (const option of organizeMenu.querySelectorAll("[data-sort]")) {
        const selected=option.dataset.sort === sidebarSort; option.classList.toggle("is-selected",selected);option.setAttribute("aria-pressed",String(selected));
    }
    for (const option of organizeMenu.querySelectorAll("[data-filter]")) {
        const selected=option.dataset.filter === sidebarFilter; option.classList.toggle("is-selected",selected);option.setAttribute("aria-pressed",String(selected));
    }
    renderFilteredConversations();
    closeSidebarPopovers();
});

// These actions operate only on messages already visible in the current saved
// conversation. Uploaded attachment metadata deliberately lacks download IDs;
// show the original message location, never guess or bypass file privacy checks.
function currentChatContents(attachmentsOnly) {
    const ownerThread = activeThreadId, epoch = threadEpoch;
    const dialog = document.createElement("dialog");
    dialog.className = "shell-dialog chat-contents-dialog";
    dialog.setAttribute("aria-label", attachmentsOnly ? "Uploaded files" : "Find in chat");
    const heading = document.createElement("h2");
    heading.textContent = attachmentsOnly ? "Uploaded files" : "Find in chat";
    const query = document.createElement("input");
    query.type="search"; query.placeholder=attachmentsOnly?"Search attachments":"Search messages";
    query.setAttribute("aria-label",query.placeholder);
    const help=document.createElement("p");
    help.className="profile-meta";
    help.textContent=attachmentsOnly?"Attachment names from this chat. Open the message to see the original context.":"Search only the messages in this saved chat.";
    const results=document.createElement("div");results.className="chat-contents-results";results.setAttribute("aria-live","polite");
    const button=document.createElement("button");button.textContent="Close";button.onclick=()=>dialog.close();
    function render(){
        results.replaceChildren();
        if(ownerThread!==activeThreadId||epoch!==threadEpoch){dialog.close();return;}
        const needle=query.value.trim().toLocaleLowerCase();
        let count=0;
        const append=(message,text)=>{
            const opt=document.createElement("button");
            opt.type="button"; opt.className="chat-contents-result";
            opt.textContent=text;
            opt.onclick=()=>{
                if(ownerThread!==activeThreadId||threadEpoch!==epoch){dialog.close();return;}
                const item=[...messageList.querySelectorAll("[data-saved-message-id]")].find(el=>el.dataset.savedMessageId===String(message.id));
                dialog.close();
                if(item){item.scrollIntoView({block:"center",behavior:"auto"});item.tabIndex=-1;item.focus({preventScroll:true});}
            };
            results.append(opt); count++;
        };
        for(const msg of visibleMessages){
            if(msg.id==null)continue;
            if(attachmentsOnly){
                for(const {name} of msg.attachments||[])if(name.toLocaleLowerCase().includes(needle))append(msg,name);
            }else if(needle){
                const raw=msg.content||"", index=raw.toLocaleLowerCase().indexOf(needle);
                if(index>=0){
                    const start=Math.max(0,index-50);
                    append(msg,(msg.role==="user"?"You: ":"Assistant: ")+(start?"…":"")+raw.slice(start,index+Math.max(needle.length,1)+85));
                }
            }
        }
        if(!count){const empty=document.createElement("p");empty.textContent=attachmentsOnly?(needle?"No matching attachments.":"No uploaded attachments in this chat."):(needle?"No matching messages.":"Enter a word or phrase.");results.append(empty);}
    }
    const closeOnThread=()=>{if(dialog.open)dialog.close();};
    dialog.addEventListener("close",()=>{window.removeEventListener("threadchange",closeOnThread);dialog.remove();},{once:true});
    window.addEventListener("threadchange",closeOnThread);
    query.addEventListener("input",render);
    dialog.append(heading,query,help,results,button);
    document.body.append(dialog);dialog.showModal();render();query.focus();
}

for(const [label,action,symbol] of [["New chat","new","newchat"],["Uploaded files","attachments","space"],["Find in chat","find","search"]]){
    const button=document.createElement("button");button.type="button";button.dataset.ctx=action;button.dataset.currentChat="true";button.hidden=true;
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");svg.classList.add("ui-icon");svg.setAttribute("aria-hidden","true");
    const use=document.createElementNS("http://www.w3.org/2000/svg","use");use.setAttribute("href","#icon-"+symbol);svg.append(use);
    const text=document.createElement("span");text.textContent=label;button.append(svg,text);
    const target=action==="new"?threadContextMenu.firstElementChild:threadContextMenu.querySelector('[data-ctx="archive"]');
    threadContextMenu.insertBefore(button,target);
}

threadContextMenu?.addEventListener("click", async (event) => {
    const btn = event.target.closest("button[data-ctx]");
    const conv = contextTargetConv;
    const anchorRow = contextTargetRow;
    if (!btn || !conv) {
        return;
    }
    const ctx = btn.dataset.ctx;
    closeSidebarPopovers();
    try {
        if (ctx === "new" && conv.id===activeThreadId) {
            await createAndOpenNewChat();
        } else if (["find","attachments"].includes(ctx) && conv.id===activeThreadId) {
            currentChatContents(ctx==="attachments");
        } else if (ctx === "pin") {
            await runThreadAction("pin", conv, { pinned: !conv.pinned });
        } else if (ctx === "lock") {
            await runThreadAction("lock", conv, { locked: !conv.locked });
            showTurnStatus(conv.locked ? "Chat unlocked. Its files are available again." :
                "Chat is read-only. Known chat-origin files without project links are hidden from Space until unlocked. This is not PIN protection.");
        } else if (ctx === "rename") {
            if (anchorRow?.matches(".thread-row")) {
                openInlineThreadTitle(conv, anchorRow);
                return;
            }
            const nextTitle = await window.chatPrompt("Rename chat", conv.title, "Save");
            if (nextTitle && nextTitle.trim()) {
                await runThreadAction("rename", conv, { title: nextTitle.trim() });
                if (activeThreadId === conv.id && threadHeaderTitle) {
                    setThreadHeaderTitle(nextTitle.trim());
                }
            }
        } else if (ctx === "share") {
            const hist = await request(`/api/history?thread=${encodeURIComponent(conv.id)}`);
            const exportText = (hist.messages || [])
                .map((m) => `${m.role === "user" ? "You" : assistantName}: ${m.content}`)
                .join("\n\n");
            openShareDialog(exportText || conv.title);
        } else if (ctx === "space") {
            const space = await window.chatPrompt("Move to project", conv.space, "Move", true);
            if (space !== null) {
                await runThreadAction("move", conv, { space: space.trim(), projectId: (window.projectCatalog || []).find(p => p.name === space.trim())?.id });
            }
        } else if (ctx === "archive") {
            await runThreadAction("archive", conv, { archived: !conv.archived });
        } else if (ctx === "link") {
            const link = new URL("/", location.origin);
            link.searchParams.set("thread", conv.id);
            const copied=await copyMessageText(link.href,btn);
            showTurnStatus(copied?"Private link copied. Sign in with this account to open it.":"Could not access the clipboard.",!copied);
        } else if (ctx === "delete") {
            const options = await confirmChatDeletion(conv);
            if (options) await runThreadAction("delete", conv, options);
        }
    } catch (error) {
        showTurnStatus(error.message, true);
    }
});

document.addEventListener("click", (event) => {
    if (!event.target.closest("#sidebar-more-menu, #sidebar-more-btn, #organize-menu, #recents-organize-btn, #thread-context-menu, .thread-more-btn, #project-sort-menu, #project-sort-btn")) {
        closeSidebarPopovers();
    }
});

async function createAndOpenNewChat() {
    closeSidebarPopovers();
    await switchThread("__draft__");
}

newChatBtn?.addEventListener("click", () => void createAndOpenNewChat());
recentsNewBtn?.addEventListener("click", () => void createAndOpenNewChat());

dotModeBtn?.addEventListener("click", () => {
    closeSidebarPopovers();
    void switchThread("dot");
});

window.prepareImageDraft = kind => {
    if (!input || workspaceSessionBlocked) return;
    const prefix=kind==="poster"?"Create an offline text poster about ":"Generate an image of ";
    const draft=input.value.replace(/^(?:Generate an image of|Create an offline text poster about)\s*/i,"").trimStart();
    input.value=prefix+draft;
    resizeComposer();
    syncSendButton();
    input.focus();
    input.setSelectionRange(input.value.length,input.value.length);
};
document.querySelector("#menu-create-image")?.addEventListener("click", () => {
    setAttachmentMenu(false);
    window.openSharedImagePicker?.({focus:attach});
});

async function start() {
    readSendRecoveries();
    const route=readWorkspaceRoute(), bootModelEpoch=workspaceModelEpoch;
    const statusRequest=routeRead("/api/status").then(value=>({status:"fulfilled",value}),()=>({status:"rejected"}));
    window.bootStatusReady=statusRequest;
    const conversationsRequest=loadConversations();
    const initialView=workspaceViewEpoch;
    function openView(view,section){
        if(view==="plugins")void openPluginsView({tab:section||"plugins"});
        else if(view==="space")void window.openSpaceView(section||"Suggested");
        else if(view==="settings")showPreferences(document.querySelector('[data-settings-cat="'+(section||"general")+'"]')?section||"general":"general");
        else if(view==="coding")void window.openCoding({boot:true});
        else if(view==="work")document.querySelector('[data-work-mode="work"]').click();
    }
    let routePromise;
    if(!threadEpoch&&(route.thread||route.view||route.project)){
        const view=route.view;
        const full=["plugins","space","settings","coding"].includes(view);
        const target=view==="new"||view==="work"?"__draft__":route.thread||"__draft__";
        const projectId=target==="__draft__"&&view!=="new"?route.project:null;
        routePromise=switchThread(target,{preserveView:full,boot:true,pendingProjectId:projectId,deferHistory:full});
        if(projectId){
            const epoch=threadEpoch;
            const restore=restoreProjectDraft(projectId,epoch,conversationsRequest);
            if(!full)routePromise=Promise.all([routePromise,restore]);
            else void restore;
        }
        if(view)openView(view,route.section);
    } else {
        // The default preference is only needed without an explicit route.
        // Do not block on the model or conversations while choosing the shell.
        await window.prefsReady;
        if(workspaceSessionBlocked)return;
        if(!threadEpoch&&workspaceViewEpoch===initialView){
            const choice=window.prefs?.workspace;
            routePromise=switchThread(choice==="Dot"?"dot":"__draft__",{boot:true});
            if(choice==="Work")openView("work");
            if(choice==="Space")openView("space");
        }else if(!threadEpoch){
            routePromise=switchThread("__draft__",{preserveView:true,boot:true});
        }
    }
    const status=await statusRequest;
    // UI route/history has already started. Readiness only gates model sends.
    await window.prefsReady;
    if(workspaceSessionBlocked)return;
    await Promise.allSettled([routePromise]);
    void conversationsRequest;
    if(workspaceSessionBlocked)return;
    window.syncWorkspaceRoute();
    // One synchronous publication: no history/prefs await may interleave a
    // newer successful Connect or model choice with this old boot snapshot.
    if(currentWorkspaceModelEpoch(bootModelEpoch)&&workspaceModelPendingEpoch===null){
        if(status.status==="fulfilled"){
            window.setPersonalProvider?.(status.value.personal);
            chatReady=Boolean(status.value.ready);
            window.updateSharedDemoStatus?.(status.value);
            window.refreshModel?.({modelStatus:status.value});
            modelStatus.textContent=status.value.message;
            if(status.value.download){download.href=status.value.download;download.hidden=false;}
            syncLockState();
            if(chatReady)resizeComposer();
            else showTurnStatus("No model available. Current time/date questions work without a model. Choose a model for other messages.",true);
        }else{
            workspaceStatusResolved=false;chatReady=false;syncLockState();
            modelStatus.textContent="Could not check the model. Make sure the app is running, then reload.";
            showTurnStatus("No model available. Choose a model or configure a provider in the composer.",true);
        }
    }
    // One-tab, short-lived guest draft handoff. Do not expose the draft in an
    // existing conversation or automatically send it to any provider.
    try{
        const key="chattpg.guest-draft.v1",raw=sessionStorage.getItem(key);
        sessionStorage.removeItem(key);
        if(raw && window.account?.referenceCatalog===true && activeThreadId==="__draft__" && !projectDraftRouteId && !input.value && !workspaceSessionBlocked){
            const value=JSON.parse(raw),age=Date.now()-value.issuedAt;
            if(typeof value.text==="string" && value.text.length<=500 && age>=0 && age<=300000 &&
                window.confirm("Restore your unsent draft from this tab? It will not be sent until you press Send.")){
                input.value=value.text;input.dispatchEvent(new Event("input",{bubbles:true}));resizeComposer();
            }
        }
    }catch{}
    if(status.status === "fulfilled") {
        await window.consumeConnectorIntent?.();
        if(currentWorkspaceModelEpoch(bootModelEpoch)&&!window.sharedDemoSelected())void window.maybeShowHostedDemoNotice?.(status.value);
    }
}

// Start discovering voices before the first click. Playback always rechecks the list.
speech?.getVoices();
window.addEventListener("DOMContentLoaded", start);
