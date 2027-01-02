/* Closed unit-conversion classifier for ordinary chat. The authenticated
   Python broker independently reparses and computes every actual answer. */
(()=>{
"use strict";
const MAX=180;
const aliases={"mm":"mm","millimeter":"mm","millimeters":"mm","millimetre":"mm","millimetres":"mm","மில்லிமீட்டர்":"mm","cm":"cm","centimeter":"cm","centimeters":"cm","centimetre":"cm","centimetres":"cm","சென்டிமீட்டர்":"cm","m":"m","meter":"m","meters":"m","metre":"m","metres":"m","மீட்டர்":"m","km":"km","kilometer":"km","kilometers":"km","kilometre":"km","kilometres":"km","கிலோமீட்டர்":"km","in":"in","inch":"in","inches":"in","அங்குலம்":"in","ft":"ft","foot":"ft","feet":"ft","அடி":"ft","yd":"yd","yard":"yd","yards":"yd","யார்டு":"yd","mi":"mi","mile":"mi","miles":"mi","மைல்":"mi","mg":"mg","milligram":"mg","milligrams":"mg","மில்லிகிராம்":"mg","g":"g","gram":"g","grams":"g","கிராம்":"g","kg":"kg","kilogram":"kg","kilograms":"kg","கிலோகிராம்":"kg","lb":"lb","lbs":"lb","pound":"lb","pounds":"lb","பவுண்ட்":"lb","avoirdupois oz":"avoirdupois oz","avoirdupois ounce":"avoirdupois oz","avoirdupois ounces":"avoirdupois oz","oz avoirdupois":"avoirdupois oz","mL":"mL","ml":"mL","milliliter":"mL","milliliters":"mL","millilitre":"mL","millilitres":"mL","மில்லிலிட்டர்":"mL","L":"L","l":"L","liter":"L","liters":"L","litre":"L","litres":"L","லிட்டர்":"L","US liquid gal":"US liquid gal","US liquid gallon":"US liquid gal","US liquid gallons":"US liquid gal","US fluid oz":"US fluid oz","US fluid ounce":"US fluid oz","US fluid ounces":"US fluid oz","ms":"ms","millisecond":"ms","milliseconds":"ms","மில்லிவினாடி":"ms","s":"s","sec":"s","second":"s","seconds":"s","வினாடி":"s","min":"min","minute":"min","minutes":"min","நிமிடம்":"min","h":"h","hr":"h","hour":"h","hours":"h","மணி":"h","day":"day","days":"day","நாள்":"day","°C":"°C","°c":"°C","Celsius":"°C","degree Celsius":"°C","degrees Celsius":"°C","செல்சியஸ்":"°C","°F":"°F","°f":"°F","Fahrenheit":"°F","degree Fahrenheit":"°F","degrees Fahrenheit":"°F","பாரன்ஹீட்":"°F","K":"K","kelvin":"K","kelvins":"K","கெல்வின்":"K"};
const words={"millimeter":"mm","millimeters":"mm","millimetre":"mm","millimetres":"mm","centimeter":"cm","centimeters":"cm","centimetre":"cm","centimetres":"cm","meter":"m","meters":"m","metre":"m","metres":"m","kilometer":"km","kilometers":"km","kilometre":"km","kilometres":"km","inch":"in","inches":"in","foot":"ft","feet":"ft","yard":"yd","yards":"yd","mile":"mi","miles":"mi","milligram":"mg","milligrams":"mg","gram":"g","grams":"g","kilogram":"kg","kilograms":"kg","pound":"lb","pounds":"lb","avoirdupois oz":"avoirdupois oz","avoirdupois ounce":"avoirdupois oz","avoirdupois ounces":"avoirdupois oz","oz avoirdupois":"avoirdupois oz","milliliter":"mL","milliliters":"mL","millilitre":"mL","millilitres":"mL","liter":"L","liters":"L","litre":"L","litres":"L","us liquid gal":"US liquid gal","us liquid gallon":"US liquid gal","us liquid gallons":"US liquid gal","us fluid oz":"US fluid oz","us fluid ounce":"US fluid oz","us fluid ounces":"US fluid oz","millisecond":"ms","milliseconds":"ms","second":"s","seconds":"s","minute":"min","minutes":"min","hour":"h","hours":"h","day":"day","days":"day","celsius":"°C","degree celsius":"°C","degrees celsius":"°C","fahrenheit":"°F","degree fahrenheit":"°F","degrees fahrenheit":"°F","kelvin":"K","kelvins":"K"};
const dimensions={"mm":"length","cm":"length","m":"length","km":"length","in":"length","ft":"length","yd":"length","mi":"length","mg":"mass","g":"mass","kg":"mass","lb":"mass","avoirdupois oz":"mass","mL":"volume","L":"volume","US liquid gal":"volume","US fluid oz":"volume","ms":"time","s":"time","min":"time","h":"time","day":"time","\u00b0C":"temperature","\u00b0F":"temperature","K":"temperature"};
const candidateUnits=["imperial fluid ounces","imperial fluid ounce","avoirdupois ounces","degrees Fahrenheit","US liquid gallons","avoirdupois ounce","degree Fahrenheit","imperial fluid oz","US liquid gallon","imperial gallons","US fluid ounces","degrees Celsius","imperial gallon","US fluid ounce","avoirdupois oz","degree Celsius","oz avoirdupois","US liquid gal","சென்டிமீட்டர்","மில்லிமீட்டர்","மில்லிலிட்டர்","fluid ounces","milliseconds","மில்லிகிராம்","மில்லிவினாடி","US fluid oz","centimeters","centimetres","fluid ounce","milliliters","millilitres","millimeters","millimetres","millisecond","கிலோமீட்டர்","Fahrenheit","centimeter","centimetre","kilometers","kilometres","milligrams","milliliter","millilitre","millimeter","millimetre","கிலோகிராம்","kilograms","kilometer","kilometre","milligram","செல்சியஸ்","பாரன்ஹீட்","kilogram","அங்குலம்","கெல்வின்","Celsius","gallons","imp gal","kelvins","minutes","seconds","நிமிடம்","பவுண்ட்","மீட்டர்","லிட்டர்","gallon","inches","kelvin","liters","litres","meters","metres","minute","ounces","pounds","quarts","second","tonnes","கிராம்","யார்டு","வினாடி","fl oz","grams","hours","liter","litre","meter","metre","miles","ounce","pints","pound","quart","tonne","yards","days","feet","foot","gram","hour","inch","mile","pint","tons","yard","நாள்","மைல்","day","gal","lbs","min","sec","ton","அடி","மணி","cm","ft","hr","in","kg","km","lb","mL","mg","mi","ml","mm","ms","oz","yd","°C","°F","°c","°f","C","F","K","L","g","h","l","m","s"];
const NUMBER="[+\\-\u2212]?(?:(?:0|[1-9][0-9]{0,11})(?:\\.[0-9]{1,6})?|\\.[0-9]{1,6})";

const own=(obj,key)=>Object.hasOwn(obj,key)?obj[key]:null;
const unit=text=>own(aliases,text)||(/^[\x00-\x7f]+$/.test(text)?own(words,text.toLowerCase()):null);
const esc=s=>s.replace(/[.*+?^$(){}|[\]\\]/g,"\\$&");
const CANDIDATE=new RegExp("^(?:"+candidateUnits.map(esc).join("|")+")(?=$|[ .,!?;:&/\\^²³⋅\\-])","i");
const EN_LEAD=/^(?:please +)?convert +/i;
const EN=new RegExp("^(?:please +)?convert +("+NUMBER+") +(.+?) +to +(.+?)[.!?]?$","i");
const TA=new RegExp("^("+NUMBER+") +(.+?) +ஐ +(.+?) +ஆக +மாற்று[.!?]?$");
const MEASURE_LEAD=/^[+\-−]?(?:[0-9]|\.[0-9])[0-9.,eE+\-−/]* */;
const TA_CANDIDATE=/ +ஐ +(.+?) +ஆக +மாற்று(?=$|[ .,!?;:&])/;
const CONNECTOR=/ +(?:to|into|in|as) +/i;
const REFERENCE=/^(?:(?:the|this|these|my|our) +)?(?:(?:attached|selected|uploaded|local) +(?:measurements?|units?|values?|weights?|lengths?|distances?|temperatures?|durations?|files?|attachments?|documents?|tables?|spreadsheets?|csv|tsv|data)|(?:this|these|my|our|the) +(?:files?|attachments?|documents?|csv|tsv|tables?|spreadsheets?|measurements?|units?|values?))(?=$|[ .,:;])/i;
const CLAUSES=/[;]+|, +(?=(?:then +)?(?:please +)?[a-z\u0b80-\u0bff])|[.!?] +(?=(?:then +)?(?:please +)?[a-z\u0b80-\u0bff])| +& +| +(?:and then|then|and) +/i;
function measurementOperand(text){
    text=text.replace(/[.!?]+$/,"");
    const hit=CANDIDATE.exec(text);
    return Boolean(hit&&(hit[0].length===text.length||"/^²³⋅".includes(text[hit[0].length])));
}
function candidate(text){
    const en=EN_LEAD.exec(text),rest=en?text.slice(en[0].length):text;
    const num=MEASURE_LEAD.exec(rest),tail=num?rest.slice(num[0].length):rest;
    if(en){
        const target=/ +(?:to|into) +/i.exec(tail)||CONNECTOR.exec(tail);
        const operand=target?tail.slice(0,target.index).trim():tail.replace(/ +(?:to|into|in|as)$/i,"");
        const targetKnown=Boolean(target&&CANDIDATE.test(tail.slice(target.index+target[0].length)));
        if(num)return measurementOperand(operand)||targetKnown;
        return targetKnown&&(measurementOperand(operand.replace(/^from +/i,""))||REFERENCE.test(operand));
    }
    const ta=TA_CANDIDATE.exec(tail);if(!ta)return false;
    if(num)return CANDIDATE.test(tail)||CANDIDATE.test(ta[1]);
    return measurementOperand(tail.slice(0,ta.index).trim())&&CANDIDATE.test(ta[1]);
}
function maskQuotes(text){
    let out="",closing="",escaped=false;
    for(let i=0;i<text.length;i++){
        const ch=text[i];
        if(closing){
            if(escaped){escaped=false;continue;}
            if(ch.charCodeAt(0)===92&&[34,39,96].includes(closing.charCodeAt(0))){escaped=true;continue;}
            if(ch===closing)closing="";
            continue;
        }
        if(['"',"\u0060","“","‘"].includes(ch)||ch==="'"&&(i===0||/\s/u.test(text[i-1])||"([{=:,;".includes(text[i-1]))){
            closing=ch==="“"?"”":ch==="‘"?"’":ch;out+=" □ ";continue;
        }
        out+=ch;
    }
    return out;
}
const normalized=s=>s.trim().split(/\s+/u).join(" ");
function matches(raw){
    if(typeof raw!=="string")return false;
    const bounded=Array.from(raw.trimStart().slice(0,2*(MAX+1))).slice(0,MAX+1).join("");
    for(const replacement of [""," "]){
        if(candidate(normalized(bounded.replace(/\p{C}/gu,replacement))))return true;
        const masked=maskQuotes(bounded.replace(/[\r\n]/g,";").replace(/\p{C}/gu,replacement));
        // Same bounded prefix and clause cap; mask quoted operands first.
        for(const part of normalized(masked).split(CLAUSES,32)){
            if(candidate(part.trim().replace(/^then +/i,"")))return true;
        }
    }
    return false;
}
function bounded(raw){
    if(typeof raw!=="string"||!raw.length||raw.length>2*MAX||Array.from(raw).length>MAX||/\p{C}/u.test(raw))return false;
    // The preceding boundary does not authorize any non-ASCII interior
    // separator. C1/Cf and control characters are refused for execution.
    if(Array.from(raw).some(c=>c!==" "&&/\s/u.test(c)))return false;
    const t=raw.trim(),m=EN.exec(t)||TA.exec(t);if(!m)return false;
    const a=unit(m[2]),b=unit(m[3]);if(!a||!b||own(dimensions,a)!==own(dimensions,b))return false;
    if(dimensions[a]==="temperature"){
        const sign=m[1][0]==="-"||m[1][0]==="−"?-1n:1n,[whole="",part=""]=m[1].replace(/^[+\-−]/,"").split(".");
        const scaled=sign*BigInt((whole||"0")+part.padEnd(6,"0"));
        const minimum=a==="°C"?-273150000n:a==="°F"?-459670000n:0n;
        if(scaled<minimum)return false;
    }
    return true;
}
window.localUnitIntent=matches;
window.localUnitBounded=bounded;
})();
