"""Closed exact first derivative of one bounded rational polynomial; no evaluator."""
from dataclasses import dataclass
from fractions import Fraction
import re
import unicodedata

RECEIPT_PREFIX = "derivative:"
MAX_QUERY, MAX_TERMS, MAX_DIGITS, MAX_DEGREE = 180, 16, 12, 8
MAX_BITS, MAX_INTERMEDIATE_BITS, MAX_ANSWER_BYTES = 128, 256, 8192
ZERO = Fraction(0)
# Known math symbols only; never case-fold the expression or interpret code.
_SYMBOLS = str.maketrans({"−":"-", "×":"*", "÷":"/", **dict(zip("⁰¹²³⁴⁵⁶⁷⁸", ("^"+str(n) for n in range(9))))})
_EN = re.compile(r"^differentiate(?:\s*:\s*|\s+|$)", re.IGNORECASE | re.ASCII)
_TA = re.compile(r"^வகையிடு:\s*")
# Math-shaped imperative, including unsupported syntax for local refusal;
# comparative/explanatory prose is not an exact calculator command.
_MATH_LEAD = re.compile(r"^(?:[+\-−]\s*)?(?:\(|√|[A-Za-zα-ωΑ-ΩϑϕϖϱϵKſ](?=$|\s*[+\-−*/×÷^().=⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺′″‴])|[xXyYzZtT](?=\s+(?:with respect to|step by step|from first principles|and|then|at)\b)|[A-Za-z][A-Za-z0-9_]*\s*\(|(?:sin|cos|tan|cot|sec|csc|log|ln|sqrt|exp)\s+[A-Za-zα-ωΑ-ΩϑϕϖϱϵKſ])", re.ASCII)
_NUMERIC_LEAD = re.compile(r"^(?:[+\-−]\s*)?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", re.ASCII)
_NUMERIC_TAIL = re.compile(r"^(?:[+\-−*/×÷^().=⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺′″‴]|[A-Za-zα-ωΑ-ΩϑϕϖϱϵKſ](?=$|\s*[+\-−*/×÷^().=⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺′″‴])|[xXyYzZtT](?=\s+(?:with respect to|step by step|from first principles|and|then|at)\b)|[A-Za-z][A-Za-z0-9_]*\s*\(|(?:sin|cos|tan|cot|sec|csc|log|ln|sqrt|exp)\s+[A-Za-zα-ωΑ-ΩϑϕϖϱϵKſ]|(?:with respect to|step by step|from first principles|and|then|at)\b)", re.ASCII)
# Explicit Unicode mathematical shapes are refusal-only; the executable
# polynomial grammar below is unchanged. ASCII-only case folding is applied
# to candidate text, with Greek/special math glyphs explicitly enumerated.
_UNICODE_LEAD = re.compile(r"^(?:[+\-−]\s*)?(?:∂(?=\s*[A-Za-zα-ωΑ-Ωϑϕϖϱϵ])|[¼½¾⅐-⅟](?=$|\s*(?:[xX]|[+\-−*/×÷^().=]))|[α-ωΑ-Ωϑϕϖϱϵ]\s*[xX](?=$|\s*[+\-−*/×÷^().=⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺′″‴]))", re.ASCII)
_ASCII_FOLD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_MATH_REFERENCE = re.compile(r"^(?:(?:this|the|my|selected)\s+(?:(?:attached|selected)\s+)?|(?:attached|selected)\s+)?(?:equation|polynomial|expression|function|derivative)\b", re.ASCII | re.IGNORECASE)
_FILE_REFERENCE = re.compile(r"^(?:(?:this|the|my|selected)\s+(?:(?:attached|selected)\s+)?|(?:attached|selected)\s+)(?:file|attachment|document|pdf|image|photo|spreadsheet|csv|tsv|xlsx|docx)\b", re.ASCII | re.IGNORECASE)
# Only a clearly comparative pair of reference nouns is an ordinary
# comparison. Do not exclude "from" globally: an explicitly mathematical
# operand or an attached polynomial from a file must still refuse locally.
_FROM_COMPARISON = re.compile(r"^(?:(?:this|the|my|selected)\s+(?:(?:attached|selected)\s+)?|(?:attached|selected)\s+)?(?:function\s+from\s+(?:(?:this|the|my|selected)\s+)?(?:method|procedure)\b|(?:image|photo)\s+from\s+(?:(?:this|the|my|selected|attached)\s+)?(?:reference\s+)?(?:image|photo|picture)\b)", re.ASCII | re.IGNORECASE)
_NUMBER = r"(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"
_VARIABLE = r"x(?:\s*(?:\^|\*\*)\s*(?P<power>[0-8]))?"
_PATTERNS = (
    re.compile(rf"\(\s*(?P<num>{_NUMBER})\s*/\s*(?P<den>{_NUMBER})\s*\)\s*\*?\s*{_VARIABLE}", re.ASCII),
    re.compile(rf"(?P<num>{_NUMBER})\s*/\s*(?P<den>{_NUMBER})\s*\*\s*{_VARIABLE}", re.ASCII),
    re.compile(rf"(?P<num>{_NUMBER})\s*\*?\s*{_VARIABLE}", re.ASCII),
    re.compile(rf"{_VARIABLE}(?:\s*/\s*(?P<den>{_NUMBER}))?", re.ASCII),
    re.compile(rf"(?P<num>{_NUMBER})(?:\s*/\s*(?P<den>{_NUMBER}))?", re.ASCII),
)

@dataclass(frozen=True)
class Query:
    tamil: bool
    expression: str

@dataclass(frozen=True)
class Term:
    coefficient: Fraction
    degree: int
    variable: bool

class Unsupported(ValueError):
    pass


def _wrapper(text):
    ta = _TA.match(text)
    if ta:
        return True, text[ta.end():]
    en = _EN.match(text)
    if not en:
        return None
    rest = text[en.end():].strip()
    folded=rest.translate(_ASCII_FOLD)
    numeric = _NUMERIC_LEAD.match(folded)
    if numeric:
        tail=folded[numeric.end():]
        if not tail or not tail[0].isspace() or not tail.strip() or _NUMERIC_TAIL.match(tail.strip()) or _UNICODE_LEAD.match(tail.strip()):
            return False,rest
    if not rest or _MATH_LEAD.match(folded) or _UNICODE_LEAD.match(folded) or ((_MATH_REFERENCE.match(rest) or _FILE_REFERENCE.match(rest)) and not _FROM_COMPARISON.match(rest) and not re.search(r"\b(?:vs|versus|between)\b",rest,re.ASCII|re.IGNORECASE)) or re.match(r"^(?:https?://|file://|data:|with respect to\b)",rest,re.ASCII|re.IGNORECASE):
        return False, rest
    return None


def matches(message):
    """Refusal-inclusive explicit math intent, not a general calculus router."""
    if type(message) is not str:
        return False
    prefix = " ".join(message.lstrip()[:MAX_QUERY+1].split())
    # Invisible/control characters may obscure an explicit visible math
    # command. Recognize only for refusal; parse() rejects the raw input.
    for replacement in ("", " "):
        candidate="".join(replacement if unicodedata.category(c)[0]=="C" else c for c in prefix)
        if _wrapper(candidate.strip()) is not None:
            return True
    return False


def parse(message):
    if (type(message) is not str or not 1 <= len(message) <= MAX_QUERY
            or any(unicodedata.category(c)[0] == "C" for c in message)):
        return None
    wrapper = _wrapper(" ".join(message.strip().split()))
    if wrapper is None:
        return None
    tamil, expression = wrapper
    expression = re.sub(r"\s+step by step$", "", expression, count=1, flags=re.IGNORECASE | re.ASCII)
    expression = re.sub(r"\s+(?i:with respect to) x$", "", expression, count=1, flags=re.ASCII)
    return Query(tamil, expression.strip().translate(_SYMBOLS))


def _int_limit(n):
    if type(n) is not int or abs(n).bit_length() > MAX_INTERMEDIATE_BITS:
        raise Unsupported
    return n


def _fraction(n, d=1):
    n, d = _int_limit(n), _int_limit(d)
    if not d:
        raise Unsupported
    value = Fraction(n, d)
    if max(abs(value.numerator).bit_length(), value.denominator.bit_length()) > MAX_BITS:
        raise Unsupported
    return value


def _literal(raw):
    digits = raw.replace(".", "")
    if not 1 <= len(digits) <= MAX_DIGITS:
        raise Unsupported
    return _fraction(int(digits), 10**len(raw.partition(".")[2]))


def _add(a, b):
    # Bound unreduced intermediate cross-products and sum before normalization.
    left = _int_limit(a.numerator * b.denominator)
    right = _int_limit(b.numerator * a.denominator)
    return _fraction(_int_limit(left + right), _int_limit(a.denominator * b.denominator))


def _scale(a, i):
    if type(i) is not int or not -MAX_DEGREE <= i <= MAX_DEGREE:
        raise Unsupported
    return _fraction(_int_limit(a.numerator * i), a.denominator)


def _term(raw, sign):
    for pattern in _PATTERNS:
        match = pattern.fullmatch(raw.strip())
        if not match:
            continue
        fields = match.groupdict()
        value = _literal(fields["num"]) if fields.get("num") else Fraction(1)
        if fields.get("den"):
            denominator = _literal(fields["den"])
            value = _fraction(_int_limit(value.numerator * denominator.denominator),
                              _int_limit(value.denominator * denominator.numerator))
        variable = "x" in raw
        degree = int(fields.get("power") or 1) if variable else 0
        return Term(_scale(value, sign), degree, variable)
    raise Unsupported


def terms(expression):
    """Finite grammar; no products, evaluator, functions or variable division."""
    if type(expression) is not str or not 1 <= len(expression) <= MAX_QUERY*2 or not re.fullmatch(r"[0-9x +\-*/^().]+", expression, re.ASCII):
        raise Unsupported
    pieces = re.split(r"([+-])", expression.strip())
    sign = 1
    if not pieces[0].strip():
        if len(pieces) < 3:
            raise Unsupported
        sign = -1 if pieces[1] == "-" else 1
        pieces = pieces[2:]
    if (len(pieces)+1)//2 > MAX_TERMS:
        raise Unsupported
    out = []
    for i in range(0,len(pieces),2):
        raw = pieces[i].strip()
        if not raw:
            raise Unsupported
        out.append(_term(raw, sign))
        if i+1 < len(pieces):
            sign = -1 if pieces[i+1] == "-" else 1
    return tuple(out)


def derivative(expression):
    """Return original terms, exact per-term derivative and verified vectors."""
    source = terms(expression)
    polynomial = [ZERO] * (MAX_DEGREE+1)
    result = [ZERO] * (MAX_DEGREE+1)
    derived = []
    for item in source:
        polynomial[item.degree] = _add(polynomial[item.degree], item.coefficient)
        if item.degree:
            value = _scale(item.coefficient, item.degree)
            d = Term(value, item.degree-1, item.degree>1)
            result[d.degree] = _add(result[d.degree], value)
        else:
            d = Term(ZERO, 0, False)
        derived.append(d)
    # Independently compute from collected original coefficients, not the
    # per-source derivative sum; every degree must match exactly.
    check = tuple(_scale(polynomial[k+1],k+1) for k in range(MAX_DEGREE))+(ZERO,)
    if tuple(result) != check:
        raise ArithmeticError("Derivative coefficient identity failed")
    return source, tuple(derived), tuple(polynomial), tuple(result)


def _num(value):
    return str(value.numerator) if value.denominator==1 else f"{value.numerator}/{value.denominator}"


def _monomial(value, degree, *, variable=False):
    power = ("x" if degree==1 else f"x^{degree}") if degree or variable else ""
    if not power:
        return _num(value)
    if not value:
        return "0"+power if variable else "0"
    magnitude = abs(value)
    number = "" if magnitude==1 else _num(magnitude)
    if magnitude.denominator != 1:
        number = "("+number+")"
    return ("−" if value<0 else "")+number+power


def _poly(vector):
    parts = []
    for degree in range(MAX_DEGREE,-1,-1):
        value = vector[degree]
        if not value:
            continue
        item = _monomial(abs(value),degree)
        parts.append((" − " if value<0 else " + ")+item if parts else ("−" if value<0 else "")+item)
    return "".join(parts) or "0"


def solve(query):
    """Localized worked result or honest unsupported clarification; no guess."""
    if type(query) is not Query or type(query.tamil) is not bool or type(query.expression) is not str:
        raise ValueError("Invalid derivative query")
    ta = query.tamil
    label = ("**உள்ளமைந்த பல்லுறுப்புக்கோவை வகையிடல் (x-இன் முதல் வகைக்கெழு).** AI மாதிரி அல்லது இணையத் தேடல் பயன்படுத்தப்படவில்லை."
             if ta else "**Built-in polynomial differentiation (first derivative in x).** No model or external internet lookup was used.")
    unsupported = ("x மட்டும் கொண்ட, 0 முதல் 8 வரை முழு அடுக்கு உள்ள பல்லுறுப்புக்கோவையை எழுதுங்கள். உதாரணம்: `வகையிடு: 3x^4 - 2x^2 + 5x - 7`. பின்னங்களுக்கு `(1/2)x`, `1/2*x` அல்லது `x/2` பயன்படுத்துங்கள். செயல்பாடுகள், மாறியால் வகுத்தல், பல மாறிகள், பொதுவான அடைப்புக்குறிகள், உயர்படி/பின்ன அடுக்கு அல்லது அளவு மீறிய உள்ளீடு ஆதரிக்கப்படவில்லை. விடையை ஊகிக்கவில்லை."
                   if ta else "Enter a polynomial in lowercase x with integer powers 0–8, such as `Differentiate 3x^4 - 2x^2 + 5x - 7`. Use `(1/2)x`, `1/2*x` or `x/2` for fractions. General products, functions, variable denominators, other variables, negative/fractional/higher exponents, equations and oversized input are not supported. No answer was guessed.")
    try:
        source, derived, original, result = derivative(query.expression)
        lines = [label, ("1. ஒவ்வொரு உறுப்புக்கும் விதி: " if ta else "1. Apply the power rule to each source term: ")+"`d(ax^n)/dx = n·a·x^(n−1)` (n ≥ 1). "+("மாறிலியின் வகைக்கெழு 0." if ta else "A constant has derivative 0.")]
        for index,(item,d) in enumerate(zip(source,derived),1):
            literal = _monomial(item.coefficient,item.degree,variable=item.variable)
            output = _monomial(d.coefficient,d.degree)
            if item.degree:
                rule = f"`({item.degree})·({_num(item.coefficient)})·x^{item.degree-1}` = `{output}`"
            else:
                rule = "`0` ("+("மாறிலி" if ta else "constant")+")"
            lines.append(f"   {index}. `d({literal})/dx` → {rule}.")
        lines.append(("2. ஒரே அடுக்குள்ள உறுப்புகளைச் சேர்க்கவும்: " if ta else "2. Collect like powers: ")+f"`{_poly(result)}`.")
        lines.append(("3. சரிபார்ப்பு: " if ta else "3. Exact check: ")+f"`P(x) = {_poly(original)}`; `D[k] = (k+1)·P[k+1]` "+("எல்லா கெழுக்களுக்கும் பொருந்துகிறது." if ta else "matches every collected rational coefficient."))
        lines.append(("**வகைக்கெழு:** " if ta else "**Derivative:** ")+f"`{_poly(result)}`.")
        answer = "\n\n".join(lines)
        if len(answer.encode("utf-8")) > MAX_ANSWER_BYTES:
            raise Unsupported
        return answer
    except (Unsupported, ValueError, ZeroDivisionError):
        return label+"\n\n"+unsupported
    except ArithmeticError:
        return label+"\n\n"+("விடையைச் சரிபார்க்க முடியவில்லை. ஆதரிக்கப்படும் சிறிய பல்லுறுப்புக்கோவையை முயலுங்கள்."
                                  if ta else "Could not verify the derivative. Try a smaller supported polynomial.")
