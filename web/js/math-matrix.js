// Fixed ordinary typed matrix recipient. Only the backend computes.
(()=>{
"use strict";
const en=/^find[ \t\r\n\f\v]+(?:the[ \t\r\n\f\v]+)?(determinant|inverse)[ \t\r\n\f\v]+of(?:[ \t\r\n\f\v]+|$)/i;
const reference=/^(?:(?:the|this|that)[ \t\r\n\f\v]+)?(?:(?:attached|selected)[ \t\r\n\f\v]+)?matrix(?=$|[ :\[,.!?])/i;
const attached=/^(?:(?:the|this)[ \t\r\n\f\v]+)?(?:attached|selected)[ \t\r\n\f\v]+(?:matrix|matrices)(?=$|[ :,.!?])/i;
const tamil=["அணிக்கோவையைக் கணக்கிடு:","தலைகீழ் அணியைக் கணக்கிடு:"];
function wrapper(text){
    if(tamil.some(prefix=>text.startsWith(prefix)))return true;
    const m=en.exec(text);if(!m)return false;
    const rest=text.slice(m[0].length).trim();
    if(!rest||rest.startsWith("[")||attached.test(rest))return true;
    const ref=reference.exec(rest);if(!ref)return false;
    const after=rest.slice(ref[0].length).replace(/^[ :]+/,"");
    if(!after||after.startsWith("[")||["?","!","."].includes(after))return true;
    if(/^(?:using|in|with)[ \t\r\n\f\v]+(?:python|numpy|sympy|matlab|excel|code)\b/i.test(after))return false;
    return /^(?:from|in)[ \t\r\n\f\v]+(?:this|the|my)[ \t\r\n\f\v]+(?:file|document|sheet|attachment)\b/i.test(after);
}
window.localMatrixIntent=message=>{
    if(typeof message!=="string")return false;
    const prefix=[...message.trimStart()].slice(0,181).join("").trim().replace(/\s+/gu," ");
    return [""," "].some(repl=>wrapper(prefix.replace(/\p{C}/gu,repl).trim()));
};
window.localMatrixBounded=message=>typeof message==="string"&&[...message].length>=1&&[...message].length<=180&&!/\p{C}/u.test(message)&&wrapper(message.trim());
})();
