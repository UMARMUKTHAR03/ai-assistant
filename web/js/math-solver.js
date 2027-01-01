// Composer classifier only. The authenticated server independently parses
// and verifies an exact bounded algebra solution, never using a model.
(() => {
    "use strict";
    const prefix=/^(?:solve(?: for x)?(?:\s*:)?\s+|find x(?: in|:)?\s+|தீர்க்கவும்:\s*|தீர்க்கவும்\s+|கணக்கிடு:\s*|கணக்கிடு\s+)/u;
    const suffix=/(?:\s+(?:step by step|என்பதைத் தீர்க்கவும்|என்பதை தீர்க்கவும்|தீர்க்கவும்|தீர்வு காண்க))$/u;
    window.localMathIntent=message=>{
        if(typeof message!=="string"||[...message].length>180||/\p{C}/u.test(message))return false;
        let text=message.normalize("NFC").toLowerCase().trim().replace(/\s+/gu," ").replace(/[?!]+$/u,"").trim();
        const explicit=prefix.test(text)||suffix.test(text.replace(prefix,""));
        text=text.replace(prefix,"").replace(suffix,"").trim().replaceAll("−","-").replaceAll("×","*").replaceAll("÷","/").replaceAll("²","^2").replaceAll("³","^3");
        if(!text||!/^[0-9a-z +\-*/^().=]+$/u.test(text)||/[a-z]{2,}/u.test(text))return false;
        const sides=text.split("=");
        const realEquality=sides.length===2&&sides.every(side=>/[0-9a-z]/u.test(side));
        const numericForm=text.replace(/([0-9.)]) *\bx\b *(?=(?:[+-] *)*[0-9.(])/gu,"$1*");
        if(!realEquality&&!/[a-z]/u.test(numericForm))return false;
        if(explicit)return text.includes("=")||/x.*[+*/^\-]|[+*/^\-].*x/u.test(text);
        return text.includes("x")&&text.includes("=")&&/[+*/^\-]\s*x|x\s*[+*/^\-]|[0-9]\s*x/u.test(text);
    };
})();
