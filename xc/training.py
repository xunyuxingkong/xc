"""Transactional attempts and frozen question snapshots in the user database."""
import json
import sqlite3
from contextlib import closing, contextmanager
from fractions import Fraction
from uuid import uuid4

from .repository import canonical


def public_question(question):
    return {key: value for key, value in question.items()
            if key not in {"correct_answer", "solutions", "grading", "pitfalls", "explanation_status"}}


def grade(question, answer):
    if question["question_type"] == "calculation":
        spec = question.get("grading")
        if not spec:
            expected = [item["text"] for item in question["options"] if item["key"] in question["correct_answer"]]
            return str(answer).strip() in expected
        value = str(answer).strip()
        for unit in sorted(spec["units"], key=len, reverse=True):
            if value.endswith(unit):
                value = value[:-len(unit)].strip()
                break
        try:
            given = Fraction(value)
            tolerance = Fraction(str(spec["tolerance"]))
            return any(abs(given - Fraction(expected)) <= tolerance for expected in spec["answers"])
        except (ValueError, ZeroDivisionError):
            return False
    selected = answer if isinstance(answer, list) else [answer]
    return set(selected) == set(question["correct_answer"])


class TrainingService:
    def __init__(self, database):
        self.database = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS attempts (
                    id TEXT PRIMARY KEY, question_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    snapshot TEXT NOT NULL, answer TEXT, elapsed_ms INTEGER NOT NULL DEFAULT 0,
                    correct INTEGER, started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, submitted_at TEXT
                );
                CREATE INDEX IF NOT EXISTS attempts_question ON attempts(question_id, submitted_at);
                CREATE TABLE IF NOT EXISTS review (
                    attempt_id TEXT PRIMARY KEY REFERENCES attempts(id), reason TEXT NOT NULL DEFAULT '',
                    due TEXT NOT NULL, interval_days INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS review_events (
                    id INTEGER PRIMARY KEY, attempt_id TEXT NOT NULL REFERENCES attempts(id),
                    correct INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS legacy_answers (
                    fingerprint TEXT PRIMARY KEY, question_id TEXT NOT NULL, payload TEXT NOT NULL,
                    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)

    @contextmanager
    def _connection(self):
        with closing(sqlite3.connect(self.database, timeout=15)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn

    def start(self, question, *, retry=False, materials=()):
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            previous = None if retry else conn.execute(
                "SELECT id FROM attempts WHERE question_id=? ORDER BY rowid DESC LIMIT 1",
                (question["id"],)).fetchone()
            if previous:
                return previous["id"]
            attempt_id = uuid4().hex
            snapshot = dict(question, materials=list(materials))
            conn.execute("INSERT INTO attempts(id, question_id, revision, snapshot) VALUES (?,?,?,?)",
                         (attempt_id, question["id"], question.get("revision", 1), canonical(snapshot)))
            return attempt_id

    def resume(self, attempt_id):
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
            if not row:
                raise KeyError(attempt_id)
            question = json.loads(row["snapshot"])
            return {"id": attempt_id, "question": public_question(question),
                    "answer": json.loads(row["answer"]) if row["answer"] is not None else None,
                    "elapsed_ms": row["elapsed_ms"], "submitted": bool(row["submitted_at"])}

    def save_answer(self, attempt_id, answer, elapsed_ms):
        with self._connection() as conn:
            conn.execute("UPDATE attempts SET answer=?, elapsed_ms=max(elapsed_ms,?) "
                         "WHERE id=? AND submitted_at IS NULL",
                         (canonical(answer), max(0, int(elapsed_ms)), attempt_id))

    def submit(self, attempt_id):
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
            if not row:
                raise KeyError(attempt_id)
            question = json.loads(row["snapshot"])
            answer = json.loads(row["answer"]) if row["answer"] else None
            if answer is None or not (answer.strip() if isinstance(answer, str) else answer):
                raise ValueError("请先作答")
            correct = bool(row["correct"]) if row["submitted_at"] else grade(question, answer)
            if not row["submitted_at"]:
                conn.execute("UPDATE attempts SET correct=?, submitted_at=CURRENT_TIMESTAMP WHERE id=?",
                             (correct, attempt_id))
                if not correct:
                    conn.execute("INSERT INTO review(attempt_id,due) VALUES (?,date('now','+1 day'))", (attempt_id,))
            return {"correct": correct, "answers": question["correct_answer"],
                    "grading": question.get("grading"), "solutions": question["solutions"]}

    def history(self):
        with self._connection() as conn:
            rows = conn.execute("SELECT id,question_id,revision,elapsed_ms,correct,submitted_at,snapshot FROM attempts "
                                "WHERE submitted_at IS NOT NULL ORDER BY rowid DESC")
            return [dict(id=row["id"], question_id=row["question_id"], revision=row["revision"],
                         elapsed_ms=row["elapsed_ms"], correct=bool(row["correct"]), submitted_at=row["submitted_at"],
                         module=json.loads(row["snapshot"])["module"],
                         status=json.loads(row["snapshot"])["status"]) for row in rows]

    def review_items(self, *, drafts=False, due_only=False):
        with self._connection() as conn:
            sql = """SELECT r.*, a.question_id, a.snapshot FROM review r
                JOIN attempts a ON r.attempt_id=a.id WHERE r.active=1"""
            if due_only:
                sql += " AND r.due<=date('now','localtime')"
            items = []
            for row in conn.execute(sql + " ORDER BY r.due,a.rowid"):
                question = json.loads(row["snapshot"])
                if drafts or question["status"] == "published":
                    items.append(dict(attempt_id=row["attempt_id"], question_id=row["question_id"],
                                      module=question["module"], due=row["due"], reason=row["reason"]))
            return items

    def set_reason(self, attempt_id, reason):
        with self._connection() as conn:
            conn.execute("UPDATE review SET reason=? WHERE attempt_id=?", (reason.strip(), attempt_id))

    def review(self, attempt_id, correct):
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT interval_days FROM review WHERE attempt_id=? AND active=1", (attempt_id,)).fetchone()
            if not row:
                raise ValueError("复习记录不存在")
            days = min(30, row["interval_days"] * 2) if correct else 1
            conn.execute("UPDATE review SET interval_days=?,due=date('now','localtime',?) WHERE attempt_id=?",
                         (days, f"+{days} days", attempt_id))
            conn.execute("INSERT INTO review_events(attempt_id,correct) VALUES (?,?)", (attempt_id, bool(correct)))

    def statistics(self, *, module=None, drafts=False, from_date=None, to_date=None):
        entries = [row for row in reversed(self.history()) if (drafts or row["status"] == "published")]
        seen, totals = set(), {}
        for row in entries:
            key = row["question_id"]
            first = key not in seen
            seen.add(key)
            date = row["submitted_at"][:10]
            if (module and module != row["module"]) or (from_date and date < from_date) or (to_date and date > to_date):
                continue
            bucket = totals.setdefault(row["module"], dict(first=0, first_correct=0, repeat=0,
                                                          repeat_correct=0, elapsed_ms=0, questions=set()))
            category = "first" if first else "repeat"
            bucket[category] += 1
            bucket[category + "_correct"] += int(row["correct"])
            bucket["elapsed_ms"] += row["elapsed_ms"]
            bucket["questions"].add(key)
        for item in totals.values():
            item["questions"] = len(item["questions"])
        return totals

    def import_legacy(self, document):
        """Import browser records without assigning an unproven question revision."""
        from .repository import sha

        if not isinstance(document, dict) or document.get("format") != "xingce-browser-answers-v2":
            raise ValueError("请选择从旧专项训练页面导出的记录 JSON。")
        rows = document.get("records")
        if not isinstance(rows, dict):
            raise ValueError("记录格式不正确。")
        records = []
        for identifier, payload in rows.items():
            if not isinstance(identifier, str) or not isinstance(payload, dict) or payload.get("version") != 2:
                raise ValueError("存在无效的旧作答记录。")
            elapsed = payload.get("elapsed")
            if type(elapsed) not in (int, float) or not 0 <= elapsed <= 365 * 86400 * 1000:
                raise ValueError("旧作答耗时字段不正确。")
            if payload.get("answer") is not None and not isinstance(payload["answer"], str):
                raise ValueError("旧答案字段不正确。")
            if type(payload.get("submitted")) is not bool:
                raise ValueError("旧提交状态字段不正确。")
            text = canonical(payload)
            records.append((sha(canonical([identifier, payload]).encode()), identifier, text))
        with self._connection() as conn:
            conn.executemany("INSERT OR IGNORE INTO legacy_answers(fingerprint,question_id,payload) VALUES (?,?,?)", records)
            return conn.total_changes

    def legacy_history(self):
        with self._connection() as conn:
            return [(row["question_id"], json.loads(row["payload"])) for row in conn.execute(
                "SELECT question_id,payload FROM legacy_answers ORDER BY imported_at DESC")]
