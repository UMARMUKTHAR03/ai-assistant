"""Process-local, bounded rolling limits and short cache for public source reads."""
from collections import OrderedDict, deque
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
from threading import Lock
from time import monotonic

_ACCOUNT=ContextVar("source_account",default="")
_LOCK=Lock()
_GLOBAL=deque()
_ACCOUNTS=OrderedDict()
_CACHE=OrderedDict()
WINDOW=60
DAY=86400
PER_ACCOUNT=12
GLOBAL_LIMIT=60
PER_ACCOUNT_DAY=100
GLOBAL_DAY_LIMIT=1000
MAX_ACCOUNTS=512
MAX_CACHE=40
TTL=60

@contextmanager
def source_account(identity):
    token=_ACCOUNT.set(hashlib.sha256(str(identity).encode()).hexdigest())
    try: yield
    finally: _ACCOUNT.reset(token)

def copy_account_to(context):
    """Bind the current opaque budget key inside a fresh source worker context."""
    context.run(_ACCOUNT.set, _ACCOUNT.get())


def _prune(q, now):
    while q and q[0]<=now-DAY:q.popleft()

def _minute_count(q, now):
    return sum(t>now-WINDOW for t in q)

def allow():
    now=monotonic()
    with _LOCK:
        _prune(_GLOBAL, now)
        if len(_GLOBAL)>=GLOBAL_DAY_LIMIT or _minute_count(_GLOBAL,now)>=GLOBAL_LIMIT:return False
        for key,q in list(_ACCOUNTS.items()):
            _prune(q,now)
            if not q:del _ACCOUNTS[key]
        key=_ACCOUNT.get()
        if key and key not in _ACCOUNTS and len(_ACCOUNTS)>=MAX_ACCOUNTS:return False
        if key:
            q=_ACCOUNTS.setdefault(key,deque())
            if len(q)>=PER_ACCOUNT_DAY or _minute_count(q,now)>=PER_ACCOUNT:return False
            q.append(now)
        _GLOBAL.append(now)
        return True

def cached(key):
    now=monotonic()
    with _LOCK:
        item=_CACHE.get(key)
        if item and now-item[0]<TTL:
            _CACHE.move_to_end(key)
            return item[1]
        _CACHE.pop(key,None)
        return None

def cache(key, value):
    if not value:return
    with _LOCK:
        _CACHE[key]=(monotonic(),value)
        _CACHE.move_to_end(key)
        while len(_CACHE)>MAX_CACHE:_CACHE.popitem(last=False)
