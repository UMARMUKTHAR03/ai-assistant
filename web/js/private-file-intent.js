/* Refusal-only safety net after the existing private and exact handlers.
   No access to File objects, DOM, consent, workers, providers or execution.
   This deliberately bounded grammar is not semantic intent understanding. */
(()=>{
"use strict";
const LIMIT=4096,CLAUSES=32,Q="\u25a1";
const KIND=Object.freeze({
    table:/\.(?:csv|tsv|xlsx|xlsm|xls|ods)$/i,
    document:/\.(?:docx|docm|doc|txt|md|markdown|rtf|odt)$/i,
    pdf:/\.pdf$/i,
    slides:/\.(?:pptx|pptm|ppt|odp)$/i,
    image:/\.(?:png|jpe?g|webp|gif|bmp|svg|heic|heif|avif|tiff?)$/i,
    media:/\.(?:wav|mp3|m4a|ogg|opus|flac|aac|mp4|mov|avi|mkv|webm)$/i,
    archive:/\.(?:zip|rar|7z|tar(?:\.(?:gz|bz2|xz))?|tgz|gzip|gz|bz2|xz|iso)$/i,
});
function roles(names){
    const found=new Set();
    if(!Array.isArray(names)||names.length>8)return found;
    for(const name of names){
        if(typeof name!=="string"||name.length>160)continue;
        for(const [kind,pattern] of Object.entries(KIND))if(pattern.test(name))found.add(kind);
    }
    return found;
}
// Mask quoted operands before recognition or clause splitting. Preserve an
// apostrophe inside a word, and treat an unterminated quotation as literal.
// Each input code unit is visited at most once; quoted text is never a source
// qualifier, executable command, remote exclusion, or compound delimiter.
function mask(raw){
    let out="",end="",escaped=false;
    for(let i=0;i<raw.length;i++){
        const c=raw[i];
        if(end){
            if(escaped){escaped=false;continue;}
            if(c==="\\"&&(end==='"'||end==="'"||end==="\u0060")){escaped=true;continue;}
            if(c===end)end="";
            continue;
        }
        if(c==='"'||c==="\u0060"||c==="“"||c==="‘"||(c==="'"&&(i===0||/[\s([{=:,;]/u.test(raw[i-1])))){
            end=c==="“"?"”":c==="‘"?"’":c;
            out+=" "+Q+" ";continue;
        }
        out+=c;
    }
    return out;
}
const sourceType="(?:files?|attachments?|documents?|scans?|pdfs?(?: (?:files?|documents?))?|word (?:files?|documents?)|(?:docx|docm|doc|odt|rtf)(?: (?:files?|documents?))?|(?:text|markdown|outline) files?|(?:txt|md)(?: files?)?|(?:csv|tsv|xlsx|xlsm|xls|excel|ods)(?: (?:files?|tables?|workbooks?|spreadsheets?|sheets?))?|tables?|workbooks?|spreadsheets?|(?:powerpoint|pptx|pptm|ppt|odp)(?: (?:files?|slides?|decks?|presentations?))?|presentations?|decks?|slides?|(?:png|jpe?g|webp|heic|heif|avif|gif|bmp|svg|tiff?)(?: (?:files?|images?|photos?))?|images?|photos?|pictures?|(?:wav|mp3|m4a|flac|ogg|opus|aac|mp4|mov|mkv|avi|webm)(?: (?:files?|recordings?|audio|videos?))?|(?:audio|video|speech)(?: files?| recordings?)?|recordings?|videos?|(?:zip|rar|7z|tar(?:\\.(?:gz|bz2|xz))?|tgz|gzip|gz|bz2|xz|iso)(?: (?:files?|archives?))?|archives?)";
const explicitSource=new RegExp("\\b(?:this|these|that|those|my|our|the (?:attached|selected|uploaded|local)|attached|selected|uploaded|local) (?:(?:two|three|four|first|second|both|all|scanned|existing|attached|selected|uploaded|local) ){0,3}"+sourceType+"\\b","i");
const explicitLiteralSource=new RegExp("\\b(?:the )?(?:attached|selected|uploaded|local) "+Q,"i");
const localMode=/\b(?:on (?:this|my|the) device|on my (?:computer|phone)|locally|offline|without (?:uploading|sending (?:it|them|the files?)|a model|an api)|do not upload|no upload)\b/i;
const foreignObject=/\b(?:in|on|from|to|into|with|for|of) (?:this |that |the |my |our |an? )?(?:github|gitlab|google drive|onedrive|dropbox|icloud|sharepoint|notion|gmail|outlook|calendar|contacts?|emails?|linkedin|instagram|facebook|profiles?|social media|websites?|webpages?|web pages?|web apps?|databases?|sql|python|javascript|typescript|powershell|source code|repositories|repository|pdf.js|excel online|google sheets)\b/i;
const remoteSource=/\b(?:from|in|on|of) (?:this |that |the |my |our |an? )?(?:github|gitlab|google drive|onedrive|dropbox|icloud|sharepoint|notion|gmail|outlook|calendar|contacts?|emails?|linkedin|instagram|facebook|profiles?|social media|websites?|webpages?|web pages?|web apps?|databases?|repositories|repository)\b/i;
const foreignDirect=/^(?:\w+\s+)(?:(?:this|that|these|those|my|our|the|a|an)\s+){0,2}(?:contacts?|emails?|calendar|linkedin profile|social media profile|website table|powerpoint slide|web page|database (?:table|row|column|record))\b/i;
const foreignPrimary=/^(?:(?:create|make|write|generate|draft|prepare|show|give|provide|find|search)(?: me)? (?:an? |the )?(?:report|guide|tutorial|manual|example|explanation|instructions?|steps?|script|code|program|function|command|regex|sample|article|essay|story|plan|recipe|website|app|road|service|website table|powerpoint slide)\b|(?:explain|describe|tell me|teach me|show me how|help me understand|what|why|how|when|where|who|which|should i|could i|can i|do i|is it|does|would it|don't|do not|never|avoid|imagine|suppose|pretend|discuss)\b)/i;
const action=/^(?:edit|modify|update|fix|change|replace|remove|delete|drop|insert|add|move|reorder|rename|keep|select|filter|sort|clean|deduplicate|dedup|fill|format|merge|combine|append|(?:(?:inner|left|right|full|outer|cross)(?: outer)? )?join|split|divide|cut|trim|convert|turn|save|export|download|extract|unzip|untar|unpack|decompress|compress|reduce|zip|rar|tar|gzip|archive|package|encrypt|decrypt|crop|resize|rotate|flip|blur|enhance|restore|retouch|upscale|recolor|colourise|colorize|redact|annotate|watermark|transcribe|subtitle|normalize|normalise|mute|play|ocr|diff|analy[sz]e|plot|chart|read|find|search|compare|create|make|produce|generate|show|count|translate|summari[sz]e)\b/i;
const targetOutput=/\b(?:to|into|as|from) (?:(?:a|an|the|one|single|new|editable|text-only) ){0,3}(?:pdf|docx|word|pptx|powerpoint|xlsx|excel|csv|tsv|txt|markdown|md|json|xml|html|png|jpe?g|webp|gif|bmp|svg|heic|avif|wav|mp3|m4a|flac|mp4|webm|zip|rar|7z|tar(?:\.(?:gz|bz2|xz))?|gzip|archive|text|audio|video)\b/i;
const structuralChart=/^(?:create|make|produce|generate|plot|chart) (?:an? |the )?(?:\w+ ){0,3}(?:chart|graph|histogram|plot)\b/i;
const createArtifact=/^(?:create|make|produce|generate) (?:an? |one |the |single |new )?(?:pdf|docx|word document|pptx|powerpoint(?: deck| presentation)?|xlsx|excel (?:file|workbook)|csv|tsv|txt|markdown file|json file|xml file|png|jpe?g|webp|wav|mp3|mp4|zip|rar|7z|tar(?:\.(?:gz|bz2|xz))?|gzip|archive)(?: (?:file|archive|copy|document|presentation|deck|workbook))?(?=\s*(?:$|[.!?;]|\b(?:from|using|with|out of|of|on|into|as)\b))/i;
const compareStructural=/^(?:diff\b|compare (?:(?:the|these|this|those|two|both|my|our|attached|selected|local|first|second|versions? of|changes? in) ){1,5}(?:files?|documents?|pdfs?|(?:word|docx|text|txt|markdown|csv|tsv|xlsx|excel|pptx|powerpoint)(?: (?:files?|documents?|presentations?|versions?))?|versions?)\b|show (?:the )?(?:changes|differences) between\b)/i;
const literalSearch=/^(?:find|search|count) (?:an? |the )?(?:exact |literal )?(?:text|word|phrase|occurrences?)\b/i;
const textExtraction=/^(?:read|extract|ocr) (?:the )?(?:all |selectable |stored |visible )?(?:text|characters|words)\b/i;
const tableRole=/\b(?:rows?|columns?|headers?|cells?|duplicates?|delimiter|separator|worksheet|sheet tab)\b/i;
const docRole=/\b(?:paragraphs?|headings?|page breaks?|line breaks?|footnotes?|sentences?|numbered lists?|bullet lists?)\b/i;
const pdfRole=/\b(?:pdf pages?|pages?|page order|page numbers?|bookmarks?|redactions?)\b/i;
const slideRole=/\b(?:slides?|slides? order|slide titles?|speaker notes?|text boxes?)\b/i;
const imageRole=/\b(?:background|watermark|pixels?|aspect ratio|dimensions|resolution|alpha channel|metadata|exif)\b/i;
const mediaRole=/\b(?:audio track|video track|soundtrack|subtitles?|captions?|speech|silence|sample rate|bitrate|timestamps?|duration)\b/i;
function sourceRole(t,selected){
    return selected.has("table")&&tableRole.test(t)||selected.has("document")&&docRole.test(t)||selected.has("pdf")&&pdfRole.test(t)||
        selected.has("slides")&&slideRole.test(t)||selected.has("image")&&imageRole.test(t)||selected.has("media")&&mediaRole.test(t);
}
function english(part,selected){
    const t=part.trim().replace(/^(?:please\s+)?(?:(?:can|could|would|will) you\s+(?:please\s+)?)?/i,"").replace(/\s+/gu," ");
    if(!action.test(t)||foreignPrimary.test(t))return false;
    const explicit=explicitSource.test(t)||explicitLiteralSource.test(t);
    const local=localMode.test(t);
    const role=sourceRole(t,selected);
    // A source explicitly in a remote service remains ordinary. Code or
    // another remote/unrelated object alone cannot make selected files local.
    if(remoteSource.test(t)||!explicit&&!local&&(foreignObject.test(t)||foreignDirect.test(t)||/\b(?:in|to|for|on|of) (?:an? |the )?(?:powerpoint slide|website table|web page|profile|database table)\b/i.test(t)))return false;
    if(!explicit&&!(role||local&&selected.size))return false;
    // These actions routinely ask for semantic analysis or prose rather than
    // editing bytes. Require an expressly structural form, or an explicit
    // local-only qualification, rather than hijacking deliberate questions.
    if(/^(?:create|make|produce|generate)\b/i.test(t))return structuralChart.test(t)||createArtifact.test(t);
    if(/^(?:compare|diff|show)\b/i.test(t))return compareStructural.test(t)||local&&explicit;
    if(/^(?:find|search|count)\b/i.test(t))return literalSearch.test(t)||t.includes(Q)||local&&explicit;
    if(/^read\b/i.test(t))return textExtraction.test(t)||local&&explicit;
    if(/^(?:summari[sz]e|translate)\b/i.test(t))return local&&(explicit||role);
    if(/^analy[sz]e\b/i.test(t))return local||explicit&&/\b(?:csv|tsv|xlsx|xlsm|xls|excel|ods|table|spreadsheet|workbook)\b/i.test(t);
    if(/^(?:plot|chart)\b/i.test(t))return explicit||role;
    if(/^(?:turn|save)\b/i.test(t))return targetOutput.test(t)||local&&explicit;
    return true;
}
const tamilSource=/(?:^|\s)(?:இந்த|இணைத்த|தேர்ந்தெடுத்த|பதிவேற்றிய|உள்ளூர்)\s+(?:(?:இரண்டு|மூன்று|எல்லா|அனைத்து|ஸ்கேன் செய்த)\s+){0,2}(?:(?:csv|tsv|xlsx|excel|pdf|docx|word|pptx|powerpoint|txt|md|zip|tar|rar|7z|wav|mp3|mp4|உரை|குறிப்புக்)\s+)?(?:கோப்ப(?:ை|ுகள்|ுகளை|ில்|ிலிருந்து|ின்|ுகளிலிருந்து|ுகளில்)|ஆவண(?:த்தை|த்தில்|த்திலிருந்து|ங்களை|ங்கள்|த்தின்)|அட்டவண(?:ை|ையை|ையில்|ையிலிருந்து|ையின்|ைகளை)|பட(?:த்தை|ங்களை|த்தில்|த்திலிருந்து|ங்கள்|த்தின்)|புகைப்பட(?:த்தை|ங்களை|த்தில்|த்திலிருந்து|த்தின்)|விளக்கக்காட்சி(?:யை|யில்)|ஒலிப்பதிவ(?:ை|ில்|ிலிருந்து)|ஆடியோ(?:வை|வில்)|வீடியோ(?:வை|வில்)|குறிப்ப(?:ை|ுகளை)|காப்பக(?:த்தை|த்திலிருந்து))/iu;
const tamilAction=/(?:இடது இணைப்பு செய்|உள் இணைப்பு செய்|மாற்று|திருத்து|நீக்கு|அகற்று|சேர்|இணை|பிரி|பிரித்தெடு|வெட்டு|சுழற்று|புரட்டு|சுருக்கு|வெளியேற்று|வரிசைப்படுத்து|ஒப்பிடு|தேடு|உருவாக்கு|எடு|பதிவிறக்கு|வடிகட்டு|மறுபெயரிடு|நகர்த்து|மறுவரிசைப்படுத்து|பகுப்பாய்வு செய்|ஆய்வு செய்|வை)(?:ங்(?:கள்)?)?(?=$|[\s.!?,;])/u;
const tamilOrdinary=/(?:எப்படி|என்ன|ஏன்|எத்தனை|எங்கே|விளக்க(?:ம்|ு)|வழிகாட்டி|உதாரணம்|குறியீடு|அறிக்கை|பயிற்சி|செய்வது எப்படி|கற்றுக்கொடு|சொல்லு)/u;
function tamil(t){
    return tamilSource.test(t)&&tamilAction.test(t)&&!tamilOrdinary.test(t)&&!/\b(?:github|gitlab|drive|dropbox|onedrive|website|python|javascript)\b/i.test(t);
}
// One explicit grouped-table wrapper may remain private even if its
// optional controller script is unavailable. This is refusal-only and
// has no access to the source bytes, provider, or any executable action.
function groupSummaryRequest(raw,names=[]){
    if(typeof raw!=="string"||!Array.isArray(names)||!names.length||names.length>8||raw.length>LIMIT)return false;
    const t=mask(raw).trim().replace(/^please +/i,"").replace(/\s+/gu," ");
    const list=Q+"(?: *, *"+Q+")?";
    return new RegExp("^group this (?:csv|tsv) by "+list+" and summarize "+Q+" *[.!]?$","i").test(t)||
        new RegExp("^இந்த (?:csv|tsv) கோப்பை "+list+" அடிப்படையில் குழுவாக்கி "+Q+" மதிப்பை தொகுத்து கணக்கிடு[.!]?$","iu").test(t);
}
function mustHold(raw,names=[]){
    if(typeof raw!=="string"||!raw.length)return false;
    // Fixed prefix only, including overlong malformed commands with an
    // explicit action+source in that prefix. Text beyond the bound is not
    // interpreted. Quoted content is masked before any clause splitting.
    const bounded=raw.slice(0,LIMIT),selected=roles(names),t=mask(bounded).trim();
    if(!t)return false;
    if(groupSummaryRequest(raw,names)||english(t,selected)||tamil(t))return true;
    const parts=t.split(/[\n\r;]+|(?:,\s*|\s*&\s*|[.!?]\s+)(?=(?:then\s+)?(?:please\s+)?[a-z\u0b80-\u0bff])|\s+(?:and then|then)\s+/iu);
    const boundedParts=parts.slice(0,CLAUSES).map(p=>p.trim().replace(/^then\s+/i,""));
    // A remote qualifier in a later *action* must not veto a preceding
    // explicit local request. Mere source continuations such as ", from
    // Google Drive" are not independent commands; preserve remote-only Q&A.
    const laterAction=boundedParts.slice(1).some(p=>{
        const t=p.replace(/^(?:please\s+)?(?:(?:can|could|would|will) you\s+(?:please\s+)?)?/i,"");
        return action.test(t)||/^(?:open|fetch|upload|send|share|post|publish|browse|visit|check|email)\b/i.test(t)||tamil(t);
    });
    for(let i=laterAction?0:1;i<boundedParts.length;i++){
        if(english(boundedParts[i],selected)||tamil(boundedParts[i]))return true;
    }
    return false;
}
Object.defineProperty(window,"privateFileMustHold",{value:mustHold,writable:false,configurable:false});
Object.defineProperty(window,"privateFileGroupSummaryRequest",{value:groupSummaryRequest,writable:false,configurable:false});
})();
