"""Bounded, exact real-domain one-variable algebra; no evaluator or external I/O."""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
from math import gcd, isqrt, lcm
import re
import unicodedata

RECEIPT_PREFIX = "math:"
MAX_QUERY = 180
MAX_DIGITS = 12
MAX_TERMS = 16
MAX_BITS = 128
_SYMBOLS = str.maketrans({"−":"-", "×":"*", "÷":"/", "²":"^2", "³":"^3"})
_PREFIX = r"^(?:solve(?: for x)?(?:\s*:)?\s+|find x(?: in|:)?\s+|தீர்க்கவும்:\s*|தீர்க்கவும்\s+|கணக்கிடு:\s*|கணக்கிடு\s+)"
_SUFFIX = r"(?:\s+(?:step by step|என்பதைத் தீர்க்கவும்|என்பதை தீர்க்கவும்|தீர்க்கவும்|தீர்வு காண்க))$"
_MATH_CHARS = re.compile(r"[0-9a-z +\-*/^().=]+",re.ASCII)
_NUMBER = r"(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"
_VARIABLE = r"x(?:\s*(?:\^|\*\*)\s*(?P<power>[12]))?"
# A coefficient fraction beside x needs parentheses or an explicit ×. 1/2x
# is ambiguous; x/2 is a rational coefficient, never division by a variable.
_PATTERNS = (
    re.compile(rf"\(\s*(?P<num>{_NUMBER})\s*/\s*(?P<den>{_NUMBER})\s*\)\s*\*?\s*{_VARIABLE}"),
    re.compile(rf"(?P<num>{_NUMBER})\s*/\s*(?P<den>{_NUMBER})\s*\*\s*{_VARIABLE}"),
    re.compile(rf"(?P<num>{_NUMBER})\s*\*?\s*{_VARIABLE}"),
    re.compile(rf"{_VARIABLE}(?:\s*/\s*(?P<den>{_NUMBER}))?"),
    re.compile(rf"(?P<num>{_NUMBER})(?:\s*/\s*(?P<den>{_NUMBER}))?"),
)
ZERO = Fraction(0)
Vector = tuple[Fraction, Fraction, Fraction]

@dataclass(frozen=True)
class Query:
    tamil: bool
    expression: str


def parse(message):
    """Strict intent classifier only; invalid math-shaped commands clarify locally."""
    if not isinstance(message,str) or len(message)>MAX_QUERY or any(unicodedata.category(c)[0]=="C" for c in message):
        return None
    text=" ".join(unicodedata.normalize("NFC",message).lower().split()).rstrip("?!").strip()
    tamil=bool(re.search(r"[\u0b80-\u0bff]",text))
    # Strip a known exact command wrapper, not arbitrary prose.
    text,n=re.subn(_PREFIX,"",text,count=1)
    text,m=re.subn(_SUFFIX,"",text,count=1)
    explicit=bool(n or m)
    text=text.strip().translate(_SYMBOLS)
    if not text or not _MATH_CHARS.fullmatch(text) or re.search(r"[a-z]{2,}",text):return None
    # A numeric calculator's trailing "=" is punctuation, not an equation.
    # Require a real two-sided equality for explicit *variable-free* math;
    # retain legacy standalone "3 x 4 =" or "2 x 3 x 4 + 1" multiplication.
    sides=text.split("=")
    real_equality=(len(sides)==2 and all(re.search(r"[0-9a-z]",side) for side in sides))
    numeric_form=re.sub(r"([0-9.)]) *\bx\b *(?=(?:[+-] *)*[0-9.(])",r"\1*",text)
    if not real_equality and not re.search(r"[a-z]",numeric_form):return None
    if explicit:
        if "=" not in text and not re.search(r"x.*[+*/^\-]|[+*/^\-].*x",text):return None
    elif not ("x" in text and "=" in text and re.search(r"[+*/^\-]\s*x|x\s*[+*/^\-]|[0-9]\s*x",text)):
        # Bare x=3 can be a coding assignment; ordinary numeric expressions
        # and equations without a variable stay on their existing path.
        return None
    return Query(tamil,text)


class Unsupported(ValueError):
    pass


def _limit(value):
    if max(value.numerator.bit_length(),value.denominator.bit_length())>MAX_BITS:
        raise Unsupported
    return value


def _literal(raw):
    if len(raw.replace(".",""))>MAX_DIGITS:raise Unsupported
    return Fraction(raw)


def _term(raw):
    for pattern in _PATTERNS:
        match=pattern.fullmatch(raw.strip())
        if not match:continue
        fields=match.groupdict()
        coeff=_literal(fields["num"]) if fields.get("num") else Fraction(1)
        if fields.get("den"):
            denominator=_literal(fields["den"])
            if not denominator:raise Unsupported
            coeff/=denominator
        degree=(int(fields.get("power") or 1) if "x" in raw else 0)
        return degree,_limit(coeff)
    raise Unsupported


def _side(text):
    text=text.strip()
    if not text:raise Unsupported
    pieces=re.split(r"([+-])",text)
    sign=1
    if not pieces[0].strip():
        if len(pieces)<3:raise Unsupported
        sign=-1 if pieces[1]=="-" else 1
        pieces=pieces[2:]
    total=[ZERO,ZERO,ZERO]
    count=0
    for i in range(0,len(pieces),2):
        raw=pieces[i].strip()
        if not raw:raise Unsupported
        degree,value=_term(raw)
        total[degree]=_limit(total[degree]+sign*value)
        count+=1
        if count>MAX_TERMS:raise Unsupported
        if i+1<len(pieces):sign=-1 if pieces[i+1]=="-" else 1
    return tuple(total),count


def _equation(expression):
    if expression.count("=")!=1:raise Unsupported
    left,right=expression.split("=")
    lhs,n=_side(left);rhs,m=_side(right)
    if n+m>MAX_TERMS:raise Unsupported
    coefficients=tuple(_limit(a-b) for a,b in zip(lhs,rhs))
    multiple=lcm(*(v.denominator for v in coefficients))
    integer=tuple(int(v*multiple) for v in coefficients)
    divisor=gcd(*integer) or 1
    integer=tuple(v//divisor for v in integer)
    if next((v for v in reversed(integer) if v),1)<0:
        integer=tuple(-v for v in integer)
    if any(abs(v).bit_length()>MAX_BITS for v in integer):raise Unsupported
    # Normalize only by a non-zero scale; verify exact equivalence of all
    # coefficients, even after cancellations across the two original sides.
    pivot=next((i for i,v in enumerate(integer) if v),None)
    if pivot is not None:
        scale=coefficients[pivot]/integer[pivot]
        if not scale or any(old!=scale*new for old,new in zip(coefficients,integer)):
            raise ArithmeticError("Normalization failed")
    elif any(coefficients):
        raise ArithmeticError("Normalization failed")
    return lhs,rhs,coefficients,integer


def _format(value):
    value=Fraction(value)
    return str(value.numerator) if value.denominator==1 else f"{value.numerator}/{value.denominator}"


def _poly(vector):
    out=[]
    for degree in (2,1,0):
        v=Fraction(vector[degree])
        if not v:continue
        tag=("x²" if degree==2 else "x") if degree else ""
        mag=abs(v)
        literal="" if tag and mag==1 else _format(mag)
        if tag and mag.denominator!=1:literal=f"({literal})"
        term=literal+tag
        if not out:out.append(("−" if v<0 else "")+term)
        else:out.append((" − " if v<0 else " + ")+term)
    return "".join(out) or "0"


def _value(vector,x):
    c,b,a=vector
    return (a*x+b)*x+c


def _verified(lhs,rhs,root):
    left,right=_value(lhs,root),_value(rhs,root)
    if left!=right:raise ArithmeticError("Substitution failed")
    return _format(left)


def _radical_value(vector,p,q,d):
    """Exact coefficients of 1 and sqrt(D) after substituting p+q*sqrt(D)."""
    c,b,a=vector
    return a*(p*p+q*q*d)+b*p+c, a*2*p*q+b*q


def _rounded(value):
    with localcontext() as ctx:
        ctx.prec=200
        return format(Decimal(value.numerator)/Decimal(value.denominator),".12g")


def _approx_interval(b,a,d,sign):
    # Exact rational enclosing bounds for sqrt(D), with 120 fractional
    # decimal places. Only show ~12 significant digits when both enclosing
    # endpoints agree after rounding. No floating-point equality assumption.
    scale=10**120
    floor=isqrt(d*scale*scale)
    lo,hi=Fraction(floor,scale),Fraction(floor+1,scale)
    if not lo*lo<d<hi*hi:raise ArithmeticError("Radical enclosure failed")
    endpoints=[Fraction(-b,2*a)+sign*s/(2*a) for s in (lo,hi)]
    values=[_rounded(v) for v in endpoints]
    return values[0] if values[0]==values[1] else None


def solve(query):
    """Return localized worked exact answer or honest unsupported clarification."""
    if not isinstance(query,Query):raise ValueError("Invalid algebra query")
    ta=query.tamil
    label=("**உள்ளமைந்த இயற்கணிதக் கணக்கிடல் (மெய்யெண் தீர்வுகள்).** AI மாதிரி அல்லது இணையத் தேடல் பயன்படுத்தப்படவில்லை."
           if ta else "**Built-in algebra calculator (real-number solutions).** No model or external internet lookup was used.")
    try:
        lhs,rhs,raw,coeff=_equation(query.expression)
        c,b,a=coeff
        lines=[label]
        lines.append(("1. இரு பக்கங்களையும் ஒருபக்கத்திற்கு மாற்றுக: " if ta else "1. Collect like terms on one side: ")+f"`{_poly(raw)} = 0`.")
        if a and tuple(raw)!=coeff:
            lines.append(("   பொதுக் காரணியால் எளிமைப்படுத்துக: " if ta else "   Clear denominators and simplify: ")+f"`{_poly(coeff)} = 0`.")
        if not a and not b:
            if not c:
                lines.append(("2. `0 = 0` என்பதால் எல்லா மெய்யெண்களும் தீர்வுகள். இரு பக்கங்களின் கெழுக்கள் சமம்." if ta else "2. `0 = 0`: both original sides have equal coefficients, so **every real x is a solution**."))
            else:
                lines.append(("2. பூஜ்ஜியமல்லாத மாறிலி பூஜ்ஜியத்திற்கு சமமாகாது. தீர்வு இல்லை." if ta else "2. A nonzero constant cannot equal zero. **No solution**."))
        elif not a:
            root=Fraction(-c,b)
            check=_verified(lhs,rhs,root)
            raw_c,raw_b,_=raw
            isolate=("2. மாறியைத் தனியாக்குக: " if ta else "2. Isolate x: ")+f"`{_poly((0,raw_b,0))} = {_format(-raw_c)}`."
            if raw_b!=1:
                isolate+=(" இரு பக்கங்களையும் வகுக்கவும் " if ta else " Divide both sides by ")+f"`{_format(raw_b)}` → `x = {_format(root)}`."
            lines.extend([isolate,
                          ("3. மூலச் சமன்பாட்டில் சரிபார்ப்பு: " if ta else "3. Check by substitution into the original equation: ")+f"`LHS = {check}, RHS = {check}`.",
                          ("**விடை:** " if ta else "**Answer:** ")+f"`x = {_format(root)}`."])
        else:
            d=b*b-4*a*c
            lines.append(("2. பாகுபாட்டெண் D: " if ta else "2. Discriminant D: ")+f"`D = ({b})² − 4×{a}×({c}) = {d}`.")
            if d<0:
                lines.append(("3. D < 0; **மெய்யெண் தீர்வு இல்லை.** சிக்கலெண் தீர்வுகள் இங்கு கணக்கிடப்படவில்லை." if ta else "3. D < 0: **no real solution**. Complex roots are not calculated here."))
            else:
                square=isqrt(d)
                lines.append(("3. இருபடிச் சமன்பாட்டுச் சூத்திரம்: " if ta else "3. Quadratic formula: ")+"`x = (−b ± √D)/(2a)`.")
                if square*square==d:
                    roots=sorted({Fraction(-b-square,2*a),Fraction(-b+square,2*a)})
                    values=[_verified(lhs,rhs,x) for x in roots]
                    lines.append(("4. மூலச் சமன்பாட்டில் சரிபார்ப்பு: " if ta else "4. Check each root in the original equation: ")+("; ".join(f"`x = {_format(x)}: LHS = {v}, RHS = {v}`" for x,v in zip(roots,values)))+".")
                    if d==0:lines.append("D = 0: "+("இரட்டை வேர்." if ta else "repeated root."))
                    lines.append(("**விடை:** " if ta else "**Answer:** ")+", ".join(f"`x = {_format(x)}`" for x in roots)+".")
                else:
                    exact=f"({-b} ± √{d})/{2*a}"
                    # Identity is exact for the normalized polynomial and,
                    # by verified nonzero scaling, for the original equality.
                    p=Fraction(-b,2*a)
                    for sign in (-1,1):
                        q=Fraction(sign,2*a)
                        if _radical_value(lhs,p,q,d)!=_radical_value(rhs,p,q,d):
                            raise ArithmeticError("Radical substitution failed")
                    lines.append(("4. மூலச் சமன்பாட்டில் துல்லியமாகச் சரிபார்த்தல்: " if ta else "4. Exact substitution into the original equation: ")+
                                 "`4a(ax² + bx + c) = (2ax + b)² − D`; "+
                                 ("இரு வேர்களுக்கும் வலப்பக்கம் 0; மூலச் சமன்பாட்டின் இரு பக்கங்களும் துல்லியமாகச் சமம்." if ta else "substituting either root makes the right side zero. Both original sides match exactly, using rational and radical coefficients."))
                    lines.append(("**துல்லியமான விடை:** " if ta else "**Exact answer:** ")+f"`x = {exact}`.")
                    approx=[_approx_interval(b,a,d,sign) for sign in (-1,1)]
                    if all(v is not None for v in approx):
                        lines.append(("தோராய மதிப்புகள் (அதிகபட்சம் 12 முக்கிய இலக்கங்கள்): " if ta else "Approximate roots (up to 12 significant digits): ")+", ".join(f"`x ≈ {v}`" for v in approx)+".")
        return "\n\n".join(lines)
    except (Unsupported,ValueError,ZeroDivisionError):
        return label+"\n\n"+("ஒரு மாறி x கொண்ட, 1 அல்லது 2 படியுள்ள ஒரே சமன்பாட்டை எழுதுங்கள். உதாரணம்: `2x+5=13` அல்லது `x²−5x+6=0`. தெளிவான பின்னங்களுக்கு `(1/2)x` அல்லது `x/2` பயன்படுத்துங்கள். மாறியால் வகுத்தல், பிற மாறிகள், உயர்படி, பொதுவான அடைப்புக்குறிகள், மிகப் பெரிய எண்கள் இங்கு ஆதரிக்கப்படவில்லை. விடையை ஊகிக்கவில்லை."
            if ta else "Enter one equation in x of degree at most two, such as `2x+5=13` or `x²−5x+6=0`. Write fractional coefficients as `(1/2)x` or `x/2`. Variable denominators, other variables, higher powers, general parentheses and oversized numbers are not supported here. No answer was guessed.")
    except ArithmeticError:
        return label+"\n\n"+("விடையைச் சரிபார்க்க முடியவில்லை. ஆதரிக்கப்படும் சிறிய சமன்பாட்டை முயலுங்கள்." if ta else "Could not verify the solution. Try a smaller supported equation.")
