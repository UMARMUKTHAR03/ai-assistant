"""Closed deterministic unit conversion for bounded typed ordinary chat.

All scale and affine constants are exact fractions in a single base unit
per dimension. No currency, model, network, dynamic units or arbitrary math.
"""
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
import re
import unicodedata

RECEIPT_PREFIX = "unit:"
MAX_QUERY = 180
MAX_ANSWER_BYTES = 8192
_ROUND_PLACES = 8
_NUMBER = r"[+\-−]?(?:(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?|\.[0-9]{1,6})"


@dataclass(frozen=True)
class Unit:
    dimension: str
    scale: Fraction
    offset: Fraction = Fraction(0)


# Exact definitions: metre, kilogram, litre, second, kelvin. International
# yard/pound agreement; US liquid gallon = 231 cubic inches = 3.785411784 L.
_LB = Fraction(45359237, 100000000)
_GAL = Fraction(473176473, 125000000)
_ROWS = (
    ("mm", "length", Fraction(1,1000), 0, ("mm","millimeter","millimeters","millimetre","millimetres","மில்லிமீட்டர்")),
    ("cm", "length", Fraction(1,100), 0, ("cm","centimeter","centimeters","centimetre","centimetres","சென்டிமீட்டர்")),
    ("m", "length", Fraction(1), 0, ("m","meter","meters","metre","metres","மீட்டர்")),
    ("km", "length", Fraction(1000), 0, ("km","kilometer","kilometers","kilometre","kilometres","கிலோமீட்டர்")),
    ("in", "length", Fraction(127,5000), 0, ("in","inch","inches","அங்குலம்")),
    ("ft", "length", Fraction(381,1250), 0, ("ft","foot","feet","அடி")),
    ("yd", "length", Fraction(1143,1250), 0, ("yd","yard","yards","யார்டு")),
    ("mi", "length", Fraction(201168,125), 0, ("mi","mile","miles","மைல்")),
    ("mg", "mass", Fraction(1,1000000), 0, ("mg","milligram","milligrams","மில்லிகிராம்")),
    ("g", "mass", Fraction(1,1000), 0, ("g","gram","grams","கிராம்")),
    ("kg", "mass", Fraction(1), 0, ("kg","kilogram","kilograms","கிலோகிராம்")),
    ("lb", "mass", _LB, 0, ("lb","lbs","pound","pounds","பவுண்ட்")),
    ("avoirdupois oz", "mass", _LB/16, 0, ("avoirdupois oz","avoirdupois ounce","avoirdupois ounces","oz avoirdupois")),
    ("mL", "volume", Fraction(1,1000), 0, ("mL","ml","milliliter","milliliters","millilitre","millilitres","மில்லிலிட்டர்")),
    ("L", "volume", Fraction(1), 0, ("L","l","liter","liters","litre","litres","லிட்டர்")),
    ("US liquid gal", "volume", _GAL, 0, ("US liquid gal","US liquid gallon","US liquid gallons")),
    ("US fluid oz", "volume", _GAL/128, 0, ("US fluid oz","US fluid ounce","US fluid ounces")),
    ("ms", "time", Fraction(1,1000), 0, ("ms","millisecond","milliseconds","மில்லிவினாடி")),
    ("s", "time", Fraction(1), 0, ("s","sec","second","seconds","வினாடி")),
    ("min", "time", Fraction(60), 0, ("min","minute","minutes","நிமிடம்")),
    ("h", "time", Fraction(3600), 0, ("h","hr","hour","hours","மணி")),
    ("day", "time", Fraction(86400), 0, ("day","days","நாள்")),
    ("°C", "temperature", Fraction(1), Fraction(27315,100), ("°C","°c","Celsius","degree Celsius","degrees Celsius","செல்சியஸ்")),
    ("°F", "temperature", Fraction(5,9), Fraction(45967,180), ("°F","°f","Fahrenheit","degree Fahrenheit","degrees Fahrenheit","பாரன்ஹீட்")),
    ("K", "temperature", Fraction(1), 0, ("K","kelvin","kelvins","கெல்வின்")),
)
UNITS = MappingProxyType({name:Unit(dim,scale,Fraction(offset)) for name,dim,scale,offset,_ in _ROWS})
# Only words are ASCII-case-insensitive, not short ambiguous symbols (M/G,
# K/k, etc.). Exact Unicode Tamil aliases are retained, never normalized.
_WORD_ALIASES = MappingProxyType({alias.lower():name for name,_,_,_,aliases in _ROWS for alias in aliases
                    if alias.isascii() and (len(alias)>3 or alias=="day")})
_ALIASES = MappingProxyType({alias:name for name,_,_,_,aliases in _ROWS for alias in aliases})
_AMBIGUOUS = ("oz","ounce","ounces","fl oz","fluid ounce","fluid ounces","gal","gallon","gallons","ton","tons","tonne","tonnes","imp gal","imperial gallon","imperial gallons","imperial fluid oz","imperial fluid ounce","imperial fluid ounces","pint","pints","quart","quarts","C","F")

# A bounded refusal classifier recognizes explicit measurement-shaped
# imperatives, including known ambiguous units; it never strips compound
# suffixes for execution, nor claims ordinary currency or file operations.
# Unit hits are whole space-delimited operands, not substrings of prose.
_CANDIDATE_UNITS = tuple(sorted(set(_ALIASES) | set(_AMBIGUOUS), key=lambda x:(-len(x),x)))
_CANDIDATE = re.compile(r"^(?:"+"|".join(re.escape(a) for a in _CANDIDATE_UNITS)+r")(?=$|[ .,!?;:&/\^²³⋅\-])", re.ASCII|re.IGNORECASE)
_EN_LEAD = re.compile(r"^(?:please +)?convert +", re.ASCII|re.IGNORECASE)
_EN = re.compile(rf"^(?:please +)?(?i:convert) +({_NUMBER}) +(.+?) +(?i:to) +(.+?)[.!?]?$", re.ASCII|re.IGNORECASE)
_TA = re.compile(rf"^({_NUMBER}) +(.+?) +ஐ +(.+?) +ஆக +மாற்று[.!?]?$", re.ASCII)
# Numeric-looking token may be malformed, exponential, comma or fraction.
# Such candidates are held, never accepted by the finite decimal parser.
_MEASURE_LEAD = re.compile(r"^[+\-−]?(?:[0-9]|\.[0-9])[0-9.,eE+\-−/]* *", re.ASCII)
_TA_CANDIDATE = re.compile(r" +ஐ +(.+?) +ஆக +மாற்று(?=$|[ .,!?;:&])")
_CONNECTOR = re.compile(r" +(?:to|into|in|as) +", re.ASCII|re.IGNORECASE)
_REFERENCE = re.compile(r"^(?:(?:the|this|these|my|our) +)?(?:(?:attached|selected|uploaded|local) +(?:measurements?|units?|values?|weights?|lengths?|distances?|temperatures?|durations?|files?|attachments?|documents?|tables?|spreadsheets?|csv|tsv|data)|(?:this|these|my|our|the) +(?:files?|attachments?|documents?|csv|tsv|tables?|spreadsheets?|measurements?|units?|values?))(?=$|[ .,:;])", re.ASCII|re.IGNORECASE)
_CLAUSES = re.compile(r"[;]+|, +(?=(?:then +)?(?:please +)?[a-z஀-௿])|[.!?] +(?=(?:then +)?(?:please +)?[a-z஀-௿])| +& +| +(?:and then|then|and) +", re.IGNORECASE)


@dataclass(frozen=True)
class Query:
    tamil: bool
    value: Fraction
    source: str
    target: str


def _unit(text):
    return _ALIASES.get(text) or (_WORD_ALIASES.get(text.lower()) if text.isascii() else None)


def _measurement_operand(text):
    text=text.rstrip(".!?")
    hit=_CANDIDATE.match(text)
    return bool(hit and (hit.end()==len(text) or text[hit.end()] in "/^²³⋅"))


def _candidate(text):
    en = _EN_LEAD.match(text)
    rest = text[en.end():] if en else text
    num = _MEASURE_LEAD.match(rest)
    tail=rest[num.end():] if num else rest
    if en:
        target=re.search(r" +(?:to|into) +",tail,re.ASCII|re.IGNORECASE) or _CONNECTOR.search(tail)
        operand=tail[:target.start()].strip() if target else re.sub(r" +(?:to|into|in|as)$","",tail,flags=re.ASCII|re.IGNORECASE)
        target_known=bool(target and _CANDIDATE.match(tail[target.end():]))
        source_exact=_measurement_operand(operand)
        if num:
            # Do not mistake 'in this file' or other ordinary positional
            # prose for the inch symbol. Anchor to an actual unit operand.
            return source_exact or target_known
        # Explicit no-amount or file-referenced measurement conversion is
        # refusal only, not a guessed amount or file-processing permission.
        return bool(target_known and (_measurement_operand(re.sub(r"^from +","",operand,flags=re.ASCII|re.IGNORECASE)) or _REFERENCE.match(operand)))
    ta=_TA_CANDIDATE.search(tail)
    if not ta:return False
    if num:return bool(_CANDIDATE.match(tail) or _CANDIDATE.match(ta.group(1)))
    return bool(_measurement_operand(tail[:ta.start()].strip()) and _CANDIDATE.match(ta.group(1)))


def _mask_quotes(text):
    # Bound is already enforced by matches(). Quoted examples are not
    # commands or clause delimiters; preserve apostrophes inside words.
    out=[];closing="";escaped=False
    for index,ch in enumerate(text):
        if closing:
            if escaped:escaped=False;continue
            if ch==chr(92) and closing in (chr(34),chr(39),chr(96)):escaped=True;continue
            if ch==closing:closing=""
            continue
        if ch in ('"',"`","“","‘") or ch=="'" and (index==0 or text[index-1].isspace() or text[index-1] in "([{=:,;"):
            closing={"“":"”","‘":"’"}.get(ch,ch);out.append(" □ ");continue
        out.append(ch)
    return "".join(out)


def matches(message):
    if type(message) is not str:
        return False
    bounded=message.lstrip()[:MAX_QUERY+1]
    # Only refusal recognition may see through disallowed controls/spaces.
    for replacement in (""," "):
        candidate="".join(replacement if unicodedata.category(c)[0]=="C" else c for c in bounded)
        if _candidate(" ".join(candidate.split())):
            return True
        masked=_mask_quotes("".join(";" if c in (chr(13),chr(10)) else replacement if unicodedata.category(c)[0]=="C" else c for c in bounded))

        normalized=" ".join(masked.split())
        for part in _CLAUSES.split(normalized)[:32]:
            if _candidate(re.sub(r"^then +","",part.strip(),flags=re.ASCII|re.IGNORECASE)):
                return True
    return False


def valid_query(query):
    if (type(query) is not Query or type(query.tamil) is not bool or type(query.value) is not Fraction
            or abs(query.value)>=10**12 or 1000000%query.value.denominator!=0
            or type(query.source) is not str or type(query.target) is not str):
        return False
    a,b=UNITS.get(query.source),UNITS.get(query.target)
    if not a or not b or a.dimension!=b.dimension:
        return False
    return a.dimension!="temperature" or query.value*a.scale+a.offset>=0


def parse(message):
    if (type(message) is not str or not 1<=len(message)<=MAX_QUERY
            or any(unicodedata.category(c)[0]=="C" or c.isspace() and c!=" " for c in message)):
        return None
    text=message.strip()
    m=_EN.fullmatch(text)
    tamil=False
    if not m:
        m=_TA.fullmatch(text);tamil=True
    if not m:
        return None
    raw,a,b=m.groups()
    source,target=_unit(a),_unit(b)
    if not source or not target:
        return None
    try:
        value=Fraction(raw.replace("−","-"))
    except (ValueError,ZeroDivisionError):
        return None
    query=Query(tamil,value,source,target)
    return query if valid_query(query) else None


def convert(query):
    if not valid_query(query):
        raise ValueError("Unsupported unit conversion.")
    a,b=UNITS[query.source],UNITS[query.target]
    base=query.value*a.scale+a.offset
    answer=(base-b.offset)/b.scale
    if answer*b.scale+b.offset!=base or (answer*b.scale+b.offset-a.offset)/a.scale!=query.value:
        raise ArithmeticError("Exact unit identity failed.")
    if abs(answer.numerator).bit_length()>256 or answer.denominator.bit_length()>256:
        raise ValueError("Unit conversion output exceeds the fixed bound.")
    return answer


def _decimal(value):
    """Exact finite decimal, or None for a recurring rational."""
    d=value.denominator;a=b=0
    while d%2==0:d//=2;a+=1
    while d%5==0:d//=5;b+=1
    if d!=1:return None
    places=max(a,b)
    if places>128:return None
    mag=abs(value.numerator)*2**(places-a)*5**(places-b)
    scale=10**places
    whole,rem=divmod(mag,scale)
    sign="-" if value<0 else ""
    if not rem:return f"{sign}{whole}"
    return f"{sign}{whole}.{rem:0{places}d}".rstrip("0")


def solve(query):
    result=convert(query)
    original=_decimal(query.value)
    direct=_decimal(result)
    if direct is not None:
        answer=f"{original} {query.source} = {direct} {query.target}"
        answer+="\n\nதுல்லியமான அலகு மாற்றம்." if query.tamil else "\n\nExact unit conversion."
    else:
        rounded=_decimal(round(result,_ROUND_PLACES))
        exact=f"{result.numerator}/{result.denominator}"
        answer=f"{original} {query.source} = {exact} {query.target}\n≈ {rounded} {query.target}"
        answer+=("\n\nதுல்லியமான பின்னம்; தோராய மதிப்பு 8 தசம இடங்களுக்கு வட்டமிடப்பட்டது."
                 if query.tamil else "\n\nExact fraction; approximation rounded half-even to 8 decimal places.")
    if len(answer.encode("utf-8"))>MAX_ANSWER_BYTES:raise ValueError("Unit conversion output exceeds the fixed bound.")
    return answer
