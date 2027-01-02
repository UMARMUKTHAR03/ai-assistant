"""Closed exact indefinite antiderivative of a bounded rational polynomial."""
from dataclasses import dataclass
from fractions import Fraction
import re
import unicodedata
from backend import polynomial_derivative as parser

RECEIPT_PREFIX = "integral:"
MAX_QUERY = parser.MAX_QUERY
MAX_ANSWER_BYTES = parser.MAX_ANSWER_BYTES
MAX_OUTPUT_DEGREE = parser.MAX_DEGREE + 1
ZERO = Fraction(0)
_EN = re.compile(r"^integrate(?:\s*:\s*|\s+|$)", re.ASCII | re.IGNORECASE)
_TA = re.compile(r"^தொகையிடு:\s*")
# All these integral-specific forms are refusal-only. The finite polynomial
# parser never consumes bounds, differential symbols, general methods or ∫.
_UNSUPPORTED = re.compile(r"^(?:[∫∬∭∮]|d[xyzt](?=$|\s*[+*/^().=]|\s+(?:with respect to|from)\b)|from\s+[xXyYzZtT]\s*=\s*[+\-−]?\s*[0-9.]|(?:from\s+|(?:[+\-−]?\s*[0-9]+(?:\.[0-9]+)?|[xXyYzZtT])\s+(?:from|to)\s+)[+\-−]?\s*[0-9.]|(?:[+\-−]\s*)?(?:(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)\s*\*?\s*)?[xXyYzZtT]\s+d[xyzt]\b|[0-9]+(?:\.[0-9]+)?\s+d[xyzt]\b|(?:by parts|by substitution|using substitution)\b|[xXyYzZtT]\s+(?:by parts|by substitution|using substitution)\b)", re.ASCII | re.IGNORECASE)
# Refusal-only near matches with explicit, bounded-shaped notation. These
# do not add accepted polynomial syntax (bounds, d x or methods never parse).
_SINGLE_VAR = r"(?:[+\-−]\s*)?(?:(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)\s*\*?\s*)?[xXyYzZtT]"
_BOUND = r"[+\-−]?\s*(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+|[A-Za-zα-ωΑ-Ω])"
_NOTATION = re.compile(
    rf"^(?:(?:{_SINGLE_VAR}\s+)?(?:from\s+{_BOUND}\s+to\s+{_BOUND}|over\s+(?:\[\s*{_BOUND}\s*,\s*{_BOUND}\s*\]|{_BOUND}\s+to\s+{_BOUND}))(?=$|\s|[+*/^().,;=\-−])"
    rf"|{_SINGLE_VAR}\s*d\s*[xXyYzZtTα-ωΑ-Ω](?=$|\s*(?:[+*/^().,;=\-−]|(?:with respect to|from|and|then|step by step|over)\b))"
    rf"|(?:{_SINGLE_VAR}\s+)?(?:by|using)\s+u-substitution\b)",
    re.ASCII | re.IGNORECASE,
)
# Clear ordinary software integration involving a file/function is different
# from an attached mathematical polynomial; no broad generic 'with' exclusion.
_SOFTWARE = re.compile(r"\b(?:into|with)\s+(?:(?:this|the|my|our|your|existing)\s+)?(?:app|application|project|repo|repository|system|website|codebase|api|github|chattpg)\b", re.ASCII | re.IGNORECASE)
_SOFTWARE_FUNCTION = re.compile(r"^(?:(?:this|the|my|selected)\s+)?function\b", re.ASCII | re.IGNORECASE)


@dataclass(frozen=True)
class Query:
    tamil: bool
    expression: str


@dataclass(frozen=True)
class AntiderivativeTerm:
    coefficient: Fraction
    degree: int


def _wrapper(text):
    tamil = _TA.match(text)
    if tamil:
        return True,text[tamil.end():]
    # Clear bare notation, but never strip it or silently interpret dx/bounds.
    if text.startswith(("∫","∬","∭","∮")):
        return False,text
    english = _EN.match(text)
    if not english:
        return None
    rest = text[english.end():].strip()
    if not rest or _UNSUPPORTED.match(rest) or _NOTATION.match(rest):
        return False,rest
    if (parser._FILE_REFERENCE.match(rest) or _SOFTWARE_FUNCTION.match(rest)) and _SOFTWARE.search(rest):
        return None
    # Reuse the independently reviewed mathematical/attached-reference
    # candidate classifier for refusal detection only. No derivative execution.
    if parser.matches("Differentiate "+rest):
        return False,rest
    return None


def matches(message):
    if type(message) is not str:
        return False
    prefix=" ".join(message.lstrip()[:MAX_QUERY+1].split())
    # Controls may obscure a visible imperative; only classify for refusal.
    # parse() separately refuses the original raw input.
    for replacement in ("", " "):
        candidate="".join(replacement if unicodedata.category(c)[0]=="C" else c for c in prefix)
        if _wrapper(candidate.strip()) is not None:
            return True
    return False


def parse(message):
    if (type(message) is not str or not 1<=len(message)<=MAX_QUERY
            or any(unicodedata.category(c)[0]=="C" for c in message)):
        return None
    wrapper=_wrapper(" ".join(message.strip().split()))
    if wrapper is None:
        return None
    tamil,expression=wrapper
    expression=re.sub(r"\s+step by step$","",expression,count=1,flags=re.ASCII|re.IGNORECASE)
    expression=re.sub(r"\s+(?i:with respect to) x$","",expression,count=1,flags=re.ASCII)
    return Query(tamil,expression.strip().translate(parser._SYMBOLS))


def antiderivative(expression):
    """Original terms, primitive terms, collected P and verified 10-slot Q."""
    # The derivative's finite parser is immutable: same exact coercion,
    # variable, degrees 0–8, signed term/number/bit bounds. Nothing else parses.
    source=parser.terms(expression)
    polynomial=[ZERO]*(parser.MAX_DEGREE+1)
    result=[ZERO]*(MAX_OUTPUT_DEGREE+1)
    primitive=[]
    for item in source:
        polynomial[item.degree]=parser._add(polynomial[item.degree],item.coefficient)
        degree=item.degree+1
        coefficient=parser._fraction(item.coefficient.numerator,
                                     parser._int_limit(item.coefficient.denominator*degree))
        primitive.append(AntiderivativeTerm(coefficient,degree))
        result[degree]=parser._add(result[degree],coefficient)
    # Differentiate the collected primitive independently, preserving the
    # structural constant 0. Degree 9 must be included, not silently truncated.
    checked=tuple(parser._fraction(parser._int_limit(result[k+1].numerator*(k+1)),result[k+1].denominator)
                  for k in range(parser.MAX_DEGREE+1))
    if result[0]!=ZERO or checked!=tuple(polynomial):
        raise ArithmeticError("Antiderivative coefficient identity failed")
    return source,tuple(primitive),tuple(polynomial),tuple(result)


def _poly(vector):
    # Explicit degree 9 (and original vector degree 8). Do not use the
    # derivative's degree-8-only formatter.
    parts=[]
    for degree in range(len(vector)-1,-1,-1):
        value=vector[degree]
        if not value:
            continue
        term=parser._monomial(abs(value),degree)
        parts.append((" − " if value<0 else " + ")+term if parts else ("−" if value<0 else "")+term)
    return "".join(parts) or "0"


def solve(query):
    if type(query) is not Query or type(query.tamil) is not bool or type(query.expression) is not str:
        raise ValueError("Invalid polynomial integral query")
    ta=query.tamil
    label=("**உள்ளமைந்த பல்லுறுப்புக்கோவை தொகையிடல் (x-இன் வரம்பற்ற தொகையீடு).** AI மாதிரி அல்லது இணையத் தேடல் பயன்படுத்தப்படவில்லை."
           if ta else "**Built-in polynomial integration (indefinite integral in x).** No model or external internet lookup was used.")
    unsupported=("x மட்டும் கொண்ட, 0 முதல் 8 வரை முழு அடுக்கு உள்ள பல்லுறுப்புக்கோவையை எழுதுங்கள். உதாரணம்: `தொகையிடு: 3x^2 - 4x + 5`. பின்னங்களுக்கு `(1/2)x`, `1/2*x` அல்லது `x/2` பயன்படுத்துங்கள். வரம்புகள், dx/dy, செயல்பாடுகள், மாறியால் வகுத்தல், பல மாறிகள், பொதுவான அடைப்புக்குறிகள், சமன்பாடுகள், உயர்படி/பின்ன அடுக்கு அல்லது அளவு மீறிய உள்ளீடு இங்கு ஆதரிக்கப்படவில்லை. விடையை ஊகிக்கவில்லை."
                 if ta else "Enter a polynomial in lowercase x with integer powers 0–8, such as `Integrate 3x^2 - 4x + 5`. Use `(1/2)x`, `1/2*x` or `x/2` for fractions. Integral symbols, definite bounds, written dx/dy, functions, general products, variable denominators, other variables, negative/fractional/higher exponents, equations and oversized input are not supported. No answer was guessed.")
    try:
        source,primitive,original,result=antiderivative(query.expression)
        lines=[label,("1. ஒவ்வொரு உறுப்புக்கும் விதி: " if ta else "1. Apply the power rule to each source term: ")+"`∫ ax^n dx = a/(n+1)·x^(n+1)` (n ≥ 0). "+("தொகையீட்டு மாறிலி இறுதியில் ஒருமுறை சேர்க்கப்படுகிறது." if ta else "Add the constant of integration once at the end.")]
        for index,(item,term) in enumerate(zip(source,primitive),1):
            before=parser._monomial(item.coefficient,item.degree,variable=item.variable)
            after=parser._monomial(term.coefficient,term.degree)
            lines.append(f"   {index}. `∫ ({before}) dx` → `({parser._num(item.coefficient)})/{term.degree}·x^{term.degree}` = `{after}`.")
        lines.append(("2. ஒரே அடுக்குள்ள உறுப்புகளைச் சேர்க்கவும்: " if ta else "2. Collect like powers: ")+f"`{_poly(result)}`.")
        lines.append(("3. முதல் வகைக்கெழுவால் சரிபார்ப்பு: " if ta else "3. Differentiate to check exactly: ")+f"`(k+1)·Q[k+1] = P[k]`; `P(x) = {_poly(original)}`. "+("அனைத்து கெழுக்களும் துல்லியமாகப் பொருந்துகின்றன." if ta else "Every original rational coefficient matches.") )
        final=(_poly(result)+" + C") if any(result) else "C"
        lines.append(("**தொகையீடு:** " if ta else "**Integral:** ")+f"`{final}`. "+("C ஒரு விருப்ப மாறிலி." if ta else "C is an arbitrary constant.") )
        answer="\n\n".join(lines)
        if len(answer.encode('utf-8'))>MAX_ANSWER_BYTES:
            raise parser.Unsupported
        return answer
    except (parser.Unsupported,ValueError,ZeroDivisionError):
        return label+'\n\n'+unsupported
    except ArithmeticError:
        return label+'\n\n'+("விடையைச் சரிபார்க்க முடியவில்லை. ஆதரிக்கப்படும் சிறிய பல்லுறுப்புக்கோவையை முயலுங்கள்." if ta else "Could not verify the antiderivative. Try a smaller supported polynomial.")
