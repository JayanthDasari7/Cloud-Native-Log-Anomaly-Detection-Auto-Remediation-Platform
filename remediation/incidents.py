"""One control process, durable SQLite records and atomic action reservations."""

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from . import runner


class Store:
    def __init__(self, url, cooldown, auto):
        if not url.startswith("sqlite:///"):
            raise ValueError("INCIDENT_DATABASE_URL must name a SQLite file")
        self.path = Path(url.removeprefix("sqlite:///"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.cooldown = cooldown
        self.auto = auto
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS samples(at REAL PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS incidents(
              id INTEGER PRIMARY KEY, signal TEXT, title TEXT, cause TEXT, evidence TEXT,
              method TEXT, value REAL, threshold REAL, z REAL, fault_id TEXT,
              detected_at REAL, recovered_at REAL, clear_reason TEXT, alert TEXT DEFAULT 'pending',
              action TEXT, result TEXT DEFAULT 'alert only', started_at REAL, finished_at REAL,
              trigger TEXT);
            CREATE UNIQUE INDEX IF NOT EXISTS one_open ON incidents(signal) WHERE recovered_at IS NULL;
            CREATE TABLE IF NOT EXISTS attempts(
              id INTEGER PRIMARY KEY, incident_id INTEGER, action TEXT,
              trigger TEXT, started_at REAL, result TEXT, finished_at REAL);
            """)
            for table in ("incidents", "attempts"):
                db.execute(
                    f"UPDATE {table} SET result='interrupted',finished_at=? WHERE result='running'",
                    (time.time(),),
                )

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def record(self, sample):
        at = sample["sampled_at"]
        events = []
        candidates = []
        with self.connect(True) as db:
            previous = db.execute("SELECT max(at) FROM samples").fetchone()[0]
            if previous is not None and at <= previous:
                return [], []
            db.execute("INSERT INTO samples VALUES (?,?)", (at, json.dumps(sample)))
            db.execute("DELETE FROM samples WHERE at<?", (at - 86400,))
            for finding in sample["findings"]:
                row = db.execute(
                    "SELECT * FROM incidents WHERE signal=? AND recovered_at IS NULL",
                    (finding["signal"],),
                ).fetchone()
                if not row:
                    key = db.execute(
                        """INSERT INTO incidents
                      (signal,title,cause,evidence,method,value,threshold,z,fault_id,detected_at)
                      VALUES (:signal,:title,:cause,:evidence,:method,:value,:limit,:z,:fault_id,:detected_at)""",
                        dict(finding, detected_at=at),
                    ).lastrowid
                    events.append({"event": "detected", "id": key, "at": at, **finding})
                else:
                    key = row["id"]
                    if not row["fault_id"] and finding["fault_id"]:
                        db.execute(
                            "UPDATE incidents SET fault_id=?,cause=?,evidence=? WHERE id=?",
                            (
                                finding["fault_id"],
                                finding["cause"],
                                finding["evidence"],
                                key,
                            ),
                        )
                    elif row["fault_id"] != finding["fault_id"]:
                        continue
                if finding["fault_id"] and self.auto:
                    candidates.append(key)
            for fid, reason in sample["cleared"].items():
                db.execute(
                    "UPDATE incidents SET clear_reason=? WHERE fault_id=? AND recovered_at IS NULL",
                    (reason, fid),
                )
            if (
                sample["state"] == "healthy"
                and sample["healthy_polls"] >= sample["recovery_required"]
            ):
                for row in db.execute(
                    "SELECT * FROM incidents WHERE recovered_at IS NULL AND result!='running'"
                ):
                    db.execute(
                        "UPDATE incidents SET recovered_at=? WHERE id=?",
                        (at, row["id"]),
                    )
                    events.append(
                        {
                            "event": "recovered",
                            "id": row["id"],
                            "at": at,
                            "signal": row["signal"],
                            "duration": round(at - row["detected_at"], 2),
                        }
                    )
        return events, candidates

    def reserve(self, key, action, trigger):
        now = time.time()
        with self.connect(True) as db:
            row = db.execute(
                "SELECT * FROM incidents WHERE id=? AND recovered_at IS NULL", (key,)
            ).fetchone()
            if not row or not runner.allowed(action, row["fault_id"]):
                return None
            if row["result"] in ("running", "succeeded") or (
                trigger == "automatic" and row["started_at"]
            ):
                return None
            latest = json.loads(
                db.execute(
                    "SELECT body FROM samples ORDER BY at DESC LIMIT 1"
                ).fetchone()[0]
            )
            if now - latest["sampled_at"] > max(15, latest["poll"] * 3):
                return None
            if not any(
                f["signal"] == row["signal"]
                and (action != "reset" or f["fault_id"] == row["fault_id"])
                for f in latest["findings"]
            ):
                return None
            previous = db.execute(
                "SELECT max(started_at) FROM incidents WHERE signal=?", (row["signal"],)
            ).fetchone()[0]
            if previous and now - previous < self.cooldown:
                db.execute(
                    "UPDATE incidents SET result='cooldown' WHERE id=? AND started_at IS NULL",
                    (key,),
                )
                return None
            db.execute(
                """UPDATE incidents SET result='running',action=?,trigger=?,started_at=?,finished_at=NULL
                          WHERE id=?""",
                (action, trigger, now, key),
            )
            attempt = db.execute(
                """INSERT INTO attempts(incident_id,action,trigger,started_at,result)
                                  VALUES(?,?,?,?,'running')""",
                (key, action, trigger, now),
            ).lastrowid
            return (attempt, key, action, row["fault_id"])

    def execute(self, attempt, key, action, fault_id):
        result = "failed"
        try:
            result = runner.run(action, fault_id)
        finally:
            now = time.time()
            with self.connect(True) as db:
                for table, identifier in (("attempts", attempt), ("incidents", key)):
                    db.execute(
                        f"UPDATE {table} SET result=?,finished_at=? WHERE id=?",
                        (result, now, identifier),
                    )
            print(f"incident={key} ansible={action} result={result}", flush=True)

    def dashboard(self):
        with self.connect() as db:
            db.execute("BEGIN")
            points = [
                json.loads(r[0])
                for r in db.execute(
                    "SELECT body FROM samples ORDER BY at DESC LIMIT 720"
                )
            ]
            rows = [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM incidents ORDER BY recovered_at IS NULL DESC,id DESC LIMIT 200"
                )
            ]
            summary = dict(
                db.execute("""SELECT count(*) AS total, count(recovered_at) AS resolved,
                avg(recovered_at-detected_at) AS mttr FROM incidents""").fetchone()
            )
        latest = points[0] if points else None
        stale = not latest or time.time() - latest["sampled_at"] > max(
            15, latest["poll"] * 3
        )
        return {
            "latest": latest,
            "stale": stale,
            "auto": self.auto,
            "summary": summary,
            "incidents": rows,
            "series": [
                {"at": p["sampled_at"], **p["values"]} for p in reversed(points)
            ],
        }
