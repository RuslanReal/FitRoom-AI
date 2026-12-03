"""Single-worker lease and durable, transactional paid-attempt ledger (integer micro-USD)."""
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .config import Settings

PRIVATE = Path(__file__).resolve().parents[1] / ".tryon"
OUTPUT_CAP = 2048
# Upper bound using the documented *entire* input window, and the higher
# image rate for every allowed output token. No preflight countTokens call.
RESERVE = (131072 * 3 + 1) // 2 + OUTPUT_CAP * 30


class TryOnError(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code
        super().__init__(code)


def estimated_cost(usage, state):
    if not usage or state == "uncertain":
        return None
    inp, total = usage.get("prompt_token_count"), usage.get("total_token_count")
    if not inp or not total or total < inp:
        return None
    thinking = usage.get("thoughts_token_count") or 0
    out = max(total - inp, (usage.get("candidates_token_count") or 0) + thinking)
    text = min(out, thinking + sum(d["token_count"] for d in usage.get("candidates_tokens_details", [])
                                   if d.get("modality") == "TEXT"))
    image_or_unknown = out - text
    if state == "completed" and image_or_unknown < 1120:
        return None  # A completed 1K image with missing/inconsistent token counts.
    return (3*inp + 15*text + 1)//2 + 30*image_or_unknown


class GenerationGuard:
    def __init__(self, root, config):
        self.root, self.config = Path(root), config
        self.path = self.root / "ledger.sqlite"

    def start(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lease = sqlite3.connect(self.root / "worker.lock.sqlite", timeout=0)
        try:
            self.lease.execute("BEGIN EXCLUSIVE")
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("""CREATE TABLE IF NOT EXISTS jobs(
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, digest TEXT NOT NULL,
                    created INTEGER NOT NULL, state TEXT NOT NULL, held INTEGER NOT NULL,
                     error TEXT, usage TEXT, file TEXT, expires INTEGER, ratio TEXT NOT NULL DEFAULT '1:1')""")
                if "ratio" not in {row[1] for row in db.execute("PRAGMA table_info(jobs)")}:
                    db.execute("ALTER TABLE jobs ADD COLUMN ratio TEXT NOT NULL DEFAULT '1:1'")
                db.execute("UPDATE jobs SET state='uncertain',error='worker_interrupted' WHERE state='processing'")
                db.execute("UPDATE jobs SET state='failed',error='not_dispatched',held=0 WHERE state='queued'")
        except BaseException:
            self.lease.close()
            raise

    def close(self):
        self.lease.close()

    @staticmethod
    def _existing(row, owner, digest=None):
        if row is None or row["owner"] != owner:
            raise TryOnError(404, "request_not_found")
        if digest is not None and row["digest"] != digest:
            raise TryOnError(409, "request_content_conflict")
        return dict(row)

    def lookup(self, key, owner, digest=None):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
            if row is None and digest is not None:
                return None
            return self._existing(row, owner, digest)

    def reserve(self, key, owner, digest, ratio="1:1"):
        now = int(time.time())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
            if row:
                return self._existing(row, owner, digest), False
            total, today, held, active = db.execute("""SELECT count(*),coalesce(sum(created>=?),0),
                coalesce(sum(held),0), coalesce(sum(state IN ('queued','processing')),0) FROM jobs""",
                (now - now % 86400,)).fetchone()
            if total >= self.config.total:
                raise TryOnError(429, "total_limit")
            if today >= self.config.daily:
                raise TryOnError(429, "daily_limit")
            if held + RESERVE > self.config.budget_micro:
                raise TryOnError(429, "budget_limit")
            if active >= self.config.concurrent:
                raise TryOnError(429, "generation_busy")
            db.execute("INSERT INTO jobs(id,owner,digest,created,state,held,ratio) VALUES(?,?,?,?,'queued',?,?)",
                       (key, owner, digest, now, RESERVE, ratio))
            return dict(db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()), True

    def processing(self, key):
        with closing(sqlite3.connect(self.path)) as db, db:
            if db.execute("UPDATE jobs SET state='processing' WHERE id=? AND state='queued'", (key,)).rowcount != 1:
                raise RuntimeError("job already claimed")

    def finish(self, key, state, error=None, usage=None, file=None):
        # Missing/incomplete metadata is not evidence of a free request.
        estimate = estimated_cost(usage, state)
        held = RESERVE if estimate is None else estimate
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""UPDATE jobs SET state=?,error=?,usage=?,held=?,file=?,expires=?
                        WHERE id=? AND state='processing'""", (state, error, json.dumps(usage) if usage else None,
                        held, file, int(time.time())+86400 if file else None, key))

    def stats(self):
        rows = []
        if self.path.exists():
            with closing(sqlite3.connect(f"{self.path.as_uri()}?mode=ro", uri=True)) as db:
                rows = db.execute("SELECT state,created,held,usage FROM jobs").fetchall()
        counts = {state:0 for state in ("queued","processing","completed","failed","uncertain")}
        spent = reserved = inputs = outputs = known = daily = 0
        midnight = int(time.time()) // 86400 * 86400
        for state, created, held, data in rows:
            counts[state] += 1
            spent += held
            daily += created >= midnight
            usage = json.loads(data) if data else None
            if estimated_cost(usage, state) is None:
                reserved += held
            if usage:
                inp = usage.get("prompt_token_count") or 0
                inputs += inp
                outputs += max(0, (usage.get("total_token_count") or 0) - inp)
                known += 1
        return dict(requests=len(rows), today=daily, states=counts, input_tokens=inputs, output_tokens=outputs,
                    with_usage=known, reserved_usd=reserved/1e6, estimated_usage_usd=(spent-reserved)/1e6,
                    reserved_or_estimated_usd=spent/1e6,
                    remaining_budget_usd=max(0,self.config.budget_micro-spent)/1e6,
                    daily_remaining=max(0,self.config.daily-daily), total_remaining=max(0,self.config.total-len(rows)),
                    warning_80_percent=(5*spent >= 4*self.config.budget_micro or
                                        5*daily >= 4*self.config.daily or 5*len(rows) >= 4*self.config.total))


if __name__ == "__main__":
    guard = GenerationGuard(PRIVATE, Settings.load().tryon)
    print(json.dumps(guard.stats(), indent=2))
