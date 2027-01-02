"""Bounded combinations, permutations and one exact binomial probability."""
from dataclasses import dataclass
from fractions import Fraction
from math import comb, perm, factorial
import re
import unicodedata

from backend import polynomial_derivative as bounded, matrix_math as literal

RECEIPT_PREFIX="probability:"
MAX_QUERY=bounded.MAX_QUERY
MAX_ANSWER_BYTES=bounded.MAX_ANSWER_BYTES
MAX_COUNT_N=100
MAX_BINOMIAL_N=32
ZERO,ONE=Fraction(0),Fraction(1)
_EN=re.compile(r"^calculate\s+(?:the\s+)?(?P<kind>combinations|permutations|binomial\s+probability)(?=$|[ :])",re.ASCII|re.IGNORECASE)
_TA=(("சேர்வுகளைக் கணக்கிடு:","combinations"),("வரிசைமாற்றங்களைக் கணக்கிடு:","permutations"),("இருறுப்புப் பரவல் நிகழ்தகவைக் கணக்கிடு:","binomial probability"))
_TYPED=re.compile(r"^(?:(?:for|with)\s+)?(?=n *[=])",re.ASCII|re.IGNORECASE)
_LOCAL_REF=re.compile(r"^(?:for|from|with)\s+(?:(?:this|the|my)\s+(?:(?:attached|selected|local)\s+)?|(?:attached|selected|local)\s+)(?:file|data|table|spreadsheet|csv|tsv|xlsx|numbers)(?=$|[ ,.!?])",re.ASCII|re.IGNORECASE)
_SOFTWARE=re.compile(r"^(?:using|in|with)\s+(?:python|numpy|sympy|excel|r|matlab|code)\b",re.ASCII|re.IGNORECASE)
_NAT=r"(?:0|[1-9][0-9]{0,2})"
_COUNT=re.compile(rf"n *= *(?P<n>{_NAT}) *, *r *= *(?P<r>{_NAT})",re.ASCII|re.IGNORECASE)
_BINOMIAL=re.compile(rf"n *= *(?P<n>{_NAT}) *, *k *= *(?P<k>{_NAT}) *, *p *= *(?P<p>{literal._TOKEN})",re.ASCII|re.IGNORECASE)

@dataclass(frozen=True)
class Query:
    tamil: bool
    operation: str
    expression: str

@dataclass(frozen=True)
class Result:
    operation: str
    n: int
    r: int
    count: int
    p: Fraction|None=None
    q: Fraction|None=None
    p_power: Fraction|None=None
    q_power: Fraction|None=None
    probability: Fraction|None=None

def _wrapper(text):
    for prefix,operation in _TA:
        if text.startswith(prefix):return True,operation,text[len(prefix):].strip()
    m=_EN.match(text)
    if not m:return None
    op=" ".join(m["kind"].lower().split());rest=text[m.end():].strip()
    if rest.startswith(":"):return False,op,rest[1:].strip()
    if not rest:return False,op,""
    typed=_TYPED.match(rest)
    if typed:return False,op,rest[typed.end():]
    reference=_LOCAL_REF.match(rest)
    if reference:
        if _SOFTWARE.match(rest[reference.end():].strip()):return None
        return False,op,""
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
    ta,op,expr=wrapped
    expr=re.sub(r"\s+step by step$","",expr,count=1,flags=re.ASCII|re.IGNORECASE)
    return Query(ta,op,expr.strip().translate(literal._SYMBOLS))

def valid_query(q):
    return (type(q) is Query and type(q.tamil) is bool and type(q.operation) is str and
            q.operation in ("combinations","permutations","binomial probability") and
            type(q.expression) is str and len(q.expression)<=MAX_QUERY and
            not any(unicodedata.category(c)[0]=="C" for c in q.expression))

def _integer(value):
    value=bounded._int_limit(value)
    if value<0 or value.bit_length()>bounded.MAX_BITS:raise bounded.Unsupported
    return value

def _combination(n,r):
    # At most 100 finite integer recurrence steps; exact division.
    small=min(r,n-r);value=1
    for i in range(1,small+1):
        numerator=bounded._int_limit(value*(n-i+1));value,remain=divmod(numerator,i)
        if remain:raise ArithmeticError("Combination recurrence not integer")
        value=_integer(value)
    if value!=comb(n,r) or value!=comb(n,n-r) or (0<r<n and value!=comb(n-1,r-1)+comb(n-1,r)):
        raise ArithmeticError("Combination identity failed")
    return value

def _permutation(n,r):
    value=1
    for j in range(r):value=_integer(bounded._int_limit(value*(n-j)))
    # For an accepted product, r! is no larger than it.
    if value!=perm(n,r) or value!=bounded._int_limit(_combination(n,r)*_integer(factorial(r))):
        raise ArithmeticError("Permutation product identity failed")
    return value

def _power(a,n):
    value=ONE
    for _ in range(n):value=literal._mul(value,a)
    return value

def _binomial_distribution(n,p,q):
    # Independent bounded Bernoulli convolution, no factorial/power formula.
    distribution=(ONE,)
    for _ in range(n):
        next_rows=[]
        for j in range(len(distribution)+1):
            same=literal._mul(distribution[j],q) if j<len(distribution) else ZERO
            previous=literal._mul(distribution[j-1],p) if j else ZERO
            next_rows.append(bounded._add(same,previous))
        distribution=tuple(next_rows)
    if any(v<ZERO or v>ONE for v in distribution) or literal._sum(distribution)!=ONE:
        raise ArithmeticError("Binomial total probability identity failed")
    return distribution

def calculate(query):
    if not valid_query(query):raise ValueError("Invalid combinatorial probability query")
    op=query.operation
    pattern=_BINOMIAL if op=="binomial probability" else _COUNT
    m=pattern.fullmatch(query.expression)
    if not m:raise bounded.Unsupported
    n=int(m["n"]);r=int(m["k" if op=="binomial probability" else "r"])
    if not 0<=r<=n<=(MAX_BINOMIAL_N if op=="binomial probability" else MAX_COUNT_N):raise bounded.Unsupported
    if op=="permutations":return Result(op,n,r,_permutation(n,r))
    count=_combination(n,r)
    if op=="combinations":return Result(op,n,r,count)
    p=literal._cell(m["p"])
    if not ZERO<=p<=ONE:raise bounded.Unsupported
    q=bounded._add(ONE,-p)
    p_power=_power(p,r);q_power=_power(q,n-r)
    value=literal._mul(literal._mul(Fraction(count),p_power),q_power)
    distribution=_binomial_distribution(n,p,q)
    if not ZERO<=value<=ONE or distribution[r]!=value:
        raise ArithmeticError("Binomial point probability check failed")
    return Result(op,n,r,count,p,q,p_power,q_power,value)

def _num(value):return literal._num(value)
def _product(values):
    return "×".join(str(v) for v in values) or "1"

def solve(query):
    if not valid_query(query):raise ValueError("Invalid combinatorial probability request")
    ta=query.tamil
    label=("**உள்ளமைந்த துல்லியமான சேர்வுகள் / வரிசைமாற்றங்கள் / இருறுப்பு நிகழ்தகவு.** AI மாதிரியோ இணையத் தேடலோ பயன்படுத்தப்படவில்லை." if ta else
           "**Built-in exact combinatorics and binomial probability.** No model or external internet lookup was used.")
    unsupported=("சேர்வு அல்லது வரிசைமாற்றத்திற்கு `n=10, r=3`; இருறுப்பு நிகழ்தகவிற்கு `n=10, k=3, p=1/2` என உள்ளிடுங்கள். 0≤r≤n≤100, 0≤k≤n≤32, 0≤p≤1. அளவு வரம்பை மீறும் கணக்குகள், பிற வெளிப்பாடுகள், கோப்புகள் அல்லது மதிப்பைக் கணிப்பது ஆதரிக்கப்படவில்லை. விடை ஊகிக்கப்படவில்லை." if ta else
                 "Use `Calculate combinations: n=10, r=3`, `Calculate permutations: n=10, r=3` or `Calculate binomial probability: n=10, k=3, p=1/2`. Counts: 0≤r≤n≤100; single binomial: 0≤k≤n≤32 and 0≤p≤1. Use literal integers and a finite decimal or fraction for p. Oversized exact results, other expressions and file inputs are unsupported. No answer was guessed.")
    try:
        v=calculate(query);n,r=v.n,v.r
        lines=[label]
        if v.operation=="combinations":
            small=min(r,n-r)
            lines.append(("1. வரிசை முக்கியமில்லாத தேர்வு: " if ta else "1. Choose without regard to order: ")+f"`C({n},{r}) = {n}!/({r}!×{n-r}!)`.")
            if small!=r:lines.append(("சமச்சீர் அடையாளம்: " if ta else "By symmetry: ")+f"`C({n},{r}) = C({n},{small})`.")
            lines.append(("2. துல்லியமான பெருக்கல்/வகுத்தல்: " if ta else "2. Cancel common factors and calculate the exact integer: ")+f"`({_product(range(n,n-small,-1))}) / ({_product(range(small,0,-1))}) = {v.count}`.")
            lines.append("சமச்சீர் மற்றும் பொருந்தும் பாஸ்கல் அடையாளங்கள் துல்லியமாகச் சரிபார்க்கப்பட்டன." if ta else "Checked against the exact symmetry and applicable Pascal identity.")
            lines.append(("**விடை (சேர்வுகள்):** " if ta else "**Answer (combinations):** ")+f"`C({n},{r}) = {v.count}`.")
        elif v.operation=="permutations":
            lines.append(("1. வரிசை முக்கியமான தேர்வு: " if ta else "1. Choose and arrange in order: ")+f"`P({n},{r}) = {n}!/({n-r}!)`.")
            lines.append(("2. துல்லியமான பெருக்கல்: " if ta else "2. Multiply the remaining factors: ")+f"`{_product(range(n,n-r,-1))} = {v.count}`.")
            lines.append(("சரிபார்ப்பு: " if ta else "Exact check: ")+f"`P({n},{r}) = C({n},{r})×{r}!`.")
            lines.append(("**விடை (வரிசைமாற்றங்கள்):** " if ta else "**Answer (permutations):** ")+f"`P({n},{r}) = {v.count}`.")
        else:
            lines.append(("1. ஒரே நிகழ்தகவு கொண்ட சுயாதீன முயற்சிகள்: " if ta else "1. For n independent trials with a fixed success probability: ")+f"`n = {n}`, `k = {r}`, `p = {_num(v.p)}`, `1−p = {_num(v.q)}`.")
            lines.append(("2. துல்லியமான இருறுப்பு வாய்ப்பாடு: " if ta else "2. Use the exact binomial formula: ")+f"`P(X={r}) = C({n},{r})×p^{r}×(1−p)^{n-r}`.")
            lines.append(("3. துல்லியமாகக் கணக்கிடவும்: " if ta else "3. Compute the exact factors: ")+f"`C({n},{r}) = {v.count}`; `p^{r} = {_num(v.p_power)}`; `(1−p)^{n-r} = {_num(v.q_power)}`.")
            lines.append(("**விடை (நிகழ்தகவு):** " if ta else "**Answer (point probability):** ")+f"`P(X={r}) = {v.count}×({_num(v.p_power)})×({_num(v.q_power)}) = {_num(v.probability)}`.")
            lines.append("தனி பெர்னூலி விரிவாக்கத்திலும் அதே மதிப்பு; மொத்த நிகழ்தகவு துல்லியமாக 1." if ta else
                         "The independent Bernoulli convolution gives exactly the same point probability, and all outcomes sum to exactly 1.")
        answer="\n\n".join(lines)
        if len(answer.encode("utf-8"))>MAX_ANSWER_BYTES:raise bounded.Unsupported
        return answer
    except (bounded.Unsupported,ValueError,ZeroDivisionError):
        return label+"\n\n"+unsupported
