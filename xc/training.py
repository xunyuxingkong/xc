"""Transactional attempts and frozen question snapshots in the user database."""
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
from fractions import Fraction
from uuid import uuid4

from scripts.catalog import MODULES
from .learning.timing import normalize_timing, row_timing
from .projections import is_gradable, proven_family_key, public_question, question_family_key
from .repository import canonical
from .schema_migration import backup_before_schema_change


def _default_module_weights():
    module_ids = list(MODULES)
    base, remainder = divmod(100, len(module_ids))
    return {module: base + (index < remainder) for index, module in enumerate(module_ids)}


__all__ = ["TrainingService", "grade", "is_gradable", "public_question"]


def grade(question, answer):
    """Score one answer. Questions without a settled answer are never scored."""
    if not is_gradable(question):
        raise ValueError(f"题目答案状态为 {question.get('answer_status')}，不能自动判分：{question['id']}")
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
    def __init__(self, database, learner_id="local"):
        self.database = database
        # Single-user client: one learner identity unless caller proves
        # another. Legacy NULL learner rows stay unknown and still count.
        self.learner_id = learner_id
        self._history_cache = None
        self._exam_history_cache = None
        existed = database.exists()
        database.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as conn:
            backup = backup_before_schema_change(conn, database, {'attempts', 'review', 'review_events', 'review_settings',
                                                                 'review_states', 'legacy_answers', 'favorite_questions',
                                                                 'favorite_references', 'learning_plan', 'memory_cards',
                                                                 'memory_card_events', 'xc_schema_migrations',
                                                                 'drill_sets', 'drill_items', 'recognition_events',
                                                                 'attempt_context', 'strategy_hint_events', 'selection_sessions',
                                                                 'mistake_reason_events', 'short_practice_sessions',
                                                                 'selection_change_events', 'question_exposures', 'assessment_cohorts'}, existed=existed)
            conn.execute("PRAGMA journal_mode=WAL")
            quoted_backup = conn.execute('SELECT quote(?)', (str(backup) if backup else None,)).fetchone()[0]
            script = """
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS xc_schema_migrations (
                    component TEXT PRIMARY KEY, version INTEGER NOT NULL,
                    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, backup_file TEXT
                );
                CREATE TABLE IF NOT EXISTS attempts (
                    id TEXT PRIMARY KEY, question_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    snapshot TEXT NOT NULL, answer TEXT, elapsed_ms INTEGER NOT NULL DEFAULT 0,
                    -- P0-05 分列：elapsed_ms=有效(active)；三列 NULL=旧记录未知，不倒推。
                    active_ms INTEGER CHECK(active_ms >= 0),
                    paused_ms INTEGER CHECK(paused_ms >= 0),
                    unavailable_ms INTEGER CHECK(unavailable_ms >= 0),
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
                CREATE TABLE IF NOT EXISTS review_settings (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS review_states (
                    attempt_id TEXT PRIMARY KEY REFERENCES review(attempt_id),
                    state TEXT NOT NULL CHECK (state IN ('paused', 'mastered'))
                );
                CREATE TABLE IF NOT EXISTS legacy_answers (
                    fingerprint TEXT PRIMARY KEY, question_id TEXT NOT NULL, payload TEXT NOT NULL,
                    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS favorite_questions (
                    question_id TEXT PRIMARY KEY, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS favorite_references (
                    kind TEXT NOT NULL, reference_id TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(kind, reference_id)
                );
                CREATE TABLE IF NOT EXISTS learning_plan (
                    id INTEGER PRIMARY KEY CHECK (id=1), daily_questions INTEGER NOT NULL,
                    daily_minutes INTEGER NOT NULL, target_date TEXT, module_weights TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS memory_cards (
                    kind TEXT NOT NULL CHECK (kind IN ('formula','rule')), reference_id TEXT NOT NULL,
                    due TEXT NOT NULL, interval_days INTEGER NOT NULL, review_count INTEGER NOT NULL DEFAULT 0,
                    last_reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(kind, reference_id)
                );
                CREATE TABLE IF NOT EXISTS memory_card_events (
                    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, reference_id TEXT NOT NULL,
                    remembered INTEGER NOT NULL CHECK (remembered IN (0,1)),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS drill_sets (
                    id TEXT PRIMARY KEY, source_kind TEXT NOT NULL, source_id TEXT NOT NULL,
                    title TEXT NOT NULL, module TEXT, index_revision INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','finished')),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS drill_items (
                    set_id TEXT NOT NULL REFERENCES drill_sets(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL, question_id TEXT, question_revision INTEGER,
                    occurrence_id TEXT, source_number TEXT, gradable INTEGER NOT NULL DEFAULT 1,
                    skip_reason TEXT, attempt_id TEXT, correct INTEGER, updated_at TEXT,
                    state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','skipped','answered')),
                    PRIMARY KEY (set_id, position)
                );
                CREATE INDEX IF NOT EXISTS drill_items_question ON drill_items(question_id);
                CREATE INDEX IF NOT EXISTS drill_items_attempt ON drill_items(attempt_id);
                CREATE TABLE IF NOT EXISTS recognition_events (
                    id TEXT PRIMARY KEY, question_id TEXT NOT NULL, question_revision INTEGER NOT NULL,
                    module TEXT NOT NULL, candidate_nodes TEXT NOT NULL,
                    selected_node_id TEXT NOT NULL, reference_node_id TEXT NOT NULL,
                    reference_title TEXT NOT NULL, verification TEXT NOT NULL, source_status TEXT NOT NULL,
                    rationale TEXT NOT NULL, correct INTEGER NOT NULL CHECK(correct IN (0,1)),
                    elapsed_ms INTEGER NOT NULL CHECK(elapsed_ms >= 0),
                    active_ms INTEGER CHECK(active_ms >= 0),
                    paused_ms INTEGER CHECK(paused_ms >= 0),
                    unavailable_ms INTEGER CHECK(unavailable_ms >= 0),
                    attempt_id TEXT UNIQUE REFERENCES attempts(id),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS recognition_module ON recognition_events(module, created_at);
                -- 同法练习：只记录用户实际选定的解法与真实发出的提示。
                -- 旧作答没有这里的行，统计时按 unknown 处理，不补假事件。
                CREATE TABLE IF NOT EXISTS attempt_context (
                    attempt_id TEXT PRIMARY KEY REFERENCES attempts(id),
                    practice_kind TEXT NOT NULL CHECK (practice_kind IN ('strategy')),
                    occurrence_id TEXT, strategy_id TEXT, link_id TEXT,
                    hint_count INTEGER NOT NULL DEFAULT 0 CHECK (hint_count >= 0),
                    independent_answer INTEGER NOT NULL DEFAULT 1 CHECK (independent_answer IN (0,1)),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS strategy_hint_events (
                    id TEXT PRIMARY KEY, attempt_id TEXT NOT NULL REFERENCES attempts(id),
                    question_id TEXT NOT NULL, question_revision INTEGER NOT NULL,
                    strategy_id TEXT NOT NULL, level INTEGER NOT NULL CHECK (level >= 1),
                    source_kind TEXT NOT NULL, source_ref TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(attempt_id, level)
                );
                CREATE INDEX IF NOT EXISTS strategy_hint_attempt ON strategy_hint_events(attempt_id, level);
                CREATE INDEX IF NOT EXISTS attempt_context_strategy ON attempt_context(strategy_id);
                -- 错因事件：自由文本理由保留在 review.reason，事件只记 user 来源的可解释标签。
                -- 旧记录没有事件行，统计按 unknown 处理，不倒推、不补假事件。
                CREATE TABLE IF NOT EXISTS mistake_reason_events (
                    id INTEGER PRIMARY KEY, attempt_id TEXT NOT NULL REFERENCES attempts(id),
                    reason_code TEXT NOT NULL,
                    source TEXT NOT NULL CHECK (source IN ('user','derived')),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(attempt_id, source)
                );
                CREATE INDEX IF NOT EXISTS mistake_reason_source ON mistake_reason_events(source, reason_code);

                -- A5-08 独立选法会话：同一会话串联辨型、选法与作答。
                -- 一次作答只有一个 attempt；辨型事件与策略上下文是同一来源的两个侧面。
                CREATE TABLE IF NOT EXISTS selection_sessions (
                    id TEXT PRIMARY KEY, question_id TEXT NOT NULL, question_revision INTEGER NOT NULL,
                    module TEXT NOT NULL, stage TEXT NOT NULL CHECK (stage IN
                        ('recognition','selection','solving','recognition_only','completed')),
                    candidate_nodes TEXT NOT NULL, candidate_strategies TEXT NOT NULL,
                    recognition_event_id TEXT UNIQUE REFERENCES recognition_events(id),
                    selected_node_id TEXT, reference_node_id TEXT, recognition_correct INTEGER,
                    recognition_rationale TEXT, confidence INTEGER,
                    initial_strategy_id TEXT, initial_link_id TEXT, first_step TEXT,
                    selection_rationale TEXT, selection_status TEXT, selection_correct INTEGER,
                    efficiency_note TEXT, recommendation TEXT,
                    attempt_id TEXT UNIQUE REFERENCES attempts(id),
                    actual_strategy_id TEXT, actual_link_id TEXT, hinted INTEGER NOT NULL DEFAULT 0,
                    answer_correct INTEGER, deviation_recognition INTEGER,
                    deviation_selection INTEGER, deviation_execution INTEGER,
                    confirmed_reason TEXT,
                    -- P0-05 选法阶段分列（辨型在 recognition_events，求解在 attempts）。
                    selection_active_ms INTEGER CHECK(selection_active_ms >= 0),
                    selection_paused_ms INTEGER CHECK(selection_paused_ms >= 0),
                    selection_unavailable_ms INTEGER CHECK(selection_unavailable_ms >= 0),
                    unseen INTEGER CHECK(unseen IN (0,1)),
                    -- 第0.5步：测评批次与结局；旧记录 NULL=未知，不回填。
                    cohort_id TEXT, outcome TEXT CHECK(outcome IN
                        ('completed','skipped','exited','unknown')), exited_at TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS selection_sessions_open
                    ON selection_sessions(stage, created_at);
                -- P0-3 短练：只辨型/只核条件/只选第一步/只拒绝误用。
                -- 独立记录，不建 attempt、错题或整题分；reveal 区分独立短练
                -- 答后解释与连续训练延迟揭示。
                CREATE TABLE IF NOT EXISTS short_practice_sessions (
                    id TEXT PRIMARY KEY, question_id TEXT NOT NULL, question_revision INTEGER NOT NULL,
                    module TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK (kind IN
                        ('recognition','conditions','first_step','reject_misuse')),
                    stage TEXT NOT NULL CHECK (stage IN ('open','submitted','revealed')),
                    reveal TEXT NOT NULL DEFAULT 'immediate'
                        CHECK (reveal IN ('immediate','deferred')),
                    options TEXT NOT NULL, choice TEXT, correct INTEGER,
                    rationale TEXT, explanation TEXT,
                    active_ms INTEGER CHECK(active_ms >= 0),
                    paused_ms INTEGER CHECK(paused_ms >= 0),
                    unavailable_ms INTEGER CHECK(unavailable_ms >= 0),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                -- P0-3 换法记录：初选与实际方法分列，理由单独留痕。
                CREATE TABLE IF NOT EXISTS selection_change_events (
                    id INTEGER PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES selection_sessions(id),
                    initial_strategy_id TEXT, from_strategy_id TEXT, to_strategy_id TEXT,
                    reason TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS selection_change_session
                    ON selection_change_events(session_id, id);
                -- P0-06 题族曝光：呈现即记录，跨入口/重启持久；题族分组由 B
                -- 提供前以题目身份保守排除，同题异卷靠 question_id 一致性。
                CREATE TABLE IF NOT EXISTS question_exposures (
                    id INTEGER PRIMARY KEY, question_id TEXT NOT NULL,
                    question_revision INTEGER, family_key TEXT, source TEXT NOT NULL,
                    revealed TEXT NOT NULL DEFAULT 'face',
                    -- 第0.5步：资料集/学习者/入口/展示范围；旧记录 NULL=未知。
                    root_id TEXT, learner_id TEXT, entry_point TEXT,
                    shown_scope TEXT CHECK(shown_scope IN
                        ('stem','options','analysis','answer')),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                -- 第0.5步：独立测评批次，开始时冻结合格分母，资格后变不改分母。
                CREATE TABLE IF NOT EXISTS assessment_cohorts (
                    cohort_id TEXT PRIMARY KEY, learner_id TEXT, root_id TEXT,
                    family_key TEXT, model_id TEXT, module TEXT,
                    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    eligible_total INTEGER NOT NULL CHECK(eligible_total >= 0),
                    policy_version TEXT,
                    status TEXT NOT NULL DEFAULT 'open'
                        CHECK(status IN ('open','closed','abandoned'))
                );
                CREATE INDEX IF NOT EXISTS question_exposures_q
                    ON question_exposures(question_id, created_at);
                -- MIGRATION_LOG
                COMMIT;
            """
            log = (f"INSERT OR IGNORE INTO xc_schema_migrations(component,version,backup_file) VALUES ('training',3,{quoted_backup});"
                   f"INSERT OR IGNORE INTO xc_schema_migrations(component,version,backup_file) VALUES ('recognition',1,{quoted_backup});"
                   f"INSERT OR IGNORE INTO xc_schema_migrations(component,version,backup_file) VALUES ('strategy_practice',1,{quoted_backup});"
                   f"INSERT OR IGNORE INTO xc_schema_migrations(component,version,backup_file) VALUES ('learning_stats',1,{quoted_backup});"
                   f"INSERT OR IGNORE INTO xc_schema_migrations(component,version,backup_file) VALUES ('selection_session',1,{quoted_backup});"
                   f"INSERT OR IGNORE INTO xc_schema_migrations(component,version,backup_file) VALUES ('short_practice',1,{quoted_backup});")
            conn.executescript(script.replace('-- MIGRATION_LOG', log))
            # S3: unseen marker on selection sessions; NULL = legacy unknown,
            # never inferred as unseen for the fifth personal question.
            sel_cols = {row[1] for row in conn.execute("PRAGMA table_info(selection_sessions)")}
            if "unseen" not in sel_cols:
                conn.execute("ALTER TABLE selection_sessions ADD COLUMN unseen INTEGER CHECK(unseen IN (0,1))")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(question_exposures)")}
            if "family_key" not in columns:
                conn.execute("ALTER TABLE question_exposures ADD COLUMN family_key TEXT")
            # 第0.5步迁移：只加可空列，幂等；旧 NULL 保持未知，不回填。
            for column, ddl in (
                    ("cohort_id", "TEXT"),
                    ("outcome", "TEXT CHECK(outcome IN ('completed','skipped','exited','unknown'))"),
                    ("exited_at", "TEXT")):
                if column not in sel_cols:
                    conn.execute(f"ALTER TABLE selection_sessions ADD COLUMN {column} {ddl}")
            for column, ddl in (
                    ("root_id", "TEXT"), ("learner_id", "TEXT"), ("entry_point", "TEXT"),
                    ("shown_scope", "TEXT CHECK(shown_scope IN ('stem','options','analysis','answer'))")):
                if column not in columns:
                    conn.execute(f"ALTER TABLE question_exposures ADD COLUMN {column} {ddl}")
            conn.execute("CREATE INDEX IF NOT EXISTS selection_sessions_cohort "
                         "ON selection_sessions(cohort_id)")
            # Step 4: multi-solution identity persists (solution_key +
            # link revision), not just strategy/link ids. Additive
            # nullable; legacy rows stay unknown, never backfilled.
            for table, cols in (
                    ("selection_sessions", ("initial_solution_key", "actual_solution_key",
                                            "recommendation_link_id",
                                            "recommendation_solution_key")),
                    ("selection_change_events", ("initial_link_id", "from_link_id",
                                                 "to_link_id", "initial_solution_key",
                                                 "from_solution_key", "to_solution_key")),
                    ("attempt_context", ("solution_key",))):
                existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                for column in cols:
                    if column not in existing:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
            for table, cols in (
                    ("selection_sessions", ("initial_link_revision", "actual_link_revision")),
                    ("attempt_context", ("link_revision",))):
                existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                for column in cols:
                    if column not in existing:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} INTEGER")
            # P0-05: additive nullable timing buckets; existing rows keep
            # NULL = unknown breakdown, never backfilled from elapsed_ms.
            for table, prefix in (("attempts", ""), ("recognition_events", ""),
                                  ("selection_sessions", "selection_"),
                                  ("short_practice_sessions", "")):
                existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                for bucket in ("active_ms", "paused_ms", "unavailable_ms"):
                    column = prefix + bucket
                    if column not in existing:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} "
                                     f"INTEGER CHECK({column} >= 0)")
            conn.execute("UPDATE xc_schema_migrations SET version=max(version,3), backup_file=COALESCE(backup_file,?) "
                         "WHERE component='training'", (str(backup) if backup else None,))
            conn.execute("INSERT OR IGNORE INTO learning_plan "
                         "(id,daily_questions,daily_minutes,target_date,module_weights) VALUES (1,20,60,NULL,?)",
                         (canonical(_default_module_weights()),))

    @contextmanager
    def _connection(self):
        with closing(sqlite3.connect(self.database, timeout=15)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn

    def start(self, question, *, retry=False, materials=(), drill=None, recognition=None, strategy=None):
        if not is_gradable(question):
            raise ValueError(f"题目答案状态为 {question.get('answer_status')}，不能进入自动计分练习：{question['id']}")
        if drill is not None and (recognition is not None or strategy is not None):
            raise ValueError("题集作答不能同时绑定辨型或选法会话。")
        # Step 2 all-entry exposure: opening an attempt presents the face.
        self.record_exposure(
            question["id"], revision=question.get("revision", 1),
            source=("drill" if drill is not None else
                    "strategy" if strategy is not None else "training"),
            family_key=question_family_key(question))
        # A5-08: recognition + strategy describe one selection session and
        # share its single attempt; they are not two training sources.
        if strategy is not None:
            selected = strategy.get("strategy_id")
            if not isinstance(strategy, dict) or (selected is not None and
                                                  (not isinstance(selected, str) or not selected.strip())):
                raise ValueError("同法练习记录的解法字段无效。")
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if recognition is not None:
                if drill is not None:
                    raise ValueError("不能同时绑定辨型记录和题集。")
                event = conn.execute("SELECT * FROM recognition_events WHERE id=?", (recognition,)).fetchone()
                if not event or event["question_id"] != question["id"]:
                    raise ValueError("请先提交这道题的辨型判断。")
                if event["attempt_id"]:
                    if strategy is not None:
                        selected = strategy.get("strategy_id")
                        conn.execute("""INSERT OR IGNORE INTO attempt_context
                            (attempt_id,practice_kind,occurrence_id,strategy_id,link_id,
                             solution_key,link_revision)
                            VALUES (?,'strategy',?,?,?,?,?)""",
                            (event["attempt_id"], strategy.get("occurrence_id"),
                             selected.strip() if isinstance(selected, str) else None,
                             strategy.get("link_id"), strategy.get("solution_key"),
                             strategy.get("link_revision")))
                    return event["attempt_id"]
                if (event["question_revision"] != question.get("revision", 1)
                        or event["reference_node_id"] != question.get("primary_node_id")):
                    raise ValueError("题库已更新，请对新版本重新辨型。")
                previous = None
            elif drill is not None:
                item = conn.execute("SELECT * FROM drill_items WHERE set_id=? AND position=?", drill).fetchone()
                if not item or item["state"] != "pending" or item["gradable"] != 1:
                    raise ValueError("这个题位不可作答。")
                if item["question_id"] != question["id"]:
                    raise ValueError("题目与题集绑定的题位不一致。")
                if item["attempt_id"]:
                    return item["attempt_id"]
                if item["question_revision"] != question.get("revision", 1):
                    raise ValueError("题库已更新，无法开始此版本的题位。可跳过本题或重新组题集。")
                previous = None
            elif strategy is not None:
                previous = None
            else:
                previous = None if retry else conn.execute(
                    """SELECT id FROM attempts WHERE question_id=? AND NOT EXISTS (
                        SELECT 1 FROM drill_items WHERE drill_items.attempt_id=attempts.id
                    ) AND NOT EXISTS (
                        SELECT 1 FROM recognition_events WHERE recognition_events.attempt_id=attempts.id
                    ) AND NOT EXISTS (
                        SELECT 1 FROM attempt_context WHERE attempt_context.attempt_id=attempts.id
                    ) ORDER BY rowid DESC LIMIT 1""", (question["id"],)).fetchone()
            if previous:
                return previous["id"]
            attempt_id = uuid4().hex
            snapshot = dict(question, materials=list(materials))
            conn.execute("INSERT INTO attempts(id, question_id, revision, snapshot) VALUES (?,?,?,?)",
                         (attempt_id, question["id"], question.get("revision", 1), canonical(snapshot)))
            if drill is not None:
                conn.execute("UPDATE drill_items SET attempt_id=? WHERE set_id=? AND position=?",
                             (attempt_id, *drill))
            if recognition is not None:
                conn.execute("UPDATE recognition_events SET attempt_id=? WHERE id=?", (attempt_id, recognition))
            if strategy is not None:
                selected = strategy.get("strategy_id")
                conn.execute("""INSERT INTO attempt_context(attempt_id,practice_kind,occurrence_id,strategy_id,link_id,
                                    solution_key,link_revision)
                                VALUES (?,'strategy',?,?,?,?,?)""",
                             (attempt_id, strategy.get("occurrence_id"),
                              selected.strip() if isinstance(selected, str) else None,
                              strategy.get("link_id"), strategy.get("solution_key"),
                              strategy.get("link_revision")))
            return attempt_id

    def resume(self, attempt_id):
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
            if not row:
                raise KeyError(attempt_id)
            question = json.loads(row["snapshot"])
        self.record_exposure(question["id"], revision=question.get("revision", 1),
                             source="training_resume",
                             family_key=question_family_key(question))
        return {"id": attempt_id, "question": public_question(question),
                "answer": json.loads(row["answer"]) if row["answer"] is not None else None,
                "elapsed_ms": row["elapsed_ms"], "timing": row_timing(row),
                "submitted": bool(row["submitted_at"])}

    def save_answer(self, attempt_id, answer, elapsed_ms, timing=None):
        """Save answer + effective time; ``timing`` adds the P0-05 split.

        With a measured breakdown, elapsed_ms is its active bucket (paused
        and unavailable never count). Without one (legacy caller), advancing
        elapsed_ms invalidates any stored breakdown back to unknown instead
        of leaving a stale split that no longer sums to the record.
        """
        buckets = normalize_timing(timing)
        if buckets is not None:
            elapsed_ms = buckets[0]
        elapsed_ms = max(0, int(elapsed_ms))
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT elapsed_ms, submitted_at FROM attempts WHERE id=?",
                               (attempt_id,)).fetchone()
            if row is None or row["submitted_at"] is not None:
                return
            if buckets is not None and elapsed_ms >= row["elapsed_ms"]:
                conn.execute("UPDATE attempts SET answer=?, elapsed_ms=?, active_ms=?, "
                             "paused_ms=?, unavailable_ms=? WHERE id=?",
                             (canonical(answer), elapsed_ms, *buckets, attempt_id))
            elif buckets is None and elapsed_ms > row["elapsed_ms"]:
                conn.execute("UPDATE attempts SET answer=?, elapsed_ms=?, active_ms=NULL, "
                             "paused_ms=NULL, unavailable_ms=NULL WHERE id=?",
                             (canonical(answer), elapsed_ms, attempt_id))
            else:  # monotonic guard: never rewind time or its breakdown
                conn.execute("UPDATE attempts SET answer=? WHERE id=?",
                             (canonical(answer), attempt_id))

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
                item = conn.execute("SELECT set_id,state FROM drill_items WHERE attempt_id=?", (attempt_id,)).fetchone()
                if item and item["state"] != "pending":
                    raise ValueError("这个题位已经处理过。")
                conn.execute("UPDATE attempts SET correct=?, submitted_at=CURRENT_TIMESTAMP WHERE id=?",
                             (correct, attempt_id))
                context = conn.execute("SELECT hint_count,independent_answer FROM attempt_context WHERE attempt_id=?",
                                       (attempt_id,)).fetchone()
                if context:
                    # 独立作答与提示后作答分开；旧作答没有这行，保持 unknown。
                    conn.execute("UPDATE attempt_context SET independent_answer=? WHERE attempt_id=?",
                                 (int(context["hint_count"] == 0 and context["independent_answer"] == 1), attempt_id))
                if not correct:
                    first_interval = self._review_intervals(conn)[0]
                    conn.execute("INSERT INTO review(attempt_id,due,interval_days) VALUES (?,date('now','localtime',?),?)",
                                 (attempt_id, f"+{first_interval} days", first_interval))
                if item:
                    conn.execute("""UPDATE drill_items SET state='answered',correct=?,updated_at=CURRENT_TIMESTAMP
                                    WHERE attempt_id=?""", (correct, attempt_id))
                    self.finish_drill(conn, item["set_id"])
        # Step 5: every caller shows this as a result page (reference
        # answer + solutions), so exposure scope upgrades past the face.
        self.record_result_exposure(
            question["id"], revision=question.get("revision", 1),
            entry_point="practice_result",
            shown_scope="analysis" if question.get("solutions") else "answer",
            family_key=question_family_key(question))
        return {"correct": correct, "answers": question["correct_answer"],
                "grading": question.get("grading"), "solutions": question["solutions"]}

    @staticmethod
    def finish_drill(conn, set_id):
        conn.execute("""UPDATE drill_sets SET status='finished' WHERE id=? AND NOT EXISTS (
                       SELECT 1 FROM drill_items WHERE set_id=drill_sets.id AND state='pending')""", (set_id,))

    HINT_SOURCES = ("strategy_condition", "strategy_exclusion", "strategy_step")

    def record_hint(self, attempt_id, *, question_id, question_revision, strategy_id, level, source_kind, source_ref):
        """Record one revealed hint. The same level is never counted twice."""
        if type(level) is not int or level < 1:
            raise ValueError("提示级别无效。")
        if source_kind not in self.HINT_SOURCES:
            raise ValueError("提示来源无效。")
        if not all(isinstance(value, str) and value.strip()
                   for value in (question_id, strategy_id, source_ref)):
            raise ValueError("提示记录缺少来源信息。")
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            attempt = conn.execute("SELECT question_id, revision, submitted_at FROM attempts WHERE id=?",
                                   (attempt_id,)).fetchone()
            context = conn.execute("SELECT strategy_id FROM attempt_context WHERE attempt_id=?",
                                   (attempt_id,)).fetchone()
            if not attempt or not context:
                raise ValueError("这道题不是同法练习，无法记录提示。")
            if context["strategy_id"] is None:
                raise ValueError("未选定解法，不能记录提示。")
            if attempt["submitted_at"]:
                raise ValueError("已提交的作答不能追加提示。")
            if (attempt["question_id"] != question_id or attempt["revision"] != question_revision
                    or context["strategy_id"] != strategy_id):
                raise ValueError("提示与当前作答记录不一致。")
            existing = conn.execute("SELECT id FROM strategy_hint_events WHERE attempt_id=? AND level=?",
                                    (attempt_id, level)).fetchone()
            if existing:
                return existing["id"]
            event_id = uuid4().hex
            conn.execute("""INSERT INTO strategy_hint_events(id,attempt_id,question_id,question_revision,
                            strategy_id,level,source_kind,source_ref) VALUES (?,?,?,?,?,?,?,?)""",
                         (event_id, attempt_id, question_id, question_revision, strategy_id, level,
                          source_kind, source_ref))
            conn.execute("UPDATE attempt_context SET hint_count=(SELECT COUNT(*) FROM strategy_hint_events "
                         "WHERE attempt_id=?) WHERE attempt_id=?", (attempt_id, attempt_id))
            return event_id

    def hint_events(self, attempt_id):
        with self._connection() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM strategy_hint_events WHERE attempt_id=? ORDER BY level", (attempt_id,))]

    def attempt_context(self, attempt_id):
        """Recorded practice context of one attempt; older attempts have none (unknown)."""
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM attempt_context WHERE attempt_id=?", (attempt_id,)).fetchone()
        return dict(row) if row else None

    def record_exposure(self, question_id, *, revision=None, source, revealed="face",
                        family_key=None, root_id=None, learner_id=None,
                        entry_point=None, shown_scope=None):
        """P0-06: a presented question is exposed; loading without showing
        must not call this. Root/learner/entry/scope stay NULL when the
        caller cannot prove them; NULL never proves unseen."""
        if not question_id or not source:
            raise ValueError("曝光记录缺少题目或来源。")
        if shown_scope is None:
            shown_scope = {"face": "stem", "stem": "stem", "options": "options",
                           "analysis": "analysis", "answer": "answer"}.get(revealed)
        with self._connection() as conn:
            conn.execute("INSERT INTO question_exposures(question_id,question_revision,family_key,"
                         "source,revealed,root_id,learner_id,entry_point,shown_scope) "
                         "VALUES (?,?,?,?,?,?,?,?,?)",
                         (question_id, revision, family_key, source,
                          revealed, root_id, learner_id or self.learner_id,
                          entry_point or source, shown_scope))

    def record_result_exposure(self, question_id, *, revision=None, entry_point,
                               shown_scope, family_key=None, root_id=None):
        """Step 5: a result page upgrades exposure scope (analysis/answer).

        Idempotent per question+entry+scope so reload/replay of the same
        result page never stacks duplicate rows; a wider scope is a new
        row, never an in-place rewrite of the face exposure."""
        if shown_scope not in ("analysis", "answer"):
            raise ValueError("结果页曝光范围须为 analysis/answer。")
        with self._connection() as conn:
            seen = conn.execute(
                "SELECT 1 FROM question_exposures WHERE question_id=? "
                "AND entry_point=? AND shown_scope=? LIMIT 1",
                (question_id, entry_point, shown_scope)).fetchone()
        if seen:
            return False
        self.record_exposure(question_id, revision=revision, source=entry_point,
                             revealed=shown_scope, family_key=family_key,
                             root_id=root_id, entry_point=entry_point,
                             shown_scope=shown_scope)
        return True

    def start_assessment_cohort(self, eligible_total, *, family_key=None, model_id=None,
                                module=None, root_id=None, learner_id=None,
                                policy_version=None):
        """Freeze the eligible denominator at assessment start (step 0.5)."""
        if not isinstance(eligible_total, int) or eligible_total < 0:
            raise ValueError("合格分母须为非负整数。")
        from uuid import uuid4
        cohort_id = uuid4().hex
        with self._connection() as conn:
            conn.execute("INSERT INTO assessment_cohorts(cohort_id,learner_id,root_id,family_key,"
                         "model_id,module,eligible_total,policy_version) VALUES (?,?,?,?,?,?,?,?)",
                         (cohort_id, learner_id, root_id, family_key, model_id, module,
                          eligible_total, policy_version))
        return cohort_id

    def finish_assessment_cohort(self, cohort_id, status="closed"):
        if status not in ("closed", "abandoned"):
            raise ValueError("测评批次状态无效。")
        with self._connection() as conn:
            cursor = conn.execute("UPDATE assessment_cohorts SET status=? WHERE cohort_id=?",
                                  (status, cohort_id))
            if not cursor.rowcount:
                raise KeyError(cohort_id)

    @staticmethod
    def _scope_clause(root_id, learner_id):
        """Exposure counts when it matches the scope or its scope is
        unknown (NULL). A proven other root/learner is isolated; an
        unknown caller scope conservatively counts everything."""
        clauses, params = [], []
        for column, value in (("root_id", root_id), ("learner_id", learner_id)):
            if value is not None:
                clauses.append(f"({column} IS NULL OR {column}=?)")
                params.append(value)
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    def exposed_question_ids(self, *, root_id=None, learner_id=None):
        where, params = self._scope_clause(root_id, learner_id)
        with self._connection() as conn:
            return {row[0] for row in conn.execute(
                f"SELECT DISTINCT question_id FROM question_exposures{where}", params)}

    def exposed_family_keys(self, *, root_id=None, learner_id=None):
        where, params = self._scope_clause(root_id, learner_id)
        joiner = " AND " if where else " WHERE "
        with self._connection() as conn:
            return {row[0] for row in conn.execute(
                f"SELECT DISTINCT family_key FROM question_exposures{where}"
                f"{joiner}family_key IS NOT NULL", params)}

    def seen_question_ids(self, *, root_id=None, learner_id=None):
        """Any prior contact disqualifies unseen: scoped exposures plus
        legacy attempts/recognition/selection rows whose root/learner
        is unknown, so they count in every scope."""
        seen = self.exposed_question_ids(root_id=root_id, learner_id=learner_id)
        with self._connection() as conn:
            for table in ("attempts", "recognition_events",
                          "selection_sessions", "short_practice_sessions"):
                seen.update(row[0] for row in conn.execute(
                    f"SELECT DISTINCT question_id FROM {table}"))
            return seen

    @staticmethod
    def partition_unseen_reason(question):
        """Step 4 partition role gate: only a question whose every
        registry entry is a valid reserved entry in one single family
        may enter the unseen pool. Teaching/training/counterexample
        questions are meant to be shown, so unexposed ones must not be
        drawn as unseen; excluded/pending/unknown roles never enter.
        Multi-family membership (83 questions in the 2026-12-23
        registry) is ambiguous isolation, so it is excluded until B
        resolves it to one family -- never guessed."""
        roles = question.get("partition_roles")
        families = question.get("partition_families") or []
        if len(set(families)) > 1:
            return "multi_family"
        if not roles:
            return "partition_role_unknown"
        if any(role != "reserved" for role in roles):
            return "partition_role_" + "_".join(
                sorted({str(role) for role in roles if role != "reserved"}))
        eligibilities = question.get("partition_eligibilities") or []
        if any(e not in (None, "eligible", "valid", "reserved")
               for e in eligibilities):
            return "partition_ineligible"
        return None

    def unseen_eligible(self, question_id, family_key=None, *, root_id=None,
                        learner_id=None, content_hash=None,
                        partition_roles=None, partition_families=None,
                        partition_eligibilities=None):
        """Step 2+4: only a proven B-partition family with a valid
        reserved role can be unseen. Unknown family and hash-only
        identity never qualify; a hash match only proves the same
        content was already exposed."""
        if not family_key or not family_key.startswith("family:"):
            return False
        if self.partition_unseen_reason({
                "partition_roles": partition_roles,
                "partition_families": partition_families or [],
                "partition_eligibilities": partition_eligibilities or []}):
            return False
        learner_id = learner_id or self.learner_id
        if question_id in self.seen_question_ids(root_id=root_id,
                                                 learner_id=learner_id):
            return False
        exposed = self.exposed_family_keys(root_id=root_id, learner_id=learner_id)
        if family_key in exposed:
            return False
        return not content_hash or f"hash:{content_hash}" not in exposed

    def unseen_snapshot(self, *, root_id=None, learner_id=None):
        """(seen_ids, exposed_family_keys) in one connection.

        unseen_reason rebuilt both sets (5 table scans, 2 connections)
        per candidate in the draw loop; the loop creates no exposure
        until presentation is confirmed, so one snapshot is equivalent.
        """
        learner_id = learner_id or self.learner_id
        where, params = self._scope_clause(root_id, learner_id)
        joiner = " AND " if where else " WHERE "
        with self._connection() as conn:
            seen = {row[0] for row in conn.execute(
                f"SELECT DISTINCT question_id FROM question_exposures{where}", params)}
            families = {row[0] for row in conn.execute(
                f"SELECT DISTINCT family_key FROM question_exposures{where}"
                f"{joiner}family_key IS NOT NULL", params)}
            for table in ("attempts", "recognition_events",
                          "selection_sessions", "short_practice_sessions"):
                seen.update(row[0] for row in conn.execute(
                    f"SELECT DISTINCT question_id FROM {table}"))
            return seen, families

    def unseen_reason(self, question, *, root_id=None, learner_id=None, snapshot=None):
        """Exclusion reason for the unseen pool, or None when eligible."""
        family = proven_family_key(question)
        if family is None:
            # Multi-family membership has no single proven family.
            if len(set(question.get("partition_families") or [])) > 1:
                return "multi_family"
            return "unknown_family"
        role_reason = self.partition_unseen_reason(question)
        if role_reason:
            return role_reason
        if snapshot is None:
            snapshot = self.unseen_snapshot(root_id=root_id, learner_id=learner_id)
        seen, exposed = snapshot
        if question["id"] in seen:
            return "seen_question"
        if family in exposed:
            return "seen_family"
        digest = question.get("content_hash")
        if digest and f"hash:{digest}" in exposed:
            return "seen_content"
        return None

    def mark_feedback_seen(self, attempt_id):
        """P0-01: seeing selection feedback makes later solving hinted,
        even if no explicit hint level was revealed."""
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT submitted_at FROM attempts WHERE id=?", (attempt_id,)).fetchone()
            if not row:
                raise KeyError(attempt_id)
            if row["submitted_at"]:
                raise ValueError("已提交的作答不能追加反馈标记。")
            conn.execute("INSERT INTO attempt_context(attempt_id,practice_kind,independent_answer) "
                         "VALUES (?,'strategy',0) ON CONFLICT(attempt_id) DO UPDATE SET independent_answer=0",
                         (attempt_id,))

    def set_attempt_strategy(self, attempt_id, strategy_id, link_id, solution_key=None, link_revision=None):
        """Record the method actually used; initial choice lives in the session."""
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT submitted_at FROM attempts WHERE id=?", (attempt_id,)).fetchone()
            if not row:
                raise KeyError(attempt_id)
            if row["submitted_at"]:
                raise ValueError("已提交的作答不能更改实际方法。")
            conn.execute("""INSERT INTO attempt_context(attempt_id,practice_kind,strategy_id,link_id,
                                solution_key,link_revision)
                            VALUES (?,'strategy',?,?,?,?)
                            ON CONFLICT(attempt_id) DO UPDATE SET strategy_id=excluded.strategy_id,
                                link_id=excluded.link_id, solution_key=excluded.solution_key,
                                link_revision=excluded.link_revision""",
                         (attempt_id, strategy_id, link_id, solution_key, link_revision))

    def history(self):
        # Every home/learning/statistics refresh re-parsed every attempt
        # snapshot (7584 rows ~90-170ms, several times per switch).
        # Cache by a cheap version stamp; callers get row copies.
        with self._connection() as conn:
            stamp = conn.execute(
                "SELECT (SELECT count(*) FROM attempts WHERE submitted_at IS NOT NULL),"
                " (SELECT coalesce(max(rowid),0) FROM attempts WHERE submitted_at IS NOT NULL),"
                " (SELECT count(*) FROM attempt_context),"
                " (SELECT coalesce(sum(hint_count),0) FROM attempt_context),"
                " (SELECT coalesce(sum(independent_answer),0) FROM attempt_context)"
            ).fetchone()
            stamp = tuple(stamp)
            if self._history_cache is not None and self._history_cache[0] == stamp:
                return [dict(row) for row in self._history_cache[1]]
            rows = conn.execute("SELECT a.rowid AS sequence,a.id,a.question_id,a.revision,a.elapsed_ms,a.active_ms,a.paused_ms,a.unavailable_ms,a.correct,a.submitted_at,a.snapshot,"
                                "c.hint_count,c.independent_answer FROM attempts a "
                                "LEFT JOIN attempt_context c ON c.attempt_id=a.id "
                                "WHERE a.submitted_at IS NOT NULL ORDER BY a.rowid DESC")
            result = []
            for row in rows:
                question = json.loads(row['snapshot'])
                source = question.get('source') or {}
                result.append(dict(id=row['id'], attempt_id=row['id'], sequence=row['sequence'], source_kind='training',
                                   question_id=row['question_id'], revision=row['revision'],
                                   elapsed_ms=row['elapsed_ms'], timing=row_timing(row), correct=bool(row['correct']),
                                   submitted_at=row['submitted_at'], module=question['module'],
                                   status=question['status'], difficulty=question.get('difficulty'),
                                   question_source=source.get('type'),
                                   primary_node_id=question.get('primary_node_id'),
                                   family_key=question_family_key(question),
                                   hint_count=row['hint_count'],
                                   independent_answer=row['independent_answer']))
            self._history_cache = (stamp, result)
            return [dict(row) for row in result]

    def attempt_detail(self, attempt_id, *, drafts=False):
        with self._connection() as conn:
            row = conn.execute('SELECT question_id,revision,snapshot,answer,correct,elapsed_ms,active_ms,paused_ms,unavailable_ms,submitted_at '
                               'FROM attempts WHERE id=? AND submitted_at IS NOT NULL', (attempt_id,)).fetchone()
        if row is None:
            return None
        question = json.loads(row['snapshot'])
        if question['status'] != 'published' and not drafts:
            return None
        self.record_exposure(question['id'], revision=question.get('revision', 1),
                             source="history", revealed="answer",
                             family_key=question_family_key(question))
        return dict(question=question, answer=json.loads(row['answer']) if row['answer'] is not None else None,
                    correct=bool(row['correct']), revision=row['revision'], elapsed_ms=row['elapsed_ms'], timing=row_timing(row),
                    submitted_at=row['submitted_at'])

    def exam_history(self):
        with self._connection() as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'exams', 'exam_answers'} <= tables:
                return []
            stamp = tuple(conn.execute(
                "SELECT (SELECT count(*) FROM exams WHERE submitted IS NOT NULL),"
                " (SELECT coalesce(max(rowid),0) FROM exams WHERE submitted IS NOT NULL),"
                " (SELECT coalesce(sum(submitted),0) FROM exams WHERE submitted IS NOT NULL),"
                " (SELECT count(*) FROM exam_answers)").fetchone())
            if self._exam_history_cache is not None \
                    and self._exam_history_cache[0] == stamp:
                return [dict(row) for row in self._exam_history_cache[1]]
            sessions = list(conn.execute('SELECT rowid AS sequence,id,snapshot,submitted FROM exams WHERE submitted IS NOT NULL '
                                         'ORDER BY submitted DESC,rowid DESC'))
            result = []
            for session in sessions:
                snapshot = json.loads(session['snapshot'])
                answers = {row['question_id']: json.loads(row['answer']) for row in conn.execute(
                    'SELECT question_id,answer FROM exam_answers WHERE exam_id=?', (session['id'],))}
                submitted_at = datetime.fromtimestamp(session['submitted'], timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
                for index, question in enumerate(snapshot['items']):
                    source = question.get('source') or {}
                    answer = answers.get(question['id'])
                    result.append(dict(id=f"exam:{session['id']}:{question['id']}",
                                       attempt_id=session['id'], source_kind='exam',
                                       sequence=session['sequence'] * 1000 + index,
                                       question_id=question['id'], revision=question.get('revision', 1),
                                       elapsed_ms=0, correct=bool(grade(question, answer)),
                                       submitted_at=submitted_at, module=question['module'],
                                       status=question['status'], difficulty=question.get('difficulty'),
                                       question_source=source.get('type'),
                                       primary_node_id=question.get('primary_node_id'),
                                   family_key=question_family_key(question),
                                   hint_count=0, independent_answer=1))
            self._exam_history_cache = (stamp, result)
            return [dict(row) for row in result]

    def exam_detail(self, exam_id, question_id, *, drafts=False):
        with self._connection() as conn:
            row = conn.execute('SELECT snapshot,submitted FROM exams WHERE id=? AND submitted IS NOT NULL',
                               (exam_id,)).fetchone()
            if row is None:
                return None
            snapshot = json.loads(row['snapshot'])
            question = next((item for item in snapshot['items'] if item['id'] == question_id), None)
            if question is None or (question['status'] != 'published' and not drafts):
                return None
            answer_row = conn.execute('SELECT answer FROM exam_answers WHERE exam_id=? AND question_id=?',
                                      (exam_id, question_id)).fetchone()
        self.record_exposure(question['id'], revision=question.get('revision', 1),
                             source="exam_history", revealed="answer",
                             family_key=question_family_key(question))
        answer = json.loads(answer_row['answer']) if answer_row else None
        return dict(question=question, answer=answer, correct=bool(grade(question, answer)),
                    revision=question.get('revision', 1), elapsed_ms=None,
                    submitted_at=datetime.fromtimestamp(row['submitted'], timezone.utc).strftime('%Y-%m-%d %H:%M:%S'))

    def unfinished(self, *, module=None, drafts=False):
        with self._connection() as conn:
            result = []
            for row in conn.execute('SELECT id,question_id,snapshot,elapsed_ms,active_ms,paused_ms,unavailable_ms FROM attempts a '
                                    'WHERE submitted_at IS NULL AND rowid=(SELECT max(b.rowid) FROM attempts b '
                                    'WHERE b.question_id=a.question_id AND NOT EXISTS ('
                                    'SELECT 1 FROM drill_items i WHERE i.attempt_id=b.id) AND NOT EXISTS ('
                                    'SELECT 1 FROM recognition_events r WHERE r.attempt_id=b.id) AND NOT EXISTS ('
                                    'SELECT 1 FROM attempt_context c WHERE c.attempt_id=b.id)) ORDER BY rowid DESC'):
                question = json.loads(row['snapshot'])
                if (module is None or question['module'] == module) and (drafts or question['status'] == 'published'):
                    result.append(dict(id=row['id'], question_id=row['question_id'], module=question['module'],
                                       elapsed_ms=row['elapsed_ms'], timing=row_timing(row)))
            return result

    def attempted_question_ids(self):
        with self._connection() as conn:
            identifiers = {row['question_id'] for row in conn.execute('SELECT DISTINCT question_id FROM attempts')}
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='exam_answers'").fetchone():
                for row in conn.execute('SELECT question_id,answer FROM exam_answers'):
                    if json.loads(row['answer']) not in (None, '', []):
                        identifiers.add(row['question_id'])
            return identifiers

    def wrong_question_ids(self):
        with self._connection() as conn:
            return {row['question_id'] for row in conn.execute(
                'SELECT DISTINCT question_id FROM attempts WHERE correct=0 AND submitted_at IS NOT NULL')}

    def favorite_question_ids(self):
        with self._connection() as conn:
            return {row['question_id'] for row in conn.execute('SELECT question_id FROM favorite_questions')}

    def set_question_favorite(self, question_id, favorite):
        if not isinstance(question_id, str) or not question_id:
            raise ValueError('题目 ID 无效。')
        with self._connection() as conn:
            if favorite:
                conn.execute('INSERT OR IGNORE INTO favorite_questions(question_id) VALUES (?)', (question_id,))
            else:
                conn.execute('DELETE FROM favorite_questions WHERE question_id=?', (question_id,))

    def favorite_reference_ids(self):
        with self._connection() as conn:
            return {(row['kind'], row['reference_id']) for row in conn.execute(
                'SELECT kind,reference_id FROM favorite_references')}

    def set_reference_favorite(self, kind, identifier, favorite):
        if kind not in {'公式', '规则'} or not isinstance(identifier, str) or not identifier:
            raise ValueError('公式或规则 ID 无效。')
        with self._connection() as conn:
            if favorite:
                conn.execute('INSERT OR IGNORE INTO favorite_references(kind,reference_id) VALUES (?,?)', (kind, identifier))
            else:
                conn.execute('DELETE FROM favorite_references WHERE kind=? AND reference_id=?', (kind, identifier))

    @staticmethod
    def _review_intervals(conn):
        row = conn.execute("SELECT value FROM review_settings WHERE key='intervals'").fetchone()
        return json.loads(row["value"]) if row else [1, 3, 7, 14, 30]

    def review_intervals(self):
        with self._connection() as conn:
            return self._review_intervals(conn)

    def learning_plan(self):
        with self._connection() as conn:
            row = conn.execute("SELECT daily_questions,daily_minutes,target_date,module_weights "
                               "FROM learning_plan WHERE id=1").fetchone()
        return dict(daily_questions=row['daily_questions'], daily_minutes=row['daily_minutes'],
                    target_date=row['target_date'], module_weights=json.loads(row['module_weights']))

    def set_learning_plan(self, *, daily_questions, daily_minutes, target_date, module_weights):
        if type(daily_questions) is not int or not 1 <= daily_questions <= 500:
            raise ValueError('每日题量须为 1–500 的整数。')
        if type(daily_minutes) is not int or not 1 <= daily_minutes <= 1440:
            raise ValueError('每日学习时长须为 1–1440 分钟。')
        if target_date is not None:
            if not isinstance(target_date, str):
                raise ValueError('目标日期无效。')
            try:
                date.fromisoformat(target_date)
            except ValueError as error:
                raise ValueError('目标日期请使用 YYYY-MM-DD。') from error
        if not isinstance(module_weights, dict) or set(module_weights) != set(MODULES):
            raise ValueError('须为六个行测模块分别设置比重。')
        if (any(type(value) is not int or not 0 <= value <= 100 for value in module_weights.values())
                or sum(module_weights.values()) != 100):
            raise ValueError('模块比重须为 0–100 的整数，合计 100。')
        with self._connection() as conn:
            conn.execute("UPDATE learning_plan SET daily_questions=?,daily_minutes=?,target_date=?,module_weights=? "
                         "WHERE id=1", (daily_questions, daily_minutes, target_date, canonical(module_weights)))
        return self.learning_plan()

    def memory_card_states(self):
        with self._connection() as conn:
            return {(row['kind'], row['reference_id']): dict(due=row['due'],
                                                              interval_days=row['interval_days'],
                                                              review_count=row['review_count'],
                                                              last_reviewed_at=row['last_reviewed_at'])
                    for row in conn.execute('SELECT kind,reference_id,due,interval_days,review_count,last_reviewed_at '
                                            'FROM memory_cards')}

    def review_memory_card(self, kind, reference_id, remembered):
        if kind not in {'formula', 'rule'} or not isinstance(reference_id, str) or not reference_id.strip():
            raise ValueError('公式或规则 ID 无效。')
        if type(remembered) is not bool:
            raise ValueError('请指定是否回忆正确。')
        with self._connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute('SELECT interval_days FROM memory_cards WHERE kind=? AND reference_id=?',
                               (kind, reference_id)).fetchone()
            intervals = self._review_intervals(conn)
            if not remembered or row is None:
                days = intervals[0]
            else:
                days = next((day for day in intervals if day > row['interval_days']),
                            max(intervals[-1], row['interval_days']))
            conn.execute('''INSERT INTO memory_cards(kind,reference_id,due,interval_days,review_count,last_reviewed_at)
                VALUES (?,?,date('now','localtime',?),?,1,datetime('now','localtime'))
                ON CONFLICT(kind,reference_id) DO UPDATE SET due=excluded.due,
                    interval_days=excluded.interval_days,review_count=memory_cards.review_count+1,
                    last_reviewed_at=excluded.last_reviewed_at''',
                         (kind, reference_id, f'+{days} days', days))
            conn.execute('INSERT INTO memory_card_events(kind,reference_id,remembered) VALUES (?,?,?)',
                         (kind, reference_id, int(remembered)))
        return days

    def set_review_intervals(self, intervals):
        if (not isinstance(intervals, list) or not 1 <= len(intervals) <= 10
                or any(type(day) is not int or day < 1 or day > 3650 for day in intervals)
                or intervals != sorted(set(intervals))):
            raise ValueError("复习间隔请输入 1–3650 之间递增且不重复的整数，最多 10 项。")
        with self._connection() as conn:
            conn.execute("INSERT OR REPLACE INTO review_settings VALUES ('intervals',?)", (canonical(intervals),))

    def review_items(self, *, drafts=False, due_only=False, include_paused=False):
        with self._connection() as conn:
            sql = """SELECT r.*, a.question_id, a.snapshot, s.state AS inactive_state FROM review r
                JOIN attempts a ON r.attempt_id=a.id LEFT JOIN review_states s ON s.attempt_id=r.attempt_id
                WHERE 1=1"""
            if not include_paused:
                sql += " AND r.active=1"
            if due_only:
                sql += " AND r.active=1 AND r.due<=date('now','localtime')"
            items = []
            for row in conn.execute(sql + " ORDER BY r.due,a.rowid"):
                question = json.loads(row["snapshot"])
                if drafts or question["status"] == "published":
                    items.append(dict(attempt_id=row["attempt_id"], question_id=row["question_id"],
                                      module=question["module"], due=row["due"], reason=row["reason"],
                                      node_id=question.get("primary_node_id"), revision=question.get("revision", 1),
                                      active=bool(row["active"]),
                                      state='active' if row["active"] else row["inactive_state"] or 'paused'))
            return items

    def review_detail(self, attempt_id, *, drafts=False):
        with self._connection() as conn:
            row = conn.execute("""SELECT a.snapshot, a.answer, a.revision FROM attempts a
                JOIN review r ON r.attempt_id = a.id WHERE a.id=? AND a.submitted_at IS NOT NULL""",
                               (attempt_id,)).fetchone()
        if row is None:
            return None
        question = json.loads(row['snapshot'])
        if question['status'] != 'published' and not drafts:
            return None
        # Review shows stem+answer+analysis: same exposure as history.
        self.record_exposure(question['id'], revision=question.get('revision', 1),
                             source="review", revealed="answer",
                             entry_point="review", shown_scope="answer",
                             family_key=question_family_key(question))
        return question, json.loads(row['answer']), row['revision']

    def set_review_active(self, attempt_id, active):
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            result = conn.execute("UPDATE review SET active=? WHERE attempt_id=?", (int(bool(active)), attempt_id))
            if not result.rowcount:
                raise ValueError("复习记录不存在")
            if active:
                conn.execute("DELETE FROM review_states WHERE attempt_id=?", (attempt_id,))
            else:
                conn.execute("INSERT OR REPLACE INTO review_states VALUES (?,'paused')", (attempt_id,))

    def set_review_mastered(self, attempt_id):
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            result = conn.execute("UPDATE review SET active=0 WHERE attempt_id=?", (attempt_id,))
            if not result.rowcount:
                raise ValueError("复习记录不存在")
            conn.execute("INSERT OR REPLACE INTO review_states VALUES (?,'mastered')", (attempt_id,))

    def set_reason(self, attempt_id, reason):
        text = reason.strip()[:500]
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            result = conn.execute("UPDATE review SET reason=? WHERE attempt_id=?", (text, attempt_id))
            if result.rowcount:
                conn.execute("""INSERT INTO mistake_reason_events(attempt_id,reason_code,source)
                                VALUES (?,?,'user') ON CONFLICT(attempt_id,source) DO UPDATE SET
                                reason_code=excluded.reason_code, created_at=CURRENT_TIMESTAMP""",
                             (attempt_id, text))

    def mistake_reasons(self, *, source='user'):
        if source not in {'user', 'derived'}:
            raise ValueError('错因来源无效。')
        with self._connection() as conn:
            return [dict(row) for row in conn.execute(
                'SELECT attempt_id,reason_code,source,created_at FROM mistake_reason_events '
                'WHERE source=? ORDER BY created_at,attempt_id', (source,))]

    def review(self, attempt_id, correct):
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT interval_days FROM review WHERE attempt_id=? AND active=1", (attempt_id,)).fetchone()
            if not row:
                raise ValueError("复习记录不存在")
            intervals = self._review_intervals(conn)
            days = (next((day for day in intervals if day > row["interval_days"]),
                         max(intervals[-1], row["interval_days"])) if correct else intervals[0])
            conn.execute("UPDATE review SET interval_days=?,due=date('now','localtime',?) WHERE attempt_id=?",
                         (days, f"+{days} days", attempt_id))
            conn.execute("INSERT INTO review_events(attempt_id,correct) VALUES (?,?)", (attempt_id, bool(correct)))

    def statistics(self, *, module=None, drafts=False, from_date=None, to_date=None,
                   source='training', difficulty=None, question_source=None, node_ids=None):
        if source not in {'training', 'exam', 'all'}:
            raise ValueError('学习记录来源无效。')
        records = self.history() if source == 'training' else self.exam_history() if source == 'exam' else (
            self.history() + self.exam_history())
        entries = sorted((row for row in records if drafts or row['status'] == 'published'),
                         key=lambda row: (row['submitted_at'], row.get('sequence', 0)))
        seen, totals = set(), {}
        for row in entries:
            key = row["question_id"]
            first = key not in seen
            seen.add(key)
            date = datetime.fromisoformat(row['submitted_at']).replace(tzinfo=timezone.utc).astimezone().date().isoformat()
            if ((module and module != row['module']) or (from_date and date < from_date)
                    or (to_date and date > to_date)
                    or (difficulty is not None and row.get('difficulty') != difficulty)
                    or (question_source and row.get('question_source') != question_source)
                    or (node_ids is not None and row.get('primary_node_id') not in node_ids)):
                continue
            bucket = totals.setdefault(row["module"], dict(first=0, first_correct=0, repeat=0,
                                                          repeat_correct=0, elapsed_ms=0, elapsed_count=0, questions=set()))
            category = "first" if first else "repeat"
            bucket[category] += 1
            bucket[category + "_correct"] += int(row["correct"])
            if row['elapsed_ms'] > 0:
                bucket["elapsed_ms"] += row["elapsed_ms"]
                bucket["elapsed_count"] += 1
            bucket["questions"].add(key)
        for item in totals.values():
            item["questions"] = len(item["questions"])
            item['average_elapsed_ms'] = (item['elapsed_ms'] / item['elapsed_count']) if item['elapsed_count'] else None
        return totals

    def knowledge_statistics(self, *, module=None, drafts=False, from_date=None, to_date=None, source='training'):
        if source not in {'training', 'exam', 'all'}:
            raise ValueError('学习记录来源无效。')
        records = self.history() if source == 'training' else self.exam_history() if source == 'exam' else (
            self.history() + self.exam_history())
        totals = {}
        # Chronological so the first independent attempt per proven family
        # is the family outcome; repeats are rehearsal (step 3, R16).
        for row in sorted(records, key=lambda r: (r.get('submitted_at') or '',
                                                  r.get('sequence') or 0)):
            node_id = row.get('primary_node_id')
            if not node_id or (module and row['module'] != module):
                continue
            if not drafts and row['status'] != 'published':
                continue
            submitted = datetime.fromisoformat(row['submitted_at'])
            local_date = submitted.replace(tzinfo=timezone.utc).astimezone().date().isoformat()
            if (from_date and local_date < from_date) or (to_date and local_date > to_date):
                continue
            item = totals.setdefault(node_id, dict(
                node_id=node_id, module=row['module'], attempts=0, correct=0,
                elapsed_ms=0, elapsed_count=0, _families={}, _hinted_wrong=set(),
                hinted_attempts=0, unknown_attempts=0, repeat_attempts=0))
            item['attempts'] += 1
            item['correct'] += int(row['correct'])
            family = row.get('family_key')
            proven = family if family and family.startswith('family:') else None
            hint_count, independent = row.get('hint_count'), row.get('independent_answer')
            if hint_count is None and independent is None:
                kind = 'unknown'  # legacy/no context: never independent
            elif (hint_count or 0) > 0 or independent == 0:
                kind = 'hinted'
            else:
                kind = 'independent'
            if kind == 'unknown':
                item['unknown_attempts'] += 1
            elif kind == 'hinted':
                item['hinted_attempts'] += 1
                if proven and not row['correct']:
                    item['_hinted_wrong'].add(proven)
            elif not proven:
                item['unknown_attempts'] += 1  # unknown family proves nothing
            elif proven in item['_families']:
                item['repeat_attempts'] += 1
            else:
                item['_families'][proven] = bool(row['correct'])
            if row.get('elapsed_ms', 0) > 0:
                item['elapsed_ms'] += row['elapsed_ms']
                item['elapsed_count'] += 1
        result = []
        for item in totals.values():
            families = item.pop('_families')
            item['accuracy'] = item['correct'] / item['attempts']
            item['average_elapsed_ms'] = (item['elapsed_ms'] / item['elapsed_count']
                                          if item['elapsed_count'] else None)
            item['independent_families'] = len(families)
            item['wrong_families'] = sum(1 for ok in families.values() if not ok)
            item['independent_accuracy'] = (
                (len(families) - item['wrong_families']) / len(families)
                if families else None)
            item['hinted_wrong_families'] = len(item.pop('_hinted_wrong'))
            # Temporary threshold (plan step 3): >=5 proven independent
            # families AND >=1 independent error; review at step 9.
            item['weak_threshold'] = 5
            item['sample_sufficient'] = (item['independent_families'] >= 5
                                         and item['wrong_families'] > 0)
            item['pending_reason'] = None if item['sample_sufficient'] else (
                '独立题族不足5（临时阈值）' if item['independent_families'] < 5
                else '无独立错误，提示错/未知不触发薄弱判断')
            result.append(item)
        return sorted(result, key=lambda item: (item['accuracy'], -item['attempts'], item['node_id']))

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
