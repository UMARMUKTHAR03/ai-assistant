// Refusal-inclusive explicit derivative intent only. The authenticated server
// parses and verifies the bounded rational polynomial independently.
(()=>{
    "use strict";
    const en=/^differentiate(?:\s*:\s*|\s+|$)/i,ta=/^வகையிடு:\s*/u;
    const lead=/^(?:[+\-−]\s*)?(?:\(|√|[A-Za-zα-ωΑ-ΩϑϕϖϱϵKſ](?=$|\s*[+\-−*/×÷^().=⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺′″‴])|[xXyYzZtT](?=\s+(?:with respect to|step by step|from first principles|and|then|at)\b)|[A-Za-z][A-Za-z0-9_]*\s*\(|(?:sin|cos|tan|cot|sec|csc|log|ln|sqrt|exp)\s+[A-Za-zα-ωΑ-ΩϑϕϖϱϵKſ])/u;
    const numericLead=/^(?:[+\-−]\s*)?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)/u;
    const numericTail=/^(?:[+\-−*/×÷^().=⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺′″‴]|[A-Za-zα-ωΑ-ΩϑϕϖϱϵKſ](?=$|\s*[+\-−*/×÷^().=⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺′″‴])|[xXyYzZtT](?=\s+(?:with respect to|step by step|from first principles|and|then|at)\b)|[A-Za-z][A-Za-z0-9_]*\s*\(|(?:sin|cos|tan|cot|sec|csc|log|ln|sqrt|exp)\s+[A-Za-zα-ωΑ-ΩϑϕϖϱϵKſ]|(?:with respect to|step by step|from first principles|and|then|at)\b)/u;
    // Same ASCII-only candidate case fold and enumerated refusal shapes as
    // the backend. Never extend the executable polynomial grammar.
    const unicodeLead=/^(?:[+\-−]\s*)?(?:∂(?=\s*[A-Za-zα-ωΑ-Ωϑϕϖϱϵ])|[¼½¾⅐-⅟](?=$|\s*(?:[xX]|[+\-−*/×÷^().=]))|[α-ωΑ-Ωϑϕϖϱϵ]\s*[xX](?=$|\s*[+\-−*/×÷^().=⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺′″‴]))/u;
    const reference=/^(?:(?:this|the|my|selected)\s+(?:(?:attached|selected)\s+)?|(?:attached|selected)\s+)?(?:equation|polynomial|expression|function|derivative)\b/i;
    const fileReference=/^(?:(?:this|the|my|selected)\s+(?:(?:attached|selected)\s+)?|(?:attached|selected)\s+)(?:file|attachment|document|pdf|image|photo|spreadsheet|csv|tsv|xlsx|docx)\b/i;
    // Explicit noun-pair comparisons only; "from" in an actual math-shaped
    // operand or local attached polynomial is not an ordinary send escape.
    const fromComparison=/^(?:(?:this|the|my|selected)\s+(?:(?:attached|selected)\s+)?|(?:attached|selected)\s+)?(?:function\s+from\s+(?:(?:this|the|my|selected)\s+)?(?:method|procedure)\b|(?:image|photo)\s+from\s+(?:(?:this|the|my|selected|attached)\s+)?(?:reference\s+)?(?:image|photo|picture)\b)/i;
    function candidate(text){
        if(ta.test(text))return true;
        const wrapper=en.exec(text);if(!wrapper)return false;
        const rest=text.slice(wrapper[0].length).trim(),folded=rest.replace(/[A-Z]/g,c=>c.toLowerCase());
        const numeric=numericLead.exec(folded);if(numeric){const tail=folded.slice(numeric[0].length);if(!tail||!/^\s/u.test(tail)||!tail.trim()||numericTail.test(tail.trim())||unicodeLead.test(tail.trim()))return true;}
        return !rest||lead.test(folded)||unicodeLead.test(folded)||((reference.test(rest)||fileReference.test(rest))&&!fromComparison.test(rest)&&!/\b(?:vs|versus|between)\b/i.test(rest))||/^(?:https?:\/\/|file:\/\/|data:|with respect to\b)/i.test(rest);
    }
    window.localDerivativeIntent=message=>{
        if(typeof message!=="string")return false;
        let prefix="",count=0;for(const c of message.trimStart()){if(count++>=181)break;prefix+=c;}
        const text=prefix.replace(/[\s\u001c-\u001f\u0085]+/gu," ").trim();
        // Refusal-only normalization: raw controls are never parsed or sent.
        return candidate(text.replace(/\p{C}/gu,"").trim())||candidate(text.replace(/\p{C}/gu," ").trim());
    };
    window.localDerivativeBounded=message=>typeof message==="string"&&[...message].length<=180&&!/\p{C}/u.test(message);
})();
