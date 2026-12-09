"""Validated Vault snapshots and a disposable SQLite index."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from scripts.catalog import RECORD_TYPES, knowledge_paths, module_tree, record_paths
from scripts.validation import ValidationService


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def sha(value):
    return hashlib.sha256(value).hexdigest()


@dataclass(frozen=True)
class IndexStatus:
    revision: int
    updated: bool
    errors: tuple = ()


class Repository:
    def __init__(self, root, database):
        self.root = root.resolve()
        self.database = database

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

    def source_fingerprint(self):
        files = {self.root / "knowledge" / name for name in ("taxonomy.yaml", "redirects.yaml", "sources.yaml")}
        files.update((self.root / "knowledge/methods").glob("*.md"))
        files.update(path for _, path in knowledge_paths(self.root))
        files.update((self.root / "schemas").glob("*.json"))
        assets = self.root / "questions/assets"
        files.update(path for path in assets.rglob("*") if path.is_file())
        for kind in ("question", *RECORD_TYPES):
            files.update(record_paths(self.root, kind))
        if any(not path.resolve().is_relative_to(self.root) for path in files):
            raise ValueError("资料目录中存在指向外部位置的文件")
        return sha(canonical([
            (path.relative_to(self.root).as_posix(), sha(path.read_bytes()) if path.exists() else None)
            for path in sorted(files)
        ]).encode())

    @staticmethod
    def _meta(conn, key, default=None):
        row = conn.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def refresh(self):
        """Reject invalid or changing input before committing a replacement view."""
        with closing(self._connect()) as conn:
            revision = self._meta(conn, "revision", 0)
            try:
                fingerprint = self.source_fingerprint()
                if fingerprint == self._meta(conn, "fingerprint"):
                    return IndexStatus(revision, False)
                result = ValidationService(self.root).validate()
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
                if self.source_fingerprint() != fingerprint:
                    return IndexStatus(self._meta(conn, "revision", 0), False, ("源文件正在修改，请稍后重试。",))
                revision = self._meta(conn, "revision", 0)
                if self._meta(conn, "fingerprint") == fingerprint:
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
                            "redirects": result.redirects}
                conn.executemany("INSERT OR REPLACE INTO metadata VALUES (?,?)",
                                 [(key, canonical(value)) for key, value in metadata.items()])
            return IndexStatus(revision + 1, True)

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

    def search(self, kind, query="", module=None, *, drafts=False, limit=200):
        """Use trigram FTS5 for longer queries and literal substring for short Chinese queries."""
        query = query.strip()
        filters, params = ["kind=?"], [kind]
        if module:
            filters.append("module=?"); params.append(module)
        filters.append("status IN ('published','draft','verified')" if drafts else "status='published'")
        with closing(self._connect()) as conn:
            if query:
                filters.append("instr(lower(content), lower(?)) > 0")
                params.append(query)
                if len(query) >= 3 and conn.execute("SELECT 1 FROM sqlite_master WHERE name='search_fts'").fetchone():
                    filters.append("""id IN (SELECT id FROM search_fts WHERE kind=? AND search_fts MATCH ?)""")
                    params.extend([kind, '"' + query.replace('"', '""') + '"'])
            rows = conn.execute(
                "SELECT payload FROM entries WHERE " + " AND ".join(filters)
                + " ORDER BY (id=? OR title=?) DESC, id LIMIT ?",
                (*params, query, query, limit))
            return [json.loads(row["payload"]) for row in rows]

    def links(self, identifier, *, drafts=False):
        node = self.get("node", identifier, drafts=drafts)
        if not node:
            return [], []
        rows = self.search("node", drafts=drafts, limit=-1)
        ids = {item["meta"]["id"] for item in rows}
        aliases = {item["meta"]["title"]: item["meta"]["id"] for item in rows}

        def targets(item):
            meta = item["meta"]
            result = set(meta["related_nodes"] + meta["prerequisites"])
            for link in re.findall(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]", item["body"]):
                key = link.rsplit("/", 1)[-1].removesuffix(".md")
                result.add(aliases.get(key, key))
            return sorted(result & ids)

        identifier = node["meta"]["id"]
        return targets(node), [item["meta"]["id"] for item in rows if identifier in targets(item)]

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
