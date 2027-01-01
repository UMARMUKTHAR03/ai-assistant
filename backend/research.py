"""Read-only research and current data from fixed public sources."""

import html
import json
import math
import os
import socket
from concurrent.futures import ThreadPoolExecutor
import re
from contextlib import closing
from contextvars import Context
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from http.client import HTTPSConnection, HTTPException
from urllib.parse import quote, urlsplit, urlunsplit
from xml.etree import ElementTree

import httpx
from backend.live_sources import DAILY_RE, daily_weather, sports_intent, sports_sources, weather_place, location_sources
from backend import source_budget, source_diagnostics as diagnostic


FEED_HOST = "feeds.bbci.co.uk"
FEEDS = {"news": "/news/world/rss.xml", "cricket": "/sport/cricket/rss.xml"}
WIKI_HOSTS = {"en": "en.wikipedia.org", "ta": "ta.wikipedia.org"}
FEED_LIMIT = 512 * 1024
FRESH = re.compile(r"\b(?:today|latest|recent|now|current|currently|yesterday|live|this week)\b|இன்று|இன்றைய|சமீப|தற்போ|நேற்று|நேரலை")
CRICKET = re.compile(r"\b(?:cricket|ipl|t20|odi|test match)\b|கிரிக்கெட்|கிரிக்கெட|ஐபிஎல்")
NEWS = re.compile(r"\b(?:news|headlines)\b|செய்தி|தலைப்புச்")
DEEP_SEARCH = re.compile(r"\bdeep\s+research\b", re.I)
SEARCH_INTENT = re.compile(
    r"\b(?:search|look\s+up|lookup|find\s+online|web\s+search|check\s+online|search\s+online)\b|"
    r"தேடு|ஆன்லைனில்",
    re.I,
)
CURRENT_FACT = re.compile(
    r"\b(?:who is the (?:current )?(?:president|prime minister|ceo|captain|chief minister)|"
    r"release date|latest version|current (?:population|price|status|leader)|won the \d{4}|2025|2026)\b",
    re.I,
)
MATCH_RESULT = re.compile(
    r"\b(?:who won|(?:match|final) (?:scores?|results?)|(?:upcoming|next) (?:matches?|fixtures?))\b|"
    r"போட்டி முடிவு|யார் வென்ற"
)
COMMON = set(
    "the a an to of in and for on at as is are was be it that this what how who which when where "
    "can could would want tell show give please explain i me you my your do does know about with "
    "today latest recent now current currently yesterday live this week cricket ipl t20 odi score result winner won "
    "news headlines updates update fixture match world international what's tamil english answer briefly short "
    "search lookup online check find "
    "என்ன எனக்கு பற்றி சொல்லுங்கள் இன்று இன்றைய சமீபத்திய தற்போதைய கிரிக்கெட் செய்திகள் செய்தி தலைப்புச் "
    "போட்டி ஸ்கோர் முடிவு வெற்றி நேரலை நேற்று எப்படி யார் தமிழில் ஆங்கிலத்தில் பதில் தாருங்கள் பற்றி தேடு".split()
)

TAMIL_ENGLISH_TERMS = {
    "கிரிக்கெட்": "cricket",
    "இந்தியா": "india",
    "இந்திய": "india",
    "ஆஸ்திரேலியா": "australia",
    "இங்கிலாந்து": "england",
    "பாகிஸ்தான்": "pakistan",
    "இலங்கை": "sri lanka",
    "நியூசிலாந்து": "new zealand",
    "தென்னாப்பிரிக்கா": "south africa",
    "விராட்": "virat",
    "கோலி": "kohli",
    "ரோஹித்": "rohit",
    "சர்மா": "sharma",
    "தோனி": "dhoni",
    "பும்ரா": "bumrah",
    "அஸ்வின்": "ashwin",
    "உலகக்": "world",
    "கோப்பை": "cup",
    "டெஸ்ட்": "test",
    "பெண்கள்": "women",
    "சென்னை": "chennai",
    "மும்பை": "mumbai",
    "பெங்களூரு": "bengaluru",
}


def terms(text, ignored=COMMON):
    return {
        word for word in re.findall(r"[^\W_]+(?:[\u0b80-\u0bff]+[^\W_]*)*", text.casefold())
        if len(word) >= 2 and word not in ignored
    }


CODES = "USD|EUR|GBP|INR|JPY|CNY|CAD|AUD|NZD|CHF|SEK|NOK|SGD|HKD|BRL|ZAR|MXN|KRW|TRY|IDR|THB|PHP|MYR"
CURRENCY = re.compile(
    r"(?<![\w.,])(?:(\d{1,10}(?:\.\d{1,4})?)\s*)?"
    rf"({CODES})(?:\s+(?:to|in|into)\s+|\s*/\s*)({CODES})\b", re.I)
WEATHER = re.compile(r"\b(?:weather|forecast|temperature (?:in|at|for)|how (?:hot|cold) is it)\b|வானிலை", re.I)
TIME_SENSITIVE = re.compile(
    r"\b(?:exchange rate|stock price|share price|prices? (?:of|for|in)|live scores?|election results?|"
    r"who (?:won|leads)|when is the next|what(?:'s| is) new (?:in|with)|is .{1,40} down right now)\b|"
    r"இன்றைய விலை|நிலவரம்", re.I)
FRESH_INTENT = re.compile(r"\b(?:latest|current|recent|today.s|this week.s)\s+(?!flow|affairs quiz|through|in a circuit)\w+",re.I)


def automatic_source_allowed(message):
    # Keep the stricter network routing limit independent of local-only classification.
    return is_plain_instruction(message, max_length=300)


def is_plain_instruction(message, *, max_length):
    # Never interpret a quoted, negated or hypothetical action as an instruction.
    if not isinstance(message,str) or len(message)>max_length: return False
    if re.search(r"(?i)(?:AIza[A-Za-z0-9_-]{20,}|(?:sk|gsk|rk|pk)[_-][A-Za-z0-9_-]{16,}|Bearer\s+[A-Za-z0-9._~-]{16,}|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----)",message):return False
    if re.search(r"\b(?:don.t|do not|never|no need to|avoid|without|not asking|pretend|hypothetical|imagine|suppose|example|translate|quote|explain how to|if i (?:ask|say))\b|வேண்டாம்|தேடாத",message,re.I):
        return False
    if re.search(r'["“”‘’`]', message) or re.search(r"(?:^|\s)'[^']{2,}'(?:\s|$|[.!?])",message):
        return False
    return True


def current_topic(message):
    if not automatic_source_allowed(message): return None
    if re.search(r"\b(?:my|our|previous|earlier|attached|uploaded)\s+(?:chat|conversation|file|document|data|message|record)\b",message,re.I): return None
    topic=topic_for(message)
    if topic=="cricket" and not (NEWS.search(message.casefold()) and FRESH.search(message.casefold())): return None
    return topic if topic in ("weather","sports-score","news","cricket") else None


def topic_for(message):
    if not automatic_source_allowed(message): return None
    text = message.casefold()
    if DEEP_SEARCH.search(text):
        return "deep"
    if sports_intent(text):
        return "sports-score"
    if CRICKET.search(text) and (FRESH.search(text) or NEWS.search(text) or MATCH_RESULT.search(text)):
        return "cricket"
    if NEWS.search(text) and FRESH.search(text):
        return "news"
    if CURRENCY.search(text):
        return "currency"
    if WEATHER.search(text) and not re.fullmatch(r"(?:what is weather|define weather|how does weather work)[.!? ]*",text):
        return "weather"
    if TIME_SENSITIVE.search(text) or FRESH_INTENT.search(text):
        return "live"
    if SEARCH_INTENT.search(text) or CURRENT_FACT.search(text):
        return "search"
    return None


def research_unavailable(message, *, enabled, reason=None):
    if reason=="offline":
        return diagnostic.failure_text(reason,bool(re.search(r"[\u0b80-\u0bff]",message)))
    if re.search(r"[\u0b80-\u0bff]", message):
        if not enabled:
            return "நேரடி ஆதாரங்களைச் சரிபார்க்கவில்லை. ‘Online research’ அமைப்பை இயக்கி மீண்டும் கேளுங்கள்."
        return "இந்தக் கேள்விக்குப் பொருத்தமான தேதியிட்ட ஆதாரங்களைச் சரிபார்க்க முடியவில்லை." + (" "+diagnostic.failure_text(reason,True) if reason else "")
    if not enabled:
        return "I haven't checked live sources. Enable Online research and ask again."
    return "I couldn't verify a relevant, dated public source for this question." + (" "+diagnostic.failure_text(reason) if reason else "")


USER_AGENT = "DotAssistant/1.0 (+https://github.com/UMARMUKTHAR03/ai-assistant)"


def _public_read(url):
    # Fixed public API origins only. Do not follow links returned by providers.
    stage="source"
    try:
        parsed = urlsplit(url)
        paths = {
            FEED_HOST: set(FEEDS.values()),
            "api.openalex.org": {"/works"},
            "api.frankfurter.dev": {"/v2/rate/"},
            "api.open-meteo.com": {"/v1/forecast"},
            "geocoding-api.open-meteo.com": {"/v1/search"},
            "sportscore.com": {"/api/widget/matches/"},
            **{host: {"/w/api.php", "/api/rest_v1/page/summary/"} for host in WIKI_HOSTS.values()},
        }
        allowed = paths.get(parsed.hostname, set())
        if (parsed.scheme != "https" or parsed.username or parsed.password or parsed.port is not None
            or parsed.fragment or not any(parsed.path == path or path.endswith("/") and path != "/api/widget/matches/" and parsed.path.startswith(path) for path in allowed)):
            diagnostic.note("unsupported");return b""
        stage={"geocoding-api.open-meteo.com":"geocoding","api.open-meteo.com":"forecast",
               FEED_HOST:"news_feed","sportscore.com":"score_feed","api.frankfurter.dev":"currency",
               "api.openalex.org":"literature",**{host:"wiki" for host in WIKI_HOSTS.values()}}.get(parsed.hostname,"source")
        # A fresh bounded cache hit performs no network request, so do not
        # charge request quota. Caller still validates source freshness/units.
        cached=source_budget.cached(url)
        if cached is not None:return cached
        if not source_budget.allow():diagnostic.note("budget",stage);return b""
        with httpx.stream("GET", url, headers={"User-Agent": USER_AGENT}, timeout=6,
                          follow_redirects=False, trust_env=False) as response:
            if response.status_code != 200:
                diagnostic.note("rate_limited" if response.status_code==429 else "http_denied" if response.status_code in (401,403) else "upstream_unavailable",stage)
                return b""
            body = bytearray()
            for block in response.iter_bytes():
                if len(body) + len(block) > FEED_LIMIT:
                    diagnostic.note("invalid_response",stage);return b""
                body.extend(block)
            result=bytes(body)
            source_budget.cache(url,result)
            return result
    except httpx.TimeoutException:
        diagnostic.note("timeout",stage);return b""
    except httpx.TransportError as exc:
        # Classify DNS only from exception types/error numbers, never echo
        # raw exception strings that may contain query/URL/private details.
        pending=[exc];seen=set();dns=False
        while pending and len(seen)<10:
            item=pending.pop()
            if id(item) in seen:continue
            seen.add(id(item))
            if isinstance(item,socket.gaierror) or isinstance(item,OSError) and item.errno in (socket.EAI_AGAIN,socket.EAI_NONAME):
                dns=True;break
            pending.extend(v for v in (item.__cause__,item.__context__) if v is not None)
        diagnostic.note("dns" if dns else "network",stage);return b""
    except (httpx.HTTPError, ValueError):
        diagnostic.note("invalid_response",stage);return b""


def fetch_feed(topic):
    # The only outbound request is a fixed provider URL. No prompt, memory, query, or cookies.
    if os.getenv("BOT_HOSTED") == "1":
        return _public_read("https://" + FEED_HOST + FEEDS[topic])
    if not source_budget.allow(): return b""
    try:
        with closing(HTTPSConnection(FEED_HOST, timeout=6)) as connection:
            connection.request("GET", FEEDS[topic], headers={"Accept": "application/rss+xml, application/xml"})
            response = connection.getresponse()
            if response.status == 200:
                body = response.read(FEED_LIMIT + 1)
                if len(body) <= FEED_LIMIT:
                    return body
    except (OSError, HTTPException):
        return _public_read("https://" + FEED_HOST + FEEDS[topic])
    return b""


def parse_feed(body, *, now=None):
    if not body or len(body) > FEED_LIMIT or b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
        return []
    now = now or datetime.now(timezone.utc)
    try:
        items = ElementTree.fromstring(body).findall("./channel/item")
    except (ElementTree.ParseError, ValueError):
        return []
    articles = []
    seen = set()
    for item in items:
        title = " ".join((item.findtext("title") or "").split())[:240]
        detail = " ".join((item.findtext("description") or "").split())[:500]
        raw_url = (item.findtext("link") or "").strip()
        try:
            url = urlsplit(raw_url)
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
            if (
                url.scheme != "https" or url.hostname not in {"www.bbc.com", "www.bbc.co.uk", "bbc.com", "bbc.co.uk"}
                or url.username or url.password or url.port is not None or not url.path.startswith(("/news/", "/sport/"))
                or published.tzinfo is None or not now - timedelta(days=21) <= published <= now + timedelta(minutes=10)
            ):
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        link = urlunsplit((url.scheme, url.netloc, url.path, "", ""))
        if not title or link in seen:
            continue
        seen.add(link)
        articles.append({
            "title": title, "url": link, "published": published.astimezone(timezone.utc).isoformat(),
            "detail": detail, "publisher": "BBC",
        })
    return sorted(articles, key=lambda article: article["published"], reverse=True)


def _sanitized_query(message):
    cleaned = SEARCH_INTENT.sub(" ", DEEP_SEARCH.sub(" ", message))
    words = [w for w in re.findall(r"[^\W_]+(?:[\u0b80-\u0bff]+[^\W_]*)*", cleaned) if len(w) >= 2]
    filtered = [w for w in words if w.casefold() not in COMMON] or words
    return " ".join(filtered)[:120]


def _wiki_json(host, path):
    if host not in WIKI_HOSTS.values():
        return None
    try:
        data = json.loads(_public_read("https://" + host + path))
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def _tamil_to_english_terms(keywords):
    translated = set()
    unresolved = []
    for word in keywords:
        if word in TAMIL_ENGLISH_TERMS:
            translated.update(terms(TAMIL_ENGLISH_TERMS[word]))
        elif re.search(r"[\u0b80-\u0bff]", word):
            unresolved.append(word)
    if unresolved:
        query = " ".join(unresolved[:3])
        search = _wiki_json(
            WIKI_HOSTS["ta"],
            "/w/api.php?action=query&list=search&format=json&utf8=1&srlimit=2&srsearch=" + quote(query),
        )
        titles = [item.get("title", "") for item in (search or {}).get("query", {}).get("search", []) if item.get("title")]
        if titles:
            lang_data = _wiki_json(
                WIKI_HOSTS["ta"],
                "/w/api.php?action=query&prop=langlinks&lllang=en&format=json&utf8=1&titles=" + quote("|".join(titles[:2])),
            )
            for page in (lang_data or {}).get("query", {}).get("pages", {}).values():
                for link in page.get("langlinks", []):
                    translated.update(terms(link.get("*", "")))
    return translated


def _fetch_wiki_extract(host, title):
    data = _wiki_json(host, "/api/rest_v1/page/summary/" + quote(title.replace(" ", "_"), safe=""))
    if not isinstance(data, dict):
        return None
    extract = " ".join((data.get("extract") or "").split())[:500]
    url = data.get("content_urls", {}).get("desktop", {}).get("page") or f"https://{host}/wiki/{quote(title.replace(' ', '_'))}"
    if not url.startswith(f"https://{host}/wiki/"):
        return None
    timestamp = data.get("timestamp")
    if not timestamp:
        return None
    return extract, url, timestamp


def search_wikipedia(message):
    query = _sanitized_query(message)
    if not query:
        return []
    langs = ["ta", "en"] if re.search(r"[\u0b80-\u0bff]", message) else ["en"]
    results = []
    seen = set()
    for lang in langs:
        host = WIKI_HOSTS[lang]
        data = _wiki_json(
            host,
            "/w/api.php?action=query&list=search&format=json&utf8=1&srlimit=3&srsearch=" + quote(query),
        )
        items = (data or {}).get("query", {}).get("search", [])
        for idx, item in enumerate(items[:2]):
            title = (item.get("title") or "").strip()[:240]
            if not title or title.casefold().endswith("(disambiguation)"):
                continue
            snippet = html.unescape(re.sub(r"<[^>]+>", "", item.get("snippet") or ""))
            detail = " ".join(snippet.split())[:500]
            published = item.get("timestamp") or datetime.now(timezone.utc).isoformat()
            url = f"https://{host}/wiki/{quote(title.replace(' ', '_'))}"
            if idx == 0:
                summary = _fetch_wiki_extract(host, title)
                if summary and summary[0]:
                    detail, url, published = summary
            if url in seen or not detail:
                continue
            seen.add(url)
            results.append({
                "title": title,
                "url": url,
                "published": published,
                "detail": detail,
                "publisher": f"Wikipedia ({lang.upper()})",
            })
        if results and lang == "ta":
            break
    return results[:3]



def browser_search_provider(config):
    provider = (config or {}).get("search_provider", "builtin")
    if os.getenv("BOT_HOSTED") == "1":
        provider = os.getenv("BOT_SEARCH_PROVIDER", "builtin")
    return provider


def search_browser_web(query, config):
    """Configured broad web search, or explicitly limited public Wiki search.

    Default ("builtin") is keyless Wikipedia article search, not a pretend
    general search engine. Never switch to a second provider silently when
    the operator has explicitly configured one.
    """
    provider = browser_search_provider(config)
    if provider != "builtin":
        return search_configured_web(query, config, strict=True), "Configured web search"
    if (not isinstance(query, str) or not query.strip() or len(query.strip()) > 160
            or any(ord(c)<32 or 127<=ord(c)<=159 for c in query)):
        raise ValueError("Enter a search query of 1–160 characters without control characters.")
    lang = "ta" if re.search(r"[\u0b80-\u0bff]", query) else "en"
    host = WIKI_HOSTS[lang]
    path = ("/w/api.php?action=query&list=search&format=json&utf8=1&srnamespace=0&srlimit=3&srsearch="
            + quote(query.strip(), safe=""))
    data = _wiki_json(host, path)
    items = data.get("query", {}).get("search") if isinstance(data, dict) and isinstance(data.get("query"), dict) else None
    if not isinstance(items, list):
        raise ValueError("Wikipedia article search is temporarily unavailable. General web search requires a configured provider.")
    results = []
    for item in items[:3]:
        if not isinstance(item, dict):
            continue
        title, snippet = item.get("title"), item.get("snippet")
        if not isinstance(title, str) or not title.strip() or not isinstance(snippet, str):
            continue
        title = " ".join(title.split())[:240]
        detail = " ".join(html.unescape(re.sub(r"<[^>]+>", "", snippet)).split())[:500]
        url = "https://" + host + "/wiki/" + quote(title.replace(" ", "_"), safe="")
        results.append({
            "title": title, "url": url, "detail": detail,
            "publisher": f"Wikipedia ({lang.upper()})",
        })
    return results, "Wikipedia article search (limited; not general web search)"


def search_configured_web(message, config, *, strict=False):
    provider = (config or {}).get("search_provider", "builtin")
    api_key = ((config or {}).get("search_api_key") or "").strip()
    query = (message.strip() if isinstance(message,str) else "") if strict else _sanitized_query(message) or " ".join((message or "").split())[:120]
    if os.getenv("BOT_HOSTED") == "1":
        provider = os.getenv("BOT_SEARCH_PROVIDER", "builtin")
        api_key = os.getenv("BOT_SEARCH_API_KEY", "")
    if strict and (not query or len(query) > 160 or any(ord(c)<32 or 127<=ord(c)<=159 for c in message)):
        raise ValueError("Enter a search query of 1–160 characters without control characters.")
    if not api_key or not query or provider not in {"tavily","brave","serper"}:
        if strict:
            raise ValueError("Web search is unavailable: no supported search provider is configured.")
        return None
    if not source_budget.allow():
        if strict: raise ValueError("Search rate limit reached.")
        return []
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        if provider == "tavily":
            resp = httpx.post(
                "https://api.tavily.com/search",
                json={"api_key": api_key, "query": query, "max_results": 4, "search_depth": "basic"},
                timeout=10.0,
            )
            path, url_key, text_key, publisher = ("results",), "url", "content", "Tavily Web"
        elif provider == "brave":
            resp = httpx.get(
                "https://api.search.brave.com/res/v1/web/search",
                params={"q": query, "count": 4},
                headers={"Accept": "application/json", "X-Subscription-Token": api_key},
                timeout=10.0,
            )
            path, url_key, text_key, publisher = ("web","results"), "url", "description", "Brave Search"
        else:
            resp = httpx.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                json={"q": query, "num": 4},
                timeout=10.0,
            )
            path, url_key, text_key, publisher = ("organic",), "link", "snippet", "Google (Serper)"
        if resp.status_code != 200:
            if strict:
                raise ValueError("Search provider request failed.")
            return []
        items = resp.json()
        for key in path:
            if not isinstance(items, dict) or key not in items:
                if strict:
                    raise ValueError("Search provider response was invalid.")
                items = []
                break
            items = items[key]
        if not isinstance(items, list):
            raise ValueError("Search provider response was invalid.")
        results = []
        # Browser ranking needs the full bounded set we asked the provider
        # for; ordinary research retains its prior three-source limit.
        for item in items[:4 if strict else 3]:
            if not isinstance(item, dict):
                if strict:
                    raise ValueError("Search provider response was invalid.")
                continue
            title, url, detail = item.get("title") or "Result", item.get(url_key,""), item.get(text_key) or ""
            if not all(isinstance(field,str) for field in (title,url,detail)):
                if strict:
                    raise ValueError("Search provider response was invalid.")
                continue
            if url.startswith(("http://","https://")) and (detail or strict):
                results.append({"title":title[:240],"url":url,"published":now_iso,"dateType":"retrieved",
                    "detail":" ".join(detail.split())[:500],"publisher":publisher})
        return results
    except (httpx.HTTPError, ValueError, TypeError):
        if strict:
            raise ValueError("The configured search provider could not return valid results. Try again later.") from None
        return None


def search_openalex(message):
    query = _sanitized_query(message)
    if not query:
        return []
    try:
        raw = _public_read("https://api.openalex.org/works?search=" + quote(query, safe="") + "&per_page=3")
        works = json.loads(raw)["results"]
    except (KeyError, ValueError, TypeError):
        return []
    results = []
    for work in works[:3]:
        try:
            url = work["id"]
            if not re.fullmatch(r"https://openalex.org/W[0-9]+", url):
                continue
            published = datetime.fromisoformat(work["publication_date"]).date().isoformat()
            abstract = work.get("abstract_inverted_index") or {}
            positions = {pos: word for word, ids in abstract.items() for pos in ids if 0 <= pos < 120}
            detail = " ".join(positions[pos] for pos in sorted(positions))[:600]
            if detail and work["title"]:
                results.append({
                    "title": work["title"][:240], "url": url, "published": published,
                    "detail": detail, "publisher": "OpenAlex",
                })
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return results


def deep_sources(message, config):
    # Run independent overview and primary literature lookups. Add web results when configured.
    with ThreadPoolExecutor(max_workers=3) as pool:
        def submit(fn, *args):
            # Each worker gets this lookup's budget and diagnostics only. Do not
            # inherit unrelated request bindings or enter one Context concurrently.
            ctx = Context()
            source_budget.copy_account_to(ctx)
            diagnostic.copy_attempt_to(ctx)
            return pool.submit(ctx.run, fn, *args)

        jobs = [
            submit(search_wikipedia, message), submit(search_openalex, message),
            submit(search_configured_web, message, config),
        ]
        batches = [job.result() or [] for job in jobs]
    seen = set()
    rows = []
    for rank in range(3):
        for batch in batches:
            if rank >= len(batch):
                continue
            item = batch[rank]
            key = item["url"].split("#", 1)[0].rstrip("/")
            if key not in seen:
                seen.add(key)
                rows.append(item)
    return rows[:5]


def currency_rate(message):
    """Only send two currency codes. Keep amounts and arithmetic on this server."""
    match = CURRENCY.search(message)
    if not match or re.search(r"\b(?:yesterday|tomorrow|week|months?|years?|in 20\d\d|history|historical|forecast)\b",
                              message, re.I):
        return []
    if match.start() and re.search(r"[\d.,-]\s*$", message[:match.start()]):
        return []
    amount, base, target = match.groups()
    base, target = base.upper(), target.upper()
    url = f"https://api.frankfurter.dev/v2/rate/{base}/{target}?providers=ECB"
    try:
        data = json.loads(_public_read(url), parse_float=Decimal)
        rate = Decimal(str(data["rate"]))
        day = datetime.strptime(data["date"], "%Y-%m-%d").date()
        age = (datetime.now(timezone.utc).date() - day).days
        if (data["base"] != base or data["quote"] != target or not 0 <= age <= 5 or
                not rate.is_finite() or not 0 < rate < 1_000_000):
            return []
        converted = Decimal(amount or "1") * rate
        detail = (f"{amount or '1'} {base} ≈ {converted:,.4f} {target} at the ECB reference rate "
                  f"for {day:%d %b %Y}. Banks may charge a different rate.")
        return [{"publisher":"Frankfurter · ECB","title":f"{base}/{target} reference rate","url":url,
                 "published":data["date"],"detail":detail}]
    except (KeyError, TypeError, InvalidOperation, ValueError, OverflowError):
        return []


def current_weather(message):
    """Use explicit place names only. Do not infer a location from the visitor IP."""
    cleaned = re.sub(r"\b(?:today|now|right now|currently|please|right)\b|இப்போது|இப்பொழுது|தற்போது|இன்று", "", message, flags=re.I).strip(" .!?")
    if re.search(r"\b(?:tomorrow|yesterday|week|forecast|next|last|tonight|hourly)\b", cleaned, re.I):
        return []
    # Exact Tamil city+weather phrase, not a broad substring or user location.
    tamil_phrase=re.fullmatch(r"(அபுதாபி)\s+வானிலை(?:\s+என்ன)?",cleaned)
    location = tamil_phrase or re.search(r"(?:\b(?:in|at|for)\s+)([\w .,'-]{2,60})$", cleaned, re.I)
    if not location:
        location = re.fullmatch(r"([\w .,'-]{2,60})\s+(?:weather|வானிலை)", cleaned, re.I)
    if not location:
        location = re.fullmatch(r"(?:weather|temperature|வானிலை)\s+([\w .,'-]{2,60})",cleaned,re.I)
    if not location:
        diagnostic.note("no_location","geocoding");return []
    city = location[1].strip()
    if len(city.split()) > 5 or not any(c.isalpha() for c in city) or any(c.isdigit() for c in city):
        diagnostic.note("no_location","geocoding");return []
    try:
        place = weather_place(city,_public_read)
        if not place:return []
        lat, lon = float(place["latitude"]), float(place["longitude"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return []
        url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
               "&current=temperature_2m,apparent_temperature,wind_speed_10m,relative_humidity_2m&timeformat=unixtime")
        data=json.loads(_public_read(url))
        current=data["current"]
        units=data["current_units"]
        expected={"time":"unixtime","temperature_2m":"°C","apparent_temperature":"°C","wind_speed_10m":"km/h","relative_humidity_2m":"%"}
        if any(units[k]!=v for k,v in expected.items()):diagnostic.note("invalid_response");return []
        if type(current["time"]) is not int:diagnostic.note("invalid_response");return []
        stamp = datetime.fromtimestamp(current["time"], timezone.utc)
        delta=datetime.now(timezone.utc)-stamp
        if not timedelta(minutes=-15)<=delta<=timedelta(minutes=90):
            diagnostic.note("stale","forecast");return []
        fields=("temperature_2m","apparent_temperature","wind_speed_10m","relative_humidity_2m")
        if any(type(current[key]) not in (int,float) for key in fields):
            diagnostic.note("invalid_response");return []
        temp, feels, wind, humidity = (float(current[key]) for key in fields)
        if not (all(math.isfinite(x) for x in (temp, feels, wind, humidity)) and 0 <= humidity <= 100
                and -110 <= temp <= 70 and -150 <= feels <= 130 and 0 <= wind <= 500):
            diagnostic.note("invalid_response");return []
        name = ", ".join(dict.fromkeys(filter(None, [place["name"], place.get("admin1"), place.get("country")])))
        detail = (f"In {name}, it’s {temp:g}°C and feels like {feels:g}°C. "
                  f"Humidity is {humidity:g}% with winds at {wind:g} km/h. "
                  f"Open-Meteo estimate for {stamp:%H:%M} UTC.")
        return [{"publisher":"Open-Meteo","title":"Current weather · " + name,"url":url,
                 "published":stamp.isoformat(),"detail":detail}]+location_sources(place)
    except (KeyError, IndexError, TypeError, ValueError, OSError, OverflowError, AttributeError):
        diagnostic.note("invalid_response");return []


def find_sources(topic, message, config=None, *, fixed_only=False):
    if os.getenv("CHATTPG_OFFLINE_RESEARCH")=="1":diagnostic.note("offline");return []
    if not automatic_source_allowed(message):diagnostic.note("unsupported");return []
    if fixed_only and topic not in ("weather","sports-score","news","cricket"): return []
    if topic == "deep":
        return deep_sources(message, config)
    if topic == "sports-score" or sports_intent(message):
        return sports_sources(message, _public_read)
    if topic == "weather" and DAILY_RE.search(message):
        return daily_weather(message, _public_read)
    if topic in ("weather", "currency"):
        direct = current_weather(message) if topic == "weather" else currency_rate(message)
        return direct
    configured = None if fixed_only else search_configured_web(message, config)
    if configured:
        return configured
    if topic in ("live","weather","currency"):
        return []
    if topic == "search":
        return search_wikipedia(message)
    articles = parse_feed(fetch_feed(topic))
    now = datetime.now(timezone.utc)
    if re.search(r"\btoday\b|இன்றைய|இன்று", message, re.I):
        articles = [a for a in articles if datetime.fromisoformat(a["published"]).date() == now.date()]
    elif re.search(r"\byesterday\b|நேற்று", message, re.I):
        articles = [a for a in articles if datetime.fromisoformat(a["published"]).date() == now.date()-timedelta(days=1)]
    elif FRESH.search(message.casefold()):
        articles = [a for a in articles if datetime.fromisoformat(a["published"]) >= now-timedelta(days=2)]
    if not articles:
        return []
    keywords = terms(message)
    if not keywords:
        return articles[:3]
    if any(re.search(r"[\u0b80-\u0bff]", word) for word in keywords):
        keywords = keywords | (set().union(*(terms(TAMIL_ENGLISH_TERMS[w]) for w in keywords if w in TAMIL_ENGLISH_TERMS)) if fixed_only else _tamil_to_english_terms(keywords))
    candidates = [
        (len(keywords & terms(article["title"] + " " + article["detail"])), article)
        for article in articles
    ]
    return [article for score, article in sorted(candidates, key=lambda pair: -pair[0]) if score][:3]
