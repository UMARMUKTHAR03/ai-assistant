// Fixed ordinary typed combinatorics/binomial recipient; no evaluator.
(()=>{
"use strict";
const en=/^calculate[ \t\r\n\f\v]+(?:the[ \t\r\n\f\v]+)?(?:combinations|permutations|binomial[ \t\r\n\f\v]+probability)(?=$|[ :])/i;
const tamil=["சேர்வுகளைக் கணக்கிடு:","வரிசைமாற்றங்களைக் கணக்கிடு:","இருறுப்புப் பரவல் நிகழ்தகவைக் கணக்கிடு:"];
function wrapper(text){
    if(tamil.some(p=>text.startsWith(p)))return true;
    const m=en.exec(text);if(!m)return false;
    const rest=text.slice(m[0].length).trim();
    if(!rest||rest.startsWith(":")||/^(?:(?:for|with)[ \t\r\n\f\v]+)?(?=n *[=])/i.test(rest))return true;
    const ref=/^(?:for|from|with)[ \t\r\n\f\v]+(?:(?:this|the|my)[ \t\r\n\f\v]+(?:(?:attached|selected|local)[ \t\r\n\f\v]+)?|(?:attached|selected|local)[ \t\r\n\f\v]+)(?:file|data|table|spreadsheet|csv|tsv|xlsx|numbers)(?=$|[ ,.!?])/i.exec(rest);
    return Boolean(ref&&!/^(?:using|in|with)[ \t\r\n\f\v]+(?:python|numpy|sympy|excel|r|matlab|code)\b/i.test(rest.slice(ref[0].length).trim()));
}
window.localProbabilityIntent=message=>{
    if(typeof message!=="string")return false;
    const prefix=[...message.trimStart()].slice(0,181).join("").trim().replace(/\s+/gu," ");
    return [""," "].some(repl=>wrapper(prefix.replace(/\p{C}/gu,repl).trim()));
};
window.localProbabilityBounded=message=>typeof message==="string"&&[...message].length>=1&&[...message].length<=180&&!/\p{C}/u.test(message)&&wrapper(message.trim());
})();
