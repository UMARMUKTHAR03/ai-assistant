"""Durable reservation of fixed-model Groq text attempts, never refunds.

The production entry requires the preflighted remote registry. Every charge
uses a new registry transaction: no local fallback, cache or credentials are
stored here. Only hashed bucket/owner/request identifiers and time are stored.
"""
from contextlib import closing
from hashlib import sha256
import re
from threading import BoundedSemaphore

from backend import storage


def _id(kind, value):
    return sha256((kind + ":" + value).encode("ascii")).hexdigest()


class DisabledSharedBudget:
    """Deny even anonymous text/research if the requested shared pilot is unsafe."""
    def __init__(self, active):
        self.active = active

    def charge(self, *_args, **_kwargs):
        from groq_adapter import ProviderError
        raise ProviderError(503, "Shared free text unavailable.")


class DurableTextBudget:
    def __init__(self, path, active=None):
        self.path = path
        self.active = active if active is not None else BoundedSemaphore(2)
        # Do not install this ledger onto implicit/local fallback storage.
        if not storage.production_ready():
            raise storage.StorageUnavailable("Shared text requires verified durable storage.")
        with closing(storage.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS oxygen_shared_text_reservations_v1 (
                id INTEGER PRIMARY KEY, at INTEGER NOT NULL,
                peer TEXT NOT NULL, owner TEXT, request TEXT UNIQUE)""")

            db.execute("""CREATE TABLE IF NOT EXISTS oxygen_public_text_demo_reservations_v1 (
                id INTEGER PRIMARY KEY, at INTEGER NOT NULL,
                peer TEXT NOT NULL, owner TEXT NOT NULL, request TEXT UNIQUE NOT NULL)""")

    def charge(self, peer, *, owner=None, request=None, public_demo=False):
        """Return a positive retry delay, 0 on committed charge, or a safe error.

        A provider request may start ONLY after this returns zero. Denials and
        cancellations never refund a committed reservation. All text callers,
        including anonymous and consented research, use the same ledger.
        """
        from groq_adapter import ProviderError
        if not storage.production_ready():
            raise ProviderError(503, "Shared free text unavailable.")
        if not isinstance(peer, str) or not re.fullmatch(r"[a-f0-9.:/]{1,64}", peer):
            raise ProviderError(400, "Invalid shared text request.")
        if (owner is None) != (request is None) or (owner is not None and
                (not isinstance(owner, str) or not re.fullmatch(r"[0-9a-f]{32}", owner)
                 or not isinstance(request, str) or not re.fullmatch(r"[0-9a-f]{32}", request))):
            raise ProviderError(400, "Invalid shared text request.")
        if type(public_demo) is not bool or public_demo and owner is None:
            raise ProviderError(400, "Invalid shared text request.")
        try:
            peer_id = _id("peer", peer)
            owner_id = _id("owner", owner) if owner is not None else None
            request_id = _id("request", owner + ":" + request) if owner is not None else None
            with closing(storage.connect(self.path)) as db, db:
                # Single writer on the registry prevents concurrent reservations
                # oversubscribing the shared/owner windows across workers.
                db.execute("BEGIN IMMEDIATE")
                now, = db.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()
                if type(now) is not int or now <= 0:
                    raise ValueError("Unusable database clock")
                db.execute("DELETE FROM oxygen_shared_text_reservations_v1 WHERE at < ?", (now - 86400,))
                events = db.execute("SELECT at,peer,owner,request FROM oxygen_shared_text_reservations_v1 ORDER BY at LIMIT 25").fetchall()
                if len(events) > 24 or any(type(at) is not int or at > now for at, *_ in events):
                    # Clock reversal, unreviewed schema/data changes: fail closed.
                    raise ValueError("Unusable reservation ledger")
                if request_id and any(row[3] == request_id for row in events):
                    raise ProviderError(409, "Shared text request already used.")
                windows = [(86400,24,lambda row: True), (60,4,lambda row: True),
                           (3600,3,lambda row: row[1] == peer_id)]
                if owner_id is not None:
                    for seconds,cap in ((86400,6),(60,2),(3600,2)):
                        windows.append((seconds,cap,lambda row: row[2] == owner_id))
                delay = 0
                for seconds,cap,match in windows:
                    times = [row[0] for row in events if row[0] >= now-seconds and match(row)]
                    if len(times) >= cap:
                        delay = max(delay, times[-cap]+seconds+1-now)
                if public_demo:
                    db.execute("DELETE FROM oxygen_public_text_demo_reservations_v1 WHERE at < ?", (now - 86400,))
                    public = db.execute("SELECT at,peer,owner,request FROM oxygen_public_text_demo_reservations_v1 ORDER BY at LIMIT 9").fetchall()
                    if len(public) > 8 or any(type(at) is not int or at > now for at, *_ in public):
                        raise ValueError("Unusable public reservation ledger")
                    if any(row[3] == request_id for row in public):
                        raise ProviderError(409, "Shared text request already used.")
                    public_windows = [(86400,8,lambda r: True),(60,2,lambda r: True),
                        (3600,2,lambda r:r[1]==peer_id),
                        (86400,4,lambda r:r[2]==owner_id),(3600,2,lambda r:r[2]==owner_id)]
                    for seconds,cap,match in public_windows:
                        times=[row[0] for row in public if row[0]>=now-seconds and match(row)]
                        if len(times)>=cap:
                            delay=max(delay,times[-cap]+seconds+1-now)
                if delay:
                    return delay
                if public_demo:
                    db.execute("INSERT INTO oxygen_public_text_demo_reservations_v1(at,peer,owner,request) VALUES(?,?,?,?)",
                               (now,peer_id,owner_id,request_id))
                db.execute("INSERT INTO oxygen_shared_text_reservations_v1(at,peer,owner,request) VALUES(?,?,?,?)", (now,peer_id,owner_id,request_id))
            # Context manager has committed successfully before dispatch allowed.
            return 0
        except ProviderError:
            raise
        except Exception:
            # Includes disconnect, conflict, uncertain commit, missing schema,
            # and driver bugs. Never retry/forward the exception or payload.
            raise ProviderError(503, "Shared free text unavailable.") from None
