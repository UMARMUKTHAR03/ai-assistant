// Composer preflight only. The authenticated server independently validates
// the exact bounded query and uses pinned IANA data; no browser/provider lookup.
(() => {
    "use strict";
    const rules=[
        /^(?:what(?:'s| is) (?:the (?:current )?(?:local )?(?:time|date)|current (?:local )?(?:time|date)|today's date)|what time is it|time|current time|local time|current date|local date|date today)(?: now| right now| today)?(?: (?:in|at) (.+))?$/u,
        /^(?:இப்ப|இப்போ|இப்போது|இப்பொழுது|தற்போது|இன்று)\s+(.+?)\s+(?:என்ன நேரம்|நேரம் என்ன|என்ன தேதி|தேதி என்ன|எத்தனை மணி|என்ன டைம்|டைம் என்ன)$/u,
        /^(.+?)\s+(?:(?:இப்ப|இப்போ|இப்போது|இப்பொழுது|தற்போது|இன்று)\s+)?(?:என்ன நேரம்|நேரம் என்ன|என்ன தேதி|தேதி என்ன|எத்தனை மணி|என்ன டைம்|டைம் என்ன)$/u,
        /^(.+) (?:time now|current time|local time|date today|current date|local date)$/u
    ];
    window.currentClockIntent=message=>{
        if(typeof message!=="string"||message.length>180||/\p{C}/u.test(message))return false;
        const text=message.normalize("NFC").replaceAll("’","'").toLowerCase().trim().replace(/\s+/gu," ").replace(/[ .?!]+$/u,"");
        if(!text)return false;
        let value=null;
        for(const rule of rules){const match=rule.exec(text);if(match){value=match[1]||"";break;}}
        if(value===null&&/^(?:(?:இப்ப|இப்போ|இப்போது|இப்பொழுது|தற்போது|இன்று)\s+)?(?:என்ன நேரம்|நேரம் என்ன|என்ன தேதி|தேதி என்ன|எத்தனை மணி|என்ன டைம்|டைம் என்ன)$/u.test(text))value="";
        if(value===null)return false;if(!value)return !["what is time","what's time","what is date","what's date","time"].includes(text);
        value=value.replace(/ (?:right now|now|today)$/u,"").trim();
        const parts=value.split(/ (?:and|மற்றும்) /u);
        return parts.length<=2&&parts.every(p=>p.length>=1&&p.length<=70&&!p.includes("..")&&!p.startsWith("/")&&!p.includes(" /")&&/\p{L}/u.test(p)&&/^[\p{L}\p{M} ,_/.-]+$/u.test(p))&&
            !/\b(?:explain|meaning|definition|not|never|without|yesterday|tomorrow|next|last|history|weather|score|search|translate|code|file|document|poem|example|hypothetical|upload|attached|send|create|calculate|python|javascript|java|sql|physics|programming|language|grammar|story|movie|song)\b|வேண்டாம்|நேற்று|நாளை|வானிலை|தேடு/u.test(value);
    };
})();
