"""Closed exact two-variable linear equations, no evaluator, provider or I/O."""
from dataclasses import dataclass
from fractions import Fraction
import re
import unicodedata
from backend import polynomial_derivative as bounded

RECEIPT_PREFIX = "system:"
MAX_QUERY = bounded.MAX_QUERY
MAX_ANSWER_BYTES = bounded.MAX_ANSWER_BYTES
ZERO = Fraction(0)
_EN_EXPLICIT = re.compile(r"^solve\s+(?:(?:these\s+)?simultaneous(?:\s+linear)?\s+equations|(?:two-variable|two variable)\s+linear\s+equations|(?:the|this)\s+system\s+of\s+(?:linear\s+)?equations)(?:\s*:\s*|\s+|$)", re.ASCII|re.IGNORECASE)
_EN_SYSTEM = re.compile(r"^solve\s+(?:the|this)\s+system(?:\s*:\s*|\s+|$)", re.ASCII|re.IGNORECASE)
_TA = re.compile(r"^சமன்பாட்டுத் தொகுப்பைத் தீர்க்கவும்:\s*")
# Clear ordinary requests to learn a software method are not an exact
# system; explicit attached mathematical equations need typed clarification.
_SOFTWARE = re.compile(r"^(?:in|using|with)\s+(?:python|javascript|sympy|numpy|matlab|excel|code)\b",re.ASCII|re.IGNORECASE)
_FILE_REFERENCE = re.compile(r"^solve\s+(?:(?:the|this)\s+)?(?:attached|selected)\s+(?:system\s+of\s+(?:linear\s+)?equations|simultaneous(?:\s+linear)?\s+equations|(?:two-variable\s+)?linear\s+equations)(?=$|[:,.!? ]).*$",re.ASCII|re.IGNORECASE)

_MATH_START = re.compile(r"^(?:[+\-−]\s*)?(?:[0-9.(]|[xyztXYZT](?: *[xyztXYZT])?(?=$|\s*[+\-−*/×÷^²³=;])|[α-ωΑ-Ω](?=$|\s*[+\-−*/×÷^²³=;])|(?:sin|cos|tan|sqrt|log)\s*(?:\(|[xy]\b))",re.ASCII|re.IGNORECASE)
_SYMBOLS = str.maketrans({"−":"-", "×":"*", "÷":"/"})
_NUMBER = r"(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"
_VAR = r"(?P<var>[xy])"
_PATTERNS = (
    re.compile(rf"\(\s*(?P<num>{_NUMBER})\s*/\s*(?P<den>{_NUMBER})\s*\)\s*\*?\s*{_VAR}",re.ASCII),
    re.compile(rf"(?P<num>{_NUMBER})\s*/\s*(?P<den>{_NUMBER})\s*\*\s*{_VAR}",re.ASCII),
    re.compile(rf"(?P<num>{_NUMBER})\s*\*?\s*{_VAR}",re.ASCII),
    re.compile(rf"{_VAR}(?:\s*/\s*(?P<den>{_NUMBER}))?",re.ASCII),
    re.compile(rf"(?P<num>{_NUMBER})(?:\s*/\s*(?P<den>{_NUMBER}))?",re.ASCII),
)
Vector = tuple[Fraction,Fraction,Fraction]

@dataclass(frozen=True)
class Query:
    tamil: bool
    expression: str

@dataclass(frozen=True)
class Equation:
    # Original two sides ordered (x coefficient, y coefficient, constant).
    lhs: Vector
    rhs: Vector
    row: Vector  # ax + by = c

@dataclass(frozen=True)
class Solution:
    kind: str
    equations: tuple[Equation,Equation]
    determinant: Fraction
    dx: Fraction
    dy: Fraction
    base: tuple[Fraction,Fraction] | None = None
    direction: tuple[Fraction,Fraction] | None = None
    contradiction: tuple[str,Fraction] | None = None
    checks: tuple[Fraction,Fraction] | None = None

def _wrapper(text):
    tamil=_TA.match(text)
    if tamil:return True,text[tamil.end():]
    if _FILE_REFERENCE.match(text):return False,""
    explicit=_EN_EXPLICIT.match(text)
    if explicit:
        rest=text[explicit.end():]
        if _SOFTWARE.match(rest.strip()) and "=" not in rest:return None
        return False,rest
    system=_EN_SYSTEM.match(text)
    if not system:return None
    rest=text[system.end():].strip()
    if not rest or _MATH_START.match(rest):
        return False,rest
    return None

def matches(message):
    # Recognize explicit math-shaped wrappers even when a raw input is
    # unsupported. This is a refusal/recipient decision, never computation.
    if type(message) is not str:return False
    prefix=" ".join(message.lstrip()[:MAX_QUERY+1].split())
    for replacement in (""," "):
        candidate="".join(replacement if unicodedata.category(c)[0]=="C" else c for c in prefix)
        if _wrapper(candidate.strip()) is not None:return True
    return False

def parse(message):
    if (type(message) is not str or not 1<=len(message)<=MAX_QUERY or
        any(unicodedata.category(c)[0]=="C" for c in message)):
        return None
    wrapper=_wrapper(message.strip())
    if wrapper is None:return None
    tamil,expression=wrapper
    expression=re.sub(r"\s+step by step$","",expression,count=1,flags=re.ASCII|re.IGNORECASE)
    return Query(tamil,expression.strip().translate(_SYMBOLS))

def valid_query(query):
    return (type(query) is Query and type(query.tamil) is bool and type(query.expression) is str and
            len(query.expression)<=MAX_QUERY and not any(unicodedata.category(c)[0]=="C" for c in query.expression))

def _mul(a,b):
    return bounded._fraction(bounded._int_limit(a.numerator*b.numerator),
                             bounded._int_limit(a.denominator*b.denominator))

def _div(a,b):
    return bounded._fraction(bounded._int_limit(a.numerator*b.denominator),
                             bounded._int_limit(a.denominator*b.numerator))

def _sub(a,b):return bounded._add(a,-b)

def _term(raw,sign):
    for pattern in _PATTERNS:
        m=pattern.fullmatch(raw.strip())
        if not m:continue
        f=m.groupdict()
        n=bounded._literal(f["num"]) if f.get("num") else Fraction(1)
        if f.get("den"):n=_div(n,bounded._literal(f["den"]))
        var=f.get("var")
        return 0 if var=="x" else 1 if var=="y" else 2,bounded._scale(n,sign)
    raise bounded.Unsupported

def _side(text):
    text=text.strip()
    if not text or not re.fullmatch(r"[0-9xy +\-*/().]+",text,re.ASCII):raise bounded.Unsupported
    pieces=re.split(r"([+-])",text);sign=1
    if not pieces[0].strip():
        if len(pieces)<3:raise bounded.Unsupported
        sign=-1 if pieces[1]=="-" else 1;pieces=pieces[2:]
    count=(len(pieces)+1)//2
    if count>bounded.MAX_TERMS:raise bounded.Unsupported
    row=[ZERO,ZERO,ZERO]
    for i in range(0,len(pieces),2):
        index,value=_term(pieces[i],sign)
        row[index]=bounded._add(row[index],value)
        if i+1<len(pieces):sign=-1 if pieces[i+1]=="-" else 1
    return tuple(row),count

def _equation(expression):
    if expression.count("=")!=1:raise bounded.Unsupported
    left,right=expression.split("=");lhs,n=_side(left);rhs,m=_side(right)
    if n+m>bounded.MAX_TERMS:raise bounded.Unsupported
    row=(_sub(lhs[0],rhs[0]),_sub(lhs[1],rhs[1]),_sub(rhs[2],lhs[2]))
    # Explicit independent coefficient identity for moving each original term.
    if row!=(lhs[0]-rhs[0],lhs[1]-rhs[1],rhs[2]-lhs[2]):
        raise ArithmeticError("Equation equivalence failed")
    return Equation(lhs,rhs,row)

def _det(a,b,c,d):return _sub(_mul(a,d),_mul(b,c))
def _linear(a,b,point):return bounded._add(_mul(a,point[0]),_mul(b,point[1]))
def _evaluate(side,point):return bounded._add(_linear(side[0],side[1],point),side[2])

def _substitute(equations,point):
    checked=[]
    for equation in equations:
        left=_evaluate(equation.lhs,point);right=_evaluate(equation.rhs,point)
        if left!=right or _linear(*equation.row[:2],point)!=equation.row[2]:
            raise ArithmeticError("Original equation substitution failed")
        checked.append(left)
    return tuple(checked)

def solve_system(expression):
    """Two literal linear equations, exact rank and bounded rational solution."""
    if type(expression) is not str or not 1<=len(expression)<=MAX_QUERY or expression.count(";")!=1:
        raise bounded.Unsupported
    equations=tuple(_equation(e) for e in expression.split(";"))
    (a,b,c),(d,e,f)=(q.row for q in equations)
    determinant=_det(a,b,d,e);dx=_det(c,b,f,e);dy=_det(a,c,d,f)
    if determinant:
        point=(_div(dx,determinant),_div(dy,determinant))
        return Solution("unique",equations,determinant,dx,dy,base=point,checks=_substitute(equations,point))
    for i,(p,q,r) in enumerate((equations[0].row,equations[1].row),1):
        if p==q==ZERO and r:
            return Solution("none",equations,determinant,dx,dy,contradiction=(f"E{i}",r))
    # When D is zero, either augmented minor is the exact constant in a
    # zero-left-side linear combination of the two normalized equations.
    if dy:
        return Solution("none",equations,determinant,dx,dy,contradiction=(f"({_num(a)})×E2 − ({_num(d)})×E1",dy))
    if dx:
        return Solution("none",equations,determinant,dx,dy,contradiction=(f"({_num(e)})×E1 − ({_num(b)})×E2",dx))
    if a==b==d==e==ZERO:
        if c!=ZERO or f!=ZERO:raise ArithmeticError("Rank-zero consistency failed")
        return Solution("all",equations,determinant,dx,dy)
    p,q,r=next(row for row in (equations[0].row,equations[1].row) if row[0] or row[1])
    if p:
        point=(_div(r,p),ZERO);direction=(_div(-q,p),Fraction(1))
    else:
        point=(ZERO,_div(r,q));direction=(Fraction(1),ZERO)
    checks=_substitute(equations,point)
    # Verify coefficient of the free parameter in BOTH original equations,
    # plus the particular solution. This proves every real parameter works.
    for equation in equations:
        if _linear(*equation.lhs[:2],direction)!=_linear(*equation.rhs[:2],direction) or _linear(*equation.row[:2],direction)!=ZERO:
            raise ArithmeticError("Free-parameter coefficient equivalence failed")
    return Solution("infinite",equations,determinant,dx,dy,base=point,direction=direction,checks=checks)

def _num(n):return bounded._num(n)

def _form(terms):
    out=[]
    for coeff,var in terms:
        if not coeff:continue
        mag=abs(coeff);part=("" if var and mag==1 else f"({_num(mag)})" if var and mag.denominator!=1 else _num(mag))+var
        out.append(("− " if coeff<0 else "+ ")+part if out else ("−" if coeff<0 else "")+part)
    return " ".join(out) or "0"

def _row(row):return _form(((row[0],"x"),(row[1],"y")))+" = "+_num(row[2])
def _affine(base,direction):return _form(((base,""),(direction,"t")))

def solve(query):
    if not valid_query(query):raise ValueError("Invalid simultaneous-equation request")
    ta=query.tamil
    label=("**உள்ளமைந்த இரு மாறி நேரியல் சமன்பாட்டுக் கணக்கிடல்.** AI மாதிரி அல்லது இணையத் தேடல் பயன்படுத்தப்படவில்லை."
           if ta else "**Built-in two-variable linear equations (real solutions).** No model or external internet lookup was used.")
    unsupported=("x, y மட்டும் கொண்ட இரண்டு நேரியல் சமன்பாடுகளை அரைப்புள்ளி (;) மூலம் பிரித்து எழுதுங்கள். உதாரணம்: `சமன்பாட்டுத் தொகுப்பைத் தீர்க்கவும்: 2x+y=5; x-y=1`. பின்னங்களுக்கு `(1/2)x`, `1/2*x`, `x/2` பயன்படுத்துங்கள். மாறிகளின் பெருக்கல், அடுக்குகள், செயல்பாடுகள், பிற மாறிகள், பொதுவான அடைப்புக்குறிகள் அல்லது அளவு மீறிய உள்ளீடு ஆதரிக்கப்படவில்லை. விடையை ஊகிக்கவில்லை."
                 if ta else "Enter exactly two linear equations in lowercase x and y separated by a semicolon, such as `Solve the system: 2x+y=5; x-y=1`. For fractions, use `(1/2)x`, `1/2*x` or `x/2`. Products of variables, powers, functions, other variables, general parentheses and oversized inputs are not supported. No answer was guessed.")
    try:
        result=solve_system(query.expression)
        lines=[label,("1. ஒரே மாறியின் உறுப்புகளைச் சேர்த்து இரு சமன்பாடுகளையும் எளிமைப்படுத்தவும்:" if ta else "1. Collect like terms on both original equations:")+
            f"\n   `E1: {_row(result.equations[0].row)}`\n   `E2: {_row(result.equations[1].row)}`."]
        a,b,c=result.equations[0].row;d,e,f=result.equations[1].row
        lines.append(("2. கெழுக்களின் அணிக்கோவைத் தீர்மானி: " if ta else "2. Calculate the coefficient determinant: ")+
                     f"`D = ({_num(a)})×({_num(e)}) − ({_num(b)})×({_num(d)}) = {_num(result.determinant)}`.")
        if result.kind=="unique":
            x,y=result.base;v1,v2=result.checks
            lines.append(("3. கிராமர் விதியைப் பயன்படுத்தவும்: " if ta else "3. Use Cramer's rule: ")+
                         f"`Dx = ({_num(c)})×({_num(e)}) − ({_num(b)})×({_num(f)}) = {_num(result.dx)}`; "
                         f"`Dy = ({_num(a)})×({_num(f)}) − ({_num(c)})×({_num(d)}) = {_num(result.dy)}`. "
                         f"`x = Dx/D = {_num(x)}`, `y = Dy/D = {_num(y)}`.")
            lines.append(("4. இரண்டு மூலச் சமன்பாடுகளிலும் துல்லியமாகச் சரிபார்ப்பு: " if ta else "4. Substitute in BOTH original equations: ")+
                         f"`E1: LHS = RHS = {_num(v1)}`; `E2: LHS = RHS = {_num(v2)}`.")
            lines.append(("**விடை (ஒரே தீர்வு):** " if ta else "**Answer (unique solution):** ")+f"`x = {_num(x)}`, `y = {_num(y)}`.")
        elif result.kind=="none":
            combination,constant=result.contradiction
            lines.append(("3. முரண்பாடு: " if ta else "3. The equations imply a contradiction: ")+f"`{combination}: 0 = {_num(constant)}`.")
            lines.append("**தீர்வு இல்லை.**" if ta else "**No solution.**")
        elif result.kind=="all":
            lines.append(("3. இரண்டு சமன்பாடுகளும் `0 = 0` ஆகின்றன. **அனைத்து மெய்யெண் (x, y) இணைகளும் தீர்வுகள்.**" if ta else
                          "3. Both equations reduce to `0 = 0`. **Every real pair (x, y) is a solution.**"))
        else:
            x,y=result.base;u,v=result.direction
            lines.append(("3. ஒரு சார்பற்ற சமன்பாடு மட்டுமே உள்ளது; t ஒரு விருப்ப மெய்யெண்." if ta else
                          "3. One independent equation remains; let t be any real number.")+f" `x = {_affine(x,u)}`, `y = {_affine(y,v)}`.")
            lines.append("4. இரண்டு மூலச் சமன்பாடுகளிலும் மாறிலி மற்றும் t கெழுக்கள் துல்லியமாகப் பொருந்துகின்றன." if ta else
                         "4. Both original equations have exactly equal constant and t coefficients after substitution.")
            lines.append("**எண்ணற்ற தீர்வுகள்.**" if ta else "**Infinitely many solutions.**")
        answer="\n\n".join(lines)
        if len(answer.encode("utf-8"))>MAX_ANSWER_BYTES:raise bounded.Unsupported
        return answer
    except (bounded.Unsupported,ValueError,ZeroDivisionError):
        return label+"\n\n"+unsupported
