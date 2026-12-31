"use strict";

const assistantMenu = document.querySelector("#assistant-menu");
const assistantDialog = document.querySelector("#assistant-dialog");
const assistantForm = document.querySelector("#assistant-form");
const assistantEdit = document.querySelector("#assistant-edit");
const assistantEditLabel = document.querySelector("#assistant-edit-label");
const instructionsField = document.querySelector("#assistant-instructions");
const instructionsLabel = document.querySelector("#instructions-label");
const avatarOptions = document.querySelector("#avatar-options");
const avatarNameInput = document.querySelector("#avatar-name-input");
const avatarCustomIcon = document.querySelector("#avatar-custom-icon");
const avatarFile = document.querySelector("#avatar-file");
const slackDialog = document.querySelector("#slack-dialog");
const settingsSubmit = document.querySelector("#assistant-dialog-submit");
const settingsError = document.querySelector("#assistant-dialog-error");
const pauseAction = document.querySelector("#pause-action");
let profile;
let profileRequest = 0;
let savingProfile = false;
let dialogAction;
let selectedAvatar;
let pickedAvatar;
let avatarSelection = 0;

function avatarImageUrl() {
    return profile?.customAvatar ? "/api/avatar-image?v=" + profile.customAvatar : "";
}

function paintAvatar(icon, avatar, url) {
    const svg = icon.ownerSVGElement;
    let image = svg.querySelector("image");
    if (avatar === "custom" && url) {
        icon.setAttribute("visibility", "hidden");
        svg.setAttribute("viewBox", "0 0 112 82");
        if (!image) {
            image = document.createElementNS("http://www.w3.org/2000/svg", "image");
            image.setAttribute("x", "15");
            image.setAttribute("width", "82");
            image.setAttribute("height", "82");
            svg.append(image);
        }
        if (image.getAttribute("href") !== url) {
            image.setAttribute("href", url);
        }
    } else {
        image?.remove();
        svg.removeAttribute("viewBox");
        icon.removeAttribute("visibility");
        icon.setAttribute("href", "#icon-" + (avatar === "custom" ? "cloud" : avatar));
    }
}

function displayTime(timestamp) {
    return new Intl.DateTimeFormat(undefined, {dateStyle: "medium", timeStyle: "short"}).format(new Date(timestamp));
}

function applyProfile(data, recordCall = true) {
    profile = data;
    const changedSession = data.generation !== assistantGeneration;
    assistantGeneration = data.generation;
    if (changedSession) {
        clearProfileTaskCache();
        clearProfileFilesCache();
        if (recordCall && profileTasks.getClientRects().length) void loadProfileTasks();
    }
    assistantPaused = data.paused;
    assistantName = data.name;
    syncThinking();
    syncProfileToggle();
    if (changedSession || assistantPaused) {
        if (activeCall) {
            endCall(false, recordCall);
        }
        cancelMic();
        stopReading();
        interruptTextSends(!recordCall);
    }
    syncCallTitle();
    syncChatRegionLabel();
    document.querySelectorAll("[data-mobile-profile-open]").forEach((button) => {
        button.setAttribute("aria-label", `Open ${data.name}’s profile`);
    });
    document.querySelectorAll("[data-assistant-name]").forEach((node) => {
        node.textContent = data.name;
    });
    const emptyEl = document.querySelector("#empty");
    if (emptyEl) {
        const isDot = typeof activeThreadId === "undefined" || activeThreadId === "dot";
        emptyEl.textContent = `Your conversation with ${isDot ? data.name : "ChatTPG"} will appear here.`;
    }
    const browserEntryBtn = document.querySelector("#browser-entry");
    if (browserEntryBtn) {
        const label = browserEntryBtn.querySelector(".profile-option-label");
        if (!label) browserEntryBtn.textContent = `Your ${data.name}'s browser`;
        else browserEntryBtn.setAttribute("title", `Your ${data.name}'s browser`);
    }
    const contactCta = document.querySelector("#contact-cta-btn");
    if (contactCta) {
        contactCta.textContent = `Call your ${data.name}`;
    }
    document.querySelectorAll("[data-assistant-avatar]").forEach((node) => {
        paintAvatar(node, data.avatar, avatarImageUrl());
    });
    const lastActive = document.querySelector("#profile-last-active");
    lastActive.textContent = data.lastActive ? "Last active " + displayTime(data.lastActive) : "";
    lastActive.hidden = Boolean(activeCall) || !data.lastActive;
    pauseAction.querySelector("span").textContent = data.paused ? "Resume" : "Pause";
    pauseAction.querySelector("use").setAttribute("href",data.paused ? "#icon-resume-assistant" : "#icon-pause-assistant");
    document.querySelectorAll("[data-profile-status]").forEach(node => {
        node.dataset.idleStatus = data.paused ? "Paused" : data.lastActive ? "Last active " + displayTime(data.lastActive) : "No recent activity";
    });
    document.querySelector("#dot-talk").disabled = assistantPaused;
    document.querySelector("#call-open").disabled = assistantPaused;
    syncLockState();
    window.syncSearch?.();
    // Profile responses update the idle label, not the status of an actual
    // in-flight turn. Repaint from the existing foreground work state.
    syncThinking();
}

async function refreshProfile() {
    if (savingProfile) {
        return;
    }
    const number = ++profileRequest;
    try {
        const data = await request("/api/profile");
        if (number === profileRequest) {
            applyProfile(data);
        }
    } catch {
        // Chat stays available if profile status could not be fetched.
    }
}

async function saveProfile(action, values = {}) {
    if (savingProfile) {
        return;
    }
    savingProfile = true;
    profileRequest++;
    settingsSubmit.disabled = true;
    try {
        const data = await request("/api/profile", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({action, ...values}),
        });
        applyProfile(data, action !== "delete");
        if (action === "delete") {
            // Delete success is authoritative even when no generation changed.
            clearProfileTaskCache();
            clearProfileFilesCache();
            savedCallCards = [];
            callCardNodes.clear();
            activeThreadId = "dot";
            document.body.classList.remove("chat-thread-mode");
            if (typeof dotHistoryState !== "undefined") dotHistoryState = "confirmed";
            showHistory([]);
            if (typeof loadConversations === "function") {
                void loadConversations();
            }
        }
        assistantDialog.close();
        if (action === "resume") {
            showTurnStatus("Assistant resumed.");
        } else if (action === "pause") {
            showTurnStatus("");
        } else if (action === "reboot") {
            showTurnStatus("Assistant session rebooted.");
        } else if (action === "delete") {
            showTurnStatus("Saved assistant data deleted.");
        }
    } catch (error) {
        if (assistantDialog.open) {
            settingsError.textContent = error.message;
        } else {
            showTurnStatus(error.message, true);
        }
    } finally {
        savingProfile = false;
        settingsSubmit.disabled = false;
    }
}

const editors = {
    rename: {title: "Character", description: ""},
    avatar: {title: "Character", description: ""},
    instructions: {title: "Instructions", description: ""},
    reboot: {
        title: "Reboot assistant session",
        description: "This ends an active call and clears the conversation context used for new replies. Saved chat, your typed draft, and preferences stay.",
        submit: "Reboot assistant",
    },
    delete: {
        title: "Delete saved assistant data",
        description: "This permanently deletes all chats, message versions, call records, memories, assistant identity, instructions, scheduled reminders, activity, and uploaded and generated Space files. It ends any active call. Your account, provider settings, skills, appearance and coding workspaces stay. Type DELETE to confirm.",
        submit: "Delete saved data",
    },
};
const instructionsCounter = document.querySelector("#instructions-counter");
const instructionsHint = document.querySelector("#instructions-hint");

function updateInstructionsCounter() {
    if (instructionsCounter) {
        const len = instructionsField?.value?.length || 0;
        instructionsCounter.textContent = `${len.toLocaleString()} / 35,000`;
    }
}

instructionsField?.addEventListener("input", updateInstructionsCounter);
document.querySelector("#assistant-dialog-x")?.addEventListener("click", () => assistantDialog.close());

function updateAvatarOptions() {
    const customUrl = pickedAvatar?.url || avatarImageUrl();
    paintAvatar(document.querySelector("#avatar-preview-icon"), selectedAvatar, customUrl);
    if (customUrl) {
        paintAvatar(avatarCustomIcon, "custom", customUrl);
    }
    avatarOptions.querySelector("[data-avatar=custom]").hidden = !pickedAvatar && !profile?.customAvatar;
    let choice;
    avatarOptions.querySelectorAll("[data-avatar]").forEach((button) => {
        const selected = button.dataset.avatar === selectedAvatar;
        button.setAttribute("aria-pressed", String(selected));
        if (selected) choice=button.getAttribute("aria-label");
    });
    const selectedLabel=document.querySelector("#avatar-selected-label");
    if(selectedLabel) selectedLabel.textContent=choice || "Saved character";
}

function resetAvatarSelection() {
    avatarSelection++;
    if (pickedAvatar) {
        URL.revokeObjectURL(pickedAvatar.url);
        pickedAvatar = null;
    }
}

function imageDimensions(bytes) {
    const data = new DataView(bytes);
    if (data.byteLength < 24) {
        return [];
    }
    if (data.getUint32(0) === 0x89504e47 && data.getUint32(4) === 0x0d0a1a0a && data.getUint32(12) === 0x49484452) {
        return ["image/png", data.getUint32(16), data.getUint32(20)];
    }
    if (data.getUint16(0) === 0xffd8) {
        let offset = 2;
        while (offset + 4 <= data.byteLength && data.getUint8(offset++) === 0xff) {
            while (offset + 3 <= data.byteLength && data.getUint8(offset) === 0xff) {
                offset++;
            }
            if (offset + 3 > data.byteLength) {
                break;
            }
            const marker = data.getUint8(offset++);
            const size = data.getUint16(offset);
            if (marker === 0xd9 || marker === 0xda || size < 2 || offset + size > data.byteLength) {
                break;
            }
            if (size >= 8 && marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
                return ["image/jpeg", data.getUint16(offset + 5), data.getUint16(offset + 3)];
            }
            offset += size;
        }
    }
    return [];
}

async function avatarThumbnail(file) {
    if (!file.size || file.size > 3 * 1024 * 1024) {
        throw new Error("Choose a PNG or JPEG up to 3 MiB.");
    }
    const bytes = await file.arrayBuffer();
    const [type, width, height] = imageDimensions(bytes);
    if (!type || (file.type && file.type !== type) || !width || !height ||
        width > 4096 || height > 4096 || width * height > 8_000_000) {
        throw new Error("Choose a valid PNG or JPEG no larger than 4096 pixels per side and 8 megapixels.");
    }
    const image = await createImageBitmap(new Blob([bytes], {type}));
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 160;
    try {
        const size = Math.min(image.width, image.height);
        canvas.getContext("2d").drawImage(image, (image.width - size) / 2, (image.height - size) / 2,
            size, size, 0, 0, 160, 160);
    } finally {
        image.close();
    }
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob) {
        throw new Error("Could not create the avatar thumbnail.");
    }
    let raw = "";
    for (const octet of new Uint8Array(await blob.arrayBuffer())) {
        raw += String.fromCharCode(octet);
    }
    return {image: btoa(raw), url: URL.createObjectURL(blob)};
}

document.querySelector("#avatar-add").addEventListener("click", () => avatarFile.click());
avatarFile.addEventListener("change", async () => {
    const [file] = avatarFile.files;
    avatarFile.value = "";
    if (!file) {
        return;
    }
    const selection = ++avatarSelection;
    settingsError.textContent = "";
    settingsSubmit.disabled = true;
    try {
        const thumbnail = await avatarThumbnail(file);
        if (selection !== avatarSelection || !assistantDialog.open) {
            URL.revokeObjectURL(thumbnail.url);
            return;
        }
        if (pickedAvatar) {
            URL.revokeObjectURL(pickedAvatar.url);
        }
        pickedAvatar = thumbnail;
        selectedAvatar = "custom";
        updateAvatarOptions();
    } catch (error) {
        if (selection === avatarSelection && assistantDialog.open) {
            settingsError.textContent = error.message || "Could not read the selected image.";
        }
    } finally {
        if (selection === avatarSelection) {
            settingsSubmit.disabled = false;
        }
    }
});
assistantDialog.addEventListener("close", () => {
    if (!assistantDialog.open) {
        resetAvatarSelection();
        settingsSubmit.disabled = false;
    }
});

document.querySelector("#resume-composer")?.addEventListener("click", async () => {
    const b = document.querySelector("#resume-composer");
    if (!assistantPaused || savingProfile) return;
    b.disabled = true;
    await saveProfile("resume");
    b.disabled = false;
    if (!assistantPaused && !input.disabled) input.focus({preventScroll:true});
});

function openAssistantEditor(action) {
    if (!profile || savingProfile) {
        showTurnStatus("Assistant settings are unavailable. Reload the page to try again.", true);
        return;
    }
    if (action === "pause") {
        void saveProfile(assistantPaused ? "resume" : "pause");
        return;
    }
    const focusName = action === "rename";
    dialogAction = action === "rename" ? "avatar" : action;
    const editor = editors[dialogAction];
    document.querySelector("#assistant-dialog-title").textContent = editor.title;
    const descEl = document.querySelector("#assistant-dialog-description");
    descEl.textContent = editor.description;
    descEl.hidden = !editor.description;
    settingsSubmit.textContent = editor.submit || "Save";
    settingsSubmit.classList.toggle("end-call", dialogAction === "delete");
    settingsError.textContent = "";
    const hasDeleteField = dialogAction === "delete";
    assistantEdit.hidden = assistantEditLabel.hidden = !hasDeleteField;
    assistantEdit.required = hasDeleteField;
    assistantEdit.maxLength = 6;
    assistantEdit.value = "";
    assistantEditLabel.textContent = "Confirmation";
    instructionsField.hidden = instructionsLabel.hidden = dialogAction !== "instructions";
    instructionsField.value = profile.instructions;
    if (instructionsCounter) {
        instructionsCounter.hidden = dialogAction !== "instructions";
    }
    if (instructionsHint) {
        instructionsHint.hidden = dialogAction !== "instructions";
    }
    updateInstructionsCounter();
    avatarOptions.hidden = dialogAction !== "avatar";
    avatarNameInput.required = dialogAction === "avatar";
    avatarNameInput.value = profile.name;
    resetAvatarSelection();
    selectedAvatar = profile.avatar;
    updateAvatarOptions();
    assistantDialog.showModal();
    if (hasDeleteField) {
        assistantEdit.focus();
    } else if (dialogAction === "instructions") {
        instructionsField.focus();
    } else if (dialogAction === "avatar") {
        if (focusName) {
            avatarNameInput.focus();
            avatarNameInput.select();
        } else {
            (avatarOptions.querySelector("[aria-pressed=true]:not([hidden])") || avatarNameInput).focus();
        }
    } else {
        document.querySelector("#assistant-dialog-close").focus();
    }
}

function resetAssistantDisclosures(container) {
    for (const button of container.querySelectorAll(".assistant-menu-disclosure")) {
        button.setAttribute("aria-expanded", "false");
        delete button.dataset.openBy;
        const group = document.getElementById(button.getAttribute("aria-controls"));
        if (group) group.hidden = true;
    }
}
function positionAssistantAdvanced() {
    if (!assistantMenu.open) return;
    const panel = assistantMenu.querySelector(".theme-options");
    const rect = panel.getBoundingClientRect();
    const width = Math.min(240, innerWidth - 16);
    panel.dataset.submenuSide = innerWidth <= 672 ? "inline" : rect.left >= width + 12 ? "left" : innerWidth - rect.right >= width + 12 ? "right" : "inline";
}
window.addEventListener("resize", positionAssistantAdvanced);
function showAssistantDisclosure(button, container, source) {
    resetAssistantDisclosures(container);
    if (container === assistantMenu) setCallOptionsExpanded(false);
    button.setAttribute("aria-expanded", "true");
    button.dataset.openBy = source;
    document.getElementById(button.getAttribute("aria-controls")).hidden = false;
    if (container === assistantMenu) positionAssistantAdvanced();
}
function toggleAssistantDisclosure(button, container, pointerActivation = false) {
    stopAssistantHoverClose();
    if (button.getAttribute("aria-expanded") === "true") {
        if (pointerActivation && button.dataset.openBy === "hover") {
            // First explicit click pins the preview; second click dismisses.
            button.dataset.openBy = "explicit";
        } else resetAssistantDisclosures(container);
    } else showAssistantDisclosure(button,container,"explicit");
}
// On fine-pointer desktop, disclose Advanced on hover, with enough time
// to cross the small gap into the side panel. Touch and keyboard activation
// keep the explicit disclosure behavior.
const assistantFineHover = matchMedia("(hover: hover) and (pointer: fine)");
let assistantHoverClose = 0;
function stopAssistantHoverClose() {
    clearTimeout(assistantHoverClose);
    assistantHoverClose = 0;
}
function openAssistantHover(button, container) {
    stopAssistantHoverClose();
    // A deliberate Call options disclosure must not be dismissed by the
    // pointer merely passing over Advanced.
    if (container === assistantMenu && callOptionsToggle.getAttribute("aria-expanded") === "true") return;
    if (button.getAttribute("aria-expanded") !== "true") showAssistantDisclosure(button,container,"hover");
}
function wireAssistantDisclosureHover(container) {
    for (const button of container.querySelectorAll(".assistant-menu-disclosure")) {
        const group = document.getElementById(button.getAttribute("aria-controls"));
        const leave = event => {
            if (!assistantFineHover.matches || event.pointerType !== "mouse") return;
            if (button.contains(event.relatedTarget) || group.contains(event.relatedTarget)) return;
            stopAssistantHoverClose();
            assistantHoverClose = setTimeout(() => {
                if (container.isConnected && button.dataset.openBy === "hover" &&
                    !button.matches(":hover") && !group.matches(":hover") &&
                    !button.contains(document.activeElement) && !group.contains(document.activeElement)) {
                    resetAssistantDisclosures(container);
                }
            }, 250);
        };
        button.addEventListener("pointerenter", event => {
            if (assistantFineHover.matches && event.pointerType === "mouse") openAssistantHover(button,container);
        });
        button.addEventListener("pointerleave", leave);
        group.addEventListener("pointerenter", stopAssistantHoverClose);
        group.addEventListener("pointerleave", leave);
    }
}
wireAssistantDisclosureHover(assistantMenu);
function closeAssistantMenu(restoreFocus = false) {
    stopAssistantHoverClose();
    assistantMenu.open = false;
    resetAssistantDisclosures(assistantMenu);
    setCallOptionsExpanded(false);
    if (restoreFocus) assistantMenu.querySelector("summary").focus();
}
assistantMenu.addEventListener("toggle", () => {
    if (!assistantMenu.open) {
        stopAssistantHoverClose();
        resetAssistantDisclosures(assistantMenu);
        setCallOptionsExpanded(false);
    } else positionAssistantAdvanced();
});
// A disclosure is part of the normal page tab order, not a modal focus trap.
// When focus moves outside, dismiss it without stealing the new focus target.
assistantMenu.addEventListener("focusout", event => {
    if (assistantMenu.open && event.relatedTarget && !assistantMenu.contains(event.relatedTarget)) {
        closeAssistantMenu();
    }
});
assistantMenu.addEventListener("focusin", event => {
    const preview = assistantMenu.querySelector('.assistant-menu-disclosure[data-open-by="hover"]');
    if (!preview) return;
    const group = document.getElementById(preview.getAttribute("aria-controls"));
    if (!preview.contains(event.target) && !group.contains(event.target) &&
        !preview.matches(":hover") && !group.matches(":hover")) resetAssistantDisclosures(assistantMenu);
});
assistantMenu.addEventListener("click", (event) => {
    const disclosure = event.target.closest(".assistant-menu-disclosure");
    if (disclosure) {
        toggleAssistantDisclosure(disclosure, assistantMenu,
            assistantFineHover.matches && event.detail > 0 && disclosure.matches(":hover"));
        return;
    }
    const action = event.target.closest("[data-assistant-action]")?.dataset.assistantAction;
    if (action) {
        closeAssistantMenu(true);
        openAssistantEditor(action);
    }
});
assistantMenu.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && assistantMenu.open) {
        event.preventDefault();
        const disclosure = assistantMenu.querySelector(".assistant-menu-disclosure[aria-expanded=true]");
        if (assistantMenu.contains(callOptionsToggle) && callOptionsToggle.getAttribute("aria-expanded")==="true") {
            setCallOptionsExpanded(false);
            callOptionsToggle.focus();
        } else if (disclosure) {
            resetAssistantDisclosures(assistantMenu);
            disclosure.focus();
        } else closeAssistantMenu(true);
    }
});
document.addEventListener("pointerdown", (event) => {
    if (assistantMenu.open && !assistantMenu.contains(event.target)) closeAssistantMenu();
});
document.querySelectorAll("[data-avatar-picker]").forEach((button) => {
    button.addEventListener("click", () => {
        if (button.id === "profile-avatar" && typeof activeCall !== "undefined" && activeCall) {
            return;
        }
        openAssistantEditor("avatar");
    });
});
document.querySelectorAll("[data-profile-rename]").forEach((button) => {
    button.addEventListener("click", () => openAssistantEditor("rename"));
});
document.querySelectorAll("[data-mobile-profile-open]").forEach((button) => {
    button.addEventListener("click", () => document.querySelector("#mobile-profile").showModal());
});
document.querySelector("#assistant-dialog-close").addEventListener("click", () => assistantDialog.close());
document.querySelector("#more-diagnostics-btn")?.addEventListener("click", () => {
    if (typeof closeSidebarPopovers === "function") {
        closeSidebarPopovers();
    }
    if (typeof closeMobileSidebar === "function") {
        closeMobileSidebar();
    }
    document.querySelector("#diagnostics-dialog").showModal();
});
avatarOptions.addEventListener("click", (event) => {
    const avatar = event.target.closest("[data-avatar]")?.dataset.avatar;
    if (avatar) {
        selectedAvatar = avatar;
        updateAvatarOptions();
    }
});
assistantForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = {
        name: avatarNameInput.value.trim(),
        instructions: instructionsField.value,
        avatar: selectedAvatar,
        confirmation: assistantEdit.value,
    };
    if (dialogAction === "delete" && values.confirmation !== "DELETE") {
        settingsError.textContent = "Type DELETE to confirm.";
        return;
    }
    if (dialogAction === "avatar") {
        if (!values.name || values.name.length > 40) {
            settingsError.textContent = "Enter a name between 1 and 40 characters.";
            avatarNameInput.focus();
            return;
        }
        void saveProfile("identity", {
            name: values.name,
            avatar: selectedAvatar,
            ...(selectedAvatar === "custom" && pickedAvatar ? {image: pickedAvatar.image} : {}),
        });
        return;
    }
    const field = {instructions: "instructions", delete: "confirmation"}[dialogAction];
    void saveProfile(dialogAction, field ? {[field]: values[field]} : {});
});

/* Contact ChatTPG Anywhere, Slack Webhook, Settings & Plugins, and Reminders */
const contactDialog = document.querySelector("#contact-dialog");
document.querySelector("#contact-close-x")?.addEventListener("click", () => contactDialog?.close());
document.querySelector("#contact-call-btn")?.addEventListener("click", () => {
    contactDialog?.close();
    callOpen?.click();
});
document.querySelector("#contact-cta-btn")?.addEventListener("click", () => {
    contactDialog?.close();
    callOpen?.click();
});
document.querySelector("#contact-slack-btn")?.addEventListener("click", () => {
    contactDialog?.close();
    slackDialog?.showModal();
});

const slackStatusEl = document.querySelector("#slack-status");
const slackMsgInput = document.querySelector("#slack-message-input");
document.querySelector("#slack-close-btn")?.addEventListener("click", () => slackDialog?.close());
document.querySelector("#slack-open-settings")?.addEventListener("click", () => {
    slackDialog?.close();
    void openSettingsDialog();
});
document.querySelector("#slack-send-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!slackMsgInput?.value.trim()) {
        if (slackStatusEl) {
            slackStatusEl.textContent = "Enter a message to post to Slack.";
        }
        return;
    }
    try {
        await request("/api/slack", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({text: slackMsgInput.value.trim(), title: assistantName}),
        });
        slackMsgInput.value = "";
        if (slackStatusEl) {
            slackStatusEl.className = "turn-status";
            slackStatusEl.textContent = "Sent to Slack webhook.";
        }
    } catch (error) {
        if (slackStatusEl) {
            slackStatusEl.className = "turn-status error";
            slackStatusEl.textContent = error.message;
        }
    }
});

const settingsDialog = document.querySelector("#settings-dialog");
const settingsSaveStatus = document.querySelector("#settings-save-status");
// The single-user local form is not the signed-in BYOK connection picker.
// Never permit edits or saves against a previous opening's model snapshot.
let localSettingsEpoch=0,localSettingsLoaded=false,localSettingsSaving=false;
const localSettingsForm=()=>document.querySelector('#settings-form[data-local-personal-keys="true"]');
function localSettingsControls(blocked,busy=false){
    const form=localSettingsForm();if(!form)return;
    for(const field of form.querySelectorAll('fieldset'))field.disabled=blocked;
    form.querySelector('button[type="submit"]').disabled=blocked;
    const close=form.querySelector('#settings-close-btn');if(close)close.disabled=localSettingsSaving;
    form.setAttribute('aria-busy',String(busy));
}
function localSettingsCurrent(epoch,scope,account){
    return epoch===localSettingsEpoch && settingsDialog.open && !workspaceSessionBlocked && account===window.account && scope===(window.account?.sessionContext||null);
}
function applyLocalModelStatus(data){
    modelStatus.textContent=data.modelStatus?.message||"";
    chatReady=Boolean(data.modelStatus?.ready);
    window.refreshModel?.(data);
    syncLockState();
}
settingsDialog?.addEventListener('close',()=>{
    // A native close event may arrive after a new open; never invalidate it.
    if(!localSettingsForm()||settingsDialog.open)return;
    ++localSettingsEpoch;localSettingsLoaded=false;
    localSettingsControls(true,localSettingsSaving);
});
settingsDialog?.addEventListener('cancel',event=>{
    if(localSettingsForm()&&localSettingsSaving)event.preventDefault();
});

function populateLocalProviderSettings(data) {
    const cfg = data.config || {};
    document.querySelector("#cfg-provider").value = cfg.provider || "ollama";
    const localModel = document.querySelector("#cfg-ollama-model");
    const automaticRow = document.querySelector("#cfg-ollama-auto-row");
    const automatic = document.querySelector("#cfg-ollama-auto");
    const selectionNote = document.querySelector("#cfg-ollama-selection-note");
    const selection = data.modelStatus?.localOllamaSelection;
    if (automaticRow && automatic && selectionNote) {
        automaticRow.hidden = !selection;
        selectionNote.hidden = !selection;
        automatic.checked = selection?.automatic === true;
        automatic.disabled = !selection || selection.autoAvailable !== true;
        localModel.disabled = Boolean(selection && automatic.checked);
        localModel.value = selection ? (automatic.checked ? selection.model || "" : selection.model || cfg.ollama_model || "") : cfg.ollama_model || "qwen3:1.7b";
        selectionNote.textContent = selection?.reason || (selection ? "An explicitly chosen model stays selected until you change it. No model is downloaded automatically." : "");
        automatic.onchange = () => {
            localModel.disabled = automatic.checked;
            selectionNote.textContent = automatic.checked ? "Save to choose from installed local models using the available RAM. No download or paid fallback." : "Choose one of the installed local models. Your choice will stay selected until you change it.";
            if (!automatic.checked) localModel.focus();
        };
    } else localModel.value = cfg.ollama_model || "qwen3:1.7b";
    document.querySelector("#cfg-gemini-model").value = cfg.gemini_model || "gemini-2.5-flash";
    document.querySelector("#cfg-openai-model").value = cfg.openai_model || "gpt-4o-mini";
    document.querySelector("#cfg-tts-mode").value = cfg.tts_mode || "auto";
    document.querySelector("#cfg-search-provider").value = cfg.search_provider || "builtin";
    document.querySelector("#cfg-auto-memory").checked = cfg.auto_memory !== "0";

    document.querySelector("#cfg-gemini-key").value = "";
    document.querySelector("#cfg-openai-key").value = "";
    document.querySelector("#cfg-search-key").value = "";
    document.querySelector("#cfg-slack-url").value = "";
    document.querySelector("#cfg-gemini-status").textContent = cfg.gemini_api_key_configured ? `Saved (${cfg.gemini_api_key_preview})` : "Not set";
    document.querySelector("#cfg-openai-status").textContent = cfg.openai_api_key_configured ? `Saved (${cfg.openai_api_key_preview})` : "Not set";
    document.querySelector("#cfg-search-status").textContent = cfg.search_api_key_configured ? `Saved (${cfg.search_api_key_preview})` : "Not set";
    document.querySelector("#cfg-slack-status").textContent = cfg.slack_webhook_url_configured ? `Saved (${cfg.slack_webhook_url_preview})` : "Not set";

    const ollamaList = document.querySelector("#ollama-models-list");
    const pulled = data.modelStatus?.installedOllamaModels || [];
    ollamaList.replaceChildren(...pulled.map((tag) => {
        const opt = document.createElement("option");
        opt.value = tag;
        return opt;
    }));

    const tts = data.tts || {};
    document.querySelector("#cfg-tts-caps").textContent =
        `Installed voices: ${(tts.localLanguages || []).join(", ") || "none"} · ` +
        `Edge neural TTS: ${tts.edgeTtsInstalled ? "installed" : "not installed"} · ` +
        `OpenAI TTS: ${tts.openaiTtsReady ? "key saved" : "no key"}`;

}
function populateSettingsUI(data,includeLocal=false) {
    if (includeLocal&&localSettingsForm()) populateLocalProviderSettings(data);
    const pluginsUl = document.querySelector("#plugins-status-list");
    pluginsUl.replaceChildren(...(data.plugins || []).map((pl) => {
        const li = document.createElement("li");
        const info = document.createElement("div");
        const title = document.createElement("strong");
        title.textContent = pl.name;
        const desc = document.createElement("div");
        desc.className = "profile-meta";
        desc.textContent = pl.description;
        info.append(title, desc);
        const badge = document.createElement("span");
        badge.className = "key-badge";
        badge.textContent = pl.connected ? "Ready" : "Not configured";
        li.append(info, badge);
        return li;
    }));
}

async function openSettingsDialog() {
    assistantMenu.open = false;
    if (typeof closeMobileSidebar === "function") {
        closeMobileSidebar();
    }
    if(settingsDialog.open)return;
    if(!localSettingsForm()){settingsDialog.showModal();return;}
    if(localSettingsSaving){showTurnStatus("Wait for the current settings save to finish.",true);return;}
    const epoch=++localSettingsEpoch,account=window.account,scope=account?.sessionContext||null;
    localSettingsLoaded=false;localSettingsSaving=false;
    localSettingsControls(true,true);
    settingsSaveStatus.className="turn-status";
    settingsSaveStatus.textContent="Loading current settings…";
    settingsDialog.showModal();
    const readEpoch=workspaceModelEpoch;
    try {
        const data=await request("/api/settings",{cache:"no-store",signal:AbortSignal.timeout(45000)});
        if(!localSettingsCurrent(epoch,scope,account)||!currentWorkspaceModelEpoch(readEpoch)||workspaceModelPendingEpoch!==null)return;
        populateSettingsUI(data,true);
        localSettingsLoaded=true;
        localSettingsControls(false);
        settingsSaveStatus.textContent="";
        ++workspaceModelEpoch;applyLocalModelStatus(data);
    } catch (error) {
        if(!localSettingsCurrent(epoch,scope,account)||!currentWorkspaceModelEpoch(readEpoch))return;
        localSettingsControls(true);
        invalidateWorkspaceModelStatus();
        settingsSaveStatus.className="turn-status error";
        settingsSaveStatus.textContent="Could not load current settings. Close and reopen to retry.";
    }
}

const pluginsDialog = document.querySelector("#plugins-dialog");

async function openPluginsDialog() {
    assistantMenu.open = false;
    if (typeof closeMobileSidebar === "function") {
        closeMobileSidebar();
    }
    pluginsDialog?.showModal();
    try {
        populateSettingsUI(await request("/api/settings"));
    } catch {
        // Keep plugins modal responsive if status refresh fails.
    }
}

/* Full-Page Plugins & Skills Directory */
const pluginsViewEl = document.querySelector("#plugins-view");
const pluginsDirGridEl = document.querySelector("#plugins-directory-grid");
const pluginsSearchEl = document.querySelector("#plugins-search");
let pluginsCatalogData = [];
let pluginCatalogState = "loading";
let pluginCatalogSerial = 0;
let activePluginTab = "plugins";
let pluginSection = "";
let pluginSectionScroll = 0;

async function openPluginsView({tab="plugins"}={}) {
    if (!pluginsViewEl) return;
    if (typeof closeSidebarPopovers === "function") closeSidebarPopovers();
    if (typeof closeMobileSidebar === "function") closeMobileSidebar();
    closeSpaceView();
    document.querySelector(".chat").hidden = true;
    pluginsViewEl.hidden = false;
    selectPluginTab(tab);
    const serial = ++pluginCatalogSerial;
    pluginCatalogState = "loading";
    pluginsCatalogData = [];
    renderPluginsDirectory();
    try {
        const res = await routeRead("/api/settings?scope=plugins");
        if (serial !== pluginCatalogSerial || workspaceSessionBlocked || pluginsViewEl.hidden) return;
        pluginsCatalogData = res.plugins || [];
        pluginCatalogState = "ready";
    } catch {
        if (serial !== pluginCatalogSerial || workspaceSessionBlocked || pluginsViewEl.hidden) return;
        pluginCatalogState = "error";
    }
    if (workspaceSessionBlocked || pluginsViewEl.hidden) return;
    const driveCheck=refreshHostedDriveState();
    renderPluginsDirectory();
    void driveCheck.then(() => {
        if (!workspaceSessionBlocked && !pluginsViewEl.hidden) renderPluginsDirectory();
    });
    void loadWorkspaceMarks().then(() => {
        if (!workspaceSessionBlocked && !pluginsViewEl.hidden) renderPluginsDirectory();
    });
}

document.querySelector("#sidebar-plugins-btn")?.addEventListener("click", () => void openPluginsView());
document.querySelector("#plugins-view-back")?.addEventListener("click", closeSpaceView);

pluginsSearchEl?.addEventListener("input", () => { referencePage = 1; renderPluginsDirectory(); });
document.querySelectorAll("[data-plugin-tab]").forEach((btn) => {
    btn.setAttribute("role","tab");
    btn.setAttribute("aria-selected",String(btn.classList.contains("is-active")));
    btn.setAttribute("aria-controls","plugins-directory-grid");
    btn.tabIndex=btn.classList.contains("is-active")?0:-1;
    btn.addEventListener("keydown",event=>{
        if(!["ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;
        event.preventDefault();
        const tabs=[...document.querySelectorAll("[data-plugin-tab]")],current=tabs.indexOf(btn);
        const next=event.key==="Home"?tabs[0]:event.key==="End"?tabs[tabs.length-1]:tabs[(current+(event.key==="ArrowRight"?1:-1)+tabs.length)%tabs.length];
        next.click();next.focus();
    });
    btn.addEventListener("click", () => selectPluginTab(btn.dataset.pluginTab));
});
function selectPluginTab(tab,{query="",category="all"}={}) {
    activePluginTab = ["plugins","skills","archive"].includes(tab)?tab:"plugins";
    pluginSection = "";
    document.querySelectorAll("[data-plugin-tab]").forEach(b=>{
        const selected=b.dataset.pluginTab===activePluginTab;
        b.classList.toggle("is-active",selected);b.setAttribute("aria-selected",String(selected));b.tabIndex=selected?0:-1;
    });
    pluginsSearchEl.value=query;
    pluginFilter.value="all";
    referencePage=1;
    syncDirectoryCategories(category);
    renderPluginsDirectory();
    if (!pluginsViewEl.hidden)window.writeWorkspaceRoute("plugins",activePluginTab);
    if (activePluginTab==="archive") void refreshWorkspaceReference();
}
document.querySelector("#plugins-close-x")?.addEventListener("click", () => pluginsDialog?.close());
document.querySelector("#plugins-close-btn")?.addEventListener("click", () => pluginsDialog?.close());

document.querySelectorAll("[data-suggest]").forEach((btn) => {
    btn.addEventListener("click", () => {
        if (!input) return;
        input.value = btn.dataset.suggest || "";
        if (typeof resizeComposer === "function") resizeComposer();
        if (typeof syncSendButton === "function") syncSendButton();
        document.querySelector("#composer")?.requestSubmit();
    });
});

document.querySelector("#projects-toggle-btn")?.addEventListener("click", event => {
    const list = document.querySelector("#project-list");
    if (list) {
        list.hidden = !list.hidden;
        event.currentTarget.setAttribute("aria-expanded", String(!list.hidden));
    }
});
/* Chat / Work Mode Toggle & Temporary Chat */
let workMode = "chat";
document.querySelectorAll("[data-work-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
        workMode = btn.dataset.workMode === "work" ? "work" : "chat";
        window.syncWorkspaceRoute();
        document.querySelectorAll("[data-work-mode]").forEach((b) => {
            const active = b.dataset.workMode === workMode;
            b.classList.toggle("is-active", active);
            b.setAttribute("aria-selected", String(active));
        });
        if (input) {
            input.placeholder = workMode === "work" ? "Work with ChatTPG (tasks, files, code)…" : "Send a message";
        }
        const heroTitle = document.querySelector("#home-hero-title");
        if (heroTitle && document.body.classList.contains("is-empty-home") && activeThreadId !== "__temp__") {
            heroTitle.textContent = workMode === "work" ? "What should we work on?" : "What's on your mind today?";
        }
    });
});

document.querySelector("#temp-chat-btn")?.addEventListener("click", async () => {
    if (typeof switchThread === "function") {
        const initial = activeThreadId;
        await window.prefsReady;
        if (initial !== "__temp__") {
            // A different device may have changed the preference since this tab opened.
            // Fail closed if the current saved privacy choice cannot be retrieved.
            try {
                const {config} = await request("/api/settings");
                window.prefs.temporaryPersonalized = JSON.parse(config.ui_prefs || "{}").temporaryPersonalized === true;
            } catch { window.prefs.temporaryPersonalized = false; }
        }
        if (activeThreadId === initial) await switchThread(initial === "__temp__" ? "__draft__" : "__temp__");
    }
});

/* Profile Activity / Files Tabs */
const profileFilesListEl = document.querySelector("#profile-files-list");
const profileFilesEmptyEl = document.querySelector("#profile-files-empty");
document.querySelectorAll("[data-profile-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
        const target = tab.dataset.profileTab;
        document.querySelectorAll("[data-profile-tab]").forEach((t) => {
            const active = t.dataset.profileTab === target;
            t.classList.toggle("is-active", active);
            t.setAttribute("aria-selected", String(active));
            t.tabIndex = active ? 0 : -1;
        });
        const actEl = document.querySelector("#profile-tab-activity");
        const filesEl = document.querySelector("#profile-tab-files");
        const custEl = document.querySelector("#profile-tab-customize");
        if (actEl) actEl.hidden = target !== "activity";
        if (filesEl) filesEl.hidden = target !== "files";
        if (custEl) custEl.hidden = target !== "customize";
        if (target === "files") {
            void refreshProfileFiles();
        }
    });
});
document.querySelector(".profile-tabs").addEventListener("keydown", event => {
    const tabs = [...document.querySelectorAll("[data-profile-tab]")];
    const index = tabs.indexOf(event.target);
    if (index < 0) return;
    let next;
    if (event.key === "ArrowRight") next=(index+1)%tabs.length;
    else if (event.key === "ArrowLeft") next=(index+tabs.length-1)%tabs.length;
    else if (event.key === "Home") next=0;
    else if (event.key === "End") next=tabs.length-1;
    else return;
    event.preventDefault();
    tabs[next].focus();
    tabs[next].click();
});
document.querySelector("#prof-edit-instructions")?.addEventListener("click", () => openAssistantEditor("instructions"));

/* Space Workspace View */
const spaceViewEl = document.querySelector("#space-view");
const spaceFilesListEl = document.querySelector("#space-files-list");
const spaceSearchInput = document.querySelector("#space-search");
let spaceFilesData = [];
let spaceCategory = "all";

function renderSpaceFiles() {
    if (!spaceFilesListEl) {
        return;
    }
    const q = (spaceSearchInput?.value || "").trim().toLowerCase();
    const filtered = spaceFilesData.filter((f) => {
        if (q && !(f.name || "").toLowerCase().includes(q)) return false;
        const mime = (f.mime || "").toLowerCase();
        if (spaceCategory === "images") return mime.startsWith("image/");
        if (spaceCategory === "audio") return mime.startsWith("audio/");
        if (spaceCategory === "documents") return !mime.startsWith("image/") && !mime.startsWith("audio/");
        return true;
    });
    if (!filtered.length) {
        const emptyLi = document.createElement("li");
        emptyLi.className = "profile-meta";
        emptyLi.textContent = "No files in Space yet.";
        spaceFilesListEl.replaceChildren(emptyLi);
        return;
    }
    spaceFilesListEl.replaceChildren(...filtered.map((f) => {
        const li = document.createElement("li");
        li.className = "space-file-card";
        if ((f.mime || "").startsWith("image/") && f.source === "generated") {
            const thumb = document.createElement("img");
            thumb.className = "space-thumb";
            thumb.src = `/api/files/${f.id}?inline=1`;
            thumb.alt = f.name;
            li.append(thumb);
        }
        const nameEl = document.createElement("strong");
        nameEl.textContent = f.name;
        const metaEl = document.createElement("span");
        metaEl.className = "profile-meta";
        metaEl.textContent = `${f.source === "uploaded" ? "Uploaded" : "Generated"} · ${Math.max(1, Math.round((f.size || 0) / 1024))} KB`;
        const actions = document.createElement("div");
        actions.className = "space-file-actions";
        if (f.source === "generated") {
            const dl = document.createElement("a");
            dl.href = `/api/files/${f.id}`;
            dl.download = f.name;
            dl.textContent = "Download";
            actions.append(dl);
        }
        const del = document.createElement("button");
        del.type = "button";
        del.textContent = "Delete";
        del.addEventListener("click", async () => {
            if (!confirm("Delete this file from your ChatTPG workspace?")) return;
            try {
                const res = await request("/api/space/files", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ action: "delete", id: f.id, source: f.source }),
                });
                spaceFilesData = res.files || [];
                renderSpaceFiles();
            } catch (err) {
                showTurnStatus(err.message || "Could not delete file.", true);
            }
        });
        actions.append(del);
        li.append(nameEl, metaEl, actions);
        return li;
    }));
}

async function openSpaceView() {
    if (!spaceViewEl) return;
    if (typeof closeMobileSidebar === "function") closeMobileSidebar();
    closeSpaceView();
    document.querySelector(".chat").hidden = true;
    spaceViewEl.hidden = false;
    try {
        const res = await request("/api/space/files");
        spaceFilesData = res.files || [];
        renderSpaceFiles();
    } catch {
        spaceFilesData = [];
        renderSpaceFiles();
    }
}

function closeSpaceView() {
    ++workspaceViewEpoch;
    if (!activeCall && (profileOpen || browserOpen || transcriptOpen)) {
        profileOpen = browserOpen = transcriptOpen = false;
        syncCallSurface();
    }
    if (spaceViewEl) spaceViewEl.hidden = true;
    const pluginsEl = document.querySelector("#plugins-view");
    if (pluginsEl) {
        pluginsEl.hidden = true;
        pluginsEl.querySelector(".connector-page[open]")?.close();
    }
    const codingEl = document.querySelector("#coding-view");
    if (codingEl) codingEl.hidden = true;
    const fullSettingsEl = document.querySelector("#full-settings-view");
    if (fullSettingsEl) {window.closeEmbeddedProviderSettings?.();fullSettingsEl.hidden = true;}
    const chatEl = document.querySelector(".chat");
    if (chatEl) chatEl.hidden = false;
    window.syncWorkspaceRoute();
    // Opening one full page closes another synchronously first. Only resume
    // the deferred underlying history if this action actually reveals chat.
    queueMicrotask(()=>window.resumeDeferredWorkspaceHistory?.());
}

document.querySelector("#space-view-grid")?.addEventListener("click", () => {
    spaceFilesListEl?.classList.remove("space-files-list-mode");
    spaceFilesListEl?.classList.add("space-files-grid");
    document.querySelector("#space-view-grid")?.classList.add("is-active");
    document.querySelector("#space-view-list")?.classList.remove("is-active");
});
document.querySelector("#space-view-list")?.addEventListener("click", () => {
    spaceFilesListEl?.classList.remove("space-files-grid");
    spaceFilesListEl?.classList.add("space-files-list-mode");
    document.querySelector("#space-view-list")?.classList.add("is-active");
    document.querySelector("#space-view-grid")?.classList.remove("is-active");
});

/* Coding Workspace */
const codingViewEl = document.querySelector("#coding-view");
document.querySelector("#more-coding-btn")?.addEventListener("click", () => {
    if (typeof closeSidebarPopovers === "function") closeSidebarPopovers();
    if (typeof closeMobileSidebar === "function") closeMobileSidebar();
    closeSpaceView();
    document.querySelector(".chat").hidden = true;
    if (codingViewEl) codingViewEl.hidden = false;
    window.writeWorkspaceRoute("coding");
});
document.querySelector("#coding-back-btn")?.addEventListener("click", closeSpaceView);
document.querySelector("#coding-task-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const taskTxt = document.querySelector("#coding-task-input")?.value?.trim();
    if (!taskTxt) return;
    closeSpaceView();
    if (typeof switchThread === "function") {
        await switchThread("__draft__");
    }
    if (input) {
        input.value = taskTxt;
        if (typeof resizeComposer === "function") resizeComposer();
        if (typeof syncSendButton === "function") syncSendButton();
        document.querySelector("#composer")?.requestSubmit();
    }
});

/* Full-Page Settings Workspace */
const fullSettingsViewEl = document.querySelector("#full-settings-view");
const fullSettingsContentEl = document.querySelector("#full-settings-content");
let activeSettingsCat = "general";

document.querySelector("#sidebar-space-btn")?.addEventListener("click", () => void window.openSpaceView("Suggested"));
document.querySelector("#space-back-btn")?.addEventListener("click", closeSpaceView);
document.querySelector("#space-upload-btn")?.addEventListener("click", () => document.querySelector("#attachments")?.click());
spaceSearchInput?.addEventListener("input", renderSpaceFiles);
document.querySelectorAll("[data-space-cat]").forEach((btn) => {
    btn.addEventListener("click", () => {
        spaceCategory = btn.dataset.spaceCat || "all";
        document.querySelectorAll("[data-space-cat]").forEach((b) => b.classList.toggle("is-active", b === btn));
        renderSpaceFiles();
    });
});
document.querySelector("#settings-close-btn")?.addEventListener("click", () => {if(!localSettingsSaving)settingsDialog?.close();});

document.querySelector("#settings-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if(!localSettingsForm()||!localSettingsLoaded||localSettingsSaving||!settingsDialog.open||workspaceSessionBlocked)return;
    if(workspaceModelPendingEpoch!==null||providerWorkBusy()){
        settingsSaveStatus.className="turn-status error";
        settingsSaveStatus.textContent="Finish the active conversation or model change first.";
        return;
    }
    const epoch=localSettingsEpoch,account=window.account,scope=account?.sessionContext||null;
    const payload = {
        provider: document.querySelector("#cfg-provider").value,
        ollama_model: document.querySelector("#cfg-ollama-model").value.trim() || "qwen3:1.7b",
        gemini_model: document.querySelector("#cfg-gemini-model").value.trim() || "gemini-2.5-flash",
        openai_model: document.querySelector("#cfg-openai-model").value.trim() || "gpt-4o-mini",
        tts_mode: document.querySelector("#cfg-tts-mode").value,
        search_provider: document.querySelector("#cfg-search-provider").value,
        auto_memory: document.querySelector("#cfg-auto-memory").checked ? "1" : "0",
    };
    const automaticRow=document.querySelector("#cfg-ollama-auto-row");
    const automatic=document.querySelector("#cfg-ollama-auto");
    if(automaticRow && !automaticRow.hidden && automatic) {
        const chosen=document.querySelector("#cfg-ollama-model").value.trim();
        if(automatic.checked) payload.ollama_model=""; // explicitly return to automatic selection
        else if(chosen) payload.ollama_model=chosen;
        else if(payload.provider==="ollama") {
            settingsSaveStatus.className="turn-status error";
            settingsSaveStatus.textContent="Choose an installed local model or use automatic selection.";
            return;
        } else delete payload.ollama_model;
    }
    const gk = document.querySelector("#cfg-gemini-key").value.trim();
    const ok = document.querySelector("#cfg-openai-key").value.trim();
    const sk = document.querySelector("#cfg-search-key").value.trim();
    const wu = document.querySelector("#cfg-slack-url").value.trim();
    if (gk) payload.gemini_api_key = gk;
    if (ok) payload.openai_api_key = ok;
    if (sk) payload.search_api_key = sk;
    if (wu) payload.slack_webhook_url = wu;
    localSettingsSaving=true;
    localSettingsControls(true,true);
    settingsSaveStatus.className="turn-status";
    settingsSaveStatus.textContent="Saving settings…";
    // A failing/ambiguous settings change must not dispatch to the previous provider.
    const mutationEpoch=beginWorkspaceModelMutation();
    try {
        const res = await request("/api/settings", {
            method: "POST",signal:AbortSignal.timeout(45000),
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(payload),
        });
        if(!localSettingsCurrent(epoch,scope,account)||!currentWorkspaceModelEpoch(mutationEpoch))return;
        settleWorkspaceModelMutation(mutationEpoch);
        populateSettingsUI(res,true);
        applyLocalModelStatus(res);
        settingsSaveStatus.className = "turn-status";
        settingsSaveStatus.textContent = `Saved. ${res.modelStatus?.message || ""}`;
    } catch (error) {
        if(!localSettingsCurrent(epoch,scope,account))return;
        settingsSaveStatus.className = "turn-status error";
        settingsSaveStatus.textContent = error.message;
    } finally {
        settleWorkspaceModelMutation(mutationEpoch);
        localSettingsSaving=false;
        if(localSettingsCurrent(epoch,scope,account))localSettingsControls(!localSettingsLoaded);
        else if(account===window.account&&scope===(window.account?.sessionContext||null)&&currentWorkspaceModelEpoch(mutationEpoch)){
            // A forced close cannot publish a possibly changed model.
            workspaceStatusResolved=false;chatReady=false;syncLockState();
        }
    }
});

/* Scheduled Reminders & Background Tasks */
const tasksDialog = document.querySelector("#tasks-dialog");
const tasksListEl = document.querySelector("#tasks-list");
const tasksStatusEl = document.querySelector("#tasks-status");
const taskFilters = document.querySelector("#tasks-filters");
const taskSearch = document.querySelector("#tasks-search");
const taskForm = document.querySelector("#tasks-form");
const taskAdd = document.querySelector("#tasks-add-btn");
const taskRetry = document.querySelector("#tasks-retry-btn");
let scheduledLoading=false, scheduledLoadError=false;
function setScheduledBusy(busy,error=false){
    scheduledLoading=busy;scheduledLoadError=error;
    taskAdd.disabled=busy||error;
    document.querySelector('#tasks-run-now').disabled=busy||error;
}
function showTaskComposer(open, reset=false){
    if(window.account?.referenceCatalog){
        taskForm.querySelector('option[value="summary"]').textContent="Recent TOD excerpts (no AI)";
        taskForm.querySelector('option[value="research"]').textContent="Public source results (no AI synthesis)";
    }
    if(reset)taskForm?.reset();
    taskForm.hidden=!open;
    taskAdd.setAttribute("aria-expanded",String(open));
    if(open)document.querySelector("#task-title-input")?.focus();
}
let scheduledRows = [], scheduledFilter = "All", scheduledGeneration=0, scheduledReadSerial=0;
window.scheduledViewGeneration=()=>scheduledGeneration;
window.clearScheduledTaskCache=window.resetScheduledView=()=>{
    scheduledGeneration++;scheduledReadSerial++;
    scheduledRows=[];scheduledFilter="All";setScheduledBusy(false);
    showTaskComposer(false,true);taskRetry.hidden=true;
    if(taskSearch)taskSearch.value="";
    for(const id of ["#task-title-input","#task-prompt-input"]){const field=document.querySelector(id);if(field)field.value="";}
    tasksStatusEl.textContent="";
    renderTasks([],scheduledGeneration);
    if(tasksDialog.open)tasksDialog.close();
    for(const editor of document.querySelectorAll("dialog.scheduled-task-editor[open]"))editor.close();
};
function scheduledCurrent(generation){return generation===scheduledGeneration;}
function taskStatus(task) {
    if (task.enabled) return "Active";
    const terminal=task.runs?.[0]?.status;
    // A finished one-shot has nextRunAt==lastRunAt. Editing a paused
    // task to a future date must not falsely classify it as completed.
    const finished=!task.intervalMinutes && task.lastRunAt && task.nextRunAt===task.lastRunAt;
    if (finished && ["Completed","Unchanged"].includes(terminal))return "Completed";
    if (finished && terminal==="Failed")return "Failed";
    return "Paused";
}
taskSearch?.addEventListener("input",()=>renderTasks(scheduledRows));
taskFilters?.addEventListener("click",event=>{
    const option=event.target.closest("[data-task-filter]");
    if(!option)return;
    scheduledFilter=option.dataset.taskFilter;
    renderTasks(scheduledRows);
});
taskAdd?.addEventListener("click",()=>showTaskComposer(taskForm.hidden));
document.querySelector("#tasks-cancel-add")?.addEventListener("click",()=>{showTaskComposer(false,true);taskAdd.focus();});

function renderTasks(tasks,generation=scheduledGeneration) {
    if (!tasksListEl || !scheduledCurrent(generation)) {
        return;
    }
    scheduledRows=tasks;
    if(scheduledLoading||scheduledLoadError)return;
    for(const option of taskFilters?.querySelectorAll("[data-task-filter]")||[]){
        option.setAttribute("aria-pressed",String(scheduledFilter===option.dataset.taskFilter));
    }
    const needle=taskSearch?.value.trim().toLocaleLowerCase()||"";
    tasks=tasks.filter(t=>(scheduledFilter==="All"||taskStatus(t)===scheduledFilter)&&
        (!needle||(t.title+" "+t.prompt).toLocaleLowerCase().includes(needle)));
    if (!tasks.length) {
        const li = document.createElement("li");
        li.className = "profile-meta tasks-empty";
        li.textContent = scheduledRows.length ? "No matching tasks." : "No scheduled tasks yet.";
        tasksListEl.replaceChildren(li);
        return;
    }
    tasksListEl.replaceChildren(...tasks.map((t) => {
        const li = document.createElement("li");
        li.className="scheduled-task-row";
        const meta = document.createElement("div");
        meta.className="scheduled-task-meta";
        const heading=prefNode("div",null,"scheduled-task-heading");
        const title = document.createElement("strong");
        title.textContent = t.title;
        const badge=prefNode("span",taskStatus(t),"scheduled-status");
        badge.dataset.status=taskStatus(t).toLowerCase();
        heading.append(title,badge);
        const sub = document.createElement("div");
        sub.className = "profile-meta";
        sub.textContent = t.prompt;
        const timing=prefNode("small",t.enabled ? "Next: "+displayTime(t.nextRunAt) : t.lastRunAt ? "Last run: "+displayTime(t.lastRunAt) : "Not run yet","scheduled-task-time");
        meta.append(heading,sub,timing);
        if (t.runs?.length) {
            const history = prefNode("details");
            history.append(prefNode("summary","History · "+t.runs[0].status));
            for (const run of t.runs) history.append(prefNode("p",displayTime(run.time)+" · "+run.status+" · "+run.detail));
            meta.append(history);
        }
        const actions = document.createElement("div");
        actions.className="scheduled-task-actions";
        const del = document.createElement("button");
        del.type = "button";
        del.textContent = "Delete";
        del.addEventListener("click", async () => {
            if (!confirm("Delete this task and its history?")) return;
            const generation=scheduledGeneration;
            try{
                const res = await request("/api/tasks", {
                    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "delete", id: t.id,generation:assistantGeneration}),
                });
                renderTasks(res.tasks,generation);
                if(scheduledCurrent(generation))void loadProfileTasks();
            }catch(error){if(scheduledCurrent(generation))tasksStatusEl.textContent=error.message;}
        });
        const toggle = prefButton(t.enabled ? "Pause" : "Resume", async () => {
            toggle.disabled=true;
            const generation=scheduledGeneration;
            try {
                const res = await prefPost("/api/tasks", {action:"toggle",id:t.id,enabled:!t.enabled,generation:assistantGeneration});
                renderTasks(res.tasks,generation); if(scheduledCurrent(generation))void loadProfileTasks();
            } catch(error) {if(scheduledCurrent(generation)){tasksStatusEl.textContent=error.message;toggle.disabled=false;}}
        });
        actions.append(prefButton("Edit",()=>window.editDotTask(t)),toggle,del);
        li.append(meta, actions);
        return li;
    }));
}

async function loadScheduledTasks(){
    setScheduledBusy(true);taskRetry.hidden=true;
    tasksStatusEl.textContent="Loading scheduled tasks…";
    tasksListEl.replaceChildren();
    const generation=scheduledGeneration,read=++scheduledReadSerial;
    const current=()=>scheduledCurrent(generation)&&read===scheduledReadSerial&&tasksDialog.open;
    try{
        const data=await request("/api/tasks");
        if(current()){setScheduledBusy(false);renderTasks(data.tasks,generation);tasksStatusEl.textContent="";}
    }catch(error){
        if(current()&&!workspaceSessionBlocked){setScheduledBusy(false,true);tasksStatusEl.textContent="Could not load scheduled tasks: "+error.message;taskRetry.hidden=false;}
    }
}
taskRetry?.addEventListener("click",()=>void loadScheduledTasks());
document.querySelector("#more-tasks-btn")?.addEventListener("click", async () => {
    if(typeof closeSidebarPopovers==="function")closeSidebarPopovers();
    if(typeof closeMobileSidebar==="function")closeMobileSidebar();
    scheduledRows=[];scheduledFilter="All";if(taskSearch)taskSearch.value="";
    showTaskComposer(false,true);
    for(const item of taskFilters?.querySelectorAll("[data-task-filter]")||[])item.setAttribute("aria-pressed",String(item.dataset.taskFilter==="All"));
    if(!tasksDialog.open)tasksDialog.showModal();
    await loadScheduledTasks();
});
tasksDialog.addEventListener("close",()=>{scheduledReadSerial++;setScheduledBusy(false);showTaskComposer(false,true);});
document.querySelector("#tasks-close-btn")?.addEventListener("click", () => tasksDialog?.close());
document.querySelector("#tasks-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const generation=scheduledGeneration;
    const submit=taskForm.querySelector("button[type=submit]");
    submit.disabled=true;
    try {
        const res = await request("/api/tasks", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                action: "add", generation:assistantGeneration,
                kind: document.querySelector("#task-kind").value,
                title: document.querySelector("#task-title-input").value,
                prompt: document.querySelector("#task-prompt-input").value,
                delayMinutes: Number(document.querySelector("#task-delay-input").value || 5),
                intervalMinutes: Number(document.querySelector("#task-interval-input").value || 0),
            }),
        });
        if(!scheduledCurrent(generation))return;
        scheduledFilter="All";if(taskSearch)taskSearch.value="";renderTasks(res.tasks,generation);
        showTaskComposer(false,true);
        tasksStatusEl.textContent = "Task scheduled.";
    } catch (error) {
        if(scheduledCurrent(generation))tasksStatusEl.textContent = error.message;
    }finally{submit.disabled=false;}
});
document.querySelector("#tasks-run-now")?.addEventListener("click", async () => {
    const generation=scheduledGeneration;
    try {
        const res = await request("/api/tasks", {
            method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: "run-due",generation:assistantGeneration}),
        });
        if(!scheduledCurrent(generation))return;
        renderTasks(res.tasks,generation);
        if (activeThreadId === "dot") {
            await switchThread("dot");
        }
        if(scheduledCurrent(generation))tasksStatusEl.textContent = "Checked due tasks.";
    } catch (error) {
        if(scheduledCurrent(generation))tasksStatusEl.textContent = error.message;
    }
});

void refreshProfile();

// Account-scoped preferences, shared by chat, dictation, and voice calls.
function prefNode(tag, text, css) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (css) node.className = css;
    return node;
}
function prefButton(text, action, css) {
    const btn = prefNode("button", text, css);
    btn.type = "button";
    btn.addEventListener("click", action);
    return btn;
}
function prefDialog(title) {
    const dlg = prefNode("dialog", null, "settings-dialog pref-dialog");
    const h = prefNode("h2", title);
    const close = prefButton("×", () => dlg.close());
    close.setAttribute("aria-label", "Close");
    h.append(close);
    dlg.append(h);
    dlg.setAttribute("aria-label", title);
    dlg.onclose = () => dlg.remove();
    document.body.append(dlg);
    dlg.showModal();
    return dlg;
}
const prefPost = (path, values) => request(path, {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(values),
});
window.prefs = {
    skyKey:"Space",skyRules:"",skySpeech:false,classicTabs:false, autoEffort:true, turnPause:"Natural", handsFree:false, suggestions:true, sendShortcut:"Enter", workspace:"Chat", theme:validTheme(savedTheme)?savedTheme:"light", accent:"Blue",
    language:"", voice:"", dotVoice:"", activityOrder:"status", nickname:"", speechLanguage:"", dictation:true, liveTranscript:true, microphone:"", speaker:"", sttEngine:"configured", deviceDictationChoice:"ask", deviceReplyChoice:"ask", tinyAsrLanguage:"", tinyAsrRememberModel:false,
    contrast:"System", background:"", foreground:"", typeface:"System", motion:true, messageSize:"Default", codeSize:"Default", memory:true, personality:"Default", communication:"Default", replyLanguage:"Auto detect", skills:[], mobileTabs:null, compactMobileTabs:false, hideProjectRecents:false, temporaryPersonalized:false, customInstructionsEnabled:true, warmth:"Default", enthusiasm:"Default", structure:"Default", emojis:"Default",
};
const prefAccents = {Blue:"#039de4",Green:"#10825a",Purple:"#7951ce",Orange:"#ce6016",Pink:"#ca3881",Red:"#d43e43"};
let accountTheme=validTheme(savedAccountTheme)?savedAccountTheme:"light";
function applyEffectiveAppearance() {
    const browserTheme=window.chatTPGAppearance?.get();
    const browserOverride=validTheme(browserTheme)&&browserTheme!==accountTheme;
    // An explicit shared browser choice wins visually; do not write that
    // theme into a different account's saved server or owner-local settings.
    window.prefs.theme=validTheme(browserTheme)?browserTheme:accountTheme;
    applyTheme(window.prefs.theme,{persistAccount:!browserOverride});
    const root=document.documentElement;
    // A conflicting account-specific palette must not defeat a browser
    // mode (e.g. white canvas with Black selected). Retain the saved values;
    // apply them normally whenever the account and browser mode agree.
    const background=browserOverride?"":window.prefs.background;
    const foreground=browserOverride?"":window.prefs.foreground;
    for(const [name,value] of [["--chat-backdrop",background],["--page",background],["--ink",foreground]]) {
        root.style.setProperty(name,/^#[0-9a-f]{6}$/i.test(value)?value:"");
    }
}
function applyPreferences() {
    applyEffectiveAppearance();
    const root = document.documentElement;
    const {contrast,typeface,motion} = window.prefs;
    root.dataset.contrast = contrast;
    root.dataset.motion = motion ? "on" : "off";
    root.dataset.messageSize = ["Small","Default","Large"].includes(window.prefs.messageSize) ? window.prefs.messageSize.toLowerCase() : "default";
    root.dataset.codeSize = ["Small","Default","Large"].includes(window.prefs.codeSize) ? window.prefs.codeSize.toLowerCase() : "default";
    root.style.fontFamily = {Serif:"Georgia,serif",Mono:"monospace",Sans:"Arial,sans-serif"}[typeface] || "";
    for (const token of ["--accent", "--user"]) {
        document.documentElement.style.setProperty(token, prefAccents[window.prefs.accent] || prefAccents.Blue);
    }
    document.documentElement.lang = window.prefs.language || navigator.language;
    localizePreferences();
    window.dispatchEvent(new Event("prefchange"));
}
function applySavedPreferences(saved) {
    for (const key of Object.keys(window.prefs)) {
        if (key==="compactMobileTabs" || key==="mobileTabs") continue;
        if (typeof saved[key] === typeof window.prefs[key]) window.prefs[key] = saved[key];
    }
    // An older/missing preference must never inherit a different account's
    // on-device selection or model-retention choice.
    window.prefs.sttEngine=["tinyasr","tinyasr-auto"].includes(saved.sttEngine)?saved.sttEngine:"configured";
    window.prefs.deviceDictationChoice=["auto","configured"].includes(saved.deviceDictationChoice)?saved.deviceDictationChoice:"ask";
    window.prefs.deviceReplyChoice=["mithi","configured"].includes(saved.deviceReplyChoice)?saved.deviceReplyChoice:"ask";
    window.prefs.tinyAsrLanguage=typeof saved.tinyAsrLanguage==="string"?saved.tinyAsrLanguage:"";
    window.prefs.tinyAsrRememberModel=saved.tinyAsrRememberModel===true;
    if(Object.hasOwn(saved,"theme"))accountTheme=validTheme(saved.theme)?saved.theme:"light";
    window.prefs.theme=accountTheme;
    // In older accounts the Chat voice setting applied to Dot as well.
    // An explicitly empty Dot voice is independent System default.
    window.prefs.voice = typeof saved.voice==="string" ? saved.voice : "";
    window.prefs.dotVoice = typeof saved.dotVoice==="string" ? saved.dotVoice : window.prefs.voice;
}
window.bootSettingsReady = routeRead("/api/settings?scope=preferences");
window.prefsReady = window.bootSettingsReady.then(({config}) => {
    applySavedPreferences(JSON.parse(config.ui_prefs || "{}"));
}).catch(() => {}).finally(applyPreferences);
window.addEventListener("chattpg:appearancechange",()=>{
    applyEffectiveAppearance();
    // Keep visible Appearance controls in sync without rerendering unrelated
    // settings, stealing focus or issuing a server preference patch.
    document.querySelectorAll(".theme-samples [data-mode]").forEach(button=>
        button.setAttribute("aria-pressed",String(button.dataset.mode===window.prefs.theme)));
    document.querySelectorAll("select[data-browser-theme]").forEach(select=>select.value=window.prefs.theme);
});
let prefQueue = Promise.resolve();
async function savePreferences(changes,guard=()=>true) {
    if(!guard())throw Error("Preference selection changed.");
    // A user-selected theme is immediately a same-browser visual preference.
    // The existing explicit patch still updates only the current account.
    // Hydration/response callbacks must not overwrite a more recent choice.
    if(Object.hasOwn(changes,"theme")&&validTheme(changes.theme)&&window.chatTPGAppearance){
        window.chatTPGAppearance.choose(changes.theme);
        window.prefs.theme=changes.theme;
        applyTheme(changes.theme,{persistAccount:false});
        if(changes.background===""){document.documentElement.style.removeProperty("--page");document.documentElement.style.removeProperty("--chat-backdrop");}
        if(changes.foreground==="")document.documentElement.style.removeProperty("--ink");
    }
    const save = prefQueue.then(async () => {
        await window.prefsReady;
        if(!guard())throw Error("Preference selection changed.");
        const {config} = await prefPost("/api/settings", {ui_prefs_patch:changes});
        if(!guard())throw Error("Preference selection changed.");
        applySavedPreferences(JSON.parse(config.ui_prefs || "{}"));
        applyPreferences();
    });
    prefQueue = save.catch(err => {
        if(!workspaceSessionBlocked&&guard()) prefDialog("Could not save preferences").append(prefNode("p", err.message));
    });
    return save;
}
function prefSelect(key, options, customChange) {
    const select = prefNode("select");
    if(key==="theme")select.setAttribute("data-browser-theme","");
    for (const option of options) {
        const [id, name] = Array.isArray(option) ? option : [option,option];
        select.add(new Option(name,id));
    }
    select.value = window.prefs[key];
    let committed=select.value;
    select.onfocus=()=>{if(!select.disabled) committed=select.value;};
    select.onchange=async()=>{
        const desired=select.value;select.disabled=true;
        try {if(customChange) await customChange(desired);else await savePreferences({[key]:desired});
            // STT's automatic selection opens a consent/install dialog rather
            // than committing a preference. Display the persisted value until
            // successful installation explicitly saves it and re-renders Voice.
            committed=customChange&&key!=="sttEngine"?desired:window.prefs[key];select.value=committed;
        } catch(err){select.value=committed;if(customChange&&!workspaceSessionBlocked)prefDialog("Could not save preferences").append(prefNode("p",err.message));}
        finally {select.disabled=false;}
    };
    return select;
}
function prefSwitch(key, value = window.prefs[key], change) {
    const toggle = prefNode("input");
    toggle.type = "checkbox";
    toggle.role = "switch";
    toggle.checked = value;
    toggle.onchange=async()=>{
        const desired=toggle.checked;toggle.disabled=true;
        try {if(change) await change(desired);else await savePreferences({[key]:desired});
            toggle.checked=change?desired:window.prefs[key];
        } catch {toggle.checked=change?!desired:window.prefs[key];}
        finally {toggle.disabled=false;}
    };
    return toggle;
}
// A native label makes the whole row a touch target; Space toggles the input.
function navigationPrefRow(key, name, detail) {
    const label = prefNode("label", null, "settings-row");
    const text = prefNode("span", name);
    const hint = prefNode("span", detail, "profile-meta");
    hint.id = "hint-" + key; hint.style.display = "block";
    text.append(hint);
    const toggle = prefSwitch(key);
    toggle.setAttribute("aria-label", name);
    toggle.setAttribute("aria-describedby", hint.id);
    let revision = 0;
    toggle.onchange = async () => {
        const edit = ++revision;
        label.setAttribute("aria-busy","true");
        try { await savePreferences({[key]:toggle.checked}); }
        catch { if (edit === revision) toggle.checked = window.prefs[key]; }
        finally { if (edit === revision) label.removeAttribute("aria-busy"); }
    };
    label.append(text,toggle);
    return label;
}
function referenceCatalogLink() {
    if (window.account?.referenceCatalog !== true) return null;
    return prefButton("Browse reference directory archive",async()=>{
        await openPluginsView({tab:"archive"});
        pluginsViewEl.querySelector('[data-plugin-tab="archive"]')?.focus({preventScroll:true});
    },"reference-catalog-link");
}
let settingsHintSerial=0;
function prefRow(name, control, description) {
    const row = prefNode("div", null, "settings-row");
    const label = prefNode("div", name);
    if (description) {
        const detail=prefNode("div",description,"profile-meta");
        label.append(detail);
        if(control instanceof HTMLElement && control.matches("button,input,select")) {
            detail.id="settings-hint-"+(++settingsHintSerial);
            control.setAttribute("aria-describedby",detail.id);
        }
    }
    if(control instanceof HTMLElement) {control.setAttribute("aria-label",name);control.classList.add("settings-control");}
    else if(typeof control==="string") control=prefNode("span",control,"settings-static-value");
    row.append(label,control);
    return row;
}
function localizePreferences() {
    const tamil = document.documentElement.lang.toLowerCase().startsWith("ta");
    const dictionary = {
        "New chat":"புதிய உரையாடல்", Space:"இடம்", Plugins:"செருகுநிரல்கள்", More:"மேலும்",
        "Security and login":"பாதுகாப்பு மற்றும் உள்நுழைவு", Account:"கணக்கு", Usage:"பயன்பாடு",
        Profile:"சுயவிவரம்", Notifications:"அறிவிப்புகள்", General:"பொது", Appearance:"தோற்றம்", Voice:"குரல்", Personalization:"தனிப்பயனாக்கம்", Keyboard:"விசைப்பலகை",
        "Archived chats":"காப்பக உரையாடல்கள்","File storage":"கோப்பு சேமிப்பு","Data controls":"தரவு கட்டுப்பாடுகள்",
        Browser:"உலாவி", Environments:"சூழல்கள்", Help:"உதவி", "← Back to app":"← திரும்பிச் செல்",
        Activity:"செயல்பாடு",Files:"கோப்புகள்",Customize:"தனிப்பயனாக்கு"
    };
    for (const item of document.querySelectorAll(".sidebar-nav button > span:not([data-assistant-name]),[data-settings-cat],#full-settings-back,[data-profile-tab]")) {
        const target = item.querySelector(".settings-category-label") || item;
        const source = target.dataset.originalText || target.textContent;
        if (dictionary[source]) {
            target.dataset.originalText = source;
            target.textContent = tamil ? dictionary[source] : source;
        }
    }
}
const prefAccountRow = document.querySelector(".sidebar-account-row");
const prefAccountTrigger = document.querySelector("#account-menu-trigger");
const prefMenu = prefNode("div",null,"pref-menu");
prefMenu.hidden = true;
prefMenu.id = "account-menu-panel";
prefMenu.setAttribute("aria-label","Account menu");
const accountSubmenu = prefNode("div",null,"pref-menu account-submenu");
accountSubmenu.id="account-submenu-panel";
accountSubmenu.hidden=true;
let accountSubmenuOpener=null,accountSubmenuTimer;
const prefUser = () => window.account?.name || "Local user";
const accountMenuTouch = matchMedia("(max-width: 42rem), (pointer: coarse)");
function accountMenuBounds() {
    const vp=window.visualViewport;
    return {left:vp?.offsetLeft || 0,top:vp?.offsetTop || 0,width:vp?.width || innerWidth,height:vp?.height || innerHeight};
}
function positionAccountMenu() {
    if(prefMenu.hidden)return;
    const v=accountMenuBounds(), r=prefAccountRow.getBoundingClientRect(), safe=8;
    const width=Math.min(244,v.width-2*safe);
    prefMenu.style.inset="auto";
    prefMenu.style.width=width+"px";
    prefMenu.style.maxHeight=Math.max(96,v.height-2*safe)+"px";
    prefMenu.style.left=Math.max(v.left+safe,Math.min(r.left,v.left+v.width-width-safe))+"px";
    prefMenu.style.top=Math.max(v.top+safe,Math.min(r.top-prefMenu.offsetHeight-6,v.top+v.height-prefMenu.offsetHeight-safe))+"px";
    if(accountSubmenu.hidden || accountMenuTouch.matches)return;
    const a=accountSubmenuOpener.getBoundingClientRect(), submenuWidth=Math.min(226,v.width-2*safe);
    const m=prefMenu.getBoundingClientRect();
    accountSubmenu.style.width=submenuWidth+"px";
    const right=v.left+v.width-safe;
    const availableRight=right-m.right,availableLeft=m.left-v.left-safe;
    const preferRight=availableRight>=submenuWidth+4 || availableRight>=availableLeft;
    const left=preferRight?m.right+4:m.left-submenuWidth-4;
    accountSubmenu.style.left=Math.max(v.left+safe,Math.min(left,right-submenuWidth))+"px";
    accountSubmenu.style.top=Math.max(v.top+safe,Math.min(a.top,v.top+v.height-accountSubmenu.offsetHeight-safe))+"px";
}
function closeAccountSubmenu(restore=false) {
    clearTimeout(accountSubmenuTimer);
    const old=accountSubmenuOpener;
    accountSubmenu.hidden=true;
    if(old) old.setAttribute("aria-expanded","false");
    accountSubmenuOpener=null;
    if(restore&&old?.isConnected){
        old.focus({preventScroll:true});
        old.scrollIntoView({block:"nearest",inline:"nearest"});
    }
}
function setAccountMenu(open,restore=false) {
    closeAccountSubmenu();
    prefMenu.hidden = !open;
    prefAccountTrigger.setAttribute("aria-expanded",String(open));
    if (open) {
        positionAccountMenu();
        prefMenu.querySelector("button")?.focus({preventScroll:true});
    } else if (restore) prefAccountTrigger.focus({preventScroll:true});
}
function showPreferences(category,categoryOptions={}) {
    setAccountMenu(false);
    settingsReturnFocus = document.activeElement;
    prefSearch.value = "";
    prefSearch.dispatchEvent(new Event("input"));
    setSettingsPicker(false);
    closeSidebarPopovers();
    closeMobileSidebar();
    closeSpaceView();
    document.querySelector(".chat").hidden = true;
    fullSettingsViewEl.hidden = false;
    void renderFullSettings(category,categoryOptions);
    prefBack.focus({preventScroll:true});
}
let settingsReturnFocus = null;
function closeFullSettings() {
    closeSpaceView();
    const origin=settingsReturnFocus;
    settingsReturnFocus=null;
    if (origin?.isConnected && origin.getClientRects().length) origin.focus({preventScroll:true});
    else if (prefAccountTrigger.getClientRects().length) prefAccountTrigger.focus({preventScroll:true});
    else document.querySelector("#message")?.focus({preventScroll:true});
}
function accountMenuIcon(icon) {
    const glyph=document.createElementNS("http://www.w3.org/2000/svg","svg");
    glyph.classList.add("ui-icon");glyph.setAttribute("aria-hidden","true");
    const use=document.createElementNS(glyph.namespaceURI,"use");use.setAttribute("href","#icon-"+icon);glyph.append(use);
    return glyph;
}
function accountMenuItem(label, icon, action, detail="") {
    const button=prefButton("",action);
    const text=prefNode("span",label,"account-menu-label");
    if(detail)text.append(prefNode("small",detail,"account-menu-detail"));
    button.append(accountMenuIcon(icon),text);
    return button;
}
function focusAccountSubmenuFirst() {
    const first=accountSubmenu.querySelector("button:not(:disabled)");
    if(first){first.focus({preventScroll:true});first.scrollIntoView({block:"nearest",inline:"nearest"});}
}
function showAccountSubmenu(opener, entries, keyboard=false) {
    if(accountSubmenuOpener===opener && !accountSubmenu.hidden) {
        if(keyboard)focusAccountSubmenuFirst();
        return;
    }
    closeAccountSubmenu();
    accountSubmenuOpener=opener;opener.setAttribute("aria-expanded","true");
    accountSubmenu.replaceChildren(...entries.map(([label,icon,action,current,detail])=>{
        const row=accountMenuItem(label,icon,action,detail||"");
        if(current){row.setAttribute("aria-current","true");row.append(accountMenuIcon("check"));}
        return row;
    }));
    accountSubmenu.setAttribute("aria-label",opener.getAttribute("aria-label") || opener.querySelector(".account-menu-label").textContent+" options");
    accountSubmenu.style.inset="auto";
    if(accountMenuTouch.matches){
        accountSubmenu.classList.add("account-submenu-inline");
        opener.after(accountSubmenu);
        accountSubmenu.style.width="";accountSubmenu.style.left="";accountSubmenu.style.top="";
    }else{
        accountSubmenu.classList.remove("account-submenu-inline");
        document.body.append(accountSubmenu);
    }
    accountSubmenu.hidden=false;positionAccountMenu();
    if(keyboard)focusAccountSubmenuFirst();
}
function accountSubmenuItem(label,icon,entries) {
    const button=accountMenuItem(label,icon,()=>{});
    button.classList.add("account-menu-submenu-trigger");
    button.append(accountMenuIcon("account-chevron"));
    button.setAttribute("aria-controls",accountSubmenu.id);
    button.setAttribute("aria-expanded","false");
    button.addEventListener("pointerenter",event=>{if(!accountMenuTouch.matches&&event.pointerType==="mouse"){clearTimeout(accountSubmenuTimer);showAccountSubmenu(button,entries);}});
    button.addEventListener("pointerleave",event=>{
        if(accountMenuTouch.matches || event.pointerType!=="mouse")return;
        clearTimeout(accountSubmenuTimer);
        accountSubmenuTimer=setTimeout(()=>{
            if(accountSubmenuOpener===button && !button.matches(":hover,:focus-visible") && !accountSubmenu.matches(":hover,:focus-within"))closeAccountSubmenu();
        },220);
    });
    button.addEventListener("click",event=>{
        if(accountMenuTouch.matches && accountSubmenuOpener===button && !accountSubmenu.hidden){
            closeAccountSubmenu();positionAccountMenu();
        }else showAccountSubmenu(button,entries,event.detail===0);
    });
    button.addEventListener("keydown",event=>{
        if(event.key==="ArrowRight"){event.preventDefault();showAccountSubmenu(button,entries,true);}
    });
    return button;
}
function addOxygenAccount() {
    setAccountMenu(false);
    closeMobileSidebar();
    const dlg=prefDialog("Add account");
    dlg.append(prefNode("p","ChatTPG uses one signed-in account per browser session. To add or use another account here, sign out first. Your saved chats stay in their own account."));
    const cancel=prefButton("Cancel",()=>dlg.close());
    const proceed=prefButton("Sign out and continue",async()=>{
        proceed.disabled=true;cancel.disabled=true;
        try {
            const res=await workspaceFetch("/auth/logout",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
            if(!res.ok)throw Error();
            location.assign(window.account?.referenceCatalog?"/auth/firebase/login":"/");
        }catch{dlg.append(prefNode("p","Could not sign out. Try again."));proceed.disabled=cancel.disabled=false;}
    });
    dlg.append(cancel,proceed);
}
function accountIdentity() {
    closeAccountSubmenu();
    const name = prefUser();
    prefAccountRow.querySelector(".user-monogram").textContent = name.slice(0,2).toUpperCase();
    prefAccountRow.querySelector(".user-meta").replaceChildren(prefNode("strong",name),prefNode("small",window.account ? "Personal":"Local"));
    const summary=prefNode("div",null,"account-menu-summary");
    const currentEntries=[[name,"settings-person",()=>setAccountMenu(false),true]];
    if(window.account)currentEntries.push(["Add account","account-add",addOxygenAccount]);
    const switcher=accountSubmenuItem(name,"settings-person",currentEntries);
    switcher.classList.add("account-menu-switcher");
    switcher.setAttribute("aria-label",name+" account options");
    switcher.querySelector(".account-menu-label").append(prefNode("small",window.account?"Personal":"Local","account-menu-detail"));
    summary.append(switcher);
    // One authenticated workspace account per browser session. Do not
    // synthesize a second signed-in profile, a paid subscription or third-party legal links.
    const upgrade=()=>{setAccountMenu(false);const dlg=prefDialog("Upgrade plan");
        dlg.append(prefNode("p","Paid subscription upgrades are not available in this independent deployment."),
            prefButton("View usage",()=>{dlg.close();showPreferences("storage");}));
    };
    const bugReport=()=>{setAccountMenu(false);const dlg=prefDialog("Report a bug");
        dlg.append(prefNode("p","Review local diagnostics before reporting. Nothing is sent automatically."),
            prefButton("Open diagnostics",()=>{dlg.close();document.querySelector("#more-diagnostics-btn").click();}));
    };
    const info=(title,paragraphs,action)=>()=>{
        setAccountMenu(false);closeMobileSidebar();
        const dlg=prefDialog(title);
        for(const text of paragraphs)dlg.append(prefNode("p",text));
        if(action)dlg.append(prefButton(action[0],()=>{dlg.close();action[1]();}));
        dlg.append(prefButton("Done",()=>dlg.close()));
    };
    const shortcutKey=/Mac|iPhone|iPad/.test(navigator.platform)?"⌘ + /":"Ctrl + /";
    const settingsItem = accountMenuItem("Settings","gear",()=>showPreferences("general"));
    settingsItem.id = "account-settings";
    prefMenu.replaceChildren(summary,
        accountMenuItem("Upgrade plan","account-plan",upgrade),
        accountMenuItem("Personalization","sliders",()=>showPreferences("personalization")),
        accountMenuItem("Profile","settings-person",()=>showPreferences("profile")),
        settingsItem,
        accountSubmenuItem("Help","account-help",[
            ["Help center","account-help",()=>showPreferences("help")],
            ["Privacy center","lock",()=>showPreferences("privacy")],
            ["Release notes","newchat",info("Release notes",["Workspace changes: responsive navigation and menus, saved project order, chat history controls, private file selection and account settings.","Available models, connectors and browser features depend on this deployment. These notes describe this independent workspace, not another AI service."])],
            ["Download apps","download",info("Download apps",["This deployment is a web app. If your browser offers Install app or Add to Home Screen, use that browser option.","No native app-store download is published here."])],
            ["Keyboard shortcuts","account-keyboard",()=>showPreferences("keyboard"),false,shortcutKey],
            ["Terms of Service","account-help",info("Terms of Service",["This independent deployment has not published formal service terms here. Do not interpret another provider’s terms as terms for this workspace."])],
            ["Privacy Policy","settings-shield",info("Privacy Policy",["No formal privacy policy is published here. Review the data controls for your own saved chats and memories. Connected providers may have their own data practices."],["Open data controls",()=>showPreferences("privacy")])],
            ["Report a bug","gear",bugReport]
        ])
    );
    if(window.account){
        const logout=accountSubmenuItem("Log out","exit",[
            ["Log out of this account","exit",logoutAccount],
            ["Manage other sessions","lock",()=>showPreferences("security")]
        ]);
        logout.classList.add("account-menu-logout");prefMenu.append(logout);
    }
}
async function logoutAccount() {
    const res = await workspaceFetch("/auth/logout", {method:"POST", headers:{"Content-Type":"application/json"},body:"{}"});
    if (res.ok) location.reload();
    else prefDialog("Log out failed").append("Please try again.");
}
document.body.append(prefMenu,accountSubmenu);
accountSubmenu.addEventListener("pointerenter",()=>clearTimeout(accountSubmenuTimer));
accountSubmenu.addEventListener("pointerleave",event=>{
    if(accountMenuTouch.matches || event.pointerType!=="mouse")return;
    clearTimeout(accountSubmenuTimer);accountSubmenuTimer=setTimeout(()=>{
        if(!accountSubmenu.matches(":hover,:focus-within") && !accountSubmenuOpener?.matches(":hover,:focus-visible"))closeAccountSubmenu();
    },220);
});
prefMenu.addEventListener("pointerover",event=>{
    if(accountMenuTouch.matches || event.pointerType!=="mouse" || accountSubmenu.contains(event.target))return;
    const row=event.target.closest("button");
    if(row && !row.classList.contains("account-menu-submenu-trigger"))closeAccountSubmenu();
});
prefAccountTrigger.setAttribute("aria-controls",prefMenu.id);
prefAccountTrigger.onclick = () => {
    const open=prefMenu.hidden;
    if(open)accountIdentity();
    setAccountMenu(open);
};
document.addEventListener("pointerdown", e => {
    if (!prefMenu.contains(e.target) && !accountSubmenu.contains(e.target) && !prefAccountRow.contains(e.target)) setAccountMenu(false);
});
for(const menu of [prefMenu,accountSubmenu]){
    menu.addEventListener("keydown",event=>{
        if(!["ArrowDown","ArrowUp","Home","End","ArrowLeft"].includes(event.key))return;
        if(event.key==="ArrowLeft" && menu===accountSubmenu){event.preventDefault();closeAccountSubmenu(true);positionAccountMenu();return;}
        if(event.target.closest(".pref-menu")!==menu)return;
        const rows=[...menu.querySelectorAll("button")].filter(b=>b.closest(".pref-menu")===menu && !b.disabled);
        if(!rows.length)return;
        event.preventDefault();event.stopPropagation();
        const i=rows.indexOf(document.activeElement);
        const n=event.key==="Home"?0:event.key==="End"?rows.length-1:(i+(event.key==="ArrowUp"?-1:1)+rows.length)%rows.length;
        rows[n].focus({preventScroll:true});rows[n].scrollIntoView({block:"nearest"});
    });
}
window.addEventListener("resize",()=>{
    // Closing an anchored submenu on resize must not strand keyboard focus
    // inside its now-hidden rows. Restore only when it actually held focus.
    closeAccountSubmenu(accountSubmenu.contains(document.activeElement));
    positionAccountMenu();
});
window.visualViewport?.addEventListener("resize",positionAccountMenu);
document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || e.defaultPrevented || document.querySelector("dialog[open]:not(.api-embedded)")) return;
    if(document.querySelector(".api-embedded[open]")&&window.providerMutationBusy?.()){e.preventDefault();return;}
    if(!accountSubmenu.hidden){e.preventDefault();closeAccountSubmenu(true);positionAccountMenu();return;}
    if(!prefMenu.hidden){e.preventDefault();setAccountMenu(false,true);return;}
    if (!fullSettingsViewEl.hidden) {
        if (prefSearch.value) {
            e.preventDefault();prefSearch.value="";prefSearch.dispatchEvent(new Event("input"));prefSearch.focus({preventScroll:true});
        } else if (prefPickerMedia.matches && prefPicker.getAttribute("aria-expanded")==="true") {
            e.preventDefault();setSettingsPicker(false);prefPicker.focus({preventScroll:true});
        } else { e.preventDefault();closeFullSettings(); }
    }
});
window.addEventListener("DOMContentLoaded", accountIdentity);
accountIdentity();
const prefSections = {
    Profile:{profile:"Profile"},
    Account:{security:"Security and login",account:"Account",parental:"Parental controls",wellbeing:"Safety & wellbeing",trusted:"Trusted contact",storage:"Usage",billing:"Billing"},
    App:{general:"General",provider:"Model & API", appearance:"Appearance",notifications:"Notifications",voice:"Voice",personalization:"Personalization",pets:"Pets",keyboard:"Keyboard"},
    "Data & Privacy":{archived:"Archived chats",files:"File storage",privacy:"Data controls"},
    Integrations:{plugins:"Plugins",passwords:"Passwords",browser:"Browser",cloudcomputer:"Cloud computer"},
    Coding:{connections:"Connections",cloudcoding:"Cloud coding",codereview:"Code Review",coding:"Environments"},
    Support:{help:"Help"},
};
const prefNav = fullSettingsViewEl.querySelector(".settings-nav");
const prefBack = document.querySelector("#full-settings-back");
const prefSearch = prefNode("input");
prefSearch.type = "search";
prefSearch.placeholder = "Search settings";
prefSearch.id = "settings-search";
prefSearch.setAttribute("aria-controls","settings-category-list");
const prefSearchBox = prefNode("div",null,"settings-search-box");
prefSearchBox.append(accountMenuIcon("search"),prefSearch);
const prefSearchStatus = prefNode("span",null,"settings-search-status");
prefSearchStatus.setAttribute("role","status");
prefSearchBox.append(prefSearchStatus);
prefSearch.setAttribute("aria-label","Search settings");
const prefCategoryList = prefNode("div", null, "settings-category-list");
prefCategoryList.id = "settings-category-list";
const prefPicker = prefButton("Settings categories", () => {
    setSettingsPicker(prefPicker.getAttribute("aria-expanded") !== "true");
    if (prefPicker.getAttribute("aria-expanded") === "true") prefSearch.focus({preventScroll:true});
}, "settings-category-picker");
prefPicker.id = "settings-category-picker";
prefPicker.setAttribute("aria-controls",prefCategoryList.id);
const prefPickerMedia = matchMedia("(max-width:48rem)");
const settingsIcons = {profile:"settings-person",notifications:"settings-bell",security:"lock",account:"settings-person",storage:"settings-usage",general:"gear",provider:"sliders",appearance:"settings-appearance",voice:"audio",personalization:"sliders",keyboard:"account-keyboard",archived:"archive",files:"space",privacy:"settings-shield",plugins:"sidebar-plugins-tiles",browser:"site",coding:"settings-code",help:"account-help",parental:"settings-family",wellbeing:"settings-shield",trusted:"settings-trusted",billing:"profile-finance",pets:"profile-pet",passwords:"lock",cloudcomputer:"profile-device",connections:"chat-link",cloudcoding:"settings-code",codereview:"profile-instructions"};
function setSettingsPicker(open) {
    prefNav.classList.toggle("category-expanded",open);
    prefPicker.setAttribute("aria-expanded",String(open));
}
setSettingsPicker(false);
prefNav.replaceChildren(prefBack,prefPicker,prefSearchBox,prefCategoryList);
prefBack.onclick = closeFullSettings;
for (const [section,items] of Object.entries(prefSections)) {
    const heading=prefNode("small",section);heading.setAttribute("role","heading");heading.setAttribute("aria-level","3");prefCategoryList.append(heading);
    for (const [cat,label] of Object.entries(items)) {
        const btn = prefButton(label,()=>{
            void renderFullSettings(cat);
            if(prefPickerMedia.matches) {
                prefSearch.value = "";
                prefSearch.dispatchEvent(new Event("input"));
                setSettingsPicker(false);
                prefPicker.focus({preventScroll:true});
            }
        },"sidebar-item");
        btn.dataset.settingsCat = cat;btn.dataset.settingsGroup=section;btn.dataset.settingsLabel=label;
        const glyph = document.createElementNS("http://www.w3.org/2000/svg","svg");
        glyph.classList.add("ui-icon"); glyph.setAttribute("aria-hidden","true");
        const use = document.createElementNS(glyph.namespaceURI,"use");
        use.setAttribute("href","#icon-"+settingsIcons[cat]); glyph.append(use);
        btn.replaceChildren(glyph,prefNode("span",label,"settings-category-label"));
        prefCategoryList.append(btn);
    }
}
const noSettings = prefNode("p","No matching settings.","settings-search-empty");
noSettings.hidden = true;
noSettings.setAttribute("role","status");
prefCategoryList.append(noSettings);
// Index actual settings and support disclosures, never account data or
// fictitious available controls. Search locates the relevant category.
const settingsKeywords = Object.freeze({
    profile:"identity account name nickname greeting avatar character",
    security:"password sign in authentication sessions devices log out",
    account:"name email plan identity sign in",
    storage:"usage messages calls files storage quota database",
    general:"app language send message enter reply language suggestions hide project chats new chat work start screen nickname automatic effort automatic higher intelligence persistent mode reasoning install skydive",
    provider:"model api provider API key Gemini OpenAI OpenRouter Groq DeepSeek Claude AgentRouter free credit speech key connection",
    appearance:"color mode theme import copy dark light system high contrast accent background foreground font animation motion message text size code text size restore defaults",
    notifications:"scheduled tasks activity delivery push email unavailable notification categories marketing tips responses usage",
    voice:"chat voice TOD voice speech language speech-to-text engine TinyASR on-device language model pack retain offline pause before sending interrupt dictation dictate in ChatTPG live transcription recording history recent recordings voice dictionary read aloud model microphone audio output",
    personalization:"character avatar personality reply style communication warmth enthusiasm headers lists emojis custom instructions memories memory",
    keyboard:"shortcuts compose send enter new line focus copy code search sidebar attach files",
    archived:"restore archive conversation chats",
    files:"workspace storage database uploaded attachments trash draft versions private notes storage location space",
    privacy:"export conversations chats offline reader json saved memories delete assistant data reset shared links improve model recordings location work network access contact archive cookie GPC marketing",
    plugins:"workspace tools availability integrations connector catalog directory web search Slack voice browser scheduler",
    browser:"assistant browser public web search permissions",
    coding:"coding workspace code environment",
    help:"shortcuts personalization source setup GitHub help",
    parental:"parental controls managed family unavailable",
    trusted:"trusted contact safety manage unavailable",
    wellbeing:"safety wellbeing supported protections",
    billing:"billing subscriptions payment unavailable",
    pets:"pets companion unavailable",
    passwords:"passwords vault unavailable",
    cloudcomputer:"cloud computer remote desktop unavailable",
    connections:"coding connections repository connector",
    cloudcoding:"cloud coding Codex Cloud unavailable",
    codereview:"code review repository workspace"
});
function matchingSettings() {
    return [...prefCategoryList.querySelectorAll("[data-settings-cat]")].filter(btn=>!btn.hidden);
}
function focusSettingsMatch(index) {
    const buttons=matchingSettings();
    if(!buttons.length)return;
    const button=buttons[(index+buttons.length)%buttons.length];
    button.focus({preventScroll:true});button.scrollIntoView({block:"nearest"});
}
prefSearch.oninput = () => {
    const query=prefSearch.value.trim().toLowerCase();
    const words=query.split(/\s+/).filter(Boolean);
    if(prefPickerMedia.matches && query) setSettingsPicker(true);
    let visible = 0;
    for (const btn of prefNav.querySelectorAll("[data-settings-cat]")) {
        const searchable=[btn.dataset.settingsGroup,btn.dataset.settingsLabel,btn.textContent,settingsKeywords[btn.dataset.settingsCat]].join(" ").toLowerCase();
        btn.hidden = !words.every(word=>searchable.includes(word));
        if (!btn.hidden) visible++;
    }
    noSettings.hidden = visible > 0;
    prefSearchStatus.textContent=query && visible ? visible+" matching "+(visible===1?"category":"categories") : "";
    for(const heading of prefCategoryList.querySelectorAll(":scope > small")) {
        let item = heading.nextElementSibling, any = false;
        while(item?.matches("[data-settings-cat]")) {
            any ||= !item.hidden;
            item = item.nextElementSibling;
        }
        heading.hidden = !any;
    }
};
prefSearch.addEventListener("keydown",event=>{
    if(!["Enter","ArrowDown","ArrowUp"].includes(event.key))return;
    if(!matchingSettings().length)return;
    event.preventDefault();
    if(event.key==="Enter") matchingSettings()[0].click();
    else focusSettingsMatch(event.key==="ArrowUp"?-1:0);
});
prefCategoryList.addEventListener("keydown",event=>{
    const target=event.target.closest("[data-settings-cat]");
    if(!target || !["ArrowDown","ArrowUp","Home","End"].includes(event.key))return;
    event.preventDefault();event.stopPropagation();
    const buttons=matchingSettings(),i=buttons.indexOf(target);
    if(event.key==="ArrowUp"&&i===0){prefSearch.focus({preventScroll:true});return;}
    focusSettingsMatch(event.key==="Home"?0:event.key==="End"?buttons.length-1:i+(event.key==="ArrowUp"?-1:1));
});
function readableChatExport(data) {
    // Text is not HTML, including assistant markup. No scripts, external assets, or clickable user-supplied URLs.
    const escape = text => String(text).replace(/[&<>]/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;"})[c]);
    const rows = data.conversations;
    const toc = rows.map((c,i) => '<li><a href="#chat-'+i+'">'+escape(c.title)+'</a></li>').join("");
    const chats = rows.map((c,i) => '<section id="chat-'+i+'"><h2>'+escape(c.title)+'</h2>' +
        c.messages.map(m => '<article><h3>'+(m.role==="user"?"You":"ChatTPG")+'</h3><p>'+escape(m.text)+'</p></article>').join("") +
        '<a href="#contents">Back to contents</a></section>').join("");
    return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>ChatTPG chat text</title>' +
        '<style>body{max-width:48rem;margin:2rem auto;padding:0 1rem;font:1rem/1.55 system-ui;color:#252525;background:white}section{border-top:1px solid #999;margin:2rem 0}h3{font-size:1rem;margin-bottom:.15rem}p{white-space:pre-wrap;overflow-wrap:anywhere;margin-top:0}a{color:#174f96}h2,li{overflow-wrap:anywhere}</style></head>' +
        '<body><main><h1>ChatTPG chat text</h1><p>Private copy. Use your browser’s Find command to search. Only the selected chat text is included.</p>' +
        '<nav id="contents" aria-label="Chat contents"><h2>Contents</h2><ol>'+toc+'</ol></nav>'+chats+'</main></body></html>';
}

function exportConversations() {
    const d = prefDialog("Export chat text");
    d.append(prefNode("p","Keep this file private. Your words and replies can contain personal information. Nothing is published or sent to another service."));
    const fields = prefNode("fieldset"), legend = prefNode("legend","Choose what to download");
    fields.append(legend);d.append(fields);
    const field = (label,node) => {
        const el=prefNode("label",label);el.className="chat-export-field";node.setAttribute("aria-label",label);el.append(node);fields.append(el);
    };
    const scope=prefNode("select"), format=prefNode("select"), archived=prefNode("input"),
        from=prefNode("input"), to=prefNode("input");
    archived.type="checkbox";from.type=to.type="date";
    field("Include archived chats",archived);field("Conversations",scope);
    field("From date (UTC, optional)",from);field("Through date (UTC, optional)",to);
    field("File format",format);
    const option=(list,label,value)=>{const item=prefNode("option",label);item.value=value;list.append(item);};
    option(format,"Offline reader (.html)","html");option(format,"Structured text (.json)","json");
    function choices(preferred) {
        scope.replaceChildren();option(scope,"Choose a conversation scope","");scope.options[0].disabled=true;
        option(scope,"All eligible saved chats","*");
        for(const c of threadListData.filter(c=>c.mode==="chat"&&!c.locked&&(archived.checked||!c.archived))){
            option(scope,c.title+(c.archived?" (archived)":""),c.id);
        }
        scope.value=[...scope.options].some(o=>o.value===preferred)?preferred:"";
    }
    choices(activeThreadId);archived.onchange=()=>choices(scope.value);
    d.append(prefNode("p","Includes the current text of ordinary saved chats. Excludes locked chats, temporary chats, TOD, calls, files, memories, old edits and account settings. Archive inclusion is optional."));
    const status=prefNode("p","");status.setAttribute("role","status");
    const actions=prefNode("div",null,"assistant-dialog-actions");
    const cancel=prefButton("Cancel",()=>d.close());
    let url=null,busy=false,controller=null;
    const prepare=prefButton("Confirm and prepare file",async()=>{
        if(busy||!d.open)return;
        if(!scope.value){status.textContent="Choose a saved chat or all eligible chats.";scope.focus();return;}
        if(from.value && to.value && from.value>to.value){status.textContent="Start date must not be after the end date.";return;}
        busy=true;fields.disabled=true;prepare.disabled=true;status.textContent="Preparing your private file…";
        controller=new AbortController();
        try {
            const payload={action:"export-text",scope:scope.value==="*"?"all":"one",threadId:scope.value==="*"?null:scope.value,
                includeArchived:archived.checked,fromDate:from.value,toDate:to.value,confirmed:true};
            const data=await request("/api/conversations",{method:"POST",headers:{"Content-Type":"application/json"},
                body:JSON.stringify(payload),signal:controller.signal});
            if(!d.open)return;
            const html=format.value==="html";
            const blob=new Blob([html?readableChatExport(data):JSON.stringify(data,null,2)],{type:html?"text/html;charset=utf-8":"application/json;charset=utf-8"});
            url=URL.createObjectURL(blob);
            const a=prefNode("a",html?"Download offline reader":"Download JSON");
            a.href=url;a.download="oxygen-chat-text."+format.value;
            // The download itself is a fresh user gesture, including on touch browsers.
            prepare.hidden=true;actions.append(a);
            status.textContent=data.conversations.length+" chat(s), "+data.messageCount+" message(s). Ready to download.";
            a.focus();
        } catch(err) {
            if(d.open){status.textContent=err.message || "Could not prepare the file.";fields.disabled=false;prepare.disabled=false;}
        } finally {busy=false;}
    });
    actions.append(cancel,prepare);d.append(status,actions);
    d.addEventListener("close",()=>{controller?.abort();if(url)URL.revokeObjectURL(url);},{once:true});
    scope.focus();
}
function chooseVoice(key="voice") {
    const title = key === "dotVoice" ? "TOD voice" : "Chat voice";
    const dlg = prefDialog(title);
    let choice = window.prefs[key];
    let saving = false, ownsPreview = false;
    const options = prefNode("div",null,"voice-choices");
    const status = prefNode("p",null,"profile-meta");
    status.setAttribute("role","status");
    function fill() {
        const voices = localBrowserVoices();
        const focused = options.contains(document.activeElement) ? document.activeElement.dataset.voiceUri : null;
        options.replaceChildren();
        const add = (voice) => {
            const uri = voice?.voiceURI || "";
            const option = prefButton(voice ? voice.name+" · "+voice.lang : "System default", () => {
                if (saving) return;
                choice = uri;
                for (const btn of options.querySelectorAll("[data-voice-uri]")) {
                    btn.setAttribute("aria-pressed",String(btn.dataset.voiceUri === choice));
                }
                if (typeof activeCall!=="undefined" && activeCall) {
                    status.textContent="Voice selected. End the active call to listen to a preview.";
                } else if (window.speechSynthesis && typeof window.SpeechSynthesisUtterance === "function") {
                    const available = localBrowserVoices();
                    const selected = voice ? available.find(v=>v.voiceURI===uri) :
                        available.find(v=>v.default && /^en(?:-|$)/i.test(v.lang)) ||
                        available.find(v=>/^en(?:-|$)/i.test(v.lang)) || available.find(v=>v.default) || available[0];
                    if (!selected) {
                        status.textContent="No local device voice is available to preview.";
                        return;
                    }
                    const sample = /^ta(?:-|$)/i.test(selected.lang) ? "இது உள்ளூர் குரல் சோதனை. எப்படி உதவலாம்?" :
                        "Hello, I’m "+(key==="dotVoice"?assistantName:"ChatTPG")+". How can I help?";
                    const demo = new SpeechSynthesisUtterance(sample);
                    demo.voice=selected;
                    demo.lang=selected.lang;
                    speechSynthesis.cancel();
                    speechSynthesis.speak(demo);
                    ownsPreview=true;
                    status.textContent="";
                }
            });
            option.dataset.voiceUri = uri;
            option.setAttribute("aria-label",voice ? voice.name+" · "+voice.lang : "System default");
            option.setAttribute("aria-pressed",String(uri===choice));
            options.append(option);
            if (focused === uri) option.focus({preventScroll:true});
        };
        add(null);
        for(const [id,name] of Object.entries(window.mithiTTS?.installed ? window.mithiTTS.voices : {})){
            const b=prefButton(name+" (on-device)",()=>{
                if(saving)return;choice=id;
                for(const btn of options.querySelectorAll("[data-voice-uri]"))btn.setAttribute("aria-pressed",String(btn.dataset.voiceUri===id));
                status.textContent=window.publisherVoice?.enabled?"Verified voice pack installed. Reply text stays on this device.":"First playback downloads up to about 43 MB. Reply text stays on this device.";
            });
            b.dataset.voiceUri=id;b.setAttribute("aria-pressed",String(choice===id));options.append(b);
        }
        if(window.mithiTTS?.installed){
            const notices=prefNode("a","Mithi Tiny licenses & component sources");notices.href="/mithi/licenses/";notices.target="_blank";notices.rel="noopener noreferrer";options.append(notices);
        }
        const byLanguage = new Map();
        for (const voice of voices) {
            if (!byLanguage.has(voice.lang)) byLanguage.set(voice.lang,[]);
            byLanguage.get(voice.lang).push(voice);
        }
        let displayNames;
        try {displayNames=new Intl.DisplayNames([navigator.language],{type:"language"});} catch {}
        for (const [lang, group] of [...byLanguage].sort(([a],[b])=>a.localeCompare(b))) {
            let label=lang;
            try {label=displayNames?.of(lang)||lang;} catch {}
            options.append(prefNode("h3",label));
            for (const voice of group) add(voice);
        }
        if (!voices.length) options.append(prefNode("p","No installed local voices reported by this browser."));
        else if (choice && !window.mithiTTS?.selected(choice) && !voices.some(v=>v.voiceURI===choice)) options.append(prefNode("p","Saved voice is not available locally on this device. Choose a local voice or System default."));
    }
    fill();
    window.speechSynthesis?.addEventListener("voiceschanged",fill);
    dlg.addEventListener("close",()=>{
        window.speechSynthesis?.removeEventListener("voiceschanged",fill);
        if(ownsPreview && !activeCall)window.speechSynthesis?.cancel();
    });
    const cancel=prefButton("Cancel",()=>dlg.close());
    const done=prefButton("Done",async()=>{
        if(saving)return;
        if(choice && !window.mithiTTS?.selected(choice) && !localBrowserVoices().some(v=>v.voiceURI===choice)){
            status.textContent="Choose an available local voice or System default before saving.";
            return;
        }
        saving=true;done.disabled=cancel.disabled=true;
        try {await savePreferences({[key]:choice,deviceReplyChoice:window.mithiTTS?.selected(choice)?"mithi":"configured"});if(dlg.open)dlg.close();if(!fullSettingsViewEl.hidden)void renderFullSettings("voice");}
        catch(err) {status.textContent=err.message;done.disabled=cancel.disabled=false;saving=false;}
    });
    dlg.append(prefNode("p",window.publisherVoice?.enabled?"Choose an installed local voice. Install Mithi Tiny in Voice settings before selecting it. A separately selected API voice uses its provider instead.":"Choose a local voice. Installed browser voices can be previewed here; Mithi Tiny downloads on first playback. A separately selected API voice uses its provider instead.", "profile-meta"),options,status,cancel,done);
}
// Palette exchange is independent of account identity, provider settings,
// memories and credentials. No arbitrary CSS, URLs or unknown keys.
const appearancePresetKeys = ["theme","contrast","accent","background","foreground","typeface","motion","messageSize","codeSize"];
function appearancePreset() {
    // The persisted account preferences may predate current visual-field
    // checks. Apply the same strict whitelist as import before exposing any
    // value to a textarea or clipboard; fail closed on malformed values.
    return parseAppearancePreset(JSON.stringify({
        version:1,...Object.fromEntries(appearancePresetKeys.map(key=>[key,window.prefs[key]]))
    }));
}
function parseAppearancePreset(raw) {
    if(raw.length>2048)throw new Error("Use a ChatTPG appearance preset under 2 KB.");
    const data=JSON.parse(raw);
    if(!data || typeof data!=="object" || Array.isArray(data) ||
        Object.keys(data).sort().join(",")!==["version",...appearancePresetKeys].sort().join(",") || data.version!==1)
        throw new Error("Use a version 1 ChatTPG preset containing only appearance settings.");
    const choose=(key,choices)=>choices.includes(data[key]);
    const color=key=>typeof data[key]==="string" && (data[key]==="" || /^#[0-9a-f]{6}$/i.test(data[key]));
    if(!validTheme(data.theme)||!choose("contrast",["System","On","Off"])||!choose("accent",Object.keys(prefAccents))||
        !color("background")||!color("foreground")||!choose("typeface",["System","Sans","Serif","Mono"])||
        typeof data.motion!=="boolean"||!choose("messageSize",["Small","Default","Large"])||!choose("codeSize",["Small","Default","Large"]))
        throw new Error("The preset contains unsupported appearance values.");
    return Object.fromEntries(appearancePresetKeys.map(key=>[key,data[key]]));
}
function saveImportedAppearance(changes) {
    const save=prefQueue.then(async()=>{
        await window.prefsReady;
        const {config}=await prefPost("/api/settings",{ui_prefs_patch:changes});
        applySavedPreferences(JSON.parse(config.ui_prefs||"{}"));
        window.chatTPGAppearance?.choose(changes.theme);
        applyPreferences();
    });
    prefQueue=save.catch(()=>{});
    return save;
}
function appearancePresetDialog(importing) {
    const dlg=prefDialog(importing?"Import theme":"Copy theme");
    const area=prefNode("textarea",null,"appearance-preset-text");
    area.setAttribute("aria-label","Appearance preset");
    area.rows=8;area.maxLength=2048;area.spellcheck=false;
    const status=prefNode("p",null,"profile-meta");status.setAttribute("role","status");
    dlg.append(prefNode("p",importing?"Paste a ChatTPG appearance preset, then review before applying. Only visual preferences will change.":"This text contains only your appearance preferences. It contains no chats, identity, provider keys or passwords."));
    if(!importing) {
        let data;
        try {data=appearancePreset();}
        catch {
            // Do not include the rejected value, parser text, or a partially
            // constructed export. No clipboard action is offered.
            dlg.append(prefNode("p","Could not copy this appearance preset. Some saved visual settings are unsupported. Review or reset Appearance and try again."));
            return;
        }
        area.readOnly=true;area.value=JSON.stringify({version:1,...data},null,2);
        dlg.append(area,status,prefButton("Copy preset",async()=>{
            try {await navigator.clipboard.writeText(area.value);status.textContent="Copied.";}
            catch {area.focus();area.select();status.textContent="Select and copy the preset text."; }
        }));
        return;
    }
    dlg.append(area,status);
    let reviewed=null;
    const preview=prefNode("p",null,"profile-meta");
    const apply=prefButton("Apply reviewed theme",async()=>{
        if(!reviewed||apply.disabled||!dlg.open)return;
        const changes=reviewed;apply.disabled=review.disabled=area.disabled=true;
        try {await saveImportedAppearance(changes);if(dlg.open)dlg.close();if(!fullSettingsViewEl.hidden&&activeSettingsCat==="appearance")await renderFullSettings("appearance");}
        catch(err){if(dlg.open){status.textContent=err.message||"Could not apply theme.";area.disabled=review.disabled=false;}}
    });
    apply.disabled=true;
    const review=prefButton("Review preset",()=>{
        apply.disabled=true;reviewed=null;preview.textContent="";
        try {reviewed=parseAppearancePreset(area.value);preview.textContent=Object.entries(reviewed).map(([k,v])=>k+": "+(v===""?"Preset default":String(v))).join(" · ");status.textContent="Review the visual settings above; nothing has changed yet.";apply.disabled=false;}
        catch(err){status.textContent="Invalid appearance preset. "+(err instanceof SyntaxError?"Use valid JSON.":err.message);}
    });
    area.addEventListener("input",()=>{reviewed=null;apply.disabled=true;preview.textContent="";status.textContent="";});
    dlg.append(preview,review,apply);
}
async function renderFullSettings(cat = activeSettingsCat, options={}) {
    window.closeEmbeddedProviderSettings?.();
    activeSettingsCat = cat;
    if(!fullSettingsViewEl.hidden)window.writeWorkspaceRoute("settings",cat);
    const page = prefNode("section");
    const navItem = prefNav.querySelector('[data-settings-cat="'+cat+'"]');
    if(!navItem)return;
    for (const item of prefNav.querySelectorAll("[data-settings-cat]")) {
        item.classList.toggle("is-active",item===navItem);
        if(item===navItem) item.setAttribute("aria-current","page"); else item.removeAttribute("aria-current");
    }
    prefPicker.replaceChildren(accountMenuIcon(settingsIcons[cat]),prefNode("span",navItem.textContent));
    prefPicker.setAttribute("aria-label","Settings category: "+navItem.textContent);
    const title=prefNode("h2",navItem.textContent);
    title.id="settings-page-heading";
    page.setAttribute("aria-labelledby",title.id);
    page.append(title);
    const settingsSubtitles={profile:"Review your identity and customize how ChatTPG greets you.",notifications:"Review where supported updates and scheduled results appear.",general:"Choose your language and app preferences.",provider:"Choose and connect one provider for your chats and supported voice features.",appearance:"Personalize colors, fonts and visual comfort.",voice:"Configure supported voice and dictation preferences.",personalization:"Manage your private memory and reply preferences.",keyboard:"Review available keyboard shortcuts.",archived:"Find and restore archived chats.",files:"Manage private files and their storage.",privacy:"Review privacy controls and export eligible chat text.",plugins:"Review actual enabled tools and connector availability.",browser:"Manage supported browser permissions.",account:"Manage your ChatTPG account.",security:"Review account security and sign-in options.",storage:"Review storage and provider usage."};
    if(settingsSubtitles[cat]) page.append(prefNode("p",settingsSubtitles[cat],"settings-page-description"));
    fullSettingsContentEl.replaceChildren(page);
    fullSettingsContentEl.scrollTop = 0;
    const row = (...args) => page.append(prefRow(...args));
    const link = (name,callback) => prefButton(name,callback);
    const group = title => page.append(prefNode("h3",title,"settings-group-heading"));
    const disclose=(name,detail,description="Not provided in this installation.")=>row(name,link("Details",()=>prefDialog(name).append(prefNode("p",detail))),description);
    const manage = ()=>document.querySelector("#more-memory-btn").click();
    try {
        await window.prefsReady;
        if(!page.isConnected || activeSettingsCat!==cat || fullSettingsViewEl.hidden)return;
        if(cat === "provider"){
            if(!window.account){
                row("Host model",link("Configure",()=>openSettingsDialog()),"Single-user local settings are separate from account API connections.");
            }else{
                // The unified connection form is rendered inline on this Settings
                // page, not as a second modal over the composer.
                await window.openProvider(false,options.section||"chat",page,Boolean(options.changeProvider));
            }
        }else if (cat === "profile") {
            group("Your profile");
            row("Account name",prefUser());
            row("Preferred nickname",window.prefs.nickname || "Account name","Used for greetings only.");
            row("Greeting",link("Customize",()=>renderFullSettings("general")),"Change your nickname and starter suggestions.");
            group("Assistant");
            row("Character",link("Edit",()=>openAssistantEditor("avatar")),assistantName);
            row("Personalization",link("Open",()=>renderFullSettings("personalization")),"Manage reply preferences and private memory.");
        } else if (cat === "notifications") {
            group("In ChatTPG");
            row("Scheduled tasks",link("Manage",()=>document.querySelector("#more-tasks-btn").click()),"Task status and completed results are shown in TOD and Scheduled.");
            row("Task activity",link("Open TOD",async()=>{closeSpaceView();await switchThread("dot");}),"Review assistant activity inside ChatTPG.");
            row("Activity order",prefSelect("activityOrder",[["status","Status"],["recency","Recency"]]),"Order tasks within each status group.");
            row("Activity log",link("View",openProfileActivityLog),"Other recorded assistant events.");
            row("Email draft",link("Create",()=>window.emailDraft()),"Create or download an unsent draft.");
            group("Delivery");
            row("Push notifications","Unavailable","This web workspace does not register devices for push notifications.");
            row("Email notifications","Unavailable","ChatTPG does not send notification emails. Account verification and password reset emails are separate.");
            group("Notification categories");
            for(const name of ["Coding","TOD","Group chats","Health","Library","Marketing","Personalized tips","Projects","Responses","Tasks","Usage"]) {
                if(name==="TOD")row(name,link("Open TOD",async()=>{closeSpaceView();await switchThread("dot");}),"In-app assistant activity only.");
                else if(name==="Tasks")row(name,link("View activity",()=>document.querySelector("#more-tasks-btn").click()),"In-app task results only.");
                else disclose(name,"No separate "+name.toLowerCase()+" notification delivery or subscription is implemented. Content available in this workspace can still be opened directly.","No notification delivery.");
            }
        } else if (cat === "general") {
            group("Language and input");
            row("App language",prefSelect("language",[["","Auto detect"],["en","English"],["ta","தமிழ்"]]),"Main navigation and settings categories");
            row("Send message",prefSelect("sendShortcut",[["Enter","Enter"],["Ctrl + Enter", /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ + Enter" : "Ctrl + Enter"]]),"Choose which shortcut submits your message.");
            row("Reply language",prefSelect("replyLanguage",["Auto detect","English","Tamil","Hindi","French","Spanish","German","Arabic","Japanese"]));
            group("Workspace");
            row("Suggestions",prefSwitch("suggestions"),"Show starter prompts on the home screen.");
            page.append(navigationPrefRow("hideProjectRecents","Hide project chats from Recents","Keep pinned chats visible. Find other project chats in Projects, search or the sidebar filters."));
            row("Separate Chat and Work tabs",prefSwitch("classicTabs"),"Show the two workspaces on the new chat screen.");
            row("Start screen",prefSelect("workspace",["Chat","Work",["Dot","TOD"],"Space"]),"Used when opening ChatTPG without a specific conversation link.");
            const nicknameForm=prefNode("form",null,"settings-nickname");
            const nicknameInput=prefNode("input");
            nicknameInput.type="text";nicknameInput.maxLength=40;
            nicknameInput.value=window.prefs.nickname;
            nicknameInput.placeholder="Nickname";
            nicknameInput.setAttribute("aria-label","Preferred nickname");
            const nicknameSave=prefButton("Save nickname",()=>{});
            nicknameSave.type="submit";
            const nicknameStatus=prefNode("span",null,"profile-meta");
            nicknameStatus.setAttribute("role","status");
            nicknameForm.append(nicknameInput,nicknameSave,nicknameStatus);
            nicknameForm.onsubmit=async event=>{
                event.preventDefault();
                nicknameInput.disabled=nicknameSave.disabled=true;
                try {
                    await savePreferences({nickname:nicknameInput.value.trim()});
                    nicknameInput.value=window.prefs.nickname;
                    nicknameStatus.textContent=window.prefs.nickname?"Nickname saved.":"Default greeting restored.";
                } catch(err) {nicknameStatus.textContent=err.message;}
                finally {nicknameInput.disabled=nicknameSave.disabled=false;}
            };
            row("Nickname",nicknameForm,"Used for home greetings only. Does not change your account name.");
            group("Model and reasoning");
            const {config,modelStatus} = await request("/api/settings");
            const typed=Boolean(modelStatus?.personal && window.providerIsTextOnly?.(modelStatus.personal.provider));
            if(!typed) row("Automatic Higher Intelligence",prefSwitch("autoEffort"),"Use more detail for complex requests on Instant when supported by the selected model.");
            if (!typed && modelStatus?.capabilities?.includes("thinking")) {
                const selector = prefSelect("reasoning",[["fast","Instant"],["thinking","Thinking"]],async reasoning=>{
                    await prefPost("/api/settings",{reasoning});
                    document.querySelector("#composer-model-label").textContent=reasoning==="thinking"?"Thinking":"Instant";
                });
                selector.value = config.reasoning;
                row("Available reasoning levels",selector);
            } else if(!typed) disclose("Available reasoning levels","The selected model does not report configurable reasoning levels. ChatTPG does not show unsupported model controls.","Depends on the selected model.");
            disclose("Persistent mode","There is no separate persistent-mode setting. Ordinary saved chats use your account history; Temporary chat and owner-only current-message preview have separate storage rules.","No separate control.");
            row("AI provider",link(window.account ? "Model & API" : "Configure",()=>window.openProviderSettings()),modelStatus.model);
            if(window.account?.personalAudioBYOK)row("Voice settings",link("Configure",()=>window.openProviderSettings({section:"voice"})),window.personalProvider?.unifiedSpeech?"Voice follows the selected provider and API key.":"Use your connected key or a different supported voice provider.");

            group("App shortcuts");
            row("ChatTPG app",link("Installation",window.openInstall),"Open ChatTPG in its own window.");
            row("Skydive",link("Customize",window.skydiveSettings),"Shortcut, spoken answers and custom instructions.");
            row("Assistant",link("Customize",()=>renderFullSettings("personalization")),assistantName);
        } else if (cat === "appearance") {
            group("Visual style");
            // Both former controls wrote the same theme preference and reset
            // custom colors. Keep one accessible, labelled four-choice group.
            const modes = prefNode("div",null,"theme-samples");
            modes.setAttribute("role","group");
            for (const [mode,label] of [["system","System"],["light","Light"],["dark","Dark"],["black","Pure black"]]) {
                const sample = prefButton("",async()=>{
                    const controls=[...modes.querySelectorAll("button")];
                    const restoreFocus=document.activeElement===sample;
                    controls.forEach(control=>control.disabled=true);
                    try {
                        await savePreferences({theme:mode,background:"",foreground:""});
                        if(activeSettingsCat==="appearance"&&!fullSettingsViewEl.hidden){
                            await renderFullSettings("appearance");
                            if(restoreFocus && activeSettingsCat==="appearance" && !fullSettingsViewEl.hidden &&
                                (document.activeElement===document.body || document.activeElement===sample))
                                fullSettingsContentEl.querySelector('.theme-samples [data-mode="'+mode+'"]')?.focus({preventScroll:true});
                        }
                    } catch { /* Save dialog already reports the rejected change. */ }
                    finally {controls.forEach(control=>control.disabled=false);}
                });
                const preview=prefNode("span",null,"theme-preview");
                preview.setAttribute("aria-hidden","true");
                sample.append(preview,prefNode("span",label,"theme-label"));
                sample.setAttribute("aria-label",label);
                sample.setAttribute("aria-pressed", String(window.prefs.theme===mode));
                sample.dataset.mode=mode;
                modes.append(sample);
            }
            row("Color mode",modes,"Choose an appearance mode. System uses ChatTPG’s light appearance.");
            row("High contrast mode",prefSelect("contrast",["System","On","Off"]),"Make muted text, icons and controls easier to see.");
            group("Colors");
            const presetActions=prefNode("div",null,"appearance-preset-actions");
            presetActions.append(prefNode("span","ChatTPG"),link("Import",()=>appearancePresetDialog(true)),link("Copy",()=>appearancePresetDialog(false)));
            row("Theme",presetActions,"Copy or import an independent ChatTPG appearance preset.");
            row("Accent",prefSelect("accent",Object.keys(prefAccents)),"Set the color for highlights and selected controls.");
            for (const [key,label,hint] of [["background","Background","Set the color behind app content."],["foreground","Foreground","Choose the main text color."]]) {
                const field=prefNode("input");
                field.type="color";
                const dark=["dark","black"].includes(window.prefs.theme);
                field.value=window.prefs[key] || (key==="background"?(dark?"#000000":"#ffffff"):(dark?"#ededed":"#14171a"));
                field.onchange=async()=>{
                    const fallback=key==="background"?(dark?"#000000":"#ffffff"):(dark?"#ededed":"#14171a");
                    field.disabled=true;
                    try {await savePreferences({[key]:field.value});}
                    catch {field.value=window.prefs[key]||fallback;}
                    finally {field.disabled=false;}
                };
                row(label,field,hint);
            }
            const advanced=prefNode("details");
            advanced.className="settings-advanced";
            advanced.append(prefNode("summary","Advanced"),prefRow("Font",prefSelect("typeface",["System","Sans","Serif","Mono"])),
                prefRow("Message text size",prefSelect("messageSize",["Small","Default","Large"]),"Adjust conversation text without changing browser zoom."),
                prefRow("Code text size",prefSelect("codeSize",["Small","Default","Large"]),"Adjust code blocks independently."),
                prefRow("Animations",prefSwitch("motion")));
            page.append(advanced);
            const restore=link("Reset",async()=>{
                restore.disabled=true;
                try {
                    await savePreferences({theme:"light",accent:"Blue",background:"",foreground:"",motion:true,typeface:"System",contrast:"System",messageSize:"Default",codeSize:"Default"});
                    if(activeSettingsCat==="appearance"&&!fullSettingsViewEl.hidden)void renderFullSettings("appearance");
                } catch { /* Save dialog already reports the rejected change. */ }
                finally {restore.disabled=false;}
            });
            row("Restore defaults",restore);
        } else if (cat === "voice") {
            group("Voices and speech");
            for (const [label,key] of [["Chat voice","voice"],["TOD voice","dotVoice"]]) {
                const voice = localBrowserVoices().find(v=>v.voiceURI===window.prefs[key]);
                row(label,link(window.mithiTTS?.voices[window.prefs[key]] || voice?.name || (window.prefs[key]?"Saved voice unavailable":"System default"),()=>chooseVoice(key)),"Select and preview a local device voice for "+(key==="dotVoice"?"TOD calls.":"chat replies and Voice mode."));
            }
            row("Speech language",prefSelect("speechLanguage",[["","Auto detect"],["en-US","English (US)"],["en-GB","English (UK)"],["ta-IN","Tamil"],["hi-IN","Hindi"],["bn-IN","Bengali"],["gu-IN","Gujarati"],["kn-IN","Kannada"],["ml-IN","Malayalam"],["mr-IN","Marathi"],["or-IN","Odia"],["pa-IN","Punjabi"],["te-IN","Telugu"],["es-ES","Spanish"],["fr-FR","French"],["de-DE","German"]]));
            row("Speech-to-text engine",prefSelect("sttEngine",[
                ["configured","Configured speech service (limited)"],["tinyasr","TinyASR (selected language)"],...(window.publisherVoice?.enabled||window.tinyAsrAutoSelected?.()?[["tinyasr-auto","Automatic on-device dictation"]]:[])
            ],async desired=>{if(desired==="tinyasr-auto"){window.publisherVoice?.dialog("lid",{enableAuto:true});return;}await savePreferences({sttEngine:desired,deviceDictationChoice:desired==="configured"?"configured":"ask"});}),"Choose independently of the chat and reply voice provider. Automatic speech covers normal and TOD chat dictation plus eligible foreground ordinary local or connected-model calls; managed shared calls and Sky Dive need an explicitly selected supported engine. TinyASR never sends recorded audio to another speech service if it fails.");
            const tinyOptions=[["","Choose language"]];
            let tinyCatalog=null;
            try{tinyCatalog=await window.getTinyAsrCatalog();}catch{}
            if(!page.isConnected||activeSettingsCat!==cat||fullSettingsViewEl.hidden)return;
            const labels={"no-Bokmål":"Norwegian Bokmål","no-Nynorsk":"Norwegian Nynorsk","sr_latn":"Serbian Latin","uz-Latin-Russian":"Uzbek Latin / Russian","ku-Kurmanji":"Kurdish Kurmanji","ku-Sorani":"Kurdish Sorani"};
            if(tinyCatalog){
                let display;try{display=new Intl.DisplayNames(["en"],{type:"language"});}catch{}
                for(const code of Object.keys(tinyCatalog.languageToPack)){
                    const parts=code.split(/[-_]/);let label=labels[code];
                    if(!label){try{label=display?.of(parts[0]);}catch{}}
                    if(!label)label=parts[0];if(parts.length>1&&!labels[code])label+=" · "+parts.slice(1).join("-");
                    tinyOptions.push([code,label+" ("+code+")"]);
                }
                tinyOptions.splice(1,tinyOptions.length-1,...tinyOptions.slice(1).sort((a,b)=>a[1].localeCompare(b[1],"en")));
            }
            const savedTiny=window.prefs.tinyAsrLanguage;
            if(savedTiny&&!tinyOptions.some(([code])=>code===savedTiny))tinyOptions.push([savedTiny,"Saved language unavailable"]);
            const tinyLanguageControl=prefSelect("tinyAsrLanguage",tinyOptions);
            tinyLanguageControl.disabled=!tinyCatalog;
            row("TinyASR language",tinyLanguageControl,tinyCatalog?"Choose one supported language or script variant. This is not automatic language detection; real multilingual accuracy varies. One model pack downloads only after consent.":"Model catalog unavailable in this installation. An explicitly selected TinyASR engine will stop rather than use another speech service.");
            row("Retain TinyASR model pack",prefSwitch("tinyAsrRememberModel"),"Allow the browser, where supported, to retain one verified language pack (about 30–38 MiB) for faster reuse. No recording is saved in the model cache. Turning this off stops cache use and requests removal of the saved pack.");


            if(window.publisherVoice?.enabled){
                group("Install device models once");
                await window.publisherVoice.status();
                if(!page.isConnected||activeSettingsCat!==cat||fullSettingsViewEl.hidden)return;
                row("Automatic language detection",prefButton("Enable automatic speech",()=>window.publisherVoice.dialog("lid",{enableAuto:true})),"Detect supported spoken language on this device; a matching ASR model needs explicit installation.");
                row("Remove language detector",prefButton("Remove detector",async()=>{const ok=await window.publisherVoice.purge("lid");showTurnStatus(ok?"Language detector removed.":"Could not remove language detector.",!ok);}));
                row("TinyASR selected language",prefButton("Install model",()=>window.publisherVoice.dialog("asr")),"Install only the selected public pack on this browser. No speech leaves your device.");
                row("Automatic private reply voice",prefButton("Set up private voice",()=>window.publisherVoice.setupReplyVoice(true)),"One-time verified on-device voice and text-language detector setup. Existing personal API and explicitly selected voices stay unchanged.");
                row("Mithi Tiny voices",prefButton("Install voice pack",()=>window.publisherVoice.dialog("mithi")),"Install both local voices and all 11 supported languages; no subscription or API key.");
                row("Remove installed model",prefButton("Remove ASR model",async()=>{const ok=await window.publisherVoice.purge("asr");showTurnStatus(ok?"Public ASR model removed.":"Could not remove the public model from this browser.",!ok);}));
                row("Remove text-language detector",prefButton("Remove detector",async()=>{const ok=await window.publisherVoice.purge("textLid");showTurnStatus(ok?"Public text-language model removed.":"Could not remove the text-language model.",!ok);}));
                row("Remove installed voice",prefButton("Remove TTS voice",async()=>{const ok=await window.publisherVoice.purge("mithi");showTurnStatus(ok?"Public TTS voice pack removed.":"Could not remove the public voice pack from this browser.",!ok);}));
            }
            row("Pause before sending",prefSelect("turnPause",["Short","Natural","Long"]),"Wait for a pause of 0.55, 0.9, or 1.6 seconds.");
            row("Interrupt by speaking",prefSwitch("handsFree"),"While replies play, listen for your voice to stop playback. Headphones recommended.");
            group("Dictation");
            row("Enable Dictation",prefSwitch("dictation"),"Convert speech into an editable message.");
            disclose("Dictate in ChatTPG shortcut","System-wide native dictation shortcuts are not available in this web workspace. Use the mic button in the current composer.","Web composer only.");
            row("Always show live transcription",prefSwitch("liveTranscript"),"Show partial dictation text when your configured transcription supports it. Dictation must also be enabled.");
            row("Recent recordings",link("Manage",()=>window.showVoiceHistory()),"Dictation clips are held in this tab until you close or reload it.");
            disclose("Voice dictionary","Custom recognition dictionaries are not supported by the installed transcription routes.");
            row("Read Aloud Model",link("Choose voice",()=>chooseVoice("voice")),"Read aloud uses your selected device voice, including optional Mithi Tiny. Provider speech is configured separately.");
            const devices = await navigator.mediaDevices?.enumerateDevices().catch(()=>[]) || [];
            if(devices.some(d=>d.deviceId&&d.deviceId!=="default"&&(d.kind==="audioinput"||d.kind==="audiooutput"&&HTMLMediaElement.prototype.setSinkId))) group("Browser devices");
            for (const [key,kind,label] of [["microphone","audioinput","Microphone"],["speaker","audiooutput","Audio output"]]) {
                const choices = devices.filter(d=>d.kind===kind&&d.deviceId&&d.deviceId!=="default");
                if (choices.length && (key==="microphone" || HTMLMediaElement.prototype.setSinkId))
                    row(label,prefSelect(key,[["","System default"],...choices.map((d,i)=>[d.deviceId,d.label||label+" "+(i+1)])]));
            }
        } else if (cat === "personalization") {
            group("Assistant character");
            row("Character",link("Edit",()=>openAssistantEditor("avatar")),assistantName);
            row("Personality",prefSelect("personality",["Default","Friendly","Professional","Candid","Quirky"]));
            group("Reply style");
            row("Communication",prefSelect("communication",["Default","Concise","Detailed","Step by step"]));
            row("Warmth",prefSelect("warmth",["Default","Less","More"]));
            row("Enthusiasm",prefSelect("enthusiasm",["Default","Less","More"]));
            row("Headers and lists",prefSelect("structure",["Default","Less","More"]));
            row("Emojis",prefSelect("emojis",["Default","Less","More"]));
            group("Instructions and memory");
            row("Use custom instructions",prefSwitch("customInstructionsEnabled"),"Turning this off keeps your saved instructions but does not send them with future replies. Project instructions and other preferences are separate.");
            row("Custom instructions",link("Edit",()=>openAssistantEditor("instructions")));
            row("Reference saved memories",prefSwitch("memory"));
            const {config} = await request("/api/settings");
            row("Save requested memories",prefSwitch("auto_memory",config.auto_memory==="1",checked=>prefPost("/api/settings",{auto_memory:checked?"1":"0"})),"Requires memory to be enabled.");
            row("Saved memories",link("Manage",manage));
        } else if (cat === "keyboard") {
            group("Compose");
            row("Send message",window.prefs.sendShortcut);
            row("New line","Shift + Enter");
            const modifier = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";
            group("Navigation and tools");
            row("Search",modifier + " + K");
            row("Toggle sidebar",modifier + " + Shift + S");
            row("New chat",modifier + " + Shift + O");
            row("Copy last code block",modifier + " + Shift + ;");
            row("Focus message box","Shift + Escape");
            row("Show shortcuts",modifier + " + /");
            row("Attach files",modifier + " + U");
            row("Close","Escape");
        } else if (cat === "storage" || cat === "files") {
            if (cat === "storage") {
                const usage = await request("/api/usage");
                const chart = prefNode("div",null,"usage-chart");
                page.append(prefNode("h3","Your messages · last 7 days (UTC)"),chart);
                const peak = Math.max(1,...Object.values(usage.days));
                for (let i = 6; i >= 0; i--) {
                    const date = new Date(Date.now()-i*86400000);
                    const count = usage.days[date.toISOString().slice(0,10)] || 0;
                    const col = prefNode("div");
                    const bar = prefNode("i");
                    bar.style.height = (2+count/peak*76)+"px";
                    col.append(String(count),bar,date.toLocaleDateString(undefined,{weekday:"short",timeZone:"UTC"}));
                    chart.append(col);
                }
                row("Conversations",String(usage.chats));
                row("Text messages",String(usage.messages));
                row("Completed calls",String(usage.calls));
                if(window.account?.referenceCatalog)row("Hosted demo limits",link("View current availability",window.openDemoUsage),"Shared app quota; provider allowance may differ.");

                row("Files created",String(usage.files));
            }
            const stats = await request("/api/storage");
            group("Workspace storage");
            row("Storage location", ({remote:"Remote database",ephemeral:"Temporary server storage","server-file":"Database on ChatTPG server"})[stats.storageMode] || "Not reported", stats.storageMode === "ephemeral" ? "Data may disappear after restart." : "Storage belongs to your ChatTPG workspace; it is not necessarily stored in this browser.");
            const size = b => new Intl.NumberFormat(undefined,{style:"unit",unit:"kilobyte",maximumFractionDigits:1}).format((b||0)/1024);
            row("Database",size(stats.databaseBytes),stats.conversationsCount+" chats · "+stats.messagesCount+" messages");
            row("Generated files",size(stats.generatedFilesBytes),stats.generatedFilesCount+" files");
            row("Uploaded attachments",size(stats.uploadedBlobsBytes),stats.uploadedBlobsCount+" files");
            row("Trash",size(stats.trashFilesBytes || 0),(stats.trashFilesCount || 0)+" recoverable files; counts toward storage");
            row("Draft version history",size(stats.draftVersionsBytes || 0),(stats.draftVersionsCount || 0)+" saved revisions; counts toward storage");
            row("Private draft notes",size(stats.draftNotesBytes || 0),(stats.draftNotesCount || 0)+" notes; counts toward storage");
            row("Space",link("Manage files",()=>window.openSpaceView("All")));
        } else if (cat === "archived") {
            const {conversations} = await request("/api/conversations");
            const archived = conversations.filter(c=>c.archived);
            if (!archived.length) page.append("No archived chats.");
            for (const c of archived) row(c.title,link("Restore",async()=>{
                await prefPost("/api/conversations",{action:"archive",id:c.id,archived:false});
                await loadConversations();void renderFullSettings(cat);
            }));
        } else if (cat === "privacy") {
            group("Your information");
            disclose("Shared links","Copied chat links are private links to this account, not public share grants. There is no public shared-link registry.");
            disclose("Improve model for everyone","ChatTPG has no model-training opt-in feature. If you choose an external model or speech provider, its data practices are separate; review that provider and the current request consent.");
            disclose("Include audio recordings","There is no audio-training consent setting in ChatTPG. Dictation may use a local or authorized external transcription route; local clip history is separate.");
            disclose("Location","A connected location service is not available here. This Settings page never requests location.");
            row("Work network access",link("Review",()=>renderFullSettings("browser")),"Review existing bounded public-browser tools. This is not a global network or device permission.");
            disclose("Reset Work","No general Work reset is provided. Review individual saved chats and files instead.");
            disclose("App access to contact information","No connected address book or contact sync is provided here.");
            group("Chat controls");
            row("Archived chats",link("Manage",()=>renderFullSettings("archived")),"Find and restore your archived conversations.");
            disclose("Archive all chats","Bulk archive is not available. Use the real archive action on each conversation.");
            disclose("Delete all chats","Bulk chat deletion is not available here. Review individual chat and assistant data controls; no deletion occurs from opening this row.");
            row("Export conversations",link("Review export",exportConversations),"Export data: download selected chat text as an offline reader or JSON file. This is not a full provider export.");
            row("Saved memories",link("Manage",manage));
            group("Privacy preferences");
            disclose("Cookie preferences","Authentication and app preferences require browser storage. This app does not provide a separate cookie-consent preference center.");
            disclose("GPC","There is no separate Global Privacy Control settings switch in ChatTPG. This screen does not change browser privacy signals.");
            disclose("Marketing privacy","No separate marketing profile or marketing-subscription preference is implemented here.");
            group("Reset");
            row("Delete assistant data",link("Delete",()=>openAssistantEditor("delete")),"Review the confirmation before deleting.");
        } else if (cat === "plugins") {
            group("Directory");
            row("Plugins and skills",link("Manage",()=>openPluginsView()),"Review workspace tools, their access, and the connector directory.");
            const browse = referenceCatalogLink();
            if (browse) row("Plugin directory",browse,"Listings do not connect accounts.");
            group("Available workspace tools");
            page.append(prefNode("p","Availability below describes this installation, not a connected external account.","settings-group-description"));
            for (const p of (await request("/api/settings")).plugins) {
                const title=p.id==="browser"?"TOD browser":p.name;
                const description=p.id==="browser"?(p.connected?"Open public web search in the assistant browser. Hosted mode does not sign into websites or control your computer.":p.description):p.id==="slack"?"Send TOD summaries or alerts through a configured Slack channel.":p.description;
                const status=prefNode("span",p.connected?"Available":"Not configured","settings-tool-status");
                status.dataset.available=String(Boolean(p.connected));
                row(title,status,description);
            }
        } else if (cat === "security" || cat === "account") {
            group(cat==="security"?"Sign-in identity":"Account details");
            row("Name",prefUser());
            if (window.account) { if (window.account.signInMethod==="phone") row("Sign-in method","Phone"); else row("Email",window.account.email); }
            if(cat==="account") {
                row("Plan",window.account?"Personal":"Local","No subscription managed by this app.");
                row("Profile",link("Open",()=>renderFullSettings("profile")));
                row("Usage",link("Open",()=>renderFullSettings("storage")));
                row("Security and login",link("Open",()=>renderFullSettings("security")));
            }
            if (window.account && cat==="security") {
                group("Password");
                if (window.account.passwordManagement === "local") row("Password",link("Change password",()=>{
                    const dialog=prefDialog("Change password");
                    const form=prefNode("form");
                    for (const [name,title] of [["current","Current password"],["new","New password"]]) {
                        const label=prefNode("label",title);
                        const field=prefNode("input");
                        Object.assign(field,{type:"password",name,required:true,minLength:10,maxLength:256,autocomplete:name+"-password"});
                        label.append(field); form.append(label);
                    }
                    const status=prefNode("p","Changing your password signs out other devices.");
                    status.role="status";
                    const submit=prefNode("button","Save password");
                    form.append(status,submit);
                    form.onsubmit=async event=>{
                        event.preventDefault();
                        submit.disabled=true;
                        try {
                            await prefPost("/auth/password",Object.fromEntries(new FormData(form)));
                            form.replaceChildren(prefNode("p","Password changed."));
                        } catch(error) {status.textContent=error.message;submit.disabled=false}
                    };
                    dialog.append(form);
                }));
                else row("Password management","Original sign-in method", window.account.signInMethod === "phone" ? "Manage phone access through your original sign-in method." : "For email/password, use Forgot password on the ChatTPG sign-in page. For Google or Apple sign-in, manage your password with that provider. ChatTPG does not ask for provider passwords here.");
                group("Sessions");
                row("Other devices",link("Log out other sessions",()=>{
                    const dlg=prefDialog("Log out other sessions?");
                    const status=prefNode("p","Your current session stays signed in.");
                    status.setAttribute("role","status");
                    const cancel=link("Cancel",()=>dlg.close());
                    const confirm=link("Log out other sessions",async()=>{
                        confirm.disabled=cancel.disabled=true;
                        try {await prefPost("/auth/logout-others",{});if(dlg.open)dlg.close();if(!workspaceSessionBlocked)prefDialog("Other sessions signed out");}
                        catch(err){if(dlg.open){status.textContent=err.message;confirm.disabled=cancel.disabled=false;}}
                    });
                    dlg.append(status,cancel,confirm);
                }));
                row("Current session",link("Log out",logoutAccount));
            }
        } else if (cat === "parental") {
            group("Family controls");
            row("Parental controls","Unavailable","This independent workspace does not link guardian or managed child accounts. No family account access is available here.");
        } else if (cat === "wellbeing") {
            group("Supported safeguards");
            row("Sign-in security",link("Review",()=>renderFullSettings("security")),"Review this ChatTPG account and sign-in options.");
            row("Data controls",link("Review",()=>renderFullSettings("privacy")),"Review actual export, memory and data controls.");
            row("Browser access",link("Review",()=>renderFullSettings("browser")),"Review the supported browser scope; device access requires separate permission.");
            row("Wellbeing monitoring","Unavailable","This workspace does not provide a separate monitoring or wellbeing service.");
        } else if (cat === "trusted") {
            group("Contact options");
            row("Trusted contact","Unavailable","ChatTPG does not store or notify a separate trusted safety contact; no contact details are collected here.");
        } else if (cat === "billing") {
            group("This installation");
            row("Plan",window.account?"Personal":"Local","No ChatTPG subscription or payment method is managed here.");
            row("Billing","Unavailable","No paid upgrade or billing portal is provided by this independent deployment.");
            row("Usage",link("View",()=>renderFullSettings("storage")),"Review actual workspace usage, not provider billing.");
        } else if (cat === "pets") {
            group("Character");
            row("Pets","Unavailable","A separate pet service is not available in ChatTPG.");
            row("TOD Character",link("Edit",()=>openAssistantEditor("avatar")),"Change the actual assistant name and avatar instead.");
        } else if (cat === "passwords") {
            group("Password access");
            row("Password vault","Unavailable","ChatTPG does not collect or fill passwords for other services. Never enter provider passwords here.");
            row("ChatTPG sign-in",link("Review",()=>renderFullSettings("security")),"Use the supported account sign-in and password-management options.");
        } else if (cat === "cloudcomputer") {
            group("Computer access");
            row("Cloud computer","Unavailable","This installation does not provision or connect a remote desktop. No device or remote account is accessed here.");
            row("Public browser tools",link("Review",()=>renderFullSettings("browser")),"Use the supported bounded assistant browser; available functions depend on this installation.");
        } else if (cat === "connections") {
            group("Coding connections");
            row("Repository connectors",link("View directory",()=>openPluginsView()),"Review actual connector availability and permissions in Plugins. Opening the directory does not connect a repository.");
        } else if (cat === "cloudcoding") {
            group("Remote coding environment");
            row("Hosted coding environment","Unavailable","No external cloud coding workbench (such as Codex Cloud) is provisioned by this independent deployment.");
            row("Local workspace",link("Review",()=>renderFullSettings("coding")),"See actual coding workspace availability, without starting a remote session.");
        } else if (cat === "codereview") {
            group("Code review");
            row("Connected code review","Unavailable","There is no hosted repository code-review service here.");
            row("Coding workspace",link("Review",()=>renderFullSettings("coding")),"Review the existing workspace without accessing a repository.");
            row("Repository connectors",link("Review",()=>renderFullSettings("connections")),"Connections require separate authorization.");
        } else if (cat === "coding") {
            group("Supported workspace");
            row("Coding workspace",link("Open",()=>document.querySelector("#more-coding-btn").click()));
        } else if (cat === "browser") {
            group("Assistant browser");
            row("Assistant browser",link("Open",async()=>{closeSpaceView();await switchThread("dot");document.querySelector("#browser-entry").click()}),"Search public sources in the bounded assistant browser. This does not grant access to your device or private web accounts.");
        } else {
            group("Help resources");
            row("Keyboard shortcuts",link("View",()=>renderFullSettings("keyboard")));
            row("Personalization",link("Open",()=>renderFullSettings("personalization")),"Adjust memory and assistant behavior.");
            row("Source and setup",link("GitHub",()=>window.open("https://github.com/UMARMUKTHAR03/ai-assistant","_blank","noopener")));
        }
    } catch (err) { page.append(prefNode("p",err.message)); }
}

// A token is kept only for the life of this page, never sent to our backend or model.
const sessionConnectors = new Map();
const connectorSpecs = {
    "Google Drive":["drive.metadata.readonly","https://www.googleapis.com/drive/v3/files?pageSize=10&fields=files(name)", data=>data.files.map(f=>f.name)],
    "Gmail":["gmail.labels","https://www.googleapis.com/gmail/v1/users/me/labels",data=>data.labels.map(f=>f.name)],
    "Google Calendar":["calendar.readonly","https://www.googleapis.com/calendar/v3/users/me/calendarList",data=>data.items.map(f=>f.summary)],
    "Outlook Email":["Mail.ReadBasic","https://graph.microsoft.com/v1.0/me/messages?$select=subject&$top=10",data=>data.value.map(f=>f.subject)],
    "GitHub":["Metadata (read-only)","https://api.github.com/user/repos?sort=updated&per_page=10",data=>data.map(f=>f.full_name)],
};
// A fixed registry for account-return intent and capability presentation. No arbitrary
// URL, publisher name match, token, or command may be supplied by a guest route.
const connectorDetails = Object.freeze({
    "google-drive": Object.freeze({name:"Google Drive", detail:"Choose one supported file for private Space after Google authorization. The local connector can list file names.", privacy:"Only an explicitly chosen file is imported. No automatic model access."}),
    "gmail": Object.freeze({name:"Gmail", detail:"The local connector can list mailbox labels. It does not read your messages or send emails.", privacy:"Gmail message access requires a separately authorized and reviewed integration."}),
    "google-calendar": Object.freeze({name:"Google Calendar", detail:"The local connector can list calendar names. It does not create, modify or delete events.", privacy:"Only calendar names are read by the configured local connector."}),
    "outlook": Object.freeze({name:"Outlook Email", detail:"The local connector can list recent subject lines. It does not open message bodies or send email.", privacy:"No mailbox access until the provider has authorized a connection."}),
    "github": Object.freeze({name:"GitHub", detail:"The local connector can list repositories using metadata permission. It does not clone, upload or edit repositories.", privacy:"Only authorized repository metadata is read."})
});
const connectorIntentKey = "oxygen:connector-intent:v1";
window.consumeConnectorIntent = async () => {
    if (!window.account?.sessionContext || workspaceSessionBlocked) return;
    let intent;
    try {
        const raw=sessionStorage.getItem(connectorIntentKey);
        sessionStorage.removeItem(connectorIntentKey);
        if (!raw || raw.length>256) return;
        intent=JSON.parse(raw);
    } catch {return;}
    const now=Date.now();
    if (!intent || Object.keys(intent).sort().join(",")!=="expiresAt,provider" || typeof intent.provider!=="string" ||
        !Object.hasOwn(connectorDetails,intent.provider) || !Number.isSafeInteger(intent.expiresAt) ||
        intent.expiresAt<=now || intent.expiresAt>now+30*60*1000) return;
    try {
        // Authenticated workspace request revalidates the account context before revealing a detail.
        await request("/api/session");
        if(workspaceSessionBlocked)return;
        await openPluginsView();
        if(!workspaceSessionBlocked && !pluginsViewEl.hidden) await openConnector(connectorDetails[intent.provider].name);
    } catch {}
};
// The local connector identities and the reference snapshot identities are
// intentionally separate. The latter is an explicit reviewed crosswalk, not a
// normalized-name join; a similarly named app never inherits publisher art.
const directoryGroups = {
    "Popular":[
        ["Google Drive","Choose a file for private Space","google-drive","productivity","plugin_connector_1p_ab21a553bfbc81919ea8fd1858e3ffa7"],
        ["Gmail","Read mailbox labels","gmail","communication"],
        ["Google Calendar","View calendars","google-calendar","productivity"],
        ["Outlook Email","Read recent subject lines","outlook","communication","plugin_connector_1p_6bcb5879c73c819196abc70016166099"],
        ["GitHub","List repositories","github","developer-tools","plugin_connector_1p_1a69035c238881919c4190932b2df699"],
        ["Health","Explore your health data","health","healthcare","plugin_connector_1p_e569f8b8dfd08191903c9bd2cd7da9ac"]],
    "New & Noteworthy":[
        ["Shop","Shop millions of stores","shop","business-and-operations","plugin_asdk_app_6982cfb482bc81918416ec35e7cc90e5"],
        ["Booking.com","Find stays","booking","travel","plugin_asdk_app_69272cb413a081919685ec3c88d1744e"],
        ["iCloud Mail","Read and manage iCloud email","icloud-mail","communication","plugin_connector_6a99cb6846448190875813bf1e8e5504"],
        ["iCloud Calendar","Manage iCloud events","icloud-calendar","productivity","plugin_connector_6a99cb684648819088fe4d6a0e373614"],
        ["ElevenLabs","Voice agents and media","elevenlabs","creativity","plugin_asdk_app_6a8d784b60cc81919aeafbfaeda5fbcf"],
        ["Tripsy","Plan and organize your trips","tripsy","travel","plugin_asdk_app_6a03b72913d88191b464189e99b02d38"]],
    "Entertainment":[
        ["Daily Tarot","Draw cards and reflect","daily-tarot","creativity","plugin_asdk_app_6943a2c078b0819188de39e4fe168d9b"],
        ["Flaim Fantasy","Your fantasy sports leagues","flaim-fantasy","creativity","plugin_asdk_app_69a8f78087e081919e52cacacf00ff36"],
        ["Apple Music","Build playlists and find music","apple-music","creativity","plugin_asdk_app_6938a94a61d881918ef32cb999ff937c"],
        ["Steer Astro","Your personal astrologer","steer-astro","creativity","plugin_asdk_app_69655fed917081918a100b069ceb963f"],
        ["FantasyBot Sports","Waivers and trades","fantasybot-sports","creativity","plugin_asdk_app_69d319ffb64c8191a1c1abcd30fae202"],
        ["Destiny AI Astrology","Birth charts and horoscopes","destiny-ai","creativity","plugin_asdk_app_6a53190aea1481919a9070ad976cc283"]],
    "Education":[
        ["Consensus","Search peer-reviewed research","consensus","education-and-research","plugin_asdk_app_6943e6f4a928819195962de16fb9ffe4"],
        ["Zotero","Find papers and add citations","zotero","education-and-research","Plugin_a572ec6bf27481919ce6fa6e5651eb7b"],
        ["SciSpace","Find and cite research papers","scispace","education-and-research","plugin_asdk_app_69439d715a7c8191aed9e2f6649e105f"],
        ["Scite","Search scientific literature","scite","scientific-research","plugin_asdk_app_6952b3a3f1e881918951582d59483c78"],
        ["Sider Scholar","Search papers and research","sider-scholar","education-and-research","plugin_asdk_app_6948b485f5bc8191adb4df13f369cec7"],
        ["Wolfram","Add computation and knowledge","wolfram","scientific-research","plugin_asdk_app_69fe0bf66c8481919c513d799406436e"]],
    "Security":[
        ["Codex Security","Security scanning for your codebase","codex-security","security","Plugin_1e648473be9c8191a91ac3947151af55"],
        ["Malwarebytes","Verify links, domains and phones","malwarebytes","security","plugin_asdk_app_6943d1778c8c81918f4c9ddf4849ca41"],
        ["Daybreak","Find and fix vulnerabilities","daybreak","security","plugin_connector_1p_6317a32dbf5c81919acd66de6722daf5"],
        ["PrivacyHawk","Protect your personal data","privacyhawk","security","plugin_asdk_app_69ac8cc11bf48191816e305e37953f06"],
        ["AJAXX Data Scrubber","Remove exposed personal data","ajaxx","security","plugin_asdk_app_698d2bdf0eb08191890a55606150ecc2"],
        ["Bitdefender","Digital security tools","bitdefender","security","plugin_asdk_app_6a9fda75d4188191a6e27100ffefd446"]],
    "Other":[
        ["LinkedIn","Find the right professional","linkedin","communication"],
        ["Kleinanzeigen","Echte Deals. Echte Menschen.","kleinanzeigen","business-and-operations"],
        ["Etsy","Shop home, style and more","etsy","business-and-operations"],
        ["Homey","A better smart home","homey","productivity"],
        ["Ask Tarot Cards","Tarot card readings","ask-tarot","creativity"],
        ["Astrologic","Birth charts and horoscopes","astrologic","creativity"]],
};
// Signed-in discovery preview derived only from the existing recorded archive
// (guest/before-login/data/plugin-catalog.js). Keep the archive lazy: these are
// category titles, counts and names, NOT connector or installation records.
// A regression validates every ID/title/count against the archived manifest.
const workspaceDiscovery={total:6900,sections:[
    {"slug":"featured","name":"Popular","count":45,"examples":[["plugin_connector_1p_ab21a553bfbc81919ea8fd1858e3ffa7","Google Drive"],["plugin_connector_1p_6bcb5879c73c819196abc70016166099","Outlook Email"],["plugin_connector_1p_1a69035c238881919c4190932b2df699","GitHub"],["plugin_connector_1p_e569f8b8dfd08191903c9bd2cd7da9ac","Health"],["plugin_connector_1p_51c1ba70f47481919149861084681943","Browser"],["plugin_asdk_app_69c18c28f1188191bf5b8445c4ab0a2e","Notion"]]},
    {"slug":"new-and-noteworthy","name":"New & Noteworthy","count":22,"examples":[["plugin_asdk_app_6af21ca839748191acb7732eff1e8a63","Microsoft Fabric IQ"],["plugin_asdk_app_697acb8e53d88191bf7a79e62012ae14","HubSpot"],["plugin_asdk_app_694421e60cc88191a1e5bb4aa79950e4","Klaviyo"],["plugin_asdk_app_6a9b5923744081919700d462374ad1b6","PayPal"],["plugin_asdk_app_6abe4e4c028c8191bb23b163c55ef780","QuickStart"],["plugin_asdk_app_69312da8e4dc81919370cb86fd172b6c","Adobe"]]},
    {"slug":"small-business","name":"Small Business","count":17,"examples":[["plugin_asdk_app_69b31dc2110c8191b8b47dc98fe5a052","Dropbox"],["plugin_asdk_app_697acb8e53d88191bf7a79e62012ae14","HubSpot"],["plugin_connector_690ab09fa43c8191bca40280e4563238","Stripe"],["plugin_connector_68df33b1a2d081918778431a9cfca8ba","Canva"],["plugin_asdk_app_6941e1d349208191b984b93cb344be5b","Gusto"],["plugin_connector_1p_2eb0f69766cc81919c6912b2a2e0755a","ChatGPT Ads Manager"]]},
    {"slug":"real-estate","name":"Real Estate","count":22,"examples":[["plugin_asdk_app_6aecf5792cf48191b788d39e9924766e","Follow Up Boss"],["plugin_asdk_app_6ae50cc77a088191b57d13ed73b698ca","Cloze"],["plugin_asdk_app_6adaaf1b8c288191a0e51f02b4440cac","BoldTrail"],["plugin_asdk_app_6ab41c4f31c48191bd5fdca1849faa2a","BoldTrail BackOffice"],["plugin_asdk_app_69fcc3b7582c81918df4ffae40cb7204","Docusign"],["plugin_asdk_app_6aa1121df1b08191b5d69ef142b9ee42","Lofty"]]},
    {"slug":"productivity","name":"Productivity","count":653,"examples":[["plugin_connector_1p_ab21a553bfbc81919ea8fd1858e3ffa7","Google Drive"],["plugin_connector_1p_51c1ba70f47481919149861084681943","Browser"],["plugin_asdk_app_69c18c28f1188191bf5b8445c4ab0a2e","Notion"],["plugin_asdk_app_6a314a73f8ac819195b0d55e36b9c609","Firecrawl"],["plugin_asdk_app_69d73fc8aa5c8191bec1583760b130c7","Metricool"],["plugin_connector_1p_dca009ae2c848191ae14df3a47c5e7fd","SharePoint"]]},
    {"slug":"creativity","name":"Creativity","count":673,"examples":[["plugin_connector_68df33b1a2d081918778431a9cfca8ba","Canva"],["plugin_connector_68df038e0ba48191908c8434991bbac2","Figma"],["plugin_asdk_app_6a3293e129088191abf0875820e839da","Higgsfield"],["plugin_asdk_app_69418aad55e08191aa5e437b649ca2e4","HeyGen Computer"],["Plugin_fa77aec24fc08191bc6e57f377126d76","Product Design"],["plugin_asdk_app_69f0dc45f6048191876c14c1016fe778","Descript"]]},
    {"slug":"developer-tools","name":"Developer Tools","count":691,"examples":[["plugin_connector_1p_1a69035c238881919c4190932b2df699","GitHub"],["plugin_asdk_app_69d3e5ee6a708191baa733f7b8931995","Supabase"],["plugin_asdk_app_695325bae7348191b58ae9349a963d22","TinyFish"],["plugin_asdk_app_6a057d268ebc81919918d37eec718425","Remote Desktop Commander"],["plugin_connector_690a90ec05c881918afb6a55dc9bbaa1","Vercel"],["plugin_asdk_app_693a0a79ffe48191901173077edcf914","Lovable"]]},
    {"slug":"sales-curated","name":"Sales","count":89,"examples":[["Plugin_af5b4b796b588191b3f2c610aa093799","Sales"],["plugin_asdk_app_6a15fca0d57c8191a204ffdd12fbbef2","Actively"],["plugin_asdk_app_6a1406641678819185c31e8ebd379a62","Zoom Revenue Accelerator"],["plugin_asdk_app_69bd664f2a908191a3a0a47eca8559d1","Apollo.io"],["plugin_asdk_app_6a0783e216e48191957d34a5381e3b06","Outreach"],["plugin_asdk_app_6a1480a4a93c8191be8b8686d450db0a","Rox"]]},
    {"slug":"marketing","name":"Marketing","count":284,"examples":[["plugin_asdk_app_6966958473488191b775fdb667c52eab","Ahrefs"],["plugin_connector_690aabb71bf481918b8d5b614ed3fd4c","monday.com"],["plugin_asdk_app_6934801c799081918131791660f02890","Replit"],["plugin_asdk_app_69461dc91ee48191ae4a14eb9bde1c21","Adspirer"],["plugin_asdk_app_6a4fb1116fe4819198f372bd1dc45baf","ActiveCampaign"],["plugin_asdk_app_699d522f170c81919c824678c7c03732","Adobe Express"]]},
    {"slug":"legal","name":"Legal","count":32,"examples":[["plugins_6ae3e2a093f881919f29213ed1176ae6","Mitratech Legal"],["plugin_asdk_app_6aa95c3626508191a8a262e31f60aa7e","HighQ"],["plugin_asdk_app_6a9ae42bf8148191b31cd429bd5937d5","Clio"],["plugin_asdk_app_6a7f2ee21b748191ab9ae65f8228f23c","Relativity"],["plugin_asdk_app_6a7c5d8a6c508191893a34347001ed1c","iManage Work"],["plugin_asdk_app_6a8db0425790819187dd2fb0702b26ed","Litera"]]},
    {"slug":"accounting","name":"Accounting","count":8,"examples":[["plugin_asdk_app_6abe4e4c028c8191bb23b163c55ef780","QuickStart"],["plugin_asdk_app_69d954576c8081919b329f17e38e67a6","NetSuite"],["plugin_asdk_app_6a7ee05cee1881918dbfaba26fb555e1","Xero"],["plugin_asdk_app_6af43e22d5bc819191b41b37c35dca5f","Coupa I&O"],["plugin_asdk_app_6a95f1295f7c819193d4e0f73131ae7b","Rillet"],["plugin_asdk_app_6ad62fc9c0208191b0683a6b5829d0a8","Yardi Virtuoso"]]},
    {"slug":"business-and-operations","name":"Business & Operations","count":647,"examples":[["plugin_asdk_app_69e65c430b3081919aa4d962ab5d1698","Shopify"],["Plugin_af5b4b796b588191b3f2c610aa093799","Sales"],["plugin_asdk_app_69dd11f3e50c8191b1ca48d03cf7e2ad","vidIQ"],["plugin_asdk_app_694a52cfaa3c819192bea84eaa254968","Windsor.ai"],["plugin_asdk_app_6947eaa4edd081919561e4ee3a2e5dcc","Wix"],["plugin_asdk_app_6a2b62fd753c8191bcff02ac79b54c6b","WordPress"]]},
    {"slug":"data-and-analytics","name":"Data & Analytics","count":649,"examples":[["Plugin_fc9843a6fb34819195d6c7802398a8a7","Data"],["plugin_asdk_app_6a258ab1e0908191aa647c33299ad14c","GSC Wizard - SEO analysis"],["plugin_connector_691fa57b709c8191b61c48b1f78dce21","Semrush"],["plugin_asdk_app_699caef2d680819188727b0ddbb349dd","PostHog"],["plugin_asdk_app_6a9c3aa2320c81918c620f6f8b29aeca","TubeAlfred"],["plugin_asdk_app_6aaa8993171c8191828baa4545e18d2f","ProfitTree"]]},
    {"slug":"communication","name":"Communication","count":355,"examples":[["plugin_connector_1p_6bcb5879c73c819196abc70016166099","Outlook Email"],["plugin_asdk_app_69a1d78e929881919bba0dbda1f6436d","Slack"],["plugin_asdk_app_6a323a8a890c819190480c9044395170","Hostinger Mail"],["plugin_connector_1p_eba8b52fe53881918408d4b46b957644","Teams"],["plugin_asdk_app_69373a13116c819189d046aea1278836","Zoom"],["plugin_asdk_app_6a5a888639c88191bdce50fdcf90c1b5","Rhythm AI Personality Tuner"]]},
    {"slug":"education-and-research","name":"Education","count":650,"examples":[["plugin_asdk_app_6943e6f4a928819195962de16fb9ffe4","Consensus"],["Plugin_a572ec6bf27481919ce6fa6e5651eb7b","Zotero"],["plugin_asdk_app_69439d715a7c8191aed9e2f6649e105f","SciSpace"],["plugin_asdk_app_6952b3a3f1e881918951582d59483c78","Scite"],["plugin_asdk_app_6948b485f5bc8191adb4df13f369cec7","Sider Scholar"],["plugin_asdk_app_6a09fca2104c8191b160df27196228dd","Legal Data Hunter"]]},
    {"slug":"scientific-research","name":"Scientific Research","count":104,"examples":[["plugin_asdk_app_6a60df60877081919ad4a8109d27535d","Undermind"],["Plugin_3d180245a1a881918476af7b5061e1e4","Life Sciences Literature"],["Plugin_32edf73dc4f48191980d50e2cad2b3e4","NGS Analysis Workbench"],["Plugin_054ff933a434819187c4f95db80afc7f","Life Sciences Databases"],["Plugin_915f0ebef1348191bdb283c643ee98ec","Molecular Structure Viewer"],["Plugin_ff18fc908d98819197fb21beeb779684","Biological Sequence & Alignment Viewer"]]},
    {"slug":"security","name":"Security","count":227,"examples":[["Plugin_1e648473be9c8191a91ac3947151af55","Codex Security"],["plugin_asdk_app_6943d1778c8c81918f4c9ddf4849ca41","Malwarebytes"],["plugin_connector_1p_6317a32dbf5c81919acd66de6722daf5","Daybreak"],["plugin_asdk_app_69ac8cc11bf48191816e305e37953f06","PrivacyHawk"],["plugin_asdk_app_698d2bdf0eb08191890a55606150ecc2","AJAXX Data Scrubber"],["plugin_asdk_app_6a9fda75d4188191a6e27100ffefd446","Bitdefender"]]},
    {"slug":"finance","name":"Finance","count":520,"examples":[["Plugin_b31b1ece54648191a6760ea4580bba3e","Public Equity Investing"],["plugin_asdk_app_69bc11db874881918718abaca20b68ce","Interactive Brokers (IBKR)"],["plugin_asdk_app_6965faefe2b081919a998e14aa25f738","Binance"],["plugin_connector_690ab09fa43c8191bca40280e4563238","Stripe"],["Plugin_68c39ea2b3888191827c933053f3a1d1","Investment Banking"],["plugin_asdk_app_6a2baf2fad748191812393c3e00308ef","Longbridge"]]},
    {"slug":"healthcare","name":"Healthcare","count":393,"examples":[["plugin_connector_1p_e569f8b8dfd08191903c9bd2cd7da9ac","Health"],["plugin_asdk_app_6a47ca602a648191b777ecea734e4b9d","Hevy"],["plugin_asdk_app_6a0694cbb2608191bbefb74ba810ab68","COROS"],["plugin_asdk_app_69beacb8780c81919104bb111b56346b","Fitness AI Connector"],["plugin_asdk_app_69aef5b699a0819184512d57743fc1cd","Tredict"],["plugin_asdk_app_69b5c48a72348191b3ad5abf6ec5dbfb","Calorie Tracker"]]},
    {"slug":"travel","name":"Travel","count":602,"examples":[["plugin_asdk_app_69272cb413a081919685ec3c88d1744e","Booking.com"],["plugin_asdk_app_694546cd042881919bb746a8dc300f38","Skyscanner"],["plugin_asdk_app_69c4d4163c8c819183a9bdcf6d2ac262","Trip.com"],["plugin_asdk_app_69848e517d0c819191695bf9b23f0208","Flight Network"],["plugin_asdk_app_69050bf6de9c8191b3968f2cc08d33d6","Tripadvisor"],["plugin_asdk_app_6a03b72913d88191b464189e99b02d38","Tripsy"]]},
    {"slug":"other","name":"Other","count":606,"examples":[["plugin_asdk_app_68de829bf7648191acd70a907364c67c","Spotify"],["plugin_asdk_app_69a8f78087e081919e52cacacf00ff36","Flaim Fantasy"],["plugin_asdk_app_6943a2c078b0819188de39e4fe168d9b","Daily Tarot"],["plugin_asdk_app_6938a94a61d881918ef32cb999ff937c","Apple Music"],["plugin_asdk_app_69655fed917081918a100b069ceb963f","Steer Astro"],["plugin_asdk_app_69d319ffb64c8191a1c1abcd30fae202","FantasyBot Sports"]]}
]};
const workspaceReferenceCategories = new Set(["featured","new-and-noteworthy","small-business","real-estate","productivity","creativity","developer-tools","sales-curated","marketing","legal","accounting","business-and-operations","data-and-analytics","communication","education-and-research","scientific-research","security","finance","healthcare","travel","other"]);
const workspaceToolCategories = Object.freeze({web_search:"education-and-research",browser:"developer-tools",slack:"communication",scheduler:"productivity",voice_tts:"communication"});
const workspacePublisherSites = new Set(["https://www.mongodb.com/atlas","https://www.framer.com/","https://www.pinecone.io/","https://clickup.com/","https://trello.com/","https://www.airtable.com/"]);
let referencePage = 1, workspaceReference = null, referenceLoading = null, referenceFailed = false;
let workspaceMarks = null, marksFailed = false;
// Classic data scripts declare lexical globals. Never reload one that executed
// successfully (including during a partial archive-load failure).
const referenceScripts=new Map();
function loadWorkspaceScript(name) {
    if (referenceScripts.has(name)) return referenceScripts.get(name);
    const loading=new Promise((resolve,reject)=>{
        const script=document.createElement("script");
        script.src="/plugin-reference/"+name+".js";
        script.onload=()=>{
            // A loaded-but-invalid script is terminal until page reload; retrying
            // lexical declarations in this document would be unsafe.
            if (name==="catalog" ? typeof referenceManifest!=="undefined" :
                                   typeof oxygenPluginLogos!=="undefined") resolve();
            else reject(Error("Directory data unavailable"));
        };
        script.onerror=()=>{
            script.remove();
            referenceScripts.delete(name);
            reject(Error("Directory data unavailable"));
        };
        document.head.append(script);
    });
    referenceScripts.set(name,loading);
    return loading;
}
async function loadWorkspaceMarks() {
    if (workspaceMarks) return;
    marksFailed=false;
    try {
        await loadWorkspaceScript("marks");
        workspaceMarks=oxygenPluginLogos;
    } catch {marksFailed=true;}
}
function loadWorkspaceReference() {
    if (workspaceReference) return Promise.resolve();
    if (referenceLoading) return referenceLoading;
    referenceFailed=false;
    referenceLoading = (async()=>{
        await Promise.all([loadWorkspaceScript("catalog"),loadWorkspaceMarks()]);
        if (!workspaceMarks) throw Error("Directory marks unavailable");
        const records = new Map(referenceManifest.records.map(item=>[item.id,item]));
        const categories = new Map();
        const sorted = [...referenceManifest.categories.filter(c=>!["featured","new-and-noteworthy","other"].includes(c.slug)),
            ...referenceManifest.categories.filter(c=>["featured","new-and-noteworthy","other"].includes(c.slug))];
        for (const c of sorted) for (const id of c.order) if (!categories.has(id)) categories.set(id,c.slug);
        for (const rows of Object.values(directoryGroups)) for (const row of rows)
            if (row[4] && records.has(row[4])) categories.set(row[4],row[3]);
        categories.set("plugin_asdk_app_69c18c28f1188191bf5b8445c4ab0a2e","productivity"); // Notion
        workspaceReference = {records,categories,manifest:referenceManifest,marks:workspaceMarks};
    })().catch(()=>{referenceFailed=true;}).finally(()=>{referenceLoading=null;});
    return referenceLoading;
}
async function refreshWorkspaceReference() {
    const loading=loadWorkspaceReference();
    renderPluginsDirectory();
    await loading;
    if (!workspaceSessionBlocked && !pluginsViewEl.hidden && activePluginTab==="archive") {
        syncDirectoryCategories(referenceCategory.value);
        renderPluginsDirectory();
    }
}
function workspaceReferenceAsset(id) {
    return workspaceMarks?.get(id);
}
function workspacePublisherSite(id) {
    const url=workspaceReferenceAsset(id)?.publisherSite;
    return workspacePublisherSites.has(url) ? url : null;
}
function workspaceReferenceName(item) {
    const asset=workspaceReferenceAsset(item.id);
    return asset?.listingLabel || item.name+(asset?.trademarkSuffix || "");
}
function workspacePluginMark(id, category, publisherAllowed=false) {
    const icon=prefNode("b",null,"directory-art");
    icon.setAttribute("aria-hidden","true");
    icon.dataset.referenceId=id || "";
    const art=prefNode("img");art.alt="";art.decoding="async";
    const fallback=()=> {
        icon.dataset.mark="original-category";
        art.src="/plugin-category/"+(workspaceReferenceCategories.has(category)?category:"other")+".png";
    };
    const asset=workspaceReferenceAsset(id);
    if (asset && (!asset.publisherSite || publisherAllowed) && /^\.\/assets\/(?:plugin-logos\/)?[a-z0-9-]+\.(?:png|svg)$/.test(asset.path)) {
        icon.dataset.mark="publisher";
        art.addEventListener("error",fallback,{once:true});
        art.src="/plugin-reference/"+asset.path.slice(2);
    } else fallback();
    icon.append(art);
    return icon;
}
function workspaceReferencePublisherLink(item,mark) {
    const a=prefNode("a",null,"directory-publisher-link");
    a.href=workspacePublisherSite(item.id);a.target="_blank";a.rel="noopener noreferrer";a.referrerPolicy="no-referrer";
    a.setAttribute("aria-label","Visit the publisher website for "+workspaceReferenceName(item)+" (new tab)");
    a.append(mark);
    return a;
}
function workspaceReferenceNotice(asset) {
    if (!asset?.attribution) return "";
    return asset.attribution === true ?
        "Vercel, the Vercel design, Next.js and related marks, designs and logos are trademarks or registered trademarks of Vercel, Inc. or its affiliates in the US and other countries." : asset.attribution;
}
// The recorded directory is informational. Only a reviewed exact-ID
// crosswalk may link to a separately enabled workspace connector.
function workspaceReferenceConnector(item) {
    const row=Object.values(directoryGroups).flat().find(row=>row[4]===item.id && Object.hasOwn(connectorSpecs,row[0]));
    if(!row)return null;
    const name=row[0];
    const hosted=name==="Google Drive" && hostedDriveConfigured();
    const local=manualConnectorsAllowed();
    return {name,hosted,local,canOpen:hosted||local};
}
function showWorkspaceReferenceDetail(item,category=workspaceReference?.categories.get(item.id)||"other") {
    const dlg=prefDialog(workspaceReferenceName(item));
    const asset=workspaceReferenceAsset(item.id);
    const mark=workspacePluginMark(item.id,category,true);
    const site=workspacePublisherSite(item.id);
    const heading=prefNode("div",null,"directory-detail-art");
    heading.append(site?workspaceReferencePublisherLink(item,mark):mark);
    if (site) heading.append(prefNode("span","Publisher website ↗"));
    const connector=workspaceReferenceConnector(item);
    dlg.append(heading,prefNode("p",connector?.canOpen?
        "Independent reference listing. This listing does not connect your account.":
        "Service unavailable. Independent listing, not a ChatTPG integration."));
    if (site) {
        dlg.append(prefNode("p","Visit the publisher website. No account can be connected here."));
    } else {
        if (!asset) dlg.append(prefNode("p","ChatTPG category illustration."));
        if (item.referenceSummary) dlg.append(prefNode("p",item.referenceSummary));
        if(item.referenceDesktopOnly) dlg.append(prefNode("p","The saved reference marked this listing desktop only."));
    }
    if(connector){
        if(connector.hosted){
            dlg.append(prefNode("p","ChatTPG has a separate hosted Google Drive connector. Check its availability and connection status for your current login before proceeding."));
        }else if(connector.local){
            dlg.append(prefNode("p","ChatTPG has a separate local-only connector for this service in this installation. This listing does not grant access."));
        }else if(connector.name==="Google Drive"){
            dlg.append(prefNode("p","The hosted Google Drive connector is not enabled for this login. A separate local installation can list file names."));
        }else{
            dlg.append(prefNode("p","ChatTPG's separate connector for this service is available only in a local installation."));
        }
        if(connector.canOpen)dlg.append(prefButton("View ChatTPG connector",()=>{dlg.close();openConnector(connector.name);}));
    }
    const notice=workspaceReferenceNotice(asset);
    if(notice) dlg.append(prefNode("p",notice,"profile-meta"));
    dlg.append(prefNode("p","Directory information only.","profile-meta"));
}
const manualConnectorsAllowed = () => !!document.querySelector('#settings-form[data-local-personal-keys="true"]');
// Connection readiness is not the same as an active authenticated connection.
// Keep only the current document's owner-scoped boolean and byte cap, never a token.
let hostedDriveState = null, hostedDrivePending = null, hostedDriveRevision = 0;
const hostedDriveConfigured = () => !manualConnectorsAllowed() && window.account?.driveOAuth === true;
const driveLimitLabel = bytes => bytes/1024/1024 + " MiB";
function refreshHostedDriveState({afterMutation=false}={}) {
    // Catalog and detail can start in either order when Apps reopens. Share
    // just the in-flight GET, never a completed result, between current readers.
    if(afterMutation){++hostedDriveRevision;hostedDrivePending=null;}
    if(workspaceSessionBlocked || !hostedDriveConfigured() || !workspaceSessionContext) {
        ++hostedDriveRevision;hostedDriveState=hostedDrivePending=null;
        return Promise.resolve(null);
    }
    if(hostedDrivePending)return hostedDrivePending;
    const revision=hostedDriveRevision;
    hostedDriveState=null;
    hostedDrivePending=(async()=>{
        try {
            const response=await workspaceFetch("/provider-auth/drive/state",{
                mode:"same-origin",credentials:"same-origin",redirect:"error",cache:"no-store"
            });
            if(!response.ok)return null;
            const state=await response.json();
            if(typeof state.connected!=="boolean"||!Number.isSafeInteger(state.maxBytes)||state.maxBytes<1||state.maxBytes>20*1024*1024)return null;
            if(revision!==hostedDriveRevision||workspaceSessionBlocked||!hostedDriveConfigured())return null;
            hostedDriveState={connected:state.connected,maxBytes:state.maxBytes};
            return hostedDriveState;
        } catch {return null;}
        finally {if(revision===hostedDriveRevision)hostedDrivePending=null;}
    })();
    return hostedDrivePending;
}
// Curated catalog rows open an inline workspace page. No installation,
// state-changing request or off-origin navigation occurs on opening it.
function connectorPage(name, row) {
    const dlg=prefNode("dialog",null,"connector-page");
    dlg.setAttribute("aria-label",name);
    const previousScroll=pluginsViewEl.scrollTop, viewEpoch=workspaceViewEpoch;
    // Native close() queues its close event for a later task. Complete a
    // user-initiated close synchronously, while focus still belongs to it;
    // otherwise the delayed event can steal focus from the next tab or filter.
    function finishClose(restoreFocus) {
        if(!dlg.isConnected)return;
        dlg.remove();
        if(restoreFocus && viewEpoch===workspaceViewEpoch &&
                !pluginsViewEl.hidden && !workspaceSessionBlocked &&
                !pluginsViewEl.querySelector(".connector-page[open]")){
            const source=[...pluginsDirGridEl.querySelectorAll(".directory-entry")].find(e=>e.dataset.pluginId===row[2]);
            (source||pluginsSearchEl).focus({preventScroll:true});pluginsViewEl.scrollTop=previousScroll;
        }
    }
    const ownsFocus=()=>dlg.contains(document.activeElement)||document.activeElement===document.body;
    function closeDetails() {
        if(!dlg.open)return;
        const restoreFocus=ownsFocus();
        dlg.close();
        finishClose(restoreFocus);
    }
    const nav=prefNode("nav",null,"connector-crumb");
    nav.setAttribute("aria-label","Breadcrumb");
    const back=prefButton("Plugins",closeDetails);
    const sep=prefNode("span","›");sep.setAttribute("aria-hidden","true");
    const current=prefNode("span",name);current.setAttribute("aria-current","page");
    const close=prefButton("×",closeDetails,"connector-close");
    close.setAttribute("aria-label","Close");
    nav.append(back,sep,current,close);
    const header=prefNode("header",null,"connector-page-header");
    const identity=prefNode("div",null,"connector-page-name");
    identity.append(prefNode("h1",name),prefNode("p","ChatTPG workspace connector"));
    header.append(identity);
    dlg.append(nav,header);
    dlg.onkeydown=event=>{
        if(event.key==="Escape"){event.preventDefault();event.stopPropagation();closeDetails();}
    };
    // External/native closure still cleans up, but never steals deliberate
    // focus or restores a scroll position after workspace navigation.
    dlg.onclose=()=>finishClose(ownsFocus());
    pluginsViewEl.append(dlg);dlg.show();pluginsViewEl.scrollTop=0;back.focus({preventScroll:true});
    return dlg;
}
async function openConnector(name,{fromDirectory=false}={}) {
    const row = Object.values(directoryGroups).flat().find(item=>item[0]===name);
    const inline=!!(fromDirectory && row && !pluginsViewEl.hidden);
    const dlg = inline?connectorPage(name,row):prefDialog(name);
    const header=inline?dlg.querySelector(".connector-page-header"):null;
    if (row) {
        const art = prefNode("div", null, "directory-detail-art connector-detail-art");
        art.append(workspacePluginMark(row[4], row[3]));
        if(header)header.prepend(art);else dlg.append(art);
        if (!workspaceMarks) void loadWorkspaceMarks().then(()=>{
            if (dlg.open && workspaceMarks && !workspaceSessionBlocked)
                art.replaceChildren(workspacePluginMark(row[4], row[3]));
        });
    }
    const spec = connectorSpecs[name];
    const detail=Object.values(connectorDetails).find(item=>item.name===name);
    if(detail) {
        const about=prefNode("section",null,"connector-detail");
        if(inline){
            about.append(prefNode("h2","Information"));
            const info=prefNode("dl");
            for (const [label,value] of [["Capabilities",detail.detail],["Developer","ChatTPG (workspace connector)"],["Data access",detail.privacy]]) {
                info.append(prefNode("dt",label),prefNode("dd",value));
            }
            about.append(info);
        }else about.append(prefNode("h3","About"),prefNode("p",detail.detail),
                          prefNode("h3","Data access"),prefNode("p",detail.privacy));
        dlg.append(about);
    }
    if (!spec) {
        dlg.append("Service unavailable. This service needs a connector and provider authorization before it can access your data.");
        return;
    }
    if (name==="Google Drive" && hostedDriveConfigured()) {
        const status=prefNode("p"),actions=prefNode("div",null,"hosted-drive-actions");
        const primary=header?prefNode("div",null,"connector-primary-actions"):actions;
        if(header)header.append(primary);
        status.setAttribute("role","status");dlg.append(status,actions);
        async function checkStatus(afterMutation=false) {
            status.textContent="Checking this login’s Google Drive connection…";
            actions.replaceChildren();if(header)primary.replaceChildren();
            const state=await refreshHostedDriveState({afterMutation});
            if(workspaceSessionBlocked)return;
            if(!pluginsViewEl.hidden)renderPluginsDirectory();
            if(!dlg.open)return;
            if(!state){
                status.textContent="Connection status could not be verified. No file or account access was granted.";
                actions.append(prefButton("Retry status",()=>void checkStatus()));
                return;
            }
            status.textContent=state.connected?"Connected for this login. Choose a file or disconnect.":"Not connected. Google handles authorization; choose and confirm one file privately.";
            actions.append(prefNode("p","Current upload limit: "+driveLimitLabel(state.maxBytes)+" per file."),
                prefNode("p","Your existing workspace storage quota also applies. Google Docs, Sheets and Slides are exported to Office formats."));
            if(state.connected){
                const choose=prefButton("Choose a file",()=>location.assign("/provider-auth/drive/picker"));
                const disconnect=prefButton("Disconnect",async()=>{
                    choose.disabled=true;disconnect.disabled=true;
                    try{
                        const response=await workspaceFetch("/provider-auth/drive/disconnect",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
                        if(!response.ok || (await response.json()).disconnected!==true)throw Error();
                        await checkStatus(true);
                    }catch{
                        if(workspaceSessionBlocked)return;
                        hostedDriveState=null;
                        if(!pluginsViewEl.hidden)renderPluginsDirectory();
                        status.textContent="Disconnect could not be confirmed. Check the current connection before trying again.";
                        if(header)primary.replaceChildren();
                        actions.replaceChildren(prefButton("Retry status",()=>void checkStatus(true)));
                    }
                });
                primary.append(choose);actions.append(disconnect);
            }else{
                const connect=prefButton("Connect with Google",async()=>{
                    connect.disabled=true;
                    try {
                        const response=await workspaceFetch("/provider-auth/drive/start",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
                        if(!response.ok)throw Error();
                        const {url}=await response.json();
                        if(new URL(url).origin!=="https://accounts.google.com")throw Error();
                        if(dlg.open&&!workspaceSessionBlocked)location.assign(url);
                    } catch {status.textContent="Connection could not start. Check the current connection before trying again.";
                        if(header)primary.replaceChildren();
                        actions.replaceChildren(prefButton("Retry status",()=>void checkStatus(true)));}
                });
                if(header){connect.textContent="Connect";connect.setAttribute("aria-label","Connect with Google");}
                primary.append(connect);
            }
        }
        await checkStatus();
        return;
    }
    if (!manualConnectorsAllowed()) {
        dlg.append(prefNode("h3","Connection"),prefNode("p","Not connected. Service unavailable: hosted authorization for this service has not been configured. A separate provider connection and permissions review are required. Local read-only connectors are available in a local installation. Never paste provider tokens here."));
        return;
    }
    const [scope,url,extract] = spec;
    const token = prefNode("input");
    token.type = "password";
    token.autocomplete = "off";
    token.placeholder = "Access token";
    token.setAttribute("aria-label",token.placeholder);
    const status = prefNode("p",sessionConnectors.has(name)?"Connected for this page":"Not connected");
    const results = prefNode("ol");
    const disconnect = prefButton("Disconnect",()=>{
        sessionConnectors.delete(name);
        dlg.close();
        renderPluginsDirectory();
    });
    disconnect.hidden = !sessionConnectors.has(name);
    const connect = prefButton(disconnect.hidden?"Connect and read":"Refresh",async()=>{
        const key = token.value.trim() || sessionConnectors.get(name);
        if (!key) {status.textContent = "Enter a token first.";return}
        connect.disabled = true;
        status.textContent = "Connecting…";
        results.replaceChildren();
        try {
            const response = await fetch(url,{headers:{Authorization:"Bearer "+key},redirect:"error",credentials:"omit",signal:AbortSignal.timeout(15000)});
            if (!response.ok) throw new Error(response.status === 401?"Authorization expired or invalid.":response.status === 403?"Permission denied. Check the token scope.":"Request failed ("+response.status+").");
            const items = extract(await response.json());
            if (!dlg.open) return;
            sessionConnectors.set(name,key);
            token.value = "";
            status.textContent = "Connected · "+items.length+" results";
            for (const item of items) results.append(prefNode("li",item));
            connect.textContent = "Refresh";
            disconnect.hidden = false;
        } catch (e) {
            sessionConnectors.delete(name);
            status.textContent = e.message;
        } finally {connect.disabled = false; renderPluginsDirectory()}
    });
    dlg.append(prefNode("p","Use a provider access token with "+scope+" permission. This tab sends it directly to "+new URL(url).hostname+". Reloading or disconnecting clears it. Revoke permissions at the provider."),token,status,connect,disconnect,results);
}
const skillDefaults = [
    {name:"Proofreader",instructions:"For editing tasks, correct grammar, preserve the author's voice, and briefly list significant changes."},
    {name:"Meeting notes",instructions:"For meeting transcripts, extract decisions and action items with owners and deadlines. Flag missing details."},
    {name:"Code review",instructions:"When reviewing code, prioritize bugs and regressions, cite lines when available, and propose regression tests."},
];
function configureSkill(skill) {
    const installed = window.prefs.skills.includes(skill);
    const dlg = prefDialog(installed?"Configure skill":"Install skill");
    const name = prefNode("input");
    name.placeholder = "Skill name";
    name.value = skill.name;
    name.maxLength = 70;
    const instructions = prefNode("textarea");
    instructions.rows = 6;
    instructions.maxLength = 2000;
    instructions.placeholder = "Instructions";
    instructions.value = skill.instructions;
    const enabled = prefSwitch("",skill.enabled!==false,()=>{});
    const error = prefNode("p");
    async function update(remove = false) {
        const item = {name:name.value.trim(),instructions:instructions.value.trim(),enabled:enabled.checked};
        const skills = window.prefs.skills.filter(s=>s!==skill);
        if (!remove) {
            if (!item.name || !item.instructions || skills.some(s=>s.name===item.name)) {
                error.textContent = "Enter a unique name and instructions.";return;
            }
            skills.push(item);
        }
        await savePreferences({skills});
        dlg.close();
        renderPluginsDirectory();
    }
    dlg.append(name,instructions,prefRow("Enable for chat and calls",enabled),error,prefButton(installed?"Save":"Install",()=>update()));
    if (installed) {
        dlg.append(prefButton("Remove",()=>{if(confirm("Remove this skill?"))void update(true)}));
        if (skill.enabled) {
            const task = prefNode("textarea");
            task.placeholder = "Task or text for this skill";
            dlg.append(task,prefButton("Run in new chat",async()=>{
                if (!task.value.trim()) {task.focus();return}
                dlg.close();
                closeSpaceView();
                await switchThread("__draft__");
                input.value = skill.instructions+"\n\n"+task.value;
                input.dispatchEvent(new Event("input"));
                document.querySelector("#composer").requestSubmit();
            }));
        }
    }
}
const pluginTools = pluginsViewEl.querySelector(".space-toolbar");
const pluginHeading = pluginsViewEl.querySelector(".space-header");
const pluginAdd = document.querySelector("#plugins-view-config");
pluginAdd.textContent = "Add ⌄";
pluginAdd.onclick = ()=>{
    const menu = prefDialog("Add");
    menu.append(prefButton("New skill",()=>{menu.close();configureSkill({name:"",instructions:""})}));
    menu.append(prefButton("Browse recorded directory",()=>{menu.close();browseRecordedDirectory();}));
    menu.append(prefNode("p","Recorded listings cannot install or authorize an external service.","profile-meta"));
    if (manualConnectorsAllowed()) {
        for (const name of Object.keys(connectorSpecs)) menu.append(prefButton(name,()=>{menu.close();openConnector(name)}));
    } else menu.append(prefNode("p","Manual connections are not available on this site."));
};
pluginHeading.querySelector(".space-header-actions").prepend(pluginsSearchEl);
const pluginFilter = prefNode("select");
pluginFilter.setAttribute("aria-label","Filter directory");
pluginFilter.add(new Option("All","all"));
pluginFilter.add(new Option("Available","available"));
pluginFilter.add(new Option("Connected","connected"));
pluginFilter.add(new Option("Installed skills","installed"));

const directoryCount=prefNode("span",null,"directory-record-count");
directoryCount.setAttribute("aria-live","polite");
const referenceCategory=prefNode("select");
referenceCategory.setAttribute("aria-label","Directory category");
referenceCategory.add(new Option("All categories","all"));
referenceCategory.hidden=true;
const workspaceCategoryNames = Object.freeze(Object.fromEntries(workspaceDiscovery.sections.map(c=>[c.slug,c.name])));
function syncDirectoryCategories(selected="all") {
    const categories=activePluginTab==="archive" && workspaceReference?
        workspaceReference.manifest.categories.map(c=>[c.slug,c.name]):
        Object.entries(workspaceCategoryNames);
    referenceCategory.replaceChildren(new Option("All categories","all"),
        ...categories.map(([slug,name])=>new Option(name,slug)));
    if ([...referenceCategory.options].some(option=>option.value===selected)) referenceCategory.value=selected;
}
referenceCategory.onchange=()=>{referencePage=1;renderPluginsDirectory();};
pluginFilter.onchange = ()=>{pluginSection="";referencePage=1;renderPluginsDirectory();};
pluginTools.append(prefButton("Manage",()=>showPreferences("plugins")),pluginFilter,referenceCategory,directoryCount);
const workspaceDirectoryDisclosure=prefNode("p","","directory-disclaimer");
const workspaceDiscoveryShortcut=prefNode("div",null,"directory-discovery-shortcut");
workspaceDiscoveryShortcut.hidden=true;
workspaceDiscoveryShortcut.append(prefButton("Browse "+workspaceDiscovery.total.toLocaleString("en")+" recorded listings",
    ()=>browseRecordedDirectory(),"directory-discovery-link"));
pluginHeading.after(workspaceDirectoryDisclosure,workspaceDiscoveryShortcut);
// Preserve a typed search or category when explicitly switching from the
// small workspace list to the full archive. Never load that archive merely
// because the user opened Plugins or typed in its workspace search field.
function browseRecordedDirectory({query=pluginsSearchEl.value,category=referenceCategory.value}={}) {
    if(workspaceSessionBlocked || pluginsViewEl.hidden)return;
    selectPluginTab("archive",{query,category});
    pluginsViewEl.querySelector('[data-plugin-tab="archive"]')?.focus({preventScroll:true});
    pluginsViewEl.scrollTop=0;
}
function renderWorkspaceDiscovery(q,normalize) {
    if(pluginSection || pluginFilter.value!=="all")return;
    const selected=referenceCategory.value;
    const section=prefNode("li",null,"directory-discovery-section");
    const head=prefNode("h3","Discover recorded plugins","directory-discovery-title");
    const count=workspaceDiscovery.total.toLocaleString("en");
    const notice=prefNode("p",count+" informational listings in the recorded directory. They are separate from ChatTPG workspace tools and do not connect accounts.","directory-discovery-note");
    const browse=prefButton(q?"Search all recorded listings":"Browse all recorded listings",
        ()=>browseRecordedDirectory(),"directory-discovery-browse");
    section.append(head,notice,browse);
    for(const category of workspaceDiscovery.sections) {
        if(selected!=="all" && category.slug!==selected)continue;
        const matches=category.examples.filter(([,name])=>!q||normalize(name).includes(q));
        if(!matches.length)continue;
        const group=prefNode("section",null,"directory-discovery-group");
        group.dataset.discoveryCategory=category.slug;
        const title=prefNode("h4");
        const open=prefButton(category.name,()=>browseRecordedDirectory({category:category.slug}),"directory-group-open");
        // Preserve a meaningful named category heading, count and chevron;
        // counts are records in that category, not connected/installable tools.
        const suffix=prefNode("span",category.count.toLocaleString("en")+" recorded ›","directory-discovery-count");
        suffix.setAttribute("aria-hidden","true");
        open.append(suffix);open.setAttribute("aria-label","Browse recorded category "+category.name);
        title.append(open);group.append(title);
        const cards=prefNode("div",null,"directory-discovery-cards");
        for(const [id,name] of matches) {
            const item={id,name};
            const card=prefButton("",()=>showWorkspaceReferenceDetail(item,category.slug),"directory-discovery-entry");
            card.dataset.discoveryId=id;
            card.setAttribute("aria-label","About recorded plugin "+name);
            // Only the existing exact-ID reviewed mark registry can supply
            // publisher art. Other records receive the neutral category image.
            const art=workspacePluginMark(id,category.slug);
            art.querySelector("img").loading="lazy";
            const label=prefNode("span",workspaceReferenceName(item));
            label.append(prefNode("small","Reference listing"));
            const arrow=prefNode("span","›");arrow.setAttribute("aria-hidden","true");
            card.append(art,label,arrow);cards.append(card);
        }
        group.append(cards);section.append(group);
    }
    pluginsDirGridEl.append(section);
}
function renderPluginsDirectory() {
    if (workspaceSessionBlocked) return;
    const skills = activePluginTab==="skills";
    const referenceOnly = activePluginTab==="archive";
    const normalize=value=>value.normalize("NFKC").toLocaleLowerCase("en").trim().replace(/\s+/g," ");
    const q = normalize(pluginsSearchEl.value);
    pluginsSearchEl.placeholder = skills?"Search skills":referenceOnly?"Search reference listings":"Search plugins";
    pluginsSearchEl.setAttribute("aria-label",pluginsSearchEl.placeholder);
    const installedFilter=pluginFilter.querySelector('option[value="installed"]');
    installedFilter.hidden=!skills; installedFilter.disabled=!skills;
    if (!skills && pluginFilter.value==="installed") pluginFilter.value="all";
    pluginFilter.hidden=referenceOnly;
    directoryCount.hidden=!referenceOnly || !workspaceReference;
    directoryCount.textContent=workspaceReference?workspaceReference.records.size.toLocaleString("en")+" recorded listings":"";
    referenceCategory.hidden=skills || (referenceOnly && !workspaceReference);
    const directoryDisclosure=pluginsViewEl.querySelector(":scope > .directory-disclaimer");
    if(directoryDisclosure) {
        directoryDisclosure.hidden=skills;
        directoryDisclosure.textContent=referenceOnly?
            "Reference archive only. These recorded listings do not connect your accounts or represent ChatTPG integrations.":
            "ChatTPG workspace tools and connectors. Availability depends on your installation and separate provider authorization.";
    }
    workspaceDiscoveryShortcut.hidden=skills || referenceOnly;
    pluginsDirGridEl.replaceChildren();
    if (!skills && !referenceOnly && marksFailed) {
        const note=prefNode("li","Verified plugin marks could not load. Showing category illustrations.","directory-reference-note");
        note.append(prefButton("Retry marks",async()=>{await loadWorkspaceMarks();renderPluginsDirectory();}));
        pluginsDirGridEl.append(note);
    }
    if (!skills && !referenceOnly && pluginCatalogState !== "ready") {
        const notice = prefNode("li", pluginCatalogState === "loading"
            ? "Checking workspace tools…" : "Could not check workspace tools.", "directory-reference-note");
        notice.setAttribute("role", "status");
        if (pluginCatalogState === "error") notice.append(prefButton("Retry", () => void openPluginsView()));
        pluginsDirGridEl.append(notice);
    }
    let matchingGroup = false;
    if (pluginSection) {
        const back = prefButton("‹ All "+(skills?"skills":"plugins"), () => {
            const previous = pluginSection;
            pluginSection = "";
            renderPluginsDirectory();
            [...pluginsDirGridEl.querySelectorAll(".directory-group-open")].find(b=>b.dataset.group===previous)?.focus({preventScroll:true});
            pluginsViewEl.scrollTop=pluginSectionScroll;
        }, "directory-group-back");
        back.setAttribute("aria-label", "Back to all "+(skills?"skills":"plugins"));
        const row = prefNode("li", null, "directory-group-navigation");
        row.append(back);
        pluginsDirGridEl.append(row);
    }
    function group(title,entries) {
        if (pluginSection && pluginSection !== title) return;
        const visible = entries.filter(item=>normalize(item.name+" "+item.description).includes(q) &&
            (skills || referenceCategory.hidden || referenceCategory.value==="all" || item.category===referenceCategory.value) &&
            (pluginFilter.value==="all" || (pluginFilter.value==="installed"?skills && title==="Installed":pluginFilter.value==="connected"?item.connected && (skills || item.manualConnector===true):item.available)));
        if (!visible.length) return;
        const section = prefNode("li");
        matchingGroup = true;
        const heading = prefNode("h3");
        if (pluginSection) heading.textContent = title;
        else {
            const open = prefButton(title, () => {
                pluginSectionScroll=pluginsViewEl.scrollTop;
                pluginSection = title;
                renderPluginsDirectory();
                pluginsViewEl.scrollTop=0;
                pluginsDirGridEl.querySelector(".directory-group-back")?.focus({preventScroll:true});
            }, "directory-group-open");
            open.dataset.group = title;
            open.append(prefNode("span", "›", "directory-chevron"));
            open.lastChild.setAttribute("aria-hidden","true");
            heading.append(open);
        }
        section.append(heading);
        for (const item of visible) {
            const button = prefButton("",item.open,"directory-entry");
            button.dataset.pluginId=item.id || "";
            if(item.referenceId) button.dataset.referenceId=item.referenceId;
            const label = prefNode("span",item.name);
            label.append(prefNode("small",item.description));
            if(item.manualConnector)label.append(prefNode("small","ChatTPG workspace connector","directory-publisher"));
            if(item.status) label.append(prefNode("small",item.status));
            const icon=workspacePluginMark(item.referenceId,item.category || "productivity");
            const trail=prefNode("span",item.connected?"✓":item.available?"+":"›");trail.setAttribute("aria-hidden","true");
            button.append(icon,label,trail);
            button.title = item.status || (item.connected?"Enabled":item.available?"Configure":"View details");
            section.append(button);
        }
        pluginsDirGridEl.append(section);
    }
    if (skills) {
        const build = skill=>({...skill,description:skill.instructions,connected:!!skill.enabled,available:true,open:()=>configureSkill(skill)});
        group("Installed",window.prefs.skills.map(build));
        group("Suggested",skillDefaults.filter(s=>!window.prefs.skills.some(i=>i.name===s.name)).map(build));
    } else if (!referenceOnly) {
        // Default contains only actual ChatTPG connector implementations and
        // backend-declared workspace tools. Reference listings live elsewhere.
        group("Connectors",directoryGroups.Popular.filter(row=>Object.hasOwn(connectorSpecs,row[0])).map(([name,description,id,category,referenceId])=>{
                const hostedDrive=name==="Google Drive" && hostedDriveConfigured();
                const local=manualConnectorsAllowed() && !!connectorSpecs[name];
                const connected=hostedDrive?hostedDriveState?.connected===true:local && sessionConnectors.has(name);
                const available=hostedDrive?!!hostedDriveState:local;
                const status=hostedDrive?(hostedDrivePending?"Checking connection…":!hostedDriveState?"Connection status unavailable":connected?"Connected for this login":"Connect with Google"):
                    !local?"":connected?"Connected for this tab":"Configure locally";
                return {name,description,id,category,referenceId,manualConnector:true,connected,available,status,open:()=>openConnector(name,{fromDirectory:true})};
            }));
        group("Workspace",pluginsCatalogData.map(item=>({
                ...item,name:item.id==="browser"?"TOD browser":item.name,
                description:item.id==="slack"?"Send TOD summaries or alerts through a configured Slack channel.":item.description,
                category:workspaceToolCategories[item.id] || "other",available:!!item.connected, status:item.connected?"Workspace feature":"Not configured", open:()=>{
                    if (item.id==="scheduler") return document.querySelector("#more-tasks-btn").click();
                    if (item.id==="voice_tts") return showPreferences("voice");
                    if (item.id==="browser") return showPreferences("browser");
                    if (item.id==="slack" && item.connected) return slackDialog.showModal();
                    if (window.account) prefDialog(item.name).append(item.connected?item.description:"Server administrator configuration required.");
                    else void openSettingsDialog();
                },
            })));
    }
    if (referenceOnly) {
        const section=prefNode("li",null,"directory-reference-section");
        const top=prefNode("h3","Reference directory archive");
        section.append(top);
        const back=prefButton("Back to workspace tools",()=>{
            selectPluginTab("plugins");
            pluginsViewEl.querySelector('[data-plugin-tab="plugins"]')?.focus({preventScroll:true});
        },"directory-reference-toggle");
        section.append(back);
        if (!workspaceReference) {
            const status=prefNode("p",referenceFailed?"Recorded listings are temporarily unavailable. Workspace tools are separate.":"Loading recorded listings…","directory-reference-note");
            status.setAttribute("role","status");section.append(status);
            if(referenceFailed) section.append(prefButton("Retry archive",()=>void refreshWorkspaceReference(),"directory-reference-toggle"));
        } else {
            const {manifest,records,marks,categories}=workspaceReference;
            let ordered;
            const cat=manifest.categories.find(c=>c.slug===referenceCategory.value);
            if(cat)ordered=cat.order.map(id=>records.get(id)).filter(Boolean);
            else if(q)ordered=manifest.records;
            else {
                // Exact reviewed artwork comes first; all 6,900 recorded IDs
                // remain accessible, including separate connector listings.
                const reviewed=new Set(marks.keys());
                ordered=[...reviewed].map(id=>records.get(id)).filter(Boolean)
                    .concat(manifest.records.filter(item=>!reviewed.has(item.id)));
            }
            if(q) {
                const exact=[],partial=[],terms=q.split(" ");
                const snapshot=(referenceCategory.value==="all") && Object.hasOwn(manifest.exactQueries,q)?manifest.exactQueries[q]:null;
                if(snapshot) ordered=snapshot.map(id=>records.get(id)).filter(Boolean);
                else {
                    for(const item of ordered) {
                        const name=normalize(item.name);
                        if(name===q) exact.push(item);
                        else if(terms.every(term=>name.includes(term))) partial.push(item);
                    }
                    ordered=exact.concat(partial);
                }
            }
            const size=24,last=Math.max(1,Math.ceil(ordered.length/size));
            referencePage=Math.max(1,Math.min(last,referencePage));
            const offset=(referencePage-1)*size, visible=ordered.slice(offset,offset+size);
            const count=prefNode("p",ordered.length?"Showing "+(offset+1)+"–"+(offset+visible.length)+" of "+ordered.length+" recorded listings.":"No matching recorded listings.","directory-reference-note");
            count.setAttribute("role","status");section.append(count);
            const notices=new Set();
            for(const item of visible) {
                const wrapper=prefNode("div",null,"directory-reference-row");
                wrapper.dataset.referenceId=item.id;
                const asset=marks.get(item.id);
                const label=prefNode("span",workspaceReferenceName(item));
                label.append(prefNode("small",workspaceReferenceConnector(item)?.canOpen?
                    "Reference listing · Separate connector":"Service unavailable · Reference listing"));
                const button=prefButton("",()=>showWorkspaceReferenceDetail(item),"directory-reference-button");
                button.setAttribute("aria-label","About reference plugin "+item.name);
                const icon=workspacePluginMark(item.id,categories.get(item.id),true);
                if(workspacePublisherSite(item.id)) {
                    wrapper.classList.add("publisher-linked");
                    wrapper.append(workspaceReferencePublisherLink(item,icon));
                } else button.append(icon);
                button.append(label,prefNode("span","›"));wrapper.append(button);section.append(wrapper);
                const notice=workspaceReferenceNotice(asset); if(notice) notices.add(notice);
            }
            if(last>1) {
                const pager=prefNode("div",null,"directory-reference-pager");
                const move=delta=>{
                    referencePage+=delta;renderPluginsDirectory();
                    const controls=[...pluginsDirGridEl.querySelectorAll(".directory-reference-pager button")];
                    (controls[delta<0?0:1]?.disabled?controls.find(button=>!button.disabled):controls[delta<0?0:1])?.focus({preventScroll:true});
                };
                const prev=prefButton("Previous page",()=>move(-1));
                const next=prefButton("Next page",()=>move(1));
                prev.disabled=referencePage===1; next.disabled=referencePage===last;
                pager.append(prev,prefNode("span","Page "+referencePage+" of "+last),next); section.append(pager);
            }
            for(const notice of notices) section.append(prefNode("p",notice,"directory-reference-note profile-meta"));
        }
        pluginsDirGridEl.append(section);
    }
    if ((pluginSection && !matchingGroup) || !pluginsDirGridEl.childElementCount) pluginsDirGridEl.append(prefNode("li","No matching results."));
    if(!skills&&!referenceOnly)renderWorkspaceDiscovery(q,normalize);
}

// Summary lists only real, account-visible recent files. Space remains the
// place to search, upload, create and manage the full library.
const filesTab=document.querySelector("#profile-tab-files");
const profileFilesContent=prefNode("div");
profileFilesContent.id="profile-files-content";
const profileFilesHeading=prefButton("Files",event=>{
    event.stopPropagation();
    const expanded=profileFilesHeading.getAttribute("aria-expanded")==="true";
    profileFilesHeading.setAttribute("aria-expanded",String(!expanded));
    profileFilesContent.hidden=expanded;
},"profile-files-heading");
profileFilesHeading.append(profileIcon("chevron-right"));
profileFilesHeading.setAttribute("aria-controls",profileFilesContent.id);
profileFilesHeading.setAttribute("aria-expanded","true");
const profileFilesMore=prefButton("Show more",event=>{
    event.stopPropagation();
    const next=profileFilesVisible;
    profileFilesVisible+=5;
    renderProfileFileRows();
    if(profileFilesMore.hidden)
        profileFilesListEl.children[next]?.querySelector("button")?.focus({preventScroll:true});
},"profile-files-more");
const profileFilesRetry=prefButton("Retry",event=>{event.stopPropagation();void refreshProfileFiles();},"profile-files-more");
profileFilesContent.append(profileFilesEmptyEl,profileFilesListEl,profileFilesMore,profileFilesRetry);
filesTab.append(profileFilesHeading,profileFilesContent);
profileFilesMore.hidden=profileFilesRetry.hidden=true;
let profileFilesRequest=0, profileFileRows=[], profileFilesVisible=5, profileFileOwner=null;
function profileFileCurrent(token) {
    return !!token && token.serial===profileFilesRequest && !workspaceSessionBlocked &&
        token.generation===assistantGeneration && token.owner===window.account?.storageKey &&
        token.context===window.account?.sessionContext;
}
function clearProfileFilesCache(){
    profileFilesRequest++;
    profileFileRows=[];profileFileOwner=null;profileFilesVisible=5;
    profileFilesListEl.replaceChildren();
    profileFilesEmptyEl.hidden=false;profileFilesEmptyEl.textContent="Open Files to load saved files.";
    profileFilesMore.hidden=profileFilesRetry.hidden=true;
}
function renderProfileFileRows(){
    profileFilesListEl.replaceChildren();
    if(!profileFileCurrent(profileFileOwner)){profileFilesMore.hidden=true;return;}
    for(const file of profileFileRows.slice(0,profileFilesVisible)){
        const li=prefNode("li");
        const row=prefButton(file.name,event=>{
            event.stopPropagation();
            if(profileFileCurrent(profileFileOwner) && row.isConnected) window.previewSpaceFile(file);
        },"profile-file-row");
        const icon=profileIcon(file.mime?.startsWith("image/")?"images":
            file.mime?.startsWith("audio/")?"audio":"space");
        const title=prefNode("span",file.name,"profile-file-title");
        row.replaceChildren(icon,title);
        row.setAttribute("aria-label",file.name);
        row.title=file.name;
        li.append(row);
        profileFilesListEl.append(li);
    }
    profileFilesMore.hidden=profileFileRows.length<=profileFilesVisible;
}
async function refreshProfileFiles(){
    clearProfileFilesCache();
    const token={serial:profileFilesRequest,owner:window.account?.storageKey,
        context:window.account?.sessionContext,generation:assistantGeneration};
    profileFilesEmptyEl.textContent="Loading files…";
    try{
        const {files}=await request("/api/space/files");
        if(!profileFileCurrent(token))return;
        if(!Array.isArray(files))throw Error("Could not load files.");
        profileFileOwner=token;
        profileFileRows=files; // existing backend preserves recent order, privacy and file identity
        profileFilesEmptyEl.hidden=files.length>0;
        profileFilesEmptyEl.textContent="No files yet";
        renderProfileFileRows();
    }catch(error){
        if(!profileFileCurrent(token))return;
        profileFilesEmptyEl.textContent=error.message||"Could not load files.";
        profileFilesRetry.hidden=false;
    }
}
window.addEventListener("spacechange",()=>{if(!filesTab.hidden)void refreshProfileFiles()});
window.addEventListener("threadchange",()=>{if(workspaceSessionBlocked)clearProfileFilesCache()});
const customization = document.querySelector("#profile-tab-customize");
function profileGroup(title, ...items) {
    const group = prefNode("section", null, "profile-option-group");
    group.append(prefNode("h3", title), ...items);
    return group;
}
function profileIcon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "ui-icon");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#icon-" + name);
    svg.append(use);
    return svg;
}
function profileOption(button, icon, label, detail) {
    button.classList.add("profile-option-row");
    const title = prefNode("span", label, "profile-option-label");
    const hint = prefNode("small", detail, "profile-option-value");
    button.replaceChildren(profileIcon(icon), title, hint);
    button.setAttribute("aria-label", label);
    return button;
}
function openProfileDevices() {
    const dlg = prefDialog("Devices");
    dlg.classList.add("profile-device-dialog");
    dlg.append(prefNode("p", "This web browser", "profile-device-heading"),
        prefNode("p", "Browser permissions apply to this ChatTPG session. No linked native device is registered.", "profile-meta"));
    const list = prefNode("dl", null, "profile-device-status");
    function row(label, value) {
        const name = prefNode("dt", label), status = prefNode("dd", value);
        list.append(name,status);
        return status;
    }
    const micPermission = row("Microphone", navigator.mediaDevices?.getUserMedia ? "Checking permission…" : "Unavailable");
    const cameraPermission = row("Camera", navigator.mediaDevices?.getUserMedia ? "Checking permission…" : "Unavailable");
    row("Screen sharing", navigator.mediaDevices?.getDisplayMedia ? "Browser picker available" : "Unavailable");
    row("Secure browser context", window.isSecureContext ? "Yes" : "No");
    async function permission(name, status) {
        if (!navigator.mediaDevices?.getUserMedia) return;
        if (!navigator.permissions?.query) {status.textContent="Check browser settings";return;}
        try {
            const result = await navigator.permissions.query({name});
            status.textContent = ({granted:"Allowed",denied:"Blocked",prompt:"Ask before use"})[result.state] || "Check browser settings";
        } catch {status.textContent="Check browser settings";}
    }
    void permission("microphone",micPermission);
    void permission("camera",cameraPermission);
    dlg.append(list,prefButton("Voice and microphone settings",()=>{
        dlg.close();
        document.querySelector("#mobile-profile[open]")?.close();
        showPreferences("voice");
    }));
}
const identityOptions = profileGroup("Personalize",
    profileOption(document.querySelector("#prof-edit-avatar"),"sidebar-tod","Character","Avatar and name"),
    profileOption(document.querySelector("#prof-edit-instructions"),"profile-instructions","Instructions","Custom instructions"),
    profileOption(prefButton("Devices",openProfileDevices),"profile-device","Devices","This web browser"));
// Connections are a read-only capability overview. Existing connector
// configuration remains in Plugins; this panel never requests credentials,
// starts provider authentication, reads provider data or invents an identity.
const profileLocalConnector = () => manualConnectorsAllowed();
let profileOverviewSerial=0;
function profileOverviewRow(icon,label,detail,action) {
    const row = profileOption(prefButton(label,action),icon,label,detail);
    const hint = row.querySelector(".profile-option-value");
    hint.id = "profile-connection-status-"+(++profileOverviewSerial);
    row.setAttribute("aria-describedby",hint.id);
    // Keep the neutral, clickable overview uncluttered. The accessible hint
    // and the detail dialog still explicitly disclose unavailable capabilities.
    if(detail==="Unavailable") {
        hint.classList.add("sr-only");
        row.classList.add("profile-unavailable-row");
    }
    // Opening a detail or disclosure must not dismiss the enclosing mobile
    // Summary. Real view navigation explicitly closes it itself.
    row.addEventListener("click",event=>event.stopPropagation());
    return row;
}
function openProfilePlugins() {
    document.querySelector("#mobile-profile[open]")?.close();
    void openPluginsView();
}
function openProfileConnectionOverview(label,ids) {
    const dlg = prefDialog(label);
    const local = profileLocalConnector();
    dlg.append(prefNode("p",local
        ? "Limited, read-only connectors are available in this local installation. No provider request or authorization has been started."
        : "Unavailable here. ChatTPG has no authorized hosted connector for this capability. No account is connected or accessed."));
    for (const id of ids) {
        const detail=connectorDetails[id];
        dlg.append(prefNode("h3",detail.name),prefNode("p",detail.detail),prefNode("p",detail.privacy));
        if(local) dlg.append(prefNode("p",sessionConnectors.has(detail.name)
            ? "Previously verified in this tab; current provider access is not checked here."
            : "Not connected in this tab."));
    }
    if (local) dlg.append(prefButton("View connectors in Plugins",()=>{
        dlg.close();openProfilePlugins();
    }));
}
function profileUnavailable(icon,label,detail,settingsCategory=null,settingsLabel="Open ChatTPG settings") {
    return profileOverviewRow(icon,label,"Unavailable",()=>{
        const dlg=prefDialog(label);
        dlg.append(prefNode("p",detail));
        if(settingsCategory)dlg.append(prefButton(settingsLabel,()=>{
            dlg.close();document.querySelector("#mobile-profile[open]")?.close();
            showPreferences(settingsCategory);
        }));
    });
}
const extraConnections = prefNode("div",null,"profile-connection-extras");
extraConnections.id="profile-connection-extras";
extraConnections.hidden=true;
extraConnections.append(
    profileUnavailable("profile-contacts","Contacts","Address-book integration is unavailable. ChatTPG does not read or synchronize contacts here."),
    profileUnavailable("sidebar-map","Location","A connected location service is unavailable. No location permission is requested or location collected here."),
    profileUnavailable("profile-health","Health","Health-record integration is unavailable. This workspace does not connect or collect health records here."),
    profileUnavailable("profile-finance","Finance","Financial-account integration is unavailable. This workspace does not connect, collect, or transact financial account data here."),
    profileOverviewRow("sidebar-plugins-tiles","Browse Plugins","View directory",openProfilePlugins));
const moreConnections = prefButton("Show 5 more",event=>{
    event.stopPropagation();
    extraConnections.hidden = !extraConnections.hidden;
    moreConnections.setAttribute("aria-expanded",String(!extraConnections.hidden));
    moreConnections.textContent = extraConnections.hidden ? "Show 5 more" : "Show less";
},"profile-connection-disclosure");
moreConnections.setAttribute("aria-expanded","false");
moreConnections.setAttribute("aria-controls",extraConnections.id);
const localConnectionStatus = profileLocalConnector() ? "Local only" : "Unavailable";
const connectionOptions = profileGroup("Connections",
    profileOverviewRow("envelope","Email",localConnectionStatus,()=>openProfileConnectionOverview("Email",["gmail","outlook"])),
    profileOverviewRow("sidebar-scheduled","Calendar",localConnectionStatus,()=>openProfileConnectionOverview("Calendar",["google-calendar"])),
    profileUnavailable("profile-wallet","Wallet","A payment wallet is unavailable. ChatTPG does not collect card numbers or payment credentials here."),
    profileUnavailable("lock","Passwords","A shared password vault is unavailable. This is separate from your ChatTPG sign-in password. Never enter provider passwords here.","security","Open sign-in settings"),
    extraConnections,moreConnections);
identityOptions.append(profileOverviewRow("settings-person","Personal info","ChatTPG profile",()=>{
    document.querySelector("#mobile-profile[open]")?.close();
    showPreferences("profile");
}));
const contactOptions=profileGroup("TOD contact info",
    profileUnavailable("phone","Text messaging","TOD does not have a registered phone number or text-messaging service in ChatTPG."),
    profileUnavailable("envelope","Email","TOD does not have a registered mailbox or email address in ChatTPG."));
// Browser and safety actions still belong to the main More menu.
const browserEntry=document.querySelector("#browser-entry");
customization.replaceChildren(browserEntry,connectionOptions,identityOptions,contactOptions);

// The docked profile has its own non-interactive identity while the active
// call avatar and controls remain in the draggable call card.
const dockIdentity = prefNode("div",null,"summary-dock-identity");
const dockAvatar = profileIcon("cloud");
dockAvatar.setAttribute("class","cloud-avatar");
dockAvatar.querySelector("use").setAttribute("data-assistant-avatar","");
const dockName = prefNode("h2","TOD");
dockName.setAttribute("data-assistant-name","");
const dockStatus = prefNode("p","No recent activity","profile-meta");
dockStatus.setAttribute("data-profile-status","");
dockIdentity.append(dockAvatar,dockName,dockStatus);
document.querySelector(".call-docked-profile-body")?.prepend(dockIdentity);
// Summary has one close affordance, not a second copy of the main More menu.
const profileTools = prefNode("div",null,"profile-tools");
profileTools.append(prefButton("×",()=>toggleProfile()));
profileTools.firstChild.setAttribute("aria-label","Close summary");
document.querySelector(".call-panel-content").prepend(profileTools);
// Default Activity is a compact task list. Generic settings/reply events
// remain available as a separate log, not misleading task completion rows.
async function openProfileActivityLog() {
    const dlg=prefDialog("Recent activity log");
    dlg.classList.add("profile-task-detail");
    const status=prefNode("p","Loading activity log…");
    status.setAttribute("role","status");
    dlg.append(status);
    const owner=window.account?.storageKey, context=window.account?.sessionContext, generation=assistantGeneration;
    const current=()=>dlg.open && !workspaceSessionBlocked && generation===assistantGeneration &&
        owner===window.account?.storageKey && context===window.account?.sessionContext;
    try {
        const data=await request("/api/profile");
        if(!current())return;
        if(!Array.isArray(data.activity))throw new Error("Could not load activity log.");
        if(!data.activity.length) {status.textContent="No recent activity.";return;}
        status.remove();
        const log=prefNode("ul");
        for(const {label,at} of data.activity) {
            const item=prefNode("li",label);
            const stamp=prefNode("time",displayTime(at));
            stamp.dateTime=at;
            item.append(" · ",stamp);
            if(label.startsWith("Reminder")) item.append(prefButton("Manage reminders",()=>{
                dlg.close();document.querySelector("#more-tasks-btn").click();
            }));
            log.append(item);
        }
        dlg.append(log);
    }catch{if(current())status.textContent="Could not load activity log.";}
}
const activityRegion=document.querySelector("#profile-tab-activity");
const profileTasks=prefNode("section");
profileTasks.setAttribute("aria-label","Task activity");
profileTasks.tabIndex=-1;
activityRegion.append(profileTasks);
let profileLookupData=[];
function activityRow(button, name, status, subtitle, group, id) {
    button.classList.add("profile-task-card");
    button.replaceChildren();
    const marker=prefNode("span",null,"profile-task-marker");
    marker.dataset.group=group;
    marker.setAttribute("aria-hidden","true");
    if(group==="Completed")marker.append(profileIcon("check"));
    else if(group==="Paused")marker.append(profileIcon("pause-assistant"));
    else if(group==="Not completed")marker.textContent="!";
    const text=prefNode("span",null,"profile-task-copy");
    const title=prefNode("span",name,"profile-task-title");
    const summary=prefNode("small",subtitle,"profile-task-timing");
    summary.id="profile-task-subtitle-"+id;
    text.append(title,summary);
    button.append(marker,text);
    button.setAttribute("aria-label",name);
    button.setAttribute("aria-describedby",summary.id);
    button.dataset.status=status.toLowerCase();
    button.dataset.activityRow=id;
    button.title=name+" · "+subtitle;
    return button;
}
function keepActivityDialogFocus(dlg, row) {
    const owner=window.account?.storageKey, context=window.account?.sessionContext, generation=assistantGeneration;
    const key=row.dataset.activityRow, previous=dlg.onclose;
    dlg.onclose=event=>{
        previous?.call(dlg,event);
        if(!workspaceSessionBlocked && generation===assistantGeneration &&
            owner===window.account?.storageKey && context===window.account?.sessionContext &&
            ![...document.querySelectorAll("dialog[open]")].some(other=>!other.contains(profileTasks)) &&
            profileTasks.getClientRects().length) {
            const target=[...profileTasks.querySelectorAll("[data-activity-row]")]
                .find(node=>node.dataset.activityRow===key);
            if(!target && profileTasksState==="loading")profileActivityFocus=key;
            (target||profileTasks).focus({preventScroll:true});
        }
    };
}
function profileLookupButton(lookup, group) {
    const name="Public source lookup #"+lookup.id;
    const count=lookup.sourceCount===1?"1 source":lookup.sourceCount+" sources";
    const outcome=lookup.status+(lookup.status==="Sources found" ? " · "+count : "");
    const row=prefButton(name, async event=>{
        event.stopPropagation();
        const dlg=prefDialog(name);
        dlg.classList.add("profile-task-detail");
        keepActivityDialogFocus(dlg,row);
        dlg.append(prefNode("p",outcome+" · "+displayTime(lookup.updatedAt)));
        const content=prefNode("div");
        content.setAttribute("role","status");
        dlg.append(content);
        const owner=window.account?.storageKey, context=window.account?.sessionContext, generation=assistantGeneration;
        const current=()=>dlg.open && !workspaceSessionBlocked && generation===assistantGeneration &&
            owner===window.account?.storageKey && context===window.account?.sessionContext;
        try {
            const result=await request("/api/tod-lookup-result?id="+encodeURIComponent(lookup.id));
            if(!current()) return;
            content.append(prefNode("p",result.answer || "No saved answer for this lookup."));
            const sources=answerSources(result.sources);
            if(sources.length) content.append(answerSourcesList(sources));
            content.append(prefNode("p","This lookup did not create a file."));
        } catch {
            if(current()) content.textContent="Could not load this lookup.";
        }
    });
    row.dataset.lookupId=String(lookup.id);
    return activityRow(row,name,lookup.status,outcome+" · "+displayTime(lookup.updatedAt),group,"lookup-"+lookup.id);
}
let profileActivityFocus=null;
let profileTasksRequest = 0;
let profileTaskData=[];
let profileTasksState = "idle";
let profileTasksError = "";
function clearProfileTaskCache() {
    // In-flight old-generation GETs may still resolve after a reset.
    // Invalidate their serials before replacing any cached private task text.
    profileTasksRequest++;
    profileActivityFocus=null;
    profileTaskData=[];
    profileLookupData=[];
    profileTasksState="idle";
    profileTasksError="";
    window.clearScheduledTaskCache?.();
    renderProfileTasks();
    document.querySelectorAll("dialog.profile-task-detail[open]").forEach(dialog=>dialog.close());
}
function activityTimestamp(task) {
    return Date.parse(task.lastRunAt||task.createdAt)||0;
}
function renderProfileTasks() {
    const recency=window.prefs.activityOrder==="recency";
    const focused=document.activeElement?.closest("[data-activity-row]");
    if(profileTasks.contains(focused)) {
        profileActivityFocus=focused.dataset.activityRow;
        profileTasks.focus({preventScroll:true});
    }
    profileTasks.replaceChildren();
    profileTasks.setAttribute("aria-busy",String(profileTasksState==="loading"));
    if(profileTasksState!=="ready"){
        const label=prefNode("p",{
            idle:"Open Activity to load tasks.",
            loading:"Loading task activity…",
            error:profileTasksError || "Task activity could not be loaded.",
        }[profileTasksState],"profile-meta");
        label.setAttribute("role","status");
        profileTasks.append(label);
        if(profileTasksState==="error"){
            profileTasks.append(prefButton("Retry",event=>{
                event.stopPropagation();
                void loadProfileTasks();
            },"profile-task-retry"));
        }
        return;
    }
    const rows=[
        ...profileTaskData.map(task=>{
            const status=taskStatus(task);
            const group=status==="Active"?"In progress":status==="Failed"?"Not completed":status;
            return {group,id:"task-"+task.id,stamp:activityTimestamp(task),
                deadline:task.enabled?Date.parse(task.nextRunAt):Infinity,
                button:()=>profileTaskButton(task,group)};
        }),
        ...profileLookupData.map(lookup=>{
            const group=lookup.status==="Searching"?"In progress":
                ["Sources found","No sources returned"].includes(lookup.status)?"Completed":"Not completed";
            return {group,id:"lookup-"+lookup.id,stamp:Date.parse(lookup.updatedAt)||0,
                deadline:0,button:()=>profileLookupButton(lookup,group)};
        })
    ];
    if(!rows.length){profileTasks.append(prefNode("p","No task activity yet.","profile-meta"));profileActivityFocus=null;return;}
    // Active scheduled tasks are open work, never represented as a running
    // lookup. Paused/failed work gets a distinct group only when it exists.
    for(const group of ["In progress","Paused","Completed","Not completed"]){
        const entries=rows.filter(row=>row.group===group)
            .sort((a,b)=>(!recency&&group==="In progress"?a.deadline-b.deadline:0) ||
                b.stamp-a.stamp || a.id.localeCompare(b.id));
        if(!entries.length)continue;
        const list=prefNode("section",null,"profile-task-group");
        const heading=prefNode("h3",group);
        heading.id="profile-task-group-"+group.toLowerCase().replaceAll(" ","-");
        list.setAttribute("aria-labelledby",heading.id);
        list.append(heading,...entries.map(entry=>entry.button()));
        profileTasks.append(list);
    }
    if(profileActivityFocus && document.activeElement===profileTasks) {
        const target=[...profileTasks.querySelectorAll("[data-activity-row]")]
            .find(row=>row.dataset.activityRow===profileActivityFocus);
        target?.focus({preventScroll:true});
    }
    profileActivityFocus=null;
}
function profileTaskButton(task, group) {
    const action = prefButton(task.title, (event) => {
        // Open a detail above Activity. The mobile profile normally dismisses on tool navigation.
        event.stopPropagation();
        const detail = prefDialog(task.title);
        detail.classList.add("profile-task-detail");
        keepActivityDialogFocus(detail,action);
        detail.append(prefNode("p", task.prompt), prefNode("p", task.enabled ?
            "Next run · " + displayTime(task.nextRunAt) : "Not scheduled"));
        if (task.enabled) detail.append(prefButton("Add to calendar", () => window.downloadCalendar(task)));
        detail.append(prefNode("h3", "Recent runs"));
        if (task.runs?.length) {
            const list = prefNode("ol");
            list.setAttribute("aria-label", "Recent runs, newest first");
            for (const run of task.runs) {
                const item = prefNode("li");
                const time = prefNode("time", displayTime(run.time));
                time.dateTime = run.time;
                item.append(prefNode("strong", run.status), " · ", time, prefNode("p", run.detail));
                list.append(item);
            }
            detail.append(list);
        } else {
            detail.append(prefNode("p", "No runs recorded yet."));
        }
        const feedback = prefNode("p");
        feedback.setAttribute("role", "status");
        const edit = prefButton("Edit task", () => {
            detail.close();
            window.editDotTask(task);
        });
        const toggle = prefButton(task.enabled ? "Pause" : "Resume", async () => {
            toggle.disabled = edit.disabled = true;
            try {
                await prefPost("/api/tasks", {action:"toggle", id:task.id, enabled:!task.enabled});
                if (detail.open) detail.close();
                void loadProfileTasks();
            } catch (error) {
                feedback.textContent = error.message;
                toggle.disabled = edit.disabled = false;
            }
        });
        detail.append(edit, toggle, feedback);
    });
    const status=taskStatus(task)==="Active"?"Scheduled":taskStatus(task);
    const timing=task.enabled?"Next run · "+displayTime(task.nextRunAt):
        task.lastRunAt?"Last run · "+displayTime(task.lastRunAt):"Not run yet";
    action.dataset.taskId=String(task.id);
    return activityRow(action,task.title,status,status+" · "+timing,group,"task-"+task.id);
}
async function loadProfileTasks() {
    const serial=++profileTasksRequest;
    const generation=assistantGeneration;
    const owner=window.account?.storageKey;
    const context=window.account?.sessionContext;
    const current=()=>serial===profileTasksRequest && generation===assistantGeneration &&
        !workspaceSessionBlocked && owner===window.account?.storageKey && context===window.account?.sessionContext;
    // Do not describe unconfirmed data as empty or leave stale task titles
    // available to a preference redraw while a newer request is pending.
    profileTaskData=[];
    profileLookupData=[];
    profileTasksState="loading";
    profileTasksError="";
    renderProfileTasks();
    try {
        const {tasks,todLookups}=await request("/api/tasks");
        if(!current())return;
        if(!Array.isArray(tasks)) throw new Error("Task activity could not be loaded.");
        profileTaskData=tasks;
        profileLookupData=Array.isArray(todLookups)?todLookups:[];
        profileTasksState="ready";
    } catch(err) {
        if(!current())return;
        profileTasksState="error";
        profileTasksError=err.message || "Task activity could not be loaded.";
    }
    if(current())renderProfileTasks();
}
window.addEventListener("prefchange",renderProfileTasks);
for (const el of document.querySelectorAll("#profile-open,#profile-identity,[data-profile-tab=activity]")) {
    el.addEventListener("click",()=> {
        // call.js and the tab handler have already updated visibility.
        if (profileTasks.getClientRects().length) void loadProfileTasks();
    });
}

window.addEventListener("todlookupchange",()=>{
    if (!workspaceSessionBlocked && profileTasks.getClientRects().length) void loadProfileTasks();
});
