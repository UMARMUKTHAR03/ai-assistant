"""Bounded ordinary-chat world clock. No network, model or location inference."""
from datetime import datetime, timezone
from importlib.resources import files
from functools import lru_cache
import re
import unicodedata
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

VERSION = "2026.6"
IANA_VERSION = "2026f"
SOURCE_URL = "https://www.iana.org/time-zones/releases/2026f"
# Internal route-kind namespace; public client turn IDs remain UUIDs.
RECEIPT_PREFIX = "clock:"

# Explicit supported places and local-language aliases. Never accept a user
# supplied file path or silently infer which country a duplicate city means.
_PLACES = (
    ("Abu Dhabi, UAE", "அபுதாபி, ஐக்கிய அரபு அமீரகம்", "Asia/Dubai", ("abu dhabi", "abu dhabi uae", "abu dhabi, uae", "abu dhabi, united arab emirates", "அபுதாபி", "அபுதாபியில்", "அபுதாபில")),
    ("Dubai, UAE", "துபாய், ஐக்கிய அரபு அமீரகம்", "Asia/Dubai", ("dubai", "dubai, uae", "dubai uae", "துபாய்", "துபாயில்", "துபாய்ல")),
    ("United Arab Emirates", "ஐக்கிய அரபு அமீரகம்", "Asia/Dubai", ("uae", "united arab emirates", "ஐக்கிய அரபு அமீரகம்", "யுஏஇ")),
    ("Chennai, India", "சென்னை, இந்தியா", "Asia/Kolkata", ("chennai", "chennai, india", "chennai india", "சென்னை", "சென்னையில்", "சென்னைல", "சென்னையில")),
    ("India", "இந்தியா", "Asia/Kolkata", ("india", "இந்தியா", "இந்தியாவில்", "இந்தியால", "tamil nadu", "தமிழ்நாடு", "தமிழ்நாட்டில்")),
    ("New Delhi, India", "புது தில்லி, இந்தியா", "Asia/Kolkata", ("new delhi", "new delhi, india", "delhi", "டெல்லி", "டெல்லியில்", "புது தில்லி")),
    ("Mumbai, India", "மும்பை, இந்தியா", "Asia/Kolkata", ("mumbai", "mumbai, india", "மும்பை", "மும்பையில்")),
    ("Kathmandu, Nepal", "காத்மாண்டு, நேபாளம்", "Asia/Kathmandu", ("kathmandu", "kathmandu, nepal", "nepal", "நேபாளம்", "காத்மாண்டு")),
    ("Singapore", "சிங்கப்பூர்", "Asia/Singapore", ("singapore", "சிங்கப்பூர்", "சிங்கப்பூரில்")),
    ("Tokyo, Japan", "டோக்கியோ, ஜப்பான்", "Asia/Tokyo", ("tokyo", "tokyo, japan", "japan", "டோக்கியோ", "ஜப்பான்", "ஜப்பானில்")),
    ("New York City, USA", "நியூயார்க் நகரம், அமெரிக்கா", "America/New_York", ("new york city", "new york, usa", "new york usa", "nyc", "நியூயார்க் நகரம்")),
    ("London, UK", "லண்டன், இங்கிலாந்து", "Europe/London", ("london, uk", "london uk", "london, united kingdom", "லண்டன், இங்கிலாந்து")),
    ("Paris, France", "பாரிஸ், பிரான்ஸ்", "Europe/Paris", ("paris, france", "paris france", "பாரிஸ், பிரான்ஸ்")),
    ("Havana, Cuba", "ஹவானா, கியூபா", "America/Havana", ("havana", "havana, cuba", "ஹவானா", "ஹவானாவில்")),
    ("UTC", "UTC", "Etc/UTC", ("utc", "gmt")),
)
PLACES = {alias:(en, ta, zone) for en,ta,zone,aliases in _PLACES for alias in (*aliases,zone.casefold())}
# Time-zone aliases shared by multiple places have no implied city.
ZONES = {zone.casefold():(zone,zone,zone) for _,_,zone,_ in _PLACES}
PLACES.update(ZONES)

# Mirrored by web/js/current-clock.js for composer routing only.
# The backend always re-parses the submitted request independently.
_PREFIX = (
    r"(?:what(?:'s| is) (?:the (?:current )?(?:local )?(?:time|date)|current (?:local )?(?:time|date)|today's date)|"
    r"what time is it|time|current time|local time|current date|local date|date today)"
    r"(?: now| right now| today)?(?: (?:in|at) (.+))?"
)
_SUFFIX = r"(.+) (?:time now|current time|local time|date today|current date|local date)"
_TAMIL = r"(.+?)\s+(?:(?:இப்ப|இப்போ|இப்போது|இப்பொழுது|தற்போது|இன்று)\s+)?(?:என்ன நேரம்|நேரம் என்ன|என்ன தேதி|தேதி என்ன|எத்தனை மணி|என்ன டைம்|டைம் என்ன)"
_TAMIL_FIRST = r"(?:இப்ப|இப்போ|இப்போது|இப்பொழுது|தற்போது|இன்று)\s+(.+?)\s+(?:என்ன நேரம்|நேரம் என்ன|என்ன தேதி|தேதி என்ன|எத்தனை மணி|என்ன டைம்|டைம் என்ன)"
_EMPTY_TAMIL = r"(?:(?:இப்ப|இப்போ|இப்போது|இப்பொழுது|தற்போது|இன்று)\s+)?(?:என்ன நேரம்|நேரம் என்ன|என்ன தேதி|தேதி என்ன|எத்தனை மணி|என்ன டைம்|டைம் என்ன)"

def _place_chars(value):
    # Unicode letters/marks, ordinary delimiters and known zone slash only.
    return (1 <= len(value) <= 70 and any(c.isalpha() for c in value)
            and all(unicodedata.category(c)[0] in "LM" or c in " ,_/-." for c in value))

def parse(message):
    """Return (Tamil answer?, explicit place strings) only for exact current clock intent."""
    if not isinstance(message,str) or len(message)>180 or any(unicodedata.category(c)[0]=="C" for c in message):
        return None
    text=" ".join(unicodedata.normalize("NFC",message).replace("’","'").lower().split()).rstrip(" .?!")
    if not text:return None
    tamil=bool(re.search(r"[\u0b80-\u0bff]",text))
    value=None
    for rule in (_PREFIX,_TAMIL_FIRST,_TAMIL,_SUFFIX):
        match=re.fullmatch(rule,text)
        if match:
            value=match[1] or ""
            break
    if value is None and re.fullmatch(_EMPTY_TAMIL,text):
        value=""
    if value is None:return None
    if not value:
        # Definitions / bare nouns are conversational, not current-time requests.
        if text in ("what is time","what's time","what is date","what's date","time"):return None
        return (tamil,())
    value=re.sub(r" (?:right now|now|today)$","",value).strip()
    parts=tuple(re.split(r" (?:and|மற்றும்) ",value))
    if not 1<=len(parts)<=2 or not all(_place_chars(p) and ".." not in p and not p.startswith("/") and (" /" not in p) for p in parts):
        return None
    # Reject descriptive, negative, historical, quoted, mixed-action wording
    # instead of treating it as a location or routing it to an online service.
    if re.search(r"\b(?:explain|meaning|definition|not|never|without|yesterday|tomorrow|next|last|history|weather|score|search|translate|code|file|document|poem|example|hypothetical|upload|attached|send|create|calculate|python|javascript|java|sql|physics|programming|language|grammar|story|movie|song)\b|வேண்டாம்|நேற்று|நாளை|வானிலை|தேடு",value):
        return None
    return tamil,parts

@lru_cache(maxsize=20)
def _zone(zone):
    import tzdata
    if tzdata.__version__!=VERSION or tzdata.IANA_VERSION!=IANA_VERSION or zone.casefold() not in ZONES:
        raise ValueError("Timezone data version unavailable.")
    with files("tzdata.zoneinfo").joinpath(*zone.split("/")).open("rb") as resource:
        return ZoneInfo.from_file(resource,key=zone)

def clock_answer(query, *, now=None):
    tamil,places=query
    if not places or any(p not in PLACES for p in places):
        note=("நகரம் அல்லது குறிப்பிட்ட நேர மண்டலத்தைக் குறிப்பிடுங்கள். உதாரணம்: அபுதாபி, சென்னை, London UK அல்லது UTC. "
              "தெளிவில்லாத இடத்தை ஊகிக்க மாட்டேன்." if tamil else
              "Please specify a supported city or time zone, for example Abu Dhabi, Chennai, London UK, or UTC. I won’t guess an ambiguous location.")
        return note,[]
    try:
        stamp=(datetime.now(timezone.utc) if now is None else now)
        if not isinstance(stamp,datetime) or stamp.tzinfo is None:raise ValueError
        stamp=stamp.astimezone(timezone.utc)
        lines=[]
        for name in places:
            en,ta,zone=PLACES[name]
            loc=stamp.astimezone(_zone(zone))
            delta=loc.utcoffset()
            if delta is None:raise ValueError
            seconds=int(delta.total_seconds());sign="+" if seconds>=0 else "−"
            hours,minutes=divmod(abs(seconds)//60,60)
            offset=f"UTC{sign}{hours:02}:{minutes:02}"
            clock=loc.strftime("%H:%M")
            date=f"{loc.year:04}-{loc.month:02}-{loc.day:02}"
            lines.append(f"**{ta if tamil else en}**: {clock}, {date} ({offset}, {zone})")
        checked=stamp.strftime("%Y-%m-%d %H:%M:%S UTC")
        detail=(f"சரிபார்த்த நேரம்: {checked}. செயலியின் கடிகாரம் + IANA நேர மண்டலத் தரவு {IANA_VERSION}; இணையத் தேடல் செய்யப்படவில்லை."
                if tamil else f"Checked {checked}. System clock + IANA time zone data {IANA_VERSION}; no internet lookup.")
        # A source for the local conversion rules, not a remotely acquired live time.
        source={"publisher":"IANA","title":"IANA time zone database "+IANA_VERSION,
                "url":SOURCE_URL,"retrieved":stamp.isoformat(),"dateType":"retrieved"}
        return "\n\n".join((*lines,detail)),[source]
    except (ImportError, OSError, OverflowError, ValueError, ZoneInfoNotFoundError):
        return ("உள்ளமைந்த நேர மண்டலத் தரவு கிடைக்கவில்லை. நேரத்தைச் சரிபார்க்க முடியவில்லை." if tamil else
                "The local time zone data or clock is unavailable. I couldn’t verify the current time."),[]
