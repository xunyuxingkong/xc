"""Validated Vault snapshots and a disposable SQLite index."""
import hashlib
import json
import sqlite3
import threading
from contextlib import closing
from dataclasses import dataclass

from scripts.catalog import (MAX_KNOWLEDGE_ASSET, RECORD_TYPES, knowledge_assets, knowledge_paths,
                             learning_paths, module_tree, record_paths)
from scripts.validation import ValidationService
from .knowledge_links import index_links


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def sha(value):
    return hashlib.sha256(value).hexdigest()


PROJECTION_VERSION = 1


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

    def _connect(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.database, timeout=15)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            conn.execute("""CREATE TABLE IF NOT EXISTS entries (
                kind TEXT NOT NULL, id TEXT NOT NULL, module TEXT, status TEXT, title TEXT NOT NULL,
                content TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(kind, id))""")
            conn.execute("CREATE INDEX IF NOT EXISTS entries_filter ON entries(kind, module, status)")
            try:
                conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(kind UNINDEXED, id UNINDEXED, content, tokenize='trigram')")
                conn.execute("CREATE TRIGGER IF NOT EXISTS search_insert AFTER INSERT ON entries BEGIN INSERT INTO search_fts VALUES (new.kind, new.id, new.content); END")
                conn.execute("CREATE TRIGGER IF NOT EXISTS search_delete AFTER DELETE ON entries BEGIN DELETE FROM search_fts WHERE kind = old.kind AND id = old.id; END")
                conn.execute("CREATE TRIGGER IF NOT EXISTS search_update AFTER UPDATE ON entries BEGIN DELETE FROM search_fts WHERE kind = old.kind AND id = old.id; INSERT INTO search_fts VALUES (new.kind, new.id, new.content); END")
            except sqlite3.OperationalError as error:
                if not any(term in str(error) for term in ("no such tokenizer", "no such module")):
                    raise
            return conn
        except BaseException:
            conn.close()
            raise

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
        return {path: sha(path.read_bytes()) if path.exists() else None for path in sorted(files)}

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

    @staticmethod
    def _meta(conn, key, default=None):
        row = conn.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def refresh(self, *, full=False):
        """Reject invalid or changing input before committing a replacement view."""
        with self._refresh_lock:
            return self._refresh(full)

    def _refresh(self, full):
        with closing(self._connect()) as conn:
            revision = self._meta(conn, "revision", 0)
            try:
                digests = self.source_digests()
                fingerprint = self.source_fingerprint(digests)
                if not full and fingerprint == self._meta(conn, "fingerprint") and self._meta(conn, "projection_version") == PROJECTION_VERSION:
                    return IndexStatus(revision, False)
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
                    entries[kind, rid] = (item.get("module"), item.get("status"), title, content, canonical(item))
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    if self.source_fingerprint() != fingerprint:
                        return IndexStatus(self._meta(conn, "revision", 0), False, ("源文件正在修改，请稍后重试。",))
                except (OSError, ValueError) as exc:
                    return IndexStatus(self._meta(conn, "revision", 0), False, (str(exc),))
                revision = self._meta(conn, "revision", 0)
                if not full and self._meta(conn, "fingerprint") == fingerprint and self._meta(conn, "projection_version") == PROJECTION_VERSION:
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
                metadata = {"revision": revision + 1, "fingerprint": fingerprint, "taxonomy": module_tree(result.taxonomy),
                            "redirects": result.redirects, "projection_version": PROJECTION_VERSION}
                conn.executemany("INSERT OR REPLACE INTO metadata VALUES (?,?)",
                                 [(key, canonical(value)) for key, value in metadata.items()])
            return IndexStatus(revision + 1, True)

    def learning_snapshot(self):
        """Read one index revision for all learning projections."""
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            revision = self._meta(conn, "revision", 0)
            tree = self._meta(conn, "taxonomy", [])
            entries = {}
            for row in conn.execute(
                "SELECT kind, payload FROM entries WHERE kind IN "
                "('node','question','curriculum','comparison','demo') ORDER BY id"
            ):
                entries.setdefault(row["kind"], []).append(json.loads(row["payload"]))
            return revision, tree, entries, self._meta(conn, "redirects", {})

    def tree(self):
        with closing(self._connect()) as conn:
            return self._meta(conn, "taxonomy", [])

    def get(self, kind, identifier, *, drafts=False):
        with closing(self._connect()) as conn:
            if kind == "node":
                redirects = self._meta(conn, "redirects", {})
                while identifier in redirects:
                    identifier = redirects[identifier]
            row = conn.execute("SELECT status,payload FROM entries WHERE kind=? AND id=?", (kind, identifier)).fetchone()
            if not row or (row["status"] and row["status"] != "published" and not (
                drafts and row["status"] in {"draft", "verified"}
            )):
                return None
            return json.loads(row["payload"])

    def search(self, kind, query="", module=None, *, drafts=False, limit=200, offset=0, matches=None):
        """Search visible entries, applying any payload filter before paginating."""
        query = query.strip()
        filters, params = ["kind=?"], [kind]
        if module:
            filters.append("module=?"); params.append(module)
        filters.append("status IN ('published','draft','verified')" if drafts else "status='published'")
        with closing(self._connect()) as conn:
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
            return [json.loads(row["payload"]) for row in rows]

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
        asset = self.get("asset", identifier)
        if not asset:
            return None
        base = (self.root / "questions/assets").resolve()
        path = (base / asset["path"]).resolve()
        if not path.is_relative_to(base) or not path.is_file() or path.stat().st_size > 25 * 1024 * 1024:
            return None
        return path if sha(path.read_bytes()) == asset["sha256"] else None
