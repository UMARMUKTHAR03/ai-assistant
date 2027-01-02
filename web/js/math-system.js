// Closed preflight parity for explicit two-variable systems. The typed
// backend independently parses and computes; no client evaluator or agent.
(()=>{
"use strict";
const explicit=/^solve[ \t\r\n\f\v]+(?:(?:these[ \t\r\n\f\v]+)?simultaneous(?:[ \t\r\n\f\v]+linear)?[ \t\r\n\f\v]+equations|(?:two-variable|two variable)[ \t\r\n\f\v]+linear[ \t\r\n\f\v]+equations|(?:the|this)[ \t\r\n\f\v]+system[ \t\r\n\f\v]+of[ \t\r\n\f\v]+(?:linear[ \t\r\n\f\v]+)?equations)(?:[ \t\r\n\f\v]*:[ \t\r\n\f\v]*|[ \t\r\n\f\v]+|$)/i,
      system=/^solve[ \t\r\n\f\v]+(?:the|this)[ \t\r\n\f\v]+system(?:[ \t\r\n\f\v]*:[ \t\r\n\f\v]*|[ \t\r\n\f\v]+|$)/i,
      ta=/^சமன்பாட்டுத் தொகுப்பைத் தீர்க்கவும்:\s*/u;
const mathStart=/^(?:[+\-−][ \t\r\n\f\v]*)?(?:[0-9.(]|[xyztXYZT](?: *[xyztXYZT])?(?=$|[ \t\r\n\f\v]*[+\-−*/×÷^²³=;])|[α-ωΑ-Ω](?=$|[ \t\r\n\f\v]*[+\-−*/×÷^²³=;])|(?:sin|cos|tan|sqrt|log)[ \t\r\n\f\v]*(?:\(|[xy]\b))/i;
const software=/^(?:in|using|with)[ \t\r\n\f\v]+(?:python|javascript|sympy|numpy|matlab|excel|code)\b/i,
      fileReference=/^solve[ \t\r\n\f\v]+(?:(?:the|this)[ \t\r\n\f\v]+)?(?:attached|selected)[ \t\r\n\f\v]+(?:system[ \t\r\n\f\v]+of[ \t\r\n\f\v]+(?:linear[ \t\r\n\f\v]+)?equations|simultaneous(?:[ \t\r\n\f\v]+linear)?[ \t\r\n\f\v]+equations|(?:two-variable[ \t\r\n\f\v]+)?linear[ \t\r\n\f\v]+equations)(?=$|[:,.!? ]).*$/i;
function wrapper(text){
    const tamil=ta.exec(text);if(tamil)return {tamil:true,expression:text.slice(tamil[0].length)};
    if(fileReference.test(text))return {tamil:false,expression:""};
    const math=explicit.exec(text);
    if(math){const rest=text.slice(math[0].length);if(software.test(rest.trim())&&!rest.includes("="))return null;return {tamil:false,expression:rest};}
    const command=system.exec(text);if(!command)return null;
    const rest=text.slice(command[0].length).trim();return !rest||mathStart.test(rest)?{tamil:false,expression:rest}:null;
}
window.localSystemIntent=message=>{
    if(typeof message!=="string")return false;
    const prefix=[...message.trimStart()].slice(0,181).join("").trim().replace(/\s+/gu," ");
    for(const replacement of [""," "])if(wrapper(prefix.replace(/\p{C}/gu,replacement).trim()))return true;
    return false;
};
window.localSystemBounded=message=>typeof message==="string"&&[...message].length>=1&&[...message].length<=180&&!/\p{C}/u.test(message)&&Boolean(wrapper(message.trim()));
})();
