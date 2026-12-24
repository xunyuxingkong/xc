"""Validated Vault snapshots and a disposable SQLite index."""
import hashlib
import json
import os
import sqlite3
import threading
from contextlib import closing
from dataclasses import dataclass

from scripts.catalog import (MAX_KNOWLEDGE_ASSET, RECORD_TYPES, knowledge_assets, knowledge_paths,
                             learning_paths, module_tree, record_paths)
from scripts.validation import ValidationService
from .knowledge_links import index_links
from .projections import analysis_outline, public_occurrence, public_paper_question, public_question


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def sha(value):
    return hashlib.sha256(value).hexdigest()


# Version 3: question_strategy_index is keyed by link id (P0-03), so an
# index built with the old (question, strategy) key is rebuilt on refresh.
PROJECTION_VERSION = 3

# Kinds whose stored payload carries answers or solution text. The generic
# accessors never hand these out in full; callers that need the content ask
# the dedicated catalogues for it explicitly.
REDACTED_KINDS = {"occurrence": public_occurrence, "analysis": analysis_outline}


def redact(kind, payload):
    project = REDACTED_KINDS.get(kind)
    return project(payload) if project else payload


@dataclass(frozen=True)
class IndexStatus:
    revision: int
    updated: bool
    errors: tuple = ()


class Repository:
    def __init__(self, root, database):
        self.root = root.resolve()
        self.database = database
        self._refresh_lock = threading.Lock()
        self._parsed = {}
        self._schema_digests = None
        self._validator = None
        self._links_cache = {}
        self._links_lock = threading.Lock()
        self._schema_identity = None
        self._schema_lock = threading.Lock()
        self._snapshot_cache = None
        self._snapshot_lock = threading.Lock()
        self._family_map = None
        self._partition_map = None

    def partition_entries_for(self, question_id):
        """All B-partition registry entries for a question.

        Registry v1 entries carry family/subfamily/partition (role);
        older shapes carry family_id. A question may appear under
        several families (multi-family key) or roles -- every entry is
        kept so unseen gating can refuse ambiguous membership instead
        of silently taking the last one. Absent/unreadable registry
        means unknown -- never inferred from id or content hash."""
        if self._partition_map is None:
            mapping = {}
            path = self.root / "knowledge" / "family-partition.json"
            try:
                document = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                document = {}
            if isinstance(document, dict):
                for entry in document.get("entries", []):
                    if not isinstance(entry, dict) or not entry.get("question_id"):
                        continue
                    family = entry.get("family_id") or entry.get("family")
                    if not family:
                        continue
                    if entry.get("subfamily"):
                        family = f"{family}::{entry['subfamily']}"
                    role = entry.get("partition") or entry.get("role")
                    mapping.setdefault(entry["question_id"], []).append(
                        {"family_id": family, "role": role,
                         "eligibility": entry.get("eligibility")})
                for family in document.get("families", []):
                    if isinstance(family, dict) and family.get("family_id"):
                        for qid in family.get("question_ids", []):
                            mapping.setdefault(qid, []).append(
                                {"family_id": family["family_id"],
                                 "role": family.get("partition") or family.get("role"),
                                 "eligibility": family.get("eligibility")})
                for qid, family_id in document.items():
                    if isinstance(family_id, str) and qid not in (
                            "entries", "families", "meta", "counts"):
                        mapping.setdefault(qid, []).append(
                            {"family_id": family_id, "role": None,
                             "eligibility": None})
            self._partition_map = mapping
        return list(self._partition_map.get(question_id, []))

    def family_id_for(self, question_id):
        """Single registered family, or None when unknown or ambiguous
        (multi-family membership cannot prove one family's isolation)."""
        families = {e["family_id"] for e in self.partition_entries_for(question_id)}
        return families.pop() if len(families) == 1 else None

    def with_family(self, question):
        """Question copy enriched with registered family and roles.

        partition_roles/partition_families list every registry entry;
        family_id is set only for unambiguous single-family membership.
        A pre-set family_id on the record does not bypass role gating:
        registry roles are attached regardless."""
        entries = self.partition_entries_for(question["id"])
        if not entries:
            return question
        families = sorted({e["family_id"] for e in entries})
        enriched = {**question,
                    "partition_roles": [e["role"] for e in entries],
                    "partition_families": families,
                    "partition_eligibilities": [e["eligibility"] for e in entries]}
        if len(families) == 1 and not enriched.get("family_id"):
            enriched["family_id"] = families[0]
        return enriched

    def _database_identity(self):
        try:
            stat = os.stat(self.database)
        except OSError:
            return None
        return (str(self.database), stat.st_dev, stat.st_ino)

    def _connect(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.database, timeout=15)
        try:
            conn.row_factory = sqlite3.Row
            # Fast path: once this process has created/verified the schema
            # for this exact index file, connecting must stay read-only.
            # CREATE INDEX/TRIGGER IF NOT EXISTS still takes a write lock,
            # so running the DDL on every UI query froze clicks for the
            # whole background refresh transaction (15s busy timeout).
            # The sqlite_master probe is a plain read and also catches a
            # replaced/emptied file that happens to reuse the identity.
            if self._schema_identity is not None \
                    and self._schema_identity == self._database_identity() \
                    and conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='entries'"
                    ).fetchone():
                return conn
            with self._schema_lock:
                if self._schema_identity is not None \
                        and self._schema_identity == self._database_identity() \
                        and conn.execute(
                            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='entries'"
                        ).fetchone():
                    return conn
                self._ensure_schema(conn)
                self._schema_identity = self._database_identity()
            return conn
        except BaseException:
            conn.close()
            raise

    def _ensure_schema(self, conn):
        # WAL: UI readers must not queue behind the background refresh
        # commit (rollback journal needs EXCLUSIVE to commit).
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("""CREATE TABLE IF NOT EXISTS entries (
            kind TEXT NOT NULL, id TEXT NOT NULL, module TEXT, status TEXT, title TEXT NOT NULL,
            content TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(kind, id))""")
        conn.execute("CREATE INDEX IF NOT EXISTS entries_filter ON entries(kind, module, status)")
        # Derived projections for paper slots, analyses, strategies and variations.
        # They are rewritten inside the same transaction as `entries`, so a reader
        # never mixes two revisions.
        conn.execute("""CREATE TABLE IF NOT EXISTS paper_occurrences (
            paper_id TEXT NOT NULL, ordinal INTEGER NOT NULL, slot_key TEXT NOT NULL,
            occurrence_id TEXT NOT NULL, question_id TEXT, question_revision INTEGER,
            module TEXT, completeness TEXT, status TEXT, payload TEXT NOT NULL,
            PRIMARY KEY(paper_id, ordinal))""")
        conn.execute("CREATE INDEX IF NOT EXISTS paper_occurrences_question ON paper_occurrences(question_id)")
        conn.execute("""CREATE TABLE IF NOT EXISTS analysis_index (
            question_id TEXT NOT NULL, analysis_id TEXT NOT NULL, question_revision INTEGER NOT NULL,
            solution_key TEXT NOT NULL, role TEXT, status TEXT, payload TEXT NOT NULL,
            PRIMARY KEY(question_id, analysis_id))""")
        # P0-03: one question/revision/strategy may carry several
        # relations (preferred for one solution, rejected for another,
        # or a conflicting pair), so the derived key is the link id --
        # never (question_id, strategy_id), which collapsed them.
        conn.execute("""CREATE TABLE IF NOT EXISTS question_strategy_index (
            link_id TEXT NOT NULL, question_id TEXT NOT NULL, strategy_id TEXT NOT NULL,
            question_revision INTEGER NOT NULL,
            solution_key TEXT, role TEXT, applicability TEXT, verification TEXT, status TEXT,
            payload TEXT NOT NULL, PRIMARY KEY(link_id))""")
        self._migrate_strategy_index(conn)
        conn.execute("CREATE INDEX IF NOT EXISTS question_strategy_by_strategy ON question_strategy_index(strategy_id, role)")
        conn.execute("CREATE INDEX IF NOT EXISTS question_strategy_by_question ON question_strategy_index(question_id, strategy_id)")
        conn.execute("""CREATE TABLE IF NOT EXISTS variation_members (
            group_id TEXT NOT NULL, member_kind TEXT NOT NULL, member_id TEXT NOT NULL,
            relation TEXT NOT NULL, PRIMARY KEY(group_id, member_kind, member_id))""")
        conn.execute("CREATE INDEX IF NOT EXISTS variation_members_member ON variation_members(member_kind, member_id)")
        try:
            conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(kind UNINDEXED, id UNINDEXED, content, tokenize='trigram')")
            conn.execute("CREATE TRIGGER IF NOT EXISTS search_insert AFTER INSERT ON entries BEGIN INSERT INTO search_fts VALUES (new.kind, new.id, new.content); END")
            conn.execute("CREATE TRIGGER IF NOT EXISTS search_delete AFTER DELETE ON entries BEGIN DELETE FROM search_fts WHERE kind = old.kind AND id = old.id; END")
            conn.execute("CREATE TRIGGER IF NOT EXISTS search_update AFTER UPDATE ON entries BEGIN DELETE FROM search_fts WHERE kind = old.kind AND id = old.id; INSERT INTO search_fts VALUES (new.kind, new.id, new.content); END")
        except sqlite3.OperationalError as error:
            if not any(term in str(error) for term in ("no such tokenizer", "no such module")):
                raise

    @staticmethod
    def _migrate_strategy_index(conn):
        """Rebuild a pre-P0-03 index in place, preserving its rows.

        The old table was keyed by (question_id, strategy_id); its rows
        survive with the link id recovered from each payload, so a reader
        never loses the current revision merely by opening the index.
        The next refresh (forced by the projection version bump) rewrites
        the table from source and can then hold conflicting relations.
        """
        columns = [row[1] for row in conn.execute(
            "PRAGMA table_info(question_strategy_index)")]
        if not columns or "link_id" in columns:
            return
        rows = conn.execute(
            "SELECT question_id, strategy_id, question_revision, solution_key,"
            " role, applicability, verification, status, payload"
            " FROM question_strategy_index").fetchall()
        migrated = []
        for row in rows:
            payload = json.loads(row["payload"])
            migrated.append((payload["id"], row["question_id"], row["strategy_id"],
                             row["question_revision"], row["solution_key"],
                             row["role"], row["applicability"], row["verification"],
                             row["status"], row["payload"]))
        with conn:
            conn.execute("DROP TABLE question_strategy_index")
            conn.execute("""CREATE TABLE question_strategy_index (
                link_id TEXT NOT NULL, question_id TEXT NOT NULL, strategy_id TEXT NOT NULL,
                question_revision INTEGER NOT NULL,
                solution_key TEXT, role TEXT, applicability TEXT, verification TEXT, status TEXT,
                payload TEXT NOT NULL, PRIMARY KEY(link_id))""")
            conn.executemany(
                "INSERT INTO question_strategy_index VALUES (?,?,?,?,?,?,?,?,?,?)",
                migrated)

    def source_digests(self):
        files = {self.root / "knowledge" / name for name in ("taxonomy.yaml", "redirects.yaml", "sources.yaml")}
        files.update((self.root / "knowledge/methods").glob("*.md"))
        files.update(path for _, path in knowledge_paths(self.root))
        files.update((self.root / "schemas").glob("*.json"))
        assets = self.root / "questions/assets"
        files.update(path for path in assets.rglob("*") if path.is_file())
        files.update(learning_paths(self.root))
        for path in knowledge_assets(self.root):
            if path.resolve() != path or path.stat().st_size > MAX_KNOWLEDGE_ASSET:
                raise ValueError("知识附件不能使用链接或超过 10 MiB")
            files.add(path)
        for kind in ("question", *RECORD_TYPES):
            files.update(record_paths(self.root, kind))
        if any(not path.resolve().is_relative_to(self.root) for path in files):
            raise ValueError("资料目录中存在指向外部位置的文件")
        # Incremental hashing: the 30s refresh used to read+SHA256 every
        # source file (incl. all assets) each round. Cache by
        # (size, mtime_ns, ctime_ns, ino): ctime cannot be restored by
        # utime, so a same-size edit with a forged mtime still rehashes
        # (on Windows ctime is creation time; a forged-mtime same-size
        # edit there is caught by refresh(full=True), which clears this
        # cache). Fingerprint semantics otherwise unchanged.
        cache = getattr(self, "_digest_cache", None)
        if cache is None:
            cache = self._digest_cache = {}
        digests = {}
        for path in sorted(files):
            try:
                stat = path.stat()
            except OSError:
                digests[path] = None
                continue
            key = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
            hit = cache.get(path)
            if hit is not None and hit[0] == key:
                digests[path] = hit[1]
            else:
                digest = sha(path.read_bytes())
                cache[path] = (key, digest)
                digests[path] = digest
        return digests

    def source_fingerprint(self, digests=None):
        if digests is None:
            digests = self.source_digests()
        return sha(canonical([(path.relative_to(self.root).as_posix(), digest)
                              for path, digest in digests.items()]).encode())

    def _validate_sources(self, digests, full):
        schemas = self.root / "schemas"
        schema_digests = {path: digest for path, digest in digests.items() if path.parent == schemas}

        def read(path):
            if not path.resolve().is_relative_to(self.root):
                raise ValueError("源文件不在资料目录内")
            content = path.read_bytes()
            if sha(content) != digests.get(path):
                raise ValueError("源文件正在修改，请稍后重试。")
            return content.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")

        if full or self._schema_digests != schema_digests:
            self._parsed.clear()
            self._validator = ValidationService(self.root, read_schema=read)
            self._schema_digests = schema_digests
        parsed = {}

        def load(path, parser):
            digest = digests.get(path)
            previous = self._parsed.get(path)
            if previous is not None and previous[0] == digest:
                parsed[path] = previous
            else:
                parsed[path] = (digest, parser(read(path)))
            return parsed[path][1]

        result = self._validator.validate(load_parsed=load)
        self._parsed = parsed
        return result

    @property
    def root_id(self):
        return self._root_id

    @property
    def _root_id(self):
        # P0-09: identity of this data root, stamped into the index on
        # every successful refresh.  A shared index file must never serve
        # another root's questions, mappings or caches.
        return sha(str(self.root).encode())

    def _ours(self, conn):
        stored = self._meta(conn, "root_id")
        if stored is not None:
            return stored == self._root_id
        # Legacy index without a root stamp: only a never-refreshed index
        # (no fingerprint either) may be read; a fingerprinted legacy
        # index stays hidden until refresh proves it matches this root.
        return self._meta(conn, "fingerprint") is None

    @staticmethod
    def _meta(conn, key, default=None):
        row = conn.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    @staticmethod
    def _derived_rows(result):
        """Flatten the new entities into the derived tables of one revision."""
        records = result.records
        occurrences = []
        for item in records.get("occurrence", {}).values():
            occurrences.append((item["paper_id"], item["ordinal"], item["slot_key"], item["id"],
                                item["question_id"], item["question_revision"], item["module"],
                                item["completeness"], item["status"], canonical(item)))
        analyses = []
        for item in records.get("analysis", {}).values():
            analyses.append((item["question_id"], item["id"], item["question_revision"], item["solution_key"],
                             item["role"], item["status"], canonical(item)))
        links = []
        for item in records.get("strategy_link", {}).values():
            links.append((item["id"], item["question_id"], item["strategy_id"],
                          item["question_revision"], item["solution_key"], item["role"],
                          item["applicability"], item["verification"],
                          item["status"], canonical(item)))
        members = []
        for group in records.get("variation", {}).values():
            for member in group["members"]:
                members.append((group["id"], member["kind"], member["id"], member["relation"]))
        return {"paper_occurrences": occurrences, "analysis_index": analyses,
                "question_strategy_index": links, "variation_members": members}

    def refresh(self, *, full=False):
        """Reject invalid or changing input before committing a replacement view."""
        with self._refresh_lock:
            return self._refresh(full)

    def _refresh(self, full):
        if full:
            self._digest_cache = {}
        with closing(self._connect()) as conn:
            ours = self._ours(conn)
            revision = self._meta(conn, "revision", 0) if ours else 0
            try:
                digests = self.source_digests()
                fingerprint = self.source_fingerprint(digests)
                if not full and fingerprint == self._meta(conn, "fingerprint") and self._meta(conn, "projection_version") == PROJECTION_VERSION:
                    # Content identical to this root's sources: safe to
                    # claim the index (legacy unstamped index included).
                    if not ours:
                        with conn:
                            conn.execute("INSERT OR REPLACE INTO metadata VALUES (?,?)",
                                         ("root_id", canonical(self._root_id)))
                    return IndexStatus(self._meta(conn, "revision", 0), False)
                result = self._validate_sources(digests, full)
                if result.errors:
                    return IndexStatus(revision, False, tuple(result.errors))
                if self.source_fingerprint() != fingerprint:
                    return IndexStatus(revision, False, ("源文件正在修改，请稍后重试。",))
            except (OSError, ValueError) as exc:
                return IndexStatus(revision, False, (str(exc),))
            entries = {}
            for nid, node in result.nodes.items():
                meta = node["meta"]
                content = " ".join([nid, meta["title"], *meta["aliases"], *meta["keywords"], node["body"], canonical(meta)])
                entries["node", nid] = (meta["module"], meta["status"], meta["title"], content, canonical(node))
            for kind, records in result.records.items():
                for rid, item in records.items():
                    title = item.get("title") or item.get("stem") or rid
                    content = rid + " " + title + " " + " ".join(
                        option.get("text", "") for option in item.get("options", [])
                    )
                    if kind == "analysis":
                        # Solution text stays out of the searchable content so a query
                        # cannot probe for an answer through the index.
                        content = " ".join([rid, item["question_id"], item["solution_key"], item["role"]])
                    entries[kind, rid] = (item.get("module"), item.get("status"), title, content, canonical(item))
            derived = self._derived_rows(result)
            # No source re-hash inside the write transaction: the check
            # above already ran outside the lock, and re-reading every
            # source file while holding BEGIN IMMEDIATE blocked all UI
            # queries behind it. A source edited in the remaining window
            # simply makes the stored fingerprint stale, which the next
            # refresh detects and repairs; the committed snapshot itself
            # is one consistent validated revision.
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                revision = self._meta(conn, "revision", 0) if self._ours(conn) else 0
                if not full and self._ours(conn) and self._meta(conn, "fingerprint") == fingerprint and self._meta(conn, "projection_version") == PROJECTION_VERSION:
                    return IndexStatus(revision, False)
                stale = set(entries)
                for row in conn.execute("SELECT kind,id,payload FROM entries").fetchall():
                    key = (row["kind"], row["id"])
                    if key not in entries:
                        conn.execute("DELETE FROM entries WHERE kind=? AND id=?", key)
                    elif row["payload"] == entries[key][-1]:
                        stale.discard(key)
                conn.executemany("""INSERT INTO entries VALUES (?,?,?,?,?,?,?)
                    ON CONFLICT(kind,id) DO UPDATE SET module=excluded.module,status=excluded.status,
                    title=excluded.title,content=excluded.content,payload=excluded.payload""",
                                 [(*key, *entries[key]) for key in stale])
                for table, rows in derived.items():
                    conn.execute(f"DELETE FROM {table}")
                    if rows:
                        conn.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(rows[0]))})", rows)
                metadata = {"revision": revision + 1, "fingerprint": fingerprint, "taxonomy": module_tree(result.taxonomy),
                            "redirects": result.redirects, "projection_version": PROJECTION_VERSION,
                            "root_id": self._root_id}
                conn.executemany("INSERT OR REPLACE INTO metadata VALUES (?,?)",
                                 [(key, canonical(value)) for key, value in metadata.items()])
            return IndexStatus(revision + 1, True)

    def learning_snapshot(self):
        """Read one index revision for all learning projections.

        Cached by (revision, fingerprint) like the knowledge-links index:
        loading parses every node/question payload, which on the formal
        root is thousands of JSON documents, and callers ask on ordinary
        clicks (module switch, search keystroke, home tab). Callers treat
        the snapshot as read-only; a new revision replaces the cache.
        """
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return 0, [], {}, {}
            revision = self._meta(conn, "revision", 0)
            fingerprint = self._meta(conn, "fingerprint")
            key = (revision, fingerprint)
            if fingerprint is not None:
                with self._snapshot_lock:
                    cached = self._snapshot_cache
                if cached is not None and cached[0] == key:
                    return cached[1]
            tree = self._meta(conn, "taxonomy", [])
            entries = {}
            for row in conn.execute(
                "SELECT kind, payload FROM entries WHERE kind IN "
                "('node','question','curriculum','comparison','demo') ORDER BY id"
            ):
                entries.setdefault(row["kind"], []).append(json.loads(row["payload"]))
            snapshot = (revision, tree, entries, self._meta(conn, "redirects", {}))
            if fingerprint is not None:
                with self._snapshot_lock:
                    self._snapshot_cache = (key, snapshot)
            return snapshot

    def tree(self):
        with closing(self._connect()) as conn:
            return self._meta(conn, "taxonomy", []) if self._ours(conn) else []

    def revision(self):
        """Current index revision, for callers that stamp derived output."""
        with closing(self._connect()) as conn:
            return self._meta(conn, "revision", 0) if self._ours(conn) else 0

    def index_stamp(self):
        """Read the revision and content fingerprint of one committed index."""
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return 0, None
            return self._meta(conn, "revision", 0), self._meta(conn, "fingerprint")

    def get(self, kind, identifier, *, drafts=False):
        with closing(self._connect()) as conn:
            if not self._ours(conn):
                return None
            if kind == "node":
                redirects = self._meta(conn, "redirects", {})
                while identifier in redirects:
                    identifier = redirects[identifier]
            row = conn.execute("SELECT status,payload FROM entries WHERE kind=? AND id=?", (kind, identifier)).fetchone()
            if not row or (row["status"] and row["status"] != "published" and not (
                drafts and row["status"] in {"draft", "verified"}
            )):
                return None
            return redact(kind, json.loads(row["payload"]))

    def search(self, kind, query="", module=None, *, drafts=False, limit=200, offset=0, matches=None):
        """Search visible entries, applying any payload filter before paginating."""
        query = query.strip()
        filters, params = ["kind=?"], [kind]
        if module:
            filters.append("module=?"); params.append(module)
        filters.append("status IN ('published','draft','verified')" if drafts else "status='published'")
        with closing(self._connect()) as conn:
            if not self._ours(conn):
                return []
            if matches is not None:
                conn.create_function("matches_payload", 1, lambda payload: matches(json.loads(payload)))
                filters.append("matches_payload(payload)")
            if query:
                filters.append("instr(lower(content), lower(?)) > 0")
                params.append(query)
                if len(query) >= 3 and conn.execute("SELECT 1 FROM sqlite_master WHERE name='search_fts'").fetchone():
                    filters.append("""id IN (SELECT id FROM search_fts WHERE kind=? AND search_fts MATCH ?)""")
                    params.extend([kind, '"' + query.replace('"', '""') + '"'])
            order = " ORDER BY (id=? OR title=?) DESC, id" if query else " ORDER BY id"
            if query:
                params.extend((query, query))
            rows = conn.execute(
                "SELECT payload FROM entries WHERE " + " AND ".join(filters)
                + order + " LIMIT ? OFFSET ?",
                (*params, limit, max(0, offset)))
            return [redact(kind, json.loads(row["payload"])) for row in rows]

    # ---------- 原卷题位、解析、套路与变式查询 ----------

    @staticmethod
    def _statuses(drafts):
        return ("published", "draft", "verified") if drafts else ("published",)

    def paper_slots(self, paper_id, *, drafts=False, offset=0, limit=200):
        """Slots of one paper in original order; a slot without a question is kept.

        `limit=None` returns every slot from offset, which the paper reading view needs
        because a full paper must not be silently truncated at one page.
        """
        return self._read_slots(paper_id, drafts=drafts, offset=offset, limit=limit)

    def _read_slots(self, paper_id, *, drafts, offset=0, limit=None, for_exam=False):
        """Only the exam service may request private grading data."""
        if offset < 0 or (limit is not None and limit < 1):
            raise ValueError("分页范围无效")
        statuses = self._statuses(drafts)
        marks = ",".join("?" * len(statuses))
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return {"revision": 0, "total": 0, "slots": [],
                        "slot_count": 0, "question_count": 0}
            revision = self._meta(conn, "revision", 0)
            total = conn.execute(
                f"SELECT count(*) FROM paper_occurrences WHERE paper_id=? AND status IN ({marks})",
                (paper_id, *statuses)).fetchone()[0]
            rows = conn.execute(
                f"""SELECT o.payload AS slot, q.payload AS question
                    FROM paper_occurrences o
                    LEFT JOIN entries q ON q.kind='question' AND q.id=o.question_id AND q.status IN ({marks})
                    WHERE o.paper_id=? AND o.status IN ({marks})
                    ORDER BY o.ordinal, o.occurrence_id LIMIT ? OFFSET ?""",
                (*statuses, paper_id, *statuses, -1 if limit is None else limit, offset)).fetchall()
            slots = []
            for row in rows:
                occurrence = json.loads(row["slot"])
                question = json.loads(row["question"]) if row["question"] else None
                if for_exam:
                    slots.append({"slot": occurrence, "question": question})
                    continue
                slots.append({"slot": public_occurrence(occurrence),
                              "question": public_paper_question(question, occurrence) if question else None})
            return {"revision": revision, "total": total, "slots": slots,
                    "slot_count": total,
                    "question_count": len({item["slot"]["question_id"] for item in slots if item["slot"]["question_id"]})}

    def paper_slot_questions(self, paper_id, *, drafts=False):
        """Every distinct question of one paper, in first-appearance order."""
        statuses = self._statuses(drafts)
        marks = ",".join("?" * len(statuses))
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return []
            rows = conn.execute(
                f"""SELECT q.payload FROM paper_occurrences o
                    JOIN entries q ON q.kind='question' AND q.id=o.question_id AND q.status IN ({marks})
                    WHERE o.paper_id=? AND o.status IN ({marks}) ORDER BY o.ordinal, o.occurrence_id""",
                (*statuses, paper_id, *statuses)).fetchall()
            seen, questions = set(), []
            for row in rows:
                question = json.loads(row["payload"])
                if question["id"] not in seen:
                    seen.add(question["id"])
                    questions.append(public_question(question))
            return questions

    def question_occurrences(self, question_id, *, drafts=False):
        """Every paper slot that prints this logical question, with its paper."""
        statuses = self._statuses(drafts)
        marks = ",".join("?" * len(statuses))
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return []
            rows = conn.execute(
                f"""SELECT o.payload AS slot, p.payload AS paper
                    FROM paper_occurrences o
                    JOIN entries p ON p.kind='paper' AND p.id=o.paper_id AND p.status IN ({marks})
                    WHERE o.question_id=? AND o.status IN ({marks})
                    ORDER BY o.paper_id, o.ordinal""",
                (*statuses, question_id, *statuses)).fetchall()
            return [{"slot": public_occurrence(json.loads(row["slot"])),
                     "paper": json.loads(row["paper"])} for row in rows]

    def analyses(self, question_id, *, drafts=False, revealed=False):
        """Analyses of one question. Solution text needs an explicit reveal."""
        statuses = self._statuses(drafts)
        marks = ",".join("?" * len(statuses))
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return []
            rows = conn.execute(
                f"""SELECT payload FROM analysis_index WHERE question_id=? AND status IN ({marks})
                    ORDER BY analysis_id""", (question_id, *statuses)).fetchall()
            items = [json.loads(row["payload"]) for row in rows]
            return items if revealed else [analysis_outline(item) for item in items]

    # Deterministic relation order (P0-03): every relation of a strategy
    # is returned, ordered by revision, solution key, role and finally
    # link id, so no caller ever depends on insertion order or silently
    # takes the first of several relations.
    _LINK_ORDER = ("l.question_revision, l.solution_key IS NOT NULL, l.solution_key,"
                   " CASE l.role WHEN 'preferred' THEN 0 WHEN 'alternative' THEN 1"
                   " WHEN 'rejected' THEN 2 ELSE 3 END, l.link_id")

    def question_strategies(self, question_id, *, drafts=False):
        """All strategy relations of one question with their strategy record.

        Relations are returned whatever their verification; the shared
        applicability verdict is ``classify_link``/``classify_rows``.
        """
        statuses = self._statuses(drafts)
        marks = ",".join("?" * len(statuses))
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return []
            rows = conn.execute(
                f"""SELECT l.payload AS link, s.payload AS strategy
                    FROM question_strategy_index l
                    LEFT JOIN entries s ON s.kind='strategy' AND s.id=l.strategy_id AND s.status IN ({marks})
                    WHERE l.question_id=? AND l.status IN ({marks})
                    ORDER BY l.strategy_id, {self._LINK_ORDER}""",
                (*statuses, question_id, *statuses)).fetchall()
            return [{"link": json.loads(row["link"]),
                     "strategy": json.loads(row["strategy"]) if row["strategy"] else None}
                    for row in rows]

    def question_strategies_many(self, question_ids, *, drafts=False):
        """question_strategies for many questions in one query.

        Analytics verified-strategy counting used to open a connection
        per distinct question (~7.5k on the formal root). Returns
        {question_id: [rows]} with the same row shape/order.
        """
        ids = list(dict.fromkeys(question_ids))
        result = {identifier: [] for identifier in ids}
        if not ids:
            return result
        statuses = self._statuses(drafts)
        marks = ",".join("?" * len(statuses))
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return result
            for start in range(0, len(ids), 500):
                chunk = ids[start:start + 500]
                placeholders = ",".join("?" * len(chunk))
                rows = conn.execute(
                    f"""SELECT l.question_id AS qid, l.payload AS link,
                               s.payload AS strategy
                        FROM question_strategy_index l
                        LEFT JOIN entries s ON s.kind='strategy'
                            AND s.id=l.strategy_id AND s.status IN ({marks})
                        WHERE l.question_id IN ({placeholders})
                            AND l.status IN ({marks})
                        ORDER BY l.question_id, l.strategy_id, {self._LINK_ORDER}""",
                    (*statuses, *chunk, *statuses))
                for row in rows:
                    result[row["qid"]].append({
                        "link": json.loads(row["link"]),
                        "strategy": json.loads(row["strategy"]) if row["strategy"] else None})
            return result

    def strategy_questions(self, strategy_id, *, drafts=False, role=None):
        """Questions linked to one strategy, optionally filtered by role.

        Each row also carries the strategy record (or None when it is not
        visible), so callers can apply the shared applicability verdict
        instead of re-deriving it from the role alone.
        """
        statuses = self._statuses(drafts)
        marks = ",".join("?" * len(statuses))
        filters, params = ["l.strategy_id=?", f"l.status IN ({marks})"], [strategy_id, *statuses]
        if role:
            filters.append("l.role=?"); params.append(role)
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return []
            rows = conn.execute(
                f"""SELECT l.payload AS link, q.payload AS question, s.payload AS strategy
                    FROM question_strategy_index l
                    LEFT JOIN entries q ON q.kind='question' AND q.id=l.question_id AND q.status IN ({marks})
                    LEFT JOIN entries s ON s.kind='strategy' AND s.id=l.strategy_id AND s.status IN ({marks})
                    WHERE {' AND '.join(filters)} ORDER BY l.question_id, {self._LINK_ORDER}""",
                (*statuses, *statuses, *params)).fetchall()
            return [{"link": json.loads(row["link"]),
                     "question": public_question(json.loads(row["question"])) if row["question"] else None,
                     "strategy": json.loads(row["strategy"]) if row["strategy"] else None}
                    for row in rows]

    def variations(self, *, member_kind=None, member_id=None, module=None, drafts=False):
        """Variation groups, optionally narrowed to one member or module."""
        statuses = self._statuses(drafts)
        marks = ",".join("?" * len(statuses))
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return []
            filters, params = [f"e.status IN ({marks})"], [*statuses]
            if module:
                filters.append("e.module=?"); params.append(module)
            if member_kind or member_id:
                sub = "SELECT group_id FROM variation_members WHERE 1=1"
                if member_kind:
                    sub += " AND member_kind=?"; params.append(member_kind)
                if member_id:
                    sub += " AND member_id=?"; params.append(member_id)
                filters.append(f"e.id IN ({sub})")
            rows = conn.execute(
                f"""SELECT e.payload FROM entries e WHERE e.kind='variation' AND {' AND '.join(filters)}
                    ORDER BY e.id""", params).fetchall()
            return [json.loads(row["payload"]) for row in rows]

    def occurrence_counts(self, *, module=None, drafts=False):
        """Slot occurrences and distinct questions counted separately."""
        statuses = self._statuses(drafts)
        marks = ",".join("?" * len(statuses))
        filters, params = [f"status IN ({marks})"], [*statuses]
        if module:
            filters.append("module=?"); params.append(module)
        where = " AND ".join(filters)
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return {"slots": 0, "questions": 0, "missing_slots": 0}
            row = conn.execute(
                f"""SELECT count(*) AS slots, count(DISTINCT question_id) AS questions,
                    sum(CASE WHEN question_id IS NULL THEN 1 ELSE 0 END) AS missing
                    FROM paper_occurrences WHERE {where}""", params).fetchone()
            return {"slots": row["slots"], "questions": row["questions"], "missing_slots": row["missing"] or 0}

    def links(self, identifier, *, drafts=False):
        (forward, backward, _), redirects = self._knowledge_index(drafts)
        seen = set()
        while identifier in redirects and identifier not in seen:
            seen.add(identifier)
            identifier = redirects[identifier]
        return sorted(forward.get(identifier, ())), sorted(backward.get(identifier, ()))

    def resolve_knowledge_link(self, identifier, target, *, drafts=False):
        (_, _, resolve), _ = self._knowledge_index(drafts)
        return resolve(identifier, target)

    def _knowledge_index(self, drafts):
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            if not self._ours(conn):
                return (index_links([], {}), {})
            fingerprint = self._meta(conn, "fingerprint")
            revision = self._meta(conn, "revision", 0)
            redirects = self._meta(conn, "redirects", {})
            key = (revision, fingerprint, bool(drafts))
            with self._links_lock:
                cached = self._links_cache.get(key)
            if cached is None:
                statuses = "('published','draft','verified')" if drafts else "('published')"
                rows = conn.execute("SELECT payload FROM entries WHERE kind='node' AND status IN " + statuses + " ORDER BY id")
                cached = index_links([json.loads(row['payload']) for row in rows], redirects)
                with self._links_lock:
                    self._links_cache = {k: v for k, v in self._links_cache.items() if k[:2] == key[:2]}
                    self._links_cache[key] = cached
        return cached, redirects

    def obsidian_path(self, identifier, *, drafts=False):
        node = self.get("node", identifier, drafts=drafts)
        if not node:
            return None
        path = (self.root / node["path"]).resolve()
        return path if path.is_relative_to(self.root / "knowledge") and path.is_file() else None

    def asset_path(self, identifier):
        verified = self.verified_asset(identifier)
        return verified[0] if verified else None

    def verified_asset(self, identifier):
        """Return the path, digest and exact bytes checked against the index."""
        asset = self.get("asset", identifier)
        if not asset:
            return None
        base = (self.root / "questions/assets").resolve()
        path = (base / asset["path"]).resolve()
        if not path.is_relative_to(base) or not path.is_file() or path.stat().st_size > 25 * 1024 * 1024:
            return None
        data = path.read_bytes()
        return (path, asset["sha256"], data) if sha(data) == asset["sha256"] else None
