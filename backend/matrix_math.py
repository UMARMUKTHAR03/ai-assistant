"""Exact determinant/inverse of one literal 2×2 or 3×3 rational matrix."""
from dataclasses import dataclass
from fractions import Fraction
from itertools import permutations
import re
import unicodedata

from backend import polynomial_derivative as bounded

MAX_QUERY=bounded.MAX_QUERY
MAX_ANSWER_BYTES=bounded.MAX_ANSWER_BYTES
RECEIPT_PREFIX="matrix:"
ZERO,ONE=Fraction(0),Fraction(1)
_EN=re.compile(r"^find\s+(?:the\s+)?(?P<kind>determinant|inverse)\s+of(?:\s+|$)",re.ASCII|re.IGNORECASE)
_REFERENCE=re.compile(r"^(?:(?:the|this|that)\s+)?(?:(?:attached|selected)\s+)?matrix(?=$|[ :\[,.!?])",re.ASCII|re.IGNORECASE)
_ATTACHED=re.compile(r"^(?:(?:the|this)\s+)?(?:attached|selected)\s+(?:matrix|matrices)(?=$|[ :,.!?])",re.ASCII|re.IGNORECASE)
_TA=(("அணிக்கோவையைக் கணக்கிடு:","determinant"),("தலைகீழ் அணியைக் கணக்கிடு:","inverse"))
_NUMBER=r"(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"
_TOKEN=rf"[+\-]?{_NUMBER}(?: */ *{_NUMBER})?"
_CELL=re.compile(rf"(?P<sign>[+\-]?)(?P<num>{_NUMBER})(?: */ *(?P<den>{_NUMBER}))?",re.ASCII)
_ROW=rf"\[ *{_TOKEN}(?: *, *{_TOKEN}){{1,2}} *\]"
_MATRIX=re.compile(rf"\[ *{_ROW}(?: *, *{_ROW}){{1,2}} *\]",re.ASCII)
_SYMBOLS=str.maketrans({"−":"-","÷":"/"})
Matrix=tuple[tuple[Fraction,...],...]

@dataclass(frozen=True)
class Query:
    tamil: bool
    operation: str
    expression: str

@dataclass(frozen=True)
class Result:
    determinant: Fraction
    minors: tuple[Fraction,...]
    terms: tuple[Fraction,...]
    inverse: Matrix|None=None
    # Structured elementary row operations, never arbitrary user expressions.
    operations: tuple[tuple[str,int,int,Fraction],...]=()

def _wrapper(text):
    for prefix,kind in _TA:
        if text.startswith(prefix):return True,kind,text[len(prefix):].strip()
    m=_EN.match(text)
    if not m:return None
    rest=text[m.end():].strip()
    if not rest or rest.startswith("["):return False,m.group("kind").lower(),rest
    if _ATTACHED.match(rest):return False,m.group("kind").lower(),""
    ref=_REFERENCE.match(rest)
    if ref:
        after=rest[ref.end():].lstrip(" :")
        # General educational/software questions about matrices are not
        # exact local commands, but a literal or explicitly referenced
        # matrix with no entries needs a local clarification.
        if not after or after.startswith("[") or after in ("?","!","."):
            return False,m.group("kind").lower(),after
        if re.match(r"^(?:using|in|with)\s+(?:python|numpy|sympy|matlab|excel|code)\b",after,re.ASCII|re.IGNORECASE):
            return None
        if re.match(r"^(?:from|in)\s+(?:this|the|my)\s+(?:file|document|sheet|attachment)\b",after,re.ASCII|re.IGNORECASE):
            return False,m.group("kind").lower(),""
    return None

def matches(message):
    if type(message) is not str:return False
    prefix=" ".join(message.lstrip()[:MAX_QUERY+1].split())
    for repl in (""," "):
        if _wrapper("".join(repl if unicodedata.category(c)[0]=="C" else c for c in prefix).strip()) is not None:return True
    return False

def parse(message):
    if type(message) is not str or not 1<=len(message)<=MAX_QUERY or any(unicodedata.category(c)[0]=="C" for c in message):return None
    match=_wrapper(message.strip())
    if match is None:return None
    ta,operation,expr=match
    expr=re.sub(r"\s+step by step$","",expr,count=1,flags=re.ASCII|re.IGNORECASE)
    return Query(ta,operation,expr.strip().translate(_SYMBOLS))

def valid_query(query):
    return (type(query) is Query and type(query.tamil) is bool and query.operation in ("determinant","inverse") and
            type(query.operation) is str and type(query.expression) is str and len(query.expression)<=MAX_QUERY and
            not any(unicodedata.category(c)[0]=="C" for c in query.expression))

def _mul(a,b):
    return bounded._fraction(bounded._int_limit(a.numerator*b.numerator),bounded._int_limit(a.denominator*b.denominator))
def _div(a,b):
    return bounded._fraction(bounded._int_limit(a.numerator*b.denominator),bounded._int_limit(a.denominator*b.numerator))
def _sum(values):
    result=ZERO
    for v in values:result=bounded._add(result,v)
    return result
def _cell(raw):
    m=_CELL.fullmatch(raw.strip())
    if not m:raise bounded.Unsupported
    value=bounded._literal(m["num"])
    if m["den"]:value=_div(value,bounded._literal(m["den"]))
    return -value if m["sign"]=="-" else value

def matrix_literal(expression):
    if type(expression) is not str or not 1<=len(expression)<=MAX_QUERY or not _MATRIX.fullmatch(expression):
        raise bounded.Unsupported
    rows=tuple(tuple(_cell(v) for v in row.split(",")) for row in re.findall(r"\[([^\[\]]+)\]",expression))
    if len(rows) not in (2,3) or any(len(row)!=len(rows) for row in rows):raise bounded.Unsupported
    return rows

def _det2(a,b,c,d):return bounded._add(_mul(a,d),-_mul(b,c))
def _product(a,b):
    return tuple(tuple(_sum(_mul(a[i][k],b[k][j]) for k in range(len(a))) for j in range(len(a))) for i in range(len(a)))
def _identity(n):return tuple(tuple(ONE if i==j else ZERO for j in range(n)) for i in range(n))

def calculate(expression,operation):
    if operation not in ("determinant","inverse"):raise bounded.Unsupported
    a=matrix_literal(expression);n=len(a)
    if n==2:minors=(a[1][1],a[1][0])
    else:minors=tuple(_det2(*(a[r][c] for r in (1,2) for c in range(3) if c!=j)) for j in range(3))
    terms=tuple(_mul(a[0][j],m) * (-1 if j%2 else 1) for j,m in enumerate(minors))
    determinant=_sum(terms)
    # Independent Leibniz expansion, at most six permutations, same hard
    # bit bounds. Nothing is rounded or inferred.
    check=[]
    for p in permutations(range(n)):
        term=ONE
        for i,j in enumerate(p):term=_mul(term,a[i][j])
        if sum(p[i]>p[j] for i in range(n) for j in range(i+1,n))%2:term=-term
        check.append(term)
    if _sum(check)!=determinant:raise ArithmeticError("Determinant verification failed")
    if operation=="determinant" or not determinant:return Result(determinant,minors,terms)
    identity=_identity(n)
    work=[list(a[i]+identity[i]) for i in range(n)]
    ops=[]
    for j in range(n):
        pivot=next((i for i in range(j,n) if work[i][j]),None)
        if pivot is None:raise ArithmeticError("Nonzero determinant without pivot")
        if pivot!=j:
            work[j],work[pivot]=work[pivot],work[j]
            ops.append(("swap",j,pivot,ONE))
        divisor=work[j][j]
        if divisor!=ONE:
            work[j]=[_div(v,divisor) for v in work[j]]
            ops.append(("divide",j,j,divisor))
        for i in range(n):
            if i==j:continue
            factor=work[i][j]
            if factor:
                work[i]=[bounded._add(v,-_mul(factor,w)) for v,w in zip(work[i],work[j])]
                ops.append(("subtract",i,j,factor))
    inverse=tuple(tuple(row[n:]) for row in work)
    if tuple(tuple(row[:n]) for row in work)!=identity or _product(a,inverse)!=identity or _product(inverse,a)!=identity:
        raise ArithmeticError("Inverse identity verification failed")
    return Result(determinant,minors,terms,inverse,tuple(ops))

def _num(v):return bounded._num(v)
def _display(a):return "["+", ".join("["+", ".join(_num(v) for v in row)+"]" for row in a)+"]"

def solve(query):
    if not valid_query(query):raise ValueError("Invalid matrix query")
    ta=query.tamil
    label=("**உள்ளமைந்த அணி கணக்கீடு.** AI மாதிரியோ இணையத் தேடலோ பயன்படுத்தப்படவில்லை." if ta else
           "**Built-in exact matrix calculator.** No model or external internet lookup was used.")
    unsupported=("2×2 அல்லது 3×3 சதுர அணியை மட்டும் எண்களுடன் உள்ளிடுங்கள். உதாரணம்: `அணிக்கோவையைக் கணக்கிடு: [[1,2],[3,4]]`. முழு எண்கள், முடிவுறும் தசம எண்கள், பின்னங்கள் (1/2) மட்டுமே; பிற செயல்பாடுகள், கோப்புகள் அல்லது அளவு மீறிய உள்ளீடு ஆதரிக்கப்படவில்லை. விடை ஊகிக்கப்படவில்லை." if ta else
                 "Enter one literal 2×2 or 3×3 square matrix, e.g. `Find the determinant of [[1,2],[3,4]]`. Use signed integers, finite decimals or fractions such as 1/2 only. Other expressions, file input, dimensions and oversized calculations are unsupported. No answer was guessed.")
    try:
        a=matrix_literal(query.expression)
        r=calculate(query.expression,query.operation)
        lines=[label,("1. கொடுக்கப்பட்ட அணி: " if ta else "1. Given matrix: ")+f"`A = {_display(a)}`."]
        if len(a)==2:
            lines.append(("2. அணிக்கோவை: " if ta else "2. First-row cofactor expansion: ")+
                         f"`det(A) = ({_num(a[0][0])})×({_num(r.minors[0])}) − ({_num(a[0][1])})×({_num(r.minors[1])}) = {_num(r.determinant)}`.")
        else:
            details=[]
            for j,minor in enumerate(r.minors):
                cols=[c for c in range(3) if c!=j]
                b,c,d,e=(a[i][k] for i in (1,2) for k in cols)
                details.append(f"`M1{j+1} = ({_num(b)})×({_num(e)}) − ({_num(c)})×({_num(d)}) = {_num(minor)}`")
            lines.append(("2. முதல் வரிசையின் சிறு அணிக்கோவைகள்: " if ta else "2. First-row minors: ")+"; ".join(details)+
                         f".\n\n`det(A) = ({_num(a[0][0])})×({_num(r.minors[0])}) − ({_num(a[0][1])})×({_num(r.minors[1])}) + ({_num(a[0][2])})×({_num(r.minors[2])}) = {_num(r.determinant)}`.")
        lines.append("அனைத்து பெருக்கல் வரிசை விரிவாக்கத்திலும் அதே அணிக்கோவை உறுதிப்படுத்தப்பட்டது." if ta else
                     "The independent permutation expansion gives exactly the same determinant.")
        if query.operation=="determinant":
            lines.append(("**விடை:** " if ta else "**Answer:** ")+f"`det(A) = {_num(r.determinant)}`.")
        elif not r.determinant:
            lines.append("**தலைகீழ் அணி இல்லை:** அணிக்கோவை 0." if ta else "**No inverse:** the determinant is zero, so the matrix is singular.")
        else:
            ops=[]
            for action,i,j,factor in r.operations:
                if action=="swap":ops.append(f"R{i+1} ↔ R{j+1}")
                elif action=="divide":ops.append(f"R{i+1} ← R{i+1} / ({_num(factor)})")
                else:ops.append(f"R{i+1} ← R{i+1} − ({_num(factor)})×R{j+1}")
            lines.append(("3. [A | I] மீது வரிசைச் செயல்பாடுகள்: " if ta else "3. Apply these elementary row operations to [A | I]: ")+
                         ("; ".join(f"`{op}`" for op in ops) if ops else ("ஏற்கெனவே அலகு அணி." if ta else "Already the identity matrix.")))
            lines.append(("**விடை (தலைகீழ் அணி):** " if ta else "**Answer (inverse):** ")+f"`A⁻¹ = {_display(r.inverse)}`.")
            lines.append(("இரு பெருக்கல்களும் துல்லியமான அலகு அணியாகச் சரிபார்க்கப்பட்டன: " if ta else "Both products were verified exactly: ")+
                         f"`A×A⁻¹ = A⁻¹×A = {_display(_identity(len(a)))}`.")
        answer="\n\n".join(lines)
        if len(answer.encode("utf-8"))>MAX_ANSWER_BYTES:raise bounded.Unsupported
        return answer
    except (bounded.Unsupported,ValueError,ZeroDivisionError):
        return label+"\n\n"+unsupported
