"""Freeze a configured paper, accept timed answers, and grade on submission."""
import json
import time
from uuid import uuid4

from .repository import canonical
from .training import grade, public_question


class ExamService:
    def __init__(self, training, repository):
        self.training, self.repo = training, repository
        with self.training._connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS exams(
                    id TEXT PRIMARY KEY, paper_id TEXT NOT NULL, snapshot TEXT NOT NULL,
                    started INTEGER NOT NULL, deadline INTEGER NOT NULL, submitted INTEGER
                );
                CREATE TABLE IF NOT EXISTS exam_answers(
                    exam_id TEXT NOT NULL REFERENCES exams(id), question_id TEXT NOT NULL,
                    answer TEXT NOT NULL, PRIMARY KEY(exam_id,question_id)
                );
            """)

    def start(self, paper_id, drafts=False):
        paper = self.repo.get("paper", paper_id, drafts=drafts)
        profile = self.repo.get("profile", paper["profile_id"], drafts=drafts) if paper else None
        if not profile:
            raise ValueError("试卷或考试配置不可用")
        items = []
        for identifier in paper["sequence"]:
            if identifier in paper["group_ids"]:
                group = self.repo.get("group", identifier, drafts=drafts)
                if not group:
                    raise ValueError("题组不可用")
                ids = group["question_ids"]
            else:
                ids = [identifier]
            for qid in ids:
                question = self.repo.get("question", qid, drafts=drafts)
                if not question:
                    raise ValueError(f"题目不可用：{qid}")
                materials = [self.repo.get("material", key, drafts=drafts) for key in question.get("material_ids", [])]
                if any(item is None for item in materials):
                    raise ValueError(f"题目材料不可用：{qid}")
                items.append(dict(question, materials=materials))
        if not items:
            raise ValueError("试卷没有题目")
        now = int(time.time())
        session_id = uuid4().hex
        with self.training._connection() as conn:
            conn.execute("INSERT INTO exams VALUES (?,?,?,?,?,NULL)",
                         (session_id, paper_id, canonical(dict(paper=paper, profile=profile, items=items)),
                          now, now + profile["duration_seconds"]))
        return session_id

    def latest(self):
        with self.training._connection() as conn:
            row = conn.execute("SELECT id FROM exams ORDER BY rowid DESC LIMIT 1").fetchone()
            return row["id"] if row else None

    @staticmethod
    def _load(conn, session_id):
        row = conn.execute("SELECT * FROM exams WHERE id=?", (session_id,)).fetchone()
        if not row:
            raise ValueError("考试会话不存在")
        return row, json.loads(row["snapshot"])

    def save(self, session_id, qid, answer):
        with self.training._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row, snapshot = self._load(conn, session_id)
            if row["submitted"] or time.time() >= row["deadline"]:
                return False
            if not any(item["id"] == qid for item in snapshot["items"]):
                raise ValueError("题目不属于此试卷")
            conn.execute("INSERT OR REPLACE INTO exam_answers VALUES (?,?,?)", (session_id, qid, canonical(answer)))
            return True

    def state(self, session_id, *, submit=False):
        with self.training._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row, snapshot = self._load(conn, session_id)
            remaining = max(0, row["deadline"] - int(time.time()))
            submitted = row["submitted"] or submit or not remaining
            if submitted and not row["submitted"]:
                conn.execute("UPDATE exams SET submitted=? WHERE id=?", (int(time.time()), session_id))
            answers = {a["question_id"]: json.loads(a["answer"]) for a in conn.execute(
                "SELECT question_id,answer FROM exam_answers WHERE exam_id=?", (session_id,))}
            items = snapshot["items"]
            results = {
                q["id"]: {"correct": grade(q, answers.get(q["id"])), "answers": q["correct_answer"],
                          "grading": q.get("grading"), "solutions": q["solutions"]}
                for q in items
            } if submitted else None
            return {"questions": [public_question(q) for q in items], "remaining": remaining,
                    "answers": answers, "submitted": bool(submitted), "results": results,
                    "title": snapshot["profile"]["title"]}
