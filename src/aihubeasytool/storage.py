import json
import os
import sqlite3
import sysconfig
from contextlib import contextmanager
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

from .catalog import parse_list


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def seed_path():
    paths = [
        Path(__file__).resolve().parents[2] / "aihubdatasets.list",
        Path(sysconfig.get_path("data")) / "share/aihubeasytool/aihubdatasets.list",
    ]
    try:
        dist = distribution("aihubeasytool")
        paths.extend(
            Path(dist.locate_file(p))
            for p in dist.files or ()
            if str(p).endswith("share/aihubeasytool/aihubdatasets.list")
        )
    except PackageNotFoundError:
        pass
    for path in paths:
        if path.is_file():
            return path
    raise RuntimeError("초기 데이터셋 목록을 찾을 수 없습니다. 패키지를 다시 설치하세요.")


class Store:
    def __init__(self, directory=None):
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
        self.directory = Path(directory or base / "aihubeasytool").resolve()
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.database = self.directory / "catalog.sqlite3"
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS datasets (
                    key TEXT PRIMARY KEY, name TEXT NOT NULL, active INTEGER DEFAULT 1,
                    files_at TEXT, resources_at TEXT, sections TEXT DEFAULT '[]'
                );
                CREATE TABLE IF NOT EXISTS dataset_files (
                    dataset_key TEXT, id TEXT, data TEXT NOT NULL, PRIMARY KEY(dataset_key,id)
                );
                CREATE TABLE IF NOT EXISTS resources (
                    dataset_key TEXT, id TEXT, kind TEXT, data TEXT NOT NULL, PRIMARY KEY(dataset_key,id)
                );
                CREATE INDEX IF NOT EXISTS resource_kind ON resources(kind,dataset_key);
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, dataset_key TEXT NOT NULL, status TEXT NOT NULL,
                    stage TEXT, received INTEGER DEFAULT 0, output TEXT, error TEXT,
                    created_at TEXT, updated_at TEXT, owner TEXT, selection TEXT NOT NULL,
                    results TEXT DEFAULT '[]'
                );
            """)
            db.execute("BEGIN IMMEDIATE")
            columns = {r[1] for r in db.execute("PRAGMA table_info(datasets)")}
            for name in ("resources_attempt", "resources_error"):
                if name not in columns:
                    db.execute(f"ALTER TABLE datasets ADD COLUMN {name} TEXT")
            if "speed_bps" not in {r[1] for r in db.execute("PRAGMA table_info(jobs)")}:
                db.execute("ALTER TABLE jobs ADD COLUMN speed_bps INTEGER DEFAULT 0")
            if not db.execute("SELECT 1 FROM datasets LIMIT 1").fetchone():
                db.executemany(
                    "INSERT OR IGNORE INTO datasets(key,name) VALUES(:key,:name)",
                    parse_list(seed_path().read_text(encoding="utf-8-sig")),
                )

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=20)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def sync(self, rows):
        if not rows:
            raise ValueError("빈 목록을 갱신할 수 없습니다.")
        with self.connect() as db:
            db.execute("UPDATE datasets SET active=0")
            db.executemany(
                """INSERT INTO datasets(key,name,active) VALUES(:key,:name,1)
                ON CONFLICT(key) DO UPDATE SET name=excluded.name,active=1""",
                rows,
            )
            db.execute("INSERT OR REPLACE INTO settings VALUES('synced_at',?)", (now(),))

    def search(self, q="", page=1, kind="", limit=30):
        where = "active=1 AND (instr(lower(name), lower(?))>0 OR key=?)"
        args = [q.strip(), q.strip()]
        if kind:
            where += " AND EXISTS(SELECT 1 FROM resources r WHERE r.dataset_key=datasets.key AND r.kind=?)"
            args.append(kind)
        with self.connect() as db:
            count = db.execute("SELECT count(*) FROM datasets WHERE " + where, args).fetchone()[0]
            pages = max(1, (count + limit - 1) // limit)
            page = max(1, min(page, pages))
            rows = db.execute(
                "SELECT key,name,resources_at,resources_error FROM datasets WHERE "
                + where
                + " ORDER BY (key=?) DESC,CAST(key AS INTEGER) LIMIT ? OFFSET ?",
                [*args, q, limit, (page - 1) * limit],
            )
            synced = db.execute("SELECT value FROM settings WHERE key='synced_at'").fetchone()
            coverage = db.execute(
                "SELECT count(resources_at),count(*) FROM datasets WHERE active=1"
            ).fetchone()
            return dict(
                items=[dict(row) for row in rows],
                total=count,
                page=page,
                pages=pages,
                indexed=coverage[0],
                active_total=coverage[1],
                synced_at=synced[0] if synced else None,
            )

    def info(self, key):
        with self.connect() as db:
            row = db.execute("SELECT * FROM datasets WHERE key=?", (key,)).fetchone()
        if row is None:
            raise KeyError("목록에 없는 데이터셋 번호입니다.")
        item = dict(row)
        item["sections"] = json.loads(item["sections"])
        return item

    def snapshot(self, key, group):
        table, stamp = self._table(group)
        with self.connect() as db:
            db.execute("BEGIN")
            meta = db.execute(
                f"SELECT {stamp},sections FROM datasets WHERE key=?", (key,)
            ).fetchone()
            if meta is None:
                raise KeyError("목록에 없는 데이터셋 번호입니다.")
            rows = db.execute(
                f"SELECT data FROM {table} WHERE dataset_key=? ORDER BY rowid", (key,)
            )
            return dict(
                items=[json.loads(r[0]) for r in rows],
                checked_at=meta[0],
                sections=json.loads(meta[1]) if group == "resources" else [],
                warning=None,
            )

    @staticmethod
    def _table(group):
        return {"files": ("dataset_files", "files_at"), "resources": ("resources", "resources_at")}[
            group
        ]

    def save_snapshot(self, key, group, items, sections=None):
        table, stamp = self._table(group)
        with self.connect() as db:
            db.execute(f"DELETE FROM {table} WHERE dataset_key=?", (key,))
            for item in items:
                data = json.dumps(item, ensure_ascii=False)
                if group == "resources":
                    db.execute(
                        "INSERT INTO resources VALUES(?,?,?,?)",
                        (key, item["id"], item["kind"], data),
                    )
                else:
                    db.execute("INSERT INTO dataset_files VALUES(?,?,?)", (key, item["id"], data))
            db.execute(f"UPDATE datasets SET {stamp}=? WHERE key=?", (now(), key))
            if sections is not None:
                db.execute(
                    "UPDATE datasets SET sections=?,resources_attempt=?,resources_error=NULL WHERE key=?",
                    (json.dumps(sections, ensure_ascii=False), now(), key),
                )

    def resource_error(self, key, message):
        with self.connect() as db:
            db.execute(
                "UPDATE datasets SET resources_attempt=?,resources_error=? WHERE key=?",
                (now(), message, key),
            )

    def update_probe(self, key, previous, updated):
        with self.connect() as db:
            db.execute(
                "UPDATE resources SET data=? WHERE dataset_key=? AND id=? AND data=?",
                (
                    json.dumps(updated, ensure_ascii=False),
                    key,
                    previous["id"],
                    json.dumps(previous, ensure_ascii=False),
                ),
            )
