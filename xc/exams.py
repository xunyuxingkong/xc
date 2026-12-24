"""Freeze a configured paper, accept timed answers, and grade on submission."""
import json
import hashlib
import random
import sqlite3
import threading
import time
from collections import Counter
from uuid import uuid4

from .learning.recognition import pool_allowed
from .repository import canonical
from .projections import question_family_key
from .training import grade, is_gradable, public_question
from .schema_migration import backup_before_schema_change
from scripts.catalog import MODULES


def timed_sections(profile, items, started):
    sections = profile.get('sections', [])
    if not any(section['duration_seconds'] is not None for section in sections):
        return []
    modules = [section['module'] for section in sections]
    counts = Counter(item['module'] for item in items)
    durations = [section['duration_seconds'] for section in sections]
    if (len(set(modules)) != len(modules)
            or counts != {section['module']: section['count'] for section in sections}
            or any(type(duration) is not int or duration < 1 for duration in durations)
            or sum(durations) != profile['duration_seconds']):
        raise ValueError('分模块计时要求模块不重复、各模块题量与试卷一致，且各模块时长之和等于整卷时长。')
    deadline = started
    result = []
    for module, duration in zip(modules, durations):
        deadline += duration
        result.append({'module': module, 'deadline': deadline})
    return result


def active_section(snapshot, now):
    return next((section for section in snapshot.get('timed_sections', []) if now < section['deadline']), None)


class ExamService:
    def __init__(self, training, repository):
        self.training, self.repo = training, repository
        self._locked_cache = None
        self._alias_cache = {}
        self._lock_read_conn = None
        self._lock_read_lock = threading.Lock()
        with self.training._connection() as conn:
            backup = backup_before_schema_change(conn, self.training.database, {'exams', 'exam_answers', 'exam_marks', 'exam_assets',
                                                                                'exam_positions', 'xc_schema_migrations'})
            quoted_backup = conn.execute('SELECT quote(?)', (str(backup) if backup else None,)).fetchone()[0]
            script = """
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS exams(
                    id TEXT PRIMARY KEY, paper_id TEXT NOT NULL, snapshot TEXT NOT NULL,
                    started INTEGER NOT NULL, deadline INTEGER NOT NULL, submitted INTEGER
                );
                CREATE TABLE IF NOT EXISTS exam_answers(
                    exam_id TEXT NOT NULL REFERENCES exams(id), question_id TEXT NOT NULL,
                    answer TEXT NOT NULL, PRIMARY KEY(exam_id,question_id)
                );
                CREATE TABLE IF NOT EXISTS exam_marks(
                    exam_id TEXT NOT NULL REFERENCES exams(id), question_id TEXT NOT NULL,
                    PRIMARY KEY(exam_id,question_id)
                );
                CREATE TABLE IF NOT EXISTS exam_assets(
                    exam_id TEXT NOT NULL REFERENCES exams(id), asset_id TEXT NOT NULL,
                    sha256 TEXT NOT NULL, content BLOB NOT NULL, PRIMARY KEY(exam_id,asset_id)
                );
                CREATE TABLE IF NOT EXISTS exam_positions(
                    exam_id TEXT PRIMARY KEY REFERENCES exams(id) ON DELETE CASCADE,
                    question_id TEXT NOT NULL
                );
                -- MIGRATION_LOG
                COMMIT;
            """
            log = f"INSERT OR IGNORE INTO xc_schema_migrations(component,version,backup_file) VALUES ('exams',1,{quoted_backup});"
            log += f"INSERT OR IGNORE INTO xc_schema_migrations(component,version,backup_file) VALUES ('exam_positions',1,{quoted_backup});"
            conn.executescript(script.replace('-- MIGRATION_LOG', log))

    def _freeze_question(self, question, drafts):
        from .learning.exercises import question_materials
        if not is_gradable(question):
            raise ValueError(f"题目答案状态为 {question.get('answer_status')}，不能进入计分模考：{question['id']}")
        group, by_id = question_materials(self.repo, question, drafts=drafts)
        if (question.get('group_id') and not group) or any(item is None for item in by_id.values()):
            raise ValueError(f"题目材料不可用：{question['id']}")
        return dict(question, materials=list(by_id.values()))

    @staticmethod
    def allows_full_exam(paper):
        """Legacy sample papers have no slot metadata."""
        if not any(key in paper for key in ("completeness", "expected_slots", "observed_slots")):
            return True
        expected = paper.get("expected_slots")
        return (paper.get("completeness") == "complete" and expected is not None
                and paper.get("observed_slots") in (None, expected))

    @staticmethod
    def _paper_question(item):
        from .projections import public_paper_question
        question, slot = item["question"], item["slot"]
        mapping = slot.get("option_key_map")
        if not mapping:
            return question
        display = public_paper_question(question, slot)
        reverse = {canonical: source for source, canonical in mapping.items()}
        keys = {option["key"] for option in question["options"]}
        if (display.get("paper_options_incomplete") or len(reverse) != len(mapping)
                or not reverse.keys() <= keys):
            raise ValueError("本卷选项映射不完整，不能开启整卷模考")
        answers = [reverse.get(key, key) for key in question["correct_answer"]]
        if slot.get("answer_in_paper") is not None and set(answers) != set(slot["answer_in_paper"]):
            raise ValueError("本卷答案与规范答案不一致")
        result = dict(question, options=display["options"], correct_answer=answers)
        if any(key != value for key, value in mapping.items()):
            result["exam_labels"] = mapping
        return result

    def start(self, paper_id, drafts=False):
        paper = self.repo.get("paper", paper_id, drafts=drafts)
        profile = self.repo.get("profile", paper["profile_id"], drafts=drafts) if paper else None
        if not profile:
            raise ValueError("试卷或考试配置不可用")
        if not self.allows_full_exam(paper):
            raise ValueError("本卷为节选、总题位数未知或题位数不符，不能开启整卷模考")
        slots = None
        if paper.get("completeness") is not None:
            expected = paper.get("expected_slots")
            slots = self.repo._read_slots(paper_id, drafts=drafts, for_exam=True)["slots"]
            if len(slots) != expected or any(
                    item["slot"]["completeness"] != "present" or not item["question"]
                    or item["question"].get("paper_options_incomplete") for item in slots):
                raise ValueError("本卷有未收录或不完整题位，不能开启整卷模考")
        question_ids = []
        for identifier in paper["sequence"]:
            if identifier in paper["group_ids"]:
                group = self.repo.get("group", identifier, drafts=drafts)
                if not group:
                    raise ValueError("题组不可用")
                question_ids.extend(group["question_ids"])
            else:
                question_ids.append(identifier)
        if paper.get("completeness") is not None:
            if question_ids != [item["question"]["id"] for item in slots]:
                raise ValueError("组卷顺序与登记题位不一致，不能开启整卷模考")
        # Answers and marks are keyed by question ID within an exam.
        if len(set(question_ids)) != len(question_ids):
            raise ValueError("同卷重复题目无法独立记录作答，不能开启整卷模考")
        items = []
        for index, qid in enumerate(question_ids):
            question = (self._paper_question(slots[index]) if slots is not None
                        else self.repo.get("question", qid, drafts=drafts))
            if not question:
                raise ValueError(f"题目不可用：{qid}")
            items.append(self._freeze_question(question, drafts))
        if not items:
            raise ValueError("试卷没有题目")
        return self._create(paper_id, paper, profile, items)

    def _create(self, paper_id, paper, profile, items):
        sections = timed_sections(profile, items, 0)
        asset_ids = set()
        for question in items:
            asset_ids.update(question.get('assets', []))
            for option in question.get('options', []):
                asset_ids.update(option.get('asset_ids', []))
            for material in question.get('materials', []):
                asset_ids.update(material.get('assets', []))
        assets, total_bytes = [], 0
        for identifier in sorted(asset_ids):
            asset = self.repo.get('asset', identifier)
            path = self.repo.asset_path(identifier)
            if not asset or not path:
                raise ValueError(f'考试附件不可用：{identifier}')
            content = path.read_bytes()
            if len(content) > 25 * 1024 * 1024 or hashlib.sha256(content).hexdigest() != asset['sha256']:
                raise ValueError(f'考试附件在读取时发生变化：{identifier}')
            total_bytes += len(content)
            if total_bytes > 128 * 1024 * 1024:
                raise ValueError('整卷附件超过 128 MiB，请缩小试卷范围。')
            assets.append((identifier, asset['sha256'], content))
        now = int(time.time())
        for section in sections:
            section['deadline'] += now
        session_id = uuid4().hex
        with self.training._connection() as conn:
            conn.execute("INSERT INTO exams VALUES (?,?,?,?,?,NULL)",
                         (session_id, paper_id, canonical(dict(paper=paper, profile=profile, items=items,
                                                             timed_sections=sections)),
                          now, now + profile["duration_seconds"]))
            conn.executemany("INSERT INTO exam_assets VALUES (?,?,?,?)",
                             [(session_id, identifier, digest, content) for identifier, digest, content in assets])
        # Step 4: creation presents nothing; exposure is recorded per
        # slot actually shown (record_question_shown), so unopened and
        # section-locked slots stay unexposed.
        return session_id

    def record_question_shown(self, session_id, question_id):
        """Exposure for one exam slot the panel actually rendered."""
        with self.training._connection() as conn:
            row = conn.execute("SELECT snapshot FROM exams WHERE id=?",
                               (session_id,)).fetchone()
        if not row:
            raise KeyError(session_id)
        try:
            items = json.loads(row["snapshot"])["items"]
        except (TypeError, ValueError, KeyError):
            return
        question = next((i for i in items if i.get("id") == question_id), None)
        if question is None:
            return
        enriched = self.repo.with_family(question) \
            if hasattr(self.repo, "with_family") else question
        self.training.record_exposure(
            question["id"], revision=question.get("revision", 1),
            source="exam", root_id=getattr(self.repo, "root_id", None),
            entry_point="exam", shown_scope="options",
            family_key=question_family_key(enriched))

    def asset(self, session_id, identifier):
        with self.training._connection() as conn:
            row = conn.execute("SELECT sha256,content FROM exam_assets WHERE exam_id=? AND asset_id=?",
                               (session_id, identifier)).fetchone()
            if not row:
                return None
            content = bytes(row['content'])
            if hashlib.sha256(content).hexdigest() != row['sha256']:
                raise ValueError(f'考试附件快照已损坏：{identifier}')
            return content

    def start_custom(self, module, count, duration_seconds, *, difficulty=None, source_type=None,
                     node_id=None, exclude_attempted=False, seed=0, drafts=False):
        """Build an exact-size practice paper without splitting material groups."""
        section = {'module': module, 'count': count, 'duration_seconds': duration_seconds}
        return self.start_custom_multi([section], difficulty=difficulty, source_type=source_type,
                                       node_id=node_id, exclude_attempted=exclude_attempted,
                                       seed=seed, drafts=drafts, allow_single=True)

    def start_custom_multi(self, sections, *, difficulty=None, source_type=None, node_id=None,
                           exclude_attempted=False, seed=0, drafts=False, allow_single=False):
        """Build an ordered multi-module paper with one timer for each module."""
        if not isinstance(sections, list) or not sections or (len(sections) < 2 and not allow_single):
            raise ValueError('请选择至少两个模考模块。')
        modules = [section.get('module') for section in sections if isinstance(section, dict)]
        counts = [section.get('count') for section in sections if isinstance(section, dict)]
        durations = [section.get('duration_seconds') for section in sections if isinstance(section, dict)]
        if (len(modules) != len(sections) or len(set(modules)) != len(modules)
                or any(module not in MODULES for module in modules)
                or any(type(count) is not int or not 1 <= count <= 300 for count in counts)
                or sum(counts) > 300):
            raise ValueError('模块不能重复；每模块题量需在 1 至 300 之间，整卷不超过 300 题。')
        if (any(type(duration) is not int or not 60 <= duration <= 86400 for duration in durations)
                or sum(durations) > 86400):
            raise ValueError('每模块时长至少 1 分钟，整卷时长不超过 1440 分钟。')
        if difficulty is not None and (type(difficulty) is not int or not 1 <= difficulty <= 5):
            raise ValueError('难度需在 1 至 5 之间。')
        if type(seed) is not int:
            raise ValueError('随机种子必须是整数。')
        if source_type is not None and source_type not in {'original', 'user_provided', 'exam'}:
            raise ValueError('题目来源无效。')
        if node_id is not None and (not isinstance(node_id, str) or not node_id.strip()):
            raise ValueError('知识点 ID 无效。')
        attempted = self.training.attempted_question_ids() if exclude_attempted else set()
        items = []
        normalized_sections = []
        for index, section in enumerate(sections):
            module, count = section['module'], section['count']
            pool = {item['id']: item for item in self.repo.search('question', module=module, drafts=drafts, limit=-1)
                    if (difficulty is None or item['difficulty'] == difficulty)
                    and (source_type is None or item['source']['type'] == source_type)
                    and (node_id is None or node_id in [item['primary_node_id'], *item['related_node_ids']])
                    and is_gradable(item)
                    and item['id'] not in attempted
                    # Custom assembly is a system-drawn pool: reserved
                    # questions never enter (would burn unseen
                    # eligibility). A formal whole-paper exam is the
                    # user's explicit paper choice and stays exempt.
                    and pool_allowed(self.repo.with_family(item)
                                     if hasattr(self.repo, 'with_family') else item)}
            groups, batches = set(), []
            for qid in sorted(pool):
                question = pool[qid]
                group_id = question.get('group_id')
                if not group_id:
                    batches.append([question])
                    continue
                if group_id in groups:
                    continue
                groups.add(group_id)
                group = self.repo.get('group', group_id, drafts=drafts)
                if not group or not group['question_ids'] or any(
                    member not in pool or pool[member].get('group_id') != group_id
                    for member in group['question_ids']
                ):
                    continue
                batches.append([pool[member] for member in group['question_ids']])
            random.Random(seed + index).shuffle(batches)
            combinations = {0: []}
            for batch in batches:
                for size in sorted(combinations, reverse=True):
                    new_size = size + len(batch)
                    if new_size <= count and new_size not in combinations:
                        combinations[new_size] = combinations[size] + [batch]
                if count in combinations:
                    break
            if count not in combinations:
                raise ValueError(f'{MODULES[module][0]} 符合条件的完整题目或题组不足 {count} 道，请调整条件。')
            for batch in combinations[count]:
                for question in batch:
                    items.append(self._freeze_question(question, drafts))
            normalized_sections.append({'module': module, 'count': count,
                                        'duration_seconds': section['duration_seconds']})
        total_count = sum(counts)
        total_duration = sum(durations)
        title = '自定义模拟 · ' + ' + '.join(MODULES[module][0] for module in modules) + f' · {total_count} 题'
        paper = {'id': 'CUSTOM', 'kind': 'custom', 'seed': seed, 'difficulty': difficulty,
                 'source_type': source_type, 'node_id': node_id, 'exclude_attempted': bool(exclude_attempted),
                 'sections': normalized_sections, 'sequence': [item['id'] for item in items]}
        profile = {'title': title, 'duration_seconds': total_duration, 'sections': normalized_sections}
        return self._create('CUSTOM', paper, profile, items)

    def unfinished(self):
        with self.training._connection() as conn:
            row = conn.execute("SELECT id FROM exams WHERE submitted IS NULL AND deadline>? "
                               "ORDER BY rowid DESC LIMIT 1", (int(time.time()),)).fetchone()
            return row["id"] if row else None

    def remember_position(self, session_id, qid):
        with self.training._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row, snapshot = self._load(conn, session_id)
            if not self._can_edit(row, snapshot, qid):
                return False
            conn.execute("INSERT OR REPLACE INTO exam_positions(exam_id,question_id) VALUES (?,?)",
                         (session_id, qid))
            return True

    def latest(self):
        with self.training._connection() as conn:
            row = conn.execute("SELECT id FROM exams ORDER BY rowid DESC LIMIT 1").fetchone()
            return row["id"] if row else None

    @staticmethod
    def _load(conn, session_id):
        row = conn.execute("SELECT * FROM exams WHERE id=?", (session_id,)).fetchone()
        if not row:
            raise ValueError("考试会话不存在")
        try:
            return row, json.loads(row["snapshot"])
        except (TypeError, ValueError) as error:
            raise ValueError("考试快照已损坏，无法恢复本场模考") from error

    def save(self, session_id, qid, answer):
        with self.training._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row, snapshot = self._load(conn, session_id)
            if not self._can_edit(row, snapshot, qid):
                return False
            conn.execute("INSERT OR REPLACE INTO exam_answers VALUES (?,?,?)", (session_id, qid, canonical(answer)))
            return True

    def _locked_sets(self):
        """(ids, hashes, families, corrupt) for unsubmitted unexpired exams.

        Cached by the active exam id set: snapshots are immutable after
        creation, so parsing them per question_locked call (the old path,
        ~2ms x every history/pool row) is pure waste. The cheap stamp
        query still runs per call, so start/submit/expiry take effect
        immediately. Corrupt snapshot fails closed via the flag.
        """
        # Persistent read connection: a fresh sqlite connect per call
        # paid ~1ms WAL recovery, negating the set cache in row loops.
        # Autocommit reads see each new commit (start/submit/expiry).
        with self._lock_read_lock:
            if self._lock_read_conn is None:
                self._lock_read_conn = sqlite3.connect(
                    self.training.database, timeout=15,
                    isolation_level=None, check_same_thread=False)
            conn = self._lock_read_conn
            active = tuple(sorted(row[0] for row in conn.execute(
                "SELECT id FROM exams WHERE submitted IS NULL AND deadline>?",
                (int(time.time()),))))
            if self._locked_cache is not None and self._locked_cache[0] == active:
                return self._locked_cache[1]
            rows = []
            if active:
                marks = ",".join("?" * len(active))
                rows = [row[0] for row in conn.execute(
                    f"SELECT snapshot FROM exams WHERE id IN ({marks})", active)]
        ids, hashes, families = set(), set(), set()
        for snapshot_text in rows:
            try:
                items = json.loads(snapshot_text)['items']
            except (TypeError, ValueError, KeyError):
                result = (frozenset(), frozenset(), frozenset(), True)
                self._locked_cache = (active, result)
                return result
            for item in items:
                if not isinstance(item, dict):
                    continue
                if item.get('id'):
                    ids.add(item['id'])
                if item.get('content_hash'):
                    hashes.add(item['content_hash'])
                fam = item.get('family_id') or item.get('question_family_id')
                if fam:
                    families.add(fam)
                elif hasattr(self.repo, 'partition_entries_for'):
                    families.update(e['family_id'] for e in
                                    self.repo.partition_entries_for(item.get('id')))
        result = (frozenset(ids), frozenset(hashes), frozenset(families), False)
        self._locked_cache = (active, result)
        return result

    def question_locked(self, identifier):
        """Unified exam-lock judgement for every non-exam entry point.

        A question is locked while any unsubmitted, unexpired exam contains
        it. Identity is the question ID (the same logical question printed in
        several papers shares one ID across its occurrences); a distinct ID
        carrying the same non-empty ``content_hash`` is the same question
        under another paper's record and locks with it. Callers must re-ask
        at display, submit, hint and resume time instead of trusting state
        captured before the exam started. Submission (or expiry) unlocks.
        """
        question_id = identifier.get('id') if isinstance(identifier, dict) else identifier
        content_hash = identifier.get('content_hash') if isinstance(identifier, dict) else None
        family_id = None
        if isinstance(identifier, dict):
            family_id = identifier.get('family_id') or identifier.get('question_family_id')
        ids, hashes, families, corrupt = self._locked_sets()
        if corrupt:
            return True
        if not ids and not hashes and not families:
            return False
        if question_id in ids:
            return True
        if question_id and (not content_hash or not family_id):
            # Resolve alias identity from the catalogue, drafts included:
            # a locked draft must not become reachable through its other ID.
            # Cached per id; only reached while an exam is actually active.
            if question_id not in self._alias_cache:
                try:
                    record = self.repo.get('question', question_id, drafts=True)
                except Exception:
                    record = None
                alias_hash = record.get('content_hash') if record else None
                alias_families = set()
                if record:
                    fam = record.get('family_id') or record.get('question_family_id')
                    if fam:
                        alias_families.add(fam)
                if not alias_families and hasattr(self.repo, 'partition_entries_for'):
                    alias_families.update(
                        e['family_id'] for e in self.repo.partition_entries_for(question_id))
                self._alias_cache[question_id] = (alias_hash, frozenset(alias_families))
            alias_hash, alias_families = self._alias_cache[question_id]
            content_hash = content_hash or alias_hash
            if not family_id and alias_families:
                return bool(alias_families & families) or \
                    (bool(content_hash) and content_hash in hashes)
        return (bool(content_hash) and content_hash in hashes) or \
            (bool(family_id) and family_id in families)

    def active_question(self, identifier):
        """Backward-compatible name for the unified lock judgement."""
        return self.question_locked(identifier)

    def state(self, session_id, *, submit=False):
        with self.training._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row, snapshot = self._load(conn, session_id)
            now = int(time.time())
            remaining = max(0, row["deadline"] - now)
            submitted = row["submitted"] or submit or not remaining
            if submitted and not row["submitted"]:
                conn.execute("UPDATE exams SET submitted=? WHERE id=?", (now, session_id))
            section = active_section(snapshot, now) if not submitted else None
            answers = {a["question_id"]: json.loads(a["answer"]) for a in conn.execute(
                "SELECT question_id,answer FROM exam_answers WHERE exam_id=?", (session_id,))}
            marks = [item["question_id"] for item in conn.execute(
                "SELECT question_id FROM exam_marks WHERE exam_id=? ORDER BY question_id", (session_id,))]
            items = snapshot["items"]
            position = conn.execute("SELECT question_id FROM exam_positions WHERE exam_id=?",
                                    (session_id,)).fetchone()
            # A position recorded by an older snapshot (or a removed question) is not a
            # usable cursor; callers fall back to the first question, as with no record.
            identifiers = {item["id"] for item in items}
            position_id = position[0] if position and position[0] in identifiers else None
            results = {
                q["id"]: {"correct": grade(q, answers.get(q["id"])), "answers": q["correct_answer"],
                          "grading": q.get("grading"), "solutions": q["solutions"],
                          **({"exam_labels": q["exam_labels"]} if "exam_labels" in q else {})}
                for q in items
            } if submitted else None
            return {"questions": [public_question(q) for q in items], "remaining": remaining,
                    "deadline": row["deadline"],
                    "section_deadlines": [(s['module'], s['deadline'])
                                          for s in snapshot.get('timed_sections', [])],
                    "position": position_id if not submitted else None,
                    "active_module": section['module'] if section else None,
                    "section_remaining": section['deadline'] - now if section else None,
                    "answers": answers, "submitted": bool(submitted), "results": results,
                    "marks": marks, "title": snapshot["profile"]["title"]}

    def set_mark(self, session_id, qid, marked):
        with self.training._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row, snapshot = self._load(conn, session_id)
            if not self._can_edit(row, snapshot, qid):
                return False
            if marked:
                conn.execute("INSERT OR IGNORE INTO exam_marks VALUES (?,?)", (session_id, qid))
            else:
                conn.execute("DELETE FROM exam_marks WHERE exam_id=? AND question_id=?", (session_id, qid))
            return True

    @staticmethod
    def _can_edit(row, snapshot, qid):
        now = int(time.time())
        if row['submitted'] is not None or now >= row['deadline']:
            return False
        question = next((item for item in snapshot['items'] if item['id'] == qid), None)
        if question is None:
            raise ValueError("题目不属于此试卷")
        section = active_section(snapshot, now)
        return section is None or section['module'] == question['module']
