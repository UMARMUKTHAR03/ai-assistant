"""Closed exact descriptive statistics for one bounded literal rational list."""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from math import isqrt
import re
import unicodedata

from backend import polynomial_derivative as bounded, matrix_math as literal

RECEIPT_PREFIX="stats:"
MAX_QUERY=bounded.MAX_QUERY
MAX_ANSWER_BYTES=bounded.MAX_ANSWER_BYTES
MAX_VALUES=24
ZERO=Fraction(0)
_EN=re.compile(r"^calculate\s+(?:the\s+)?descriptive\s+statistics\s+for(?:\s+|$)",re.ASCII|re.IGNORECASE)
_TA="விளக்கப் புள்ளியியலைக் கணக்கிடு:"
_LITERAL=re.compile(rf"\[ *{literal._TOKEN}(?: *, *{literal._TOKEN}){{0,{MAX_VALUES-1}}} *\]",re.ASCII)
_REFERENCE=re.compile(r"^(?:(?:the|this|these|my)\s+)?(?:(?:attached|selected)\s+)?(?:data(?:set)?|numbers|values|list|file|table|csv|tsv|xlsx)(?=$|[ :,.!?])",re.ASCII|re.IGNORECASE)
_SOFTWARE=re.compile(r"^(?:using|in|with)\s+(?:python|numpy|pandas|excel|r|matlab|code)\b",re.ASCII|re.IGNORECASE)

@dataclass(frozen=True)
class Query:
    tamil: bool
    expression: str

@dataclass(frozen=True)
class Result:
    values: tuple[Fraction,...]
    ordered: tuple[Fraction,...]
    total: Fraction
    minimum: Fraction
    maximum: Fraction
    spread: Fraction
    mean: Fraction
    median: Fraction
    modes: tuple[Fraction,...]
    frequency: int
    squared_deviation_sum: Fraction
    population_variance: Fraction
    sample_variance: Fraction|None

def _wrapper(text):
    if text.startswith(_TA):return True,text[len(_TA):].strip()
    m=_EN.match(text)
    if not m:return None
    rest=text[m.end():].strip()
    if not rest or rest.startswith("["):return False,rest
    ref=_REFERENCE.match(rest)
    if ref:
        after=rest[ref.end():].lstrip(" :")
        if _SOFTWARE.match(after):return None
        # The exact list can be shown after a plain dataset noun; otherwise
        # an explicitly referenced local data/list needs typed clarification,
        # not inferred inputs from a file.
        if not after or after.startswith("[") or after in (".","?","!"):return False,after
        if re.match(r"^(?:from|in)\s+(?:this|the|my)\s+(?:file|document|sheet|attachment|csv|tsv|xlsx)\b",after,re.ASCII|re.IGNORECASE):return False,""
    return None

def matches(message):
    if type(message) is not str:return False
    prefix=" ".join(message.lstrip()[:MAX_QUERY+1].split())
    for repl in (""," "):
        if _wrapper("".join(repl if unicodedata.category(c)[0]=="C" else c for c in prefix).strip()) is not None:return True
    return False

def parse(message):
    if type(message) is not str or not 1<=len(message)<=MAX_QUERY or any(unicodedata.category(c)[0]=="C" for c in message):return None
    wrapped=_wrapper(message.strip())
    if wrapped is None:return None
    ta,expr=wrapped
    expr=re.sub(r"\s+step by step$","",expr,count=1,flags=re.ASCII|re.IGNORECASE)
    return Query(ta,expr.strip().translate(literal._SYMBOLS))

def valid_query(query):
    return (type(query) is Query and type(query.tamil) is bool and type(query.expression) is str
            and len(query.expression)<=MAX_QUERY and not any(unicodedata.category(c)[0]=="C" for c in query.expression))

def list_literal(expression):
    if type(expression) is not str or not 1<=len(expression)<=MAX_QUERY or not _LITERAL.fullmatch(expression):
        raise bounded.Unsupported
    values=tuple(literal._cell(v) for v in expression[1:-1].split(","))
    if not 1<=len(values)<=MAX_VALUES:raise bounded.Unsupported
    return values

def calculate(expression):
    values=list_literal(expression);n=len(values);nf=Fraction(n)
    ordered=tuple(sorted(values));total=literal._sum(values)
    minimum,maximum=ordered[0],ordered[-1]
    spread=bounded._add(maximum,-minimum)
    mean=literal._div(total,nf)
    median=ordered[n//2] if n%2 else literal._div(bounded._add(ordered[n//2-1],ordered[n//2]),Fraction(2))
    freq=Counter(values);frequency=max(freq.values())
    modes=tuple(v for v in sorted(freq) if freq[v]==frequency) if frequency>1 else ()
    deviations=tuple(bounded._add(v,-mean) for v in values)
    # Exact centered sum; independently check raw-square identity and
    # zero mean of deviations. All intermediate multiplications/accumulations
    # use the earlier bounded rational arithmetic, no floating point.
    centered=literal._sum(literal._mul(d,d) for d in deviations)
    raw_squares=literal._sum(literal._mul(v,v) for v in values)
    independent=bounded._add(raw_squares,-literal._div(literal._mul(total,total),nf))
    if centered!=independent or centered<ZERO or literal._sum(deviations)!=ZERO:
        raise ArithmeticError("Exact squared deviation proof failed")
    pop=literal._div(centered,nf)
    sample=literal._div(centered,Fraction(n-1)) if n>1 else None
    if literal._mul(pop,nf)!=centered or (sample is not None and literal._mul(sample,Fraction(n-1))!=centered):
        raise ArithmeticError("Variance denominator proof failed")
    return Result(values,ordered,total,minimum,maximum,spread,mean,median,modes,frequency,centered,pop,sample)

def _sqrt(value):
    if value<ZERO:raise ArithmeticError("Negative variance")
    a,b=isqrt(value.numerator),isqrt(value.denominator)
    if a*a==value.numerator and b*b==value.denominator:return literal._num(Fraction(a,b))
    # An unsimplified rational radicand is an exact radical, not a decimal
    # approximation or a claim that factorization was performed.
    return "√("+literal._num(value)+")"

def _num(v):return literal._num(v)
def _display(values):return "["+", ".join(_num(v) for v in values)+"]"

def solve(query):
    if not valid_query(query):raise ValueError("Invalid descriptive statistics request")
    ta=query.tamil
    label=("**உள்ளமைந்த துல்லியமான விளக்கப் புள்ளியியல்.** AI மாதிரியோ இணையத் தேடலோ பயன்படுத்தப்படவில்லை." if ta else
           "**Built-in exact descriptive statistics.** No model or external internet lookup was used.")
    unsupported=("1 முதல் 24 வரை எண்களை ஒரே பட்டியலில் உள்ளிடுங்கள். உதாரணம்: `விளக்கப் புள்ளியியலைக் கணக்கிடு: [1,2,2,4]`. முழு எண்கள், முடிவுறும் தசம எண்கள் அல்லது பின்னங்கள் மட்டும். வெற்றிட மதிப்புகள், கோப்புகள், பொதுவான கணித வெளிப்பாடுகள் மற்றும் அளவு மீறிய உள்ளீடு ஆதரிக்கப்படவில்லை. விடையை ஊகிக்கவில்லை." if ta else
                 "Enter one list of 1–24 literal numbers, such as `Calculate descriptive statistics for [1,2,2,4]`. Use signed integers, finite decimals or fractions only. Missing values, files, other expressions and oversized calculations are unsupported. No answer was guessed.")
    try:
        r=calculate(query.expression);n=len(r.values)
        median_work=f"({_num(r.ordered[n//2-1])} + {_num(r.ordered[n//2])})/2 = {_num(r.median)}" if n%2==0 else _num(r.median)
        if ta:
            lines=[label,f"1. **எண்ணிக்கை, வரிசைப்படுத்திய மதிப்புகள்:** `n = {n}`; `{_display(r.ordered)}`.",
                   f"2. **கூட்டுத்தொகை, குறைந்தது, அதிகமானது, வீச்சு:** `sum = {_num(r.total)}`; `min = {_num(r.minimum)}`; `max = {_num(r.maximum)}`; `range = {_num(r.maximum)} − ({_num(r.minimum)}) = {_num(r.spread)}`.",
                   f"3. **சராசரி:** `mean = ({_num(r.total)})/{n} = {_num(r.mean)}`. **இடைநிலை:** `median = {median_work}`."]
            lines.append(f"4. **முகடு (mode):** `{_display(r.modes)}`; ஒவ்வொன்றும் {r.frequency} முறை." if r.modes else "4. **முகடு இல்லை:** எல்லா மதிப்பும் ஒரே முறை மட்டுமே வருகிறது.")
            lines.append(f"5. **சராசரியிலிருந்து விலகல்களின் வர்க்கக் கூட்டுத்தொகை:** `Σ(x−μ)² = {_num(r.squared_deviation_sum)}`. தனி அடையாளச் சமன்பாட்டிலும் துல்லியமாகச் சரிபார்க்கப்பட்டது.")
            lines.append(f"6. **முழுத் தொகுதியின் பரவல் (population variance):** `Σ(x−μ)²/n = {_num(r.population_variance)}`. **திட்ட விலக்கம்:** `{_sqrt(r.population_variance)}`.")
            lines.append(f"7. **மாதிரியின் பரவல் (sample variance):** `Σ(x−μ)²/(n−1) = {_num(r.sample_variance)}`. **மாதிரி திட்ட விலக்கம்:** `{_sqrt(r.sample_variance)}`." if r.sample_variance is not None else
                         "7. **மாதிரி பரவலும் திட்ட விலக்கமும் வரையறுக்கப்படவில்லை:** n=1 என்பதால் n−1=0.")
        else:
            lines=[label,f"1. **Count and sorted values:** `n = {n}`; `{_display(r.ordered)}`.",
                   f"2. **Sum, minimum, maximum, range:** `sum = {_num(r.total)}`; `min = {_num(r.minimum)}`; `max = {_num(r.maximum)}`; `range = {_num(r.maximum)} − ({_num(r.minimum)}) = {_num(r.spread)}`.",
                   f"3. **Mean:** `mean = ({_num(r.total)})/{n} = {_num(r.mean)}`. **Median:** `median = {median_work}`."]
            lines.append(f"4. **Mode(s):** `{_display(r.modes)}`, each occurs {r.frequency} times." if r.modes else
                         "4. **No mode:** every value occurs only once.")
            lines.append(f"5. **Sum of squared deviations:** `Σ(x−μ)² = {_num(r.squared_deviation_sum)}`. Verified exactly against `Σx² − (Σx)²/n`.")
            lines.append(f"6. **Population variance (divide by n):** `Σ(x−μ)²/n = {_num(r.population_variance)}`. **Population standard deviation:** `{_sqrt(r.population_variance)}`.")
            lines.append(f"7. **Sample variance (divide by n−1):** `Σ(x−μ)²/(n−1) = {_num(r.sample_variance)}`. **Sample standard deviation:** `{_sqrt(r.sample_variance)}`." if r.sample_variance is not None else
                         "7. **Sample variance and sample standard deviation are undefined:** n=1 gives n−1=0.")
        answer="\n\n".join(lines)
        if len(answer.encode("utf-8"))>MAX_ANSWER_BYTES:raise bounded.Unsupported
        return answer
    except (bounded.Unsupported,ValueError,ZeroDivisionError):
        return label+"\n\n"+unsupported
