// Separate explicit integral intent. Reuse the verified derivative candidate
// classifier only for math-shaped/refusal detection, never its computation.
(()=>{
    "use strict";
    const en=/^integrate(?:\s*:\s*|\s+|$)/i,ta=/^தொகையிடு:\s*/u;
    const unsupported=/^(?:[∫∬∭∮]|d[xyzt](?=$|\s*[+*/^().=]|\s+(?:with respect to|from)\b)|from\s+[xXyYzZtT]\s*=\s*[+\-−]?\s*[0-9.]|(?:from\s+|(?:[+\-−]?\s*[0-9]+(?:\.[0-9]+)?|[xXyYzZtT])\s+(?:from|to)\s+)[+\-−]?\s*[0-9.]|(?:[+\-−]\s*)?(?:(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)\s*\*?\s*)?[xXyYzZtT]\s+d[xyzt]\b|[0-9]+(?:\.[0-9]+)?\s+d[xyzt]\b|(?:by parts|by substitution|using substitution)\b|[xXyYzZtT]\s+(?:by parts|by substitution|using substitution)\b)/i;
    // Additional refusal-only single-variable/bounds/differential shapes.
    const singleVar=String.raw`(?:[+\-−]\s*)?(?:(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)\s*\*?\s*)?[xXyYzZtT]`;
    const bound=String.raw`[+\-−]?\s*(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+|[A-Za-zα-ωΑ-Ω])`;
    const notation=new RegExp(String.raw`^(?:(?:${singleVar}\s+)?(?:from\s+${bound}\s+to\s+${bound}|over\s+(?:\[\s*${bound}\s*,\s*${bound}\s*\]|${bound}\s+to\s+${bound}))(?=$|\s|[+*/^().,;=\-−])|${singleVar}\s*d\s*[xXyYzZtTα-ωΑ-Ω](?=$|\s*(?:[+*/^().,;=\-−]|(?:with respect to|from|and|then|step by step|over)\b))|(?:${singleVar}\s+)?(?:by|using)\s+u-substitution\b)`,'i');
    const fileReference=/^(?:(?:this|the|my|selected)\s+(?:(?:attached|selected)\s+)?|(?:attached|selected)\s+)(?:file|attachment|document|pdf|image|photo|spreadsheet|csv|tsv|xlsx|docx)\b/i;
    const software=/\b(?:into|with)\s+(?:(?:this|the|my|our|your|existing)\s+)?(?:app|application|project|repo|repository|system|website|codebase|api|github|chattpg)\b/i;
    const softwareFunction=/^(?:(?:this|the|my|selected)\s+)?function\b/i;
    function candidate(text){
        if(ta.test(text)||/^[∫∬∭∮]/u.test(text))return true;
        const wrapper=en.exec(text);if(!wrapper)return false;
        const rest=text.slice(wrapper[0].length).trim();
        if(!rest||unsupported.test(rest)||notation.test(rest))return true;
        if((fileReference.test(rest)||softwareFunction.test(rest))&&software.test(rest))return false;
        return window.localDerivativeIntent?.("Differentiate "+rest)===true;
    }
    window.localIntegralIntent=message=>{
        if(typeof message!=="string")return false;
        let prefix="",count=0;for(const c of message.trimStart()){if(count++>=181)break;prefix+=c;}
        const text=prefix.replace(/[\s\u001c-\u001f\u0085]+/gu," ").trim();
        return candidate(text.replace(/\p{C}/gu,"").trim())||candidate(text.replace(/\p{C}/gu," ").trim());
    };
    window.localIntegralBounded=message=>window.localDerivativeBounded?.(message)===true;
})();
