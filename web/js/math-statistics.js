// Fixed ordinary literal-list statistics recipient; no browser evaluator.
(()=>{
"use strict";
const en=/^calculate[ \t\r\n\f\v]+(?:the[ \t\r\n\f\v]+)?descriptive[ \t\r\n\f\v]+statistics[ \t\r\n\f\v]+for(?:[ \t\r\n\f\v]+|$)/i;
const ta="விளக்கப் புள்ளியியலைக் கணக்கிடு:";
const reference=/^(?:(?:the|this|these|my)[ \t\r\n\f\v]+)?(?:(?:attached|selected)[ \t\r\n\f\v]+)?(?:data(?:set)?|numbers|values|list|file|table|csv|tsv|xlsx)(?=$|[ :,.!?])/i;
function wrapper(text){
    if(text.startsWith(ta))return true;
    const m=en.exec(text);if(!m)return false;
    const rest=text.slice(m[0].length).trim();
    if(!rest||rest.startsWith("["))return true;
    const ref=reference.exec(rest);if(!ref)return false;
    const after=rest.slice(ref[0].length).replace(/^[ :]+/,"");
    if(/^(?:using|in|with)[ \t\r\n\f\v]+(?:python|numpy|pandas|excel|r|matlab|code)\b/i.test(after))return false;
    return !after||after.startsWith("[")||[".","?","!"].includes(after)||/^(?:from|in)[ \t\r\n\f\v]+(?:this|the|my)[ \t\r\n\f\v]+(?:file|document|sheet|attachment|csv|tsv|xlsx)\b/i.test(after);
}
window.localStatsIntent=message=>{
    if(typeof message!=="string")return false;
    const prefix=[...message.trimStart()].slice(0,181).join("").trim().replace(/\s+/gu," ");
    return [""," "].some(repl=>wrapper(prefix.replace(/\p{C}/gu,repl).trim()));
};
window.localStatsBounded=message=>typeof message==="string"&&[...message].length>=1&&[...message].length<=180&&!/\p{C}/u.test(message)&&wrapper(message.trim());
})();
