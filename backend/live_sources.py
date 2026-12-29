"""Fixed-origin, explicitly requested factual weather and sports records."""
from datetime import datetime, timedelta, timezone
import json
import math
import re
from threading import Lock
from urllib.parse import quote
from backend import source_diagnostics as diagnostic

SPORTS = {"cricket":"cricket", "football":"football", "soccer":"football", "basketball":"basketball", "tennis":"tennis"}
SCORE_INTENT = re.compile(r"\b(?:scores?|scoreboard|who won|results?)\b|ஸ்கோர்|முடிவு", re.I)
CURRENT_INTENT = re.compile(r"\b(?:live|now|today|latest|current|yesterday|recent)\b|இன்றைய|இன்று|நேற்று|நேரலை|தற்போதைய", re.I)
SPORT_RE = re.compile(r"\b(cricket|football|soccer|basketball|tennis)\b|கிரிக்கெட்", re.I)
DAILY_RE = re.compile(r"\b(?:tomorrow|yesterday|forecast|next (?:[2-7]|two|three|four|five|six|seven) days?)\b|நாளை|நேற்று",re.I)
_CACHE = {}
_LOCK = Lock()
SPORT_URL = "https://sportscore.com/"
STOP = set("what is the a an for of in on and vs versus against live scores score scoreboard now today latest current yesterday recent who won result results show give me please cricket football soccer basketball tennis match matches game games team teams final today's".split())
TA_TEAMS = {"இந்தியா":"india","ஆஸ்திரேலியா":"australia","இங்கிலாந்து":"england","பாகிஸ்தான்":"pakistan","இலங்கை":"sri lanka","நியூசிலாந்து":"new zealand","தென்னாப்பிரிக்கா":"south africa"}


def sports_intent(message):
    return bool(SPORT_RE.search(message) and SCORE_INTENT.search(message) and CURRENT_INTENT.search(message))


def _plain(value, maxlen):
    if not isinstance(value,str) or not value.strip() or len(value)>maxlen or any(ord(c)<32 or ord(c)==127 for c in value):
        return None
    return value.strip()


def _score(record, side, cricket):
    if cricket:
        value = record.get(side+"_score_text")
        return value if isinstance(value,str) and len(value)<=40 and re.fullmatch(r"[0-9 /&*().-]+",value) else None
    value = record.get(side+"_score")
    return str(value) if type(value) is int and 0<=value<=999 else None


def sports_sources(message, fetch, *, now=None):
    now=now or datetime.now(timezone.utc)
    m=SPORT_RE.search(message)
    if not m or not sports_intent(message):
        return []
    sport=SPORTS.get(m.group(0).casefold(),"cricket")
    yesterday=bool(re.search(r"\byesterday\b|நேற்று",message,re.I))
    live=bool(re.search(r"\b(?:live|now|current)\b|நேரலை|தற்போதைய",message,re.I))
    if yesterday and live: return []
    words=set(re.findall(r"[a-z]{2,}",message.casefold()))-STOP
    for key,value in TA_TEAMS.items():
        if key in message: words.update(value.split())
    # Unknown Tamil terms must not turn a specific question into an arbitrary match.
    tamil=re.sub(r"கிரிக்கெட்|ஸ்கோர்|முடிவு|இன்றைய|இன்று|நேற்று|நேரலை|தற்போதைய|என்ன|சொல்லுங்கள்|போட்டி|யார்|வென்றது"," ",message)
    for key in TA_TEAMS: tamil=tamil.replace(key," ")
    if re.search(r"[\u0b80-\u0bff]",tamil):
        return []
    with _LOCK:
        cached=_CACHE.get(sport)
        if cached and timedelta(0)<=now-cached[0]<timedelta(seconds=60):
            checked,payload=cached
        else:
            try:
                payload=json.loads(fetch(SPORT_URL+"api/widget/matches/?sport="+sport+"&limit=20"))
            except (ValueError,TypeError,OSError):
                return []
            checked=now
            if not isinstance(payload,dict) or not isinstance(payload.get("matches"),list) or len(payload["matches"])>20:
                return []
            _CACHE[sport]=(checked,payload)
    lines=[]
    target=now.date()-timedelta(days=int(yesterday))
    for item in payload["matches"]:
        if not isinstance(item,dict): continue
        try:
            stamp=datetime.fromisoformat(item["time"].replace("Z","+00:00"))
            if stamp.tzinfo is None: continue
            stamp=stamp.astimezone(timezone.utc)
            if stamp>now+timedelta(minutes=5) or (live and now-stamp>timedelta(days=6 if sport=="cricket" else 1)): continue
            if not live and stamp.date()!=target: continue
            status=item["status"]
            if status not in (("live",) if live else ("live","finished")): continue
            home,away=(_plain(item.get(k),100) for k in ("home","away"))
            if not home or not away: continue
            names=set(re.findall(r"[a-z]{2,}",(home+" "+away).casefold()))
            if words and not words.issubset(names): continue
            hs,as_ = (_score(item,k,sport=="cricket") for k in ("home","away"))
            if hs is None or as_ is None: continue
            lines.append(f"{home} {hs} – {as_} {away} ({status}; started {stamp:%d %b %H:%M} UTC)")
        except (KeyError,TypeError,ValueError,OverflowError,AttributeError): continue
    if not lines: return []
    detail="\n".join(lines[:3])+f"\nSportScore feed checked {checked:%d %b %Y, %H:%M} UTC. The feed can be cached for up to 60 seconds; individual score update times are unavailable."
    return [{"publisher":"SportScore","title":"Powered by SportScore","url":SPORT_URL,"dateType":"retrieved","retrieved":checked.isoformat(),"detail":detail}]


# GeoNames populated capital 292968, https://www.geonames.org/292968
# City-center coordinates, not a user's precise location. Exact aliases
# only; no fuzzy matching to distinguish the emirate/airport/other places.
_ABU_DHABI_ALIASES=frozenset(("abu dhabi","abu dhabi uae","abu dhabi united arab emirates",
    "அபுதாபி","அபுதாபி யுஏஇ","أبو ظبي","ابوظبي"))
def known_weather_place(city):
    normalized=" ".join(city.casefold().replace(","," ").split())
    if normalized in _ABU_DHABI_ALIASES:
        return {"name":"Abu Dhabi","country":"United Arab Emirates","latitude":24.45118,"longitude":54.39696,
            "reference":"https://www.geonames.org/292968"}
    return None

def weather_place(city,fetch):
    known=known_weather_place(city)
    if known:return known
    try:
        # Only explicitly extracted city names; never forward the full prompt.
        document=json.loads(fetch("https://geocoding-api.open-meteo.com/v1/search?count=1&name="+quote(city,safe="")))
        rows=document["results"]
        if not isinstance(rows,list) or len(rows)!=1:raise ValueError
        place=rows[0]
        if not isinstance(place,dict) or not _plain(place.get("name"),80) or not _plain(place.get("country"),80):raise ValueError
        return place
    except (KeyError,IndexError,TypeError,ValueError,OverflowError,OSError):
        diagnostic.note("no_location","geocoding");return None

def location_sources(place):
    if place.get("reference")=="https://www.geonames.org/292968":
        return [{"publisher":"GeoNames","title":"Abu Dhabi city coordinate reference (CC BY 4.0)",
                 "url":place["reference"],"detail":"GeoNames city center coordinates 24.45118, 54.39696."}]
    return []

def daily_weather(message, fetch, *, now=None):
    now=now or datetime.now(timezone.utc)
    if not DAILY_RE.search(message): return []
    if re.search(r"\b(?:hourly|tonight|last week|next week|month|year)\b",message,re.I): return []
    cleaned=DAILY_RE.sub(" ",message)
    cleaned=re.sub(r"\b(?:today|weather|temperature|in the|please|what is|what's|tell me|for the)\b"," ",cleaned,flags=re.I)
    cleaned=" ".join(cleaned.split()).strip(" .!?")
    match=re.fullmatch(r"(?:in|at|for)\s+([\w .'-]{2,60})",cleaned,re.I) or re.fullmatch(r"([\w .'-]{2,60})",cleaned,re.I)
    if not match: return []
    city=match[1].strip()
    if len(city.split())>5 or not any(c.isalpha() for c in city) or any(c.isdigit() for c in city): return []
    yesterday=bool(re.search(r"\byesterday\b|நேற்று",message,re.I))
    tomorrow=bool(re.search(r"\btomorrow\b|நாளை",message,re.I))
    n=re.search(r"\bnext ([2-7]|two|three|four|five|six|seven) days?\b",message,re.I)
    count=int(n[1]) if n and n[1].isdigit() else ({"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7}.get(n[1].lower(),1) if n else 1)
    try:
        place=weather_place(city,fetch)
        if not place:return []
        lat,lon=float(place["latitude"]),float(place["longitude"])
        if not (-90<=lat<=90 and -180<=lon<=180): return []
        url=(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&daily=temperature_2m_min,temperature_2m_max,precipitation_sum"
             f"&timezone=auto&past_days={int(yesterday)}&forecast_days={max(count,2 if tomorrow else 1)}")
        data=json.loads(fetch(url)); daily=data["daily"]; units=data["daily_units"]
        keys=("temperature_2m_min","temperature_2m_max","precipitation_sum")
        if [units[k] for k in keys]!=["°C","°C","mm"]: return []
        offset=data["utc_offset_seconds"]
        if type(offset) is not int or abs(offset)>14*3600: return []
        today=(now+timedelta(seconds=offset)).date()
        target=today+timedelta(days=int(tomorrow)-int(yesterday))
        dates=daily["time"]
        if not isinstance(dates,list) or not 1<=len(dates)<=8 or any(not isinstance(daily[k],list) or len(daily[k])!=len(dates) for k in keys): return []
        parsed=[datetime.strptime(date,"%Y-%m-%d").date() for date in dates]
        if len(set(parsed))!=len(parsed) or parsed!=sorted(parsed): return []
        lines=[]
        for i in range(count):
            day=target+timedelta(days=i); idx=parsed.index(day)
            low,high,rain=(float(daily[k][idx]) for k in keys)
            if not all(map(math.isfinite,(low,high,rain))) or not (-110<=low<=high<=70 and 0<=rain<=2000): return []
            lines.append(f"{day:%d %b %Y}: {low:g}–{high:g}°C, precipitation estimate {rain:g} mm")
        name=", ".join(dict.fromkeys(filter(None,[place["name"],place.get("admin1"),place.get("country")])))
        label="Archived model estimate (not observed station data)" if yesterday else "Model forecast"
        return [{"publisher":"Open-Meteo","title":label+" · "+name,"url":url,"dateType":"retrieved","retrieved":now.isoformat(),
                 "detail":label+" for "+name+" (local dates):\n"+"\n".join(lines)+f"\nOpen-Meteo checked {now:%H:%M} UTC."}]+location_sources(place)
    except (KeyError,IndexError,ValueError,TypeError,OverflowError,AttributeError,OSError): return []
