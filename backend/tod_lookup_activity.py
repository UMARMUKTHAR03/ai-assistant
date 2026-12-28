"""A small account-local ledger for actual public-source lookups during a TOD call.

This is not the scheduler. Deliberately store no queries, prompts, source URLs,
model replies or file names. The existing transcript owns any saved answer.
"""
from datetime import datetime, timedelta, timezone


DDL = """CREATE TABLE IF NOT EXISTS tod_lookup_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL, turn TEXT NOT NULL,
    started_at TEXT NOT NULL, updated_at TEXT NOT NULL, status TEXT NOT NULL,
    source_count INTEGER NOT NULL DEFAULT 0, message_id INTEGER, UNIQUE(session,turn))"""
LIMIT = 30
MAX_AGE = timedelta(minutes=15)


def now():
    return datetime.now(timezone.utc)


def start(db, session, turn):
    stamp = now().isoformat()
    # Don't relaunch a committed turn even if its bounded ledger row was pruned.
    cursor = db.execute("""INSERT OR IGNORE INTO tod_lookup_activity
        (session,turn,started_at,updated_at,status)
        SELECT ?,?,?,?,'Searching' WHERE NOT EXISTS (
        SELECT 1 FROM messages WHERE thread_id='dot' AND voice_session=? AND voice_turn=? AND role='assistant')""",
        (session, turn, stamp, stamp, session, turn))
    if cursor.rowcount == 0:
        return None
    row_id = db.execute("SELECT id FROM tod_lookup_activity WHERE session=? AND turn=?", (session, turn)).fetchone()[0]
    db.execute("DELETE FROM tod_lookup_activity WHERE id < COALESCE((SELECT id FROM tod_lookup_activity ORDER BY id DESC LIMIT 1 OFFSET ?),0)", (LIMIT - 1,))
    return row_id


def finish(db, row_id, status, count=0):
    stamp = now()
    # Update, never upsert: an ended call, deletion or eviction wins over late work.
    cutoff = (stamp - MAX_AGE).isoformat()
    db.execute("""UPDATE tod_lookup_activity SET
        status=CASE WHEN started_at < ? THEN 'Outcome unconfirmed' ELSE ? END,
        source_count=CASE WHEN started_at < ? THEN 0 ELSE ? END, updated_at=?
        WHERE id=? AND status='Searching'""", (cutoff, status, cutoff, count, stamp.isoformat(), row_id))


def link_answer(db, row_id):
    # Inside the transaction that appended this exact assistant message.
    # The session/turn alone is insufficient if a client reuses its turn ID.
    db.execute("""UPDATE tod_lookup_activity SET message_id=(
        SELECT m.id FROM messages m WHERE m.thread_id='dot' AND m.role='assistant'
        AND m.voice_session=tod_lookup_activity.session AND m.voice_turn=tod_lookup_activity.turn
        ORDER BY m.id DESC LIMIT 1)
        WHERE id=? AND message_id IS NULL AND status IN ('Sources found','No sources returned')""", (row_id,))


def cancel(db, session=None):
    sql = "UPDATE tod_lookup_activity SET status='Cancelled',updated_at=? WHERE status='Searching'"
    args = (now().isoformat(),)
    if session is not None:
        sql += " AND session=?"
        args += (session,)
    db.execute(sql, args)


def recent(db):
    cutoff = (now() - MAX_AGE).isoformat()
    return [{"id": row_id, "status": "Outcome unconfirmed" if status == "Searching" and started < cutoff else status,
             "startedAt": started, "updatedAt": updated, "sourceCount": count}
            for row_id, status, started, updated, count in db.execute(
                "SELECT id,status,started_at,updated_at,source_count FROM tod_lookup_activity ORDER BY id DESC LIMIT ?", (LIMIT,))]
