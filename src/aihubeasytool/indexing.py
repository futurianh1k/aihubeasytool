import fcntl
import json
import os
import threading
import time

from .jobs import process_token


def status(service):
    with service.store.connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key='index_run'").fetchone()
    data = (
        json.loads(row[0]) if row else {"running": False, "processed": 0, "total": 0, "failed": 0}
    )
    owner = data.pop("owner", None)
    if owner and process_token(int(owner.split(":")[0])) != owner:
        data["running"] = False
    return data


def start(service, limit=None, refresh=False, background=False):
    lock = (service.store.directory / "index.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise ValueError("이미 부속 자료 색인을 진행하고 있습니다.") from None
    with service.store.connect() as db:
        where = "active=1" if refresh else "active=1 AND resources_at IS NULL"
        sql = (
            "SELECT key FROM datasets WHERE "
            + where
            + " ORDER BY resources_attempt,CAST(key AS INTEGER) LIMIT ?"
        )
        keys = [r[0] for r in db.execute(sql, (-1 if limit is None else limit,))]
    state = {
        "running": True,
        "processed": 0,
        "failed": 0,
        "total": len(keys),
        "owner": process_token(os.getpid()),
    }

    def save():
        with service.store.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO settings VALUES('index_run',?)", (json.dumps(state),)
            )

    def work():
        try:
            for key in keys:
                try:
                    data = service.listing(key, "resources", refresh=refresh)
                    if data.get("warning"):
                        state["failed"] += 1
                except (ValueError, RuntimeError, OSError):
                    state["failed"] += 1
                state["processed"] += 1
                save()
                time.sleep(0.35)
        finally:
            state["running"] = False
            try:
                save()
            finally:
                lock.close()

    save()
    if background:
        threading.Thread(target=work, daemon=True).start()
        return {"started": True, "count": len(keys)}
    work()
    return status(service)
