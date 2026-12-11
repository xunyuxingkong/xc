"""Local proposal review. Only explicit approval writes to the shared Vault."""
import difflib
import json
import re
from pathlib import PurePosixPath
from uuid import uuid4

from scripts.catalog import LEARNING_NAMES, MODULES, NODE_NAME, learning_kind
from scripts.migrate_v1_to_v2 import apply, replace
from scripts.validation import ValidationService

from .repository import canonical, sha
from .file_transactions import pending

MANAGED = {"taxonomy.yaml", "sources.yaml", "redirects.yaml"}
MAX_FILE = 2 * 1024 * 1024


class ProposalService:
    def __init__(self, root, directory):
        self.root, self.directory = root.resolve(), directory

    def _path(self, relative):
        path = PurePosixPath(relative)
        parts = path.parts
        if len(parts) < 2 or path.is_absolute() or ".." in parts or "\\" in relative or ":" in relative:
            raise ValueError("不允许的提案路径")
        if parts[0] == "knowledge":
            allowed = (len(parts) == 2 and path.name in MANAGED) or (
                len(parts) >= 3 and parts[1] in MODULES and NODE_NAME.fullmatch(path.name))
            kind = learning_kind(path)
            if kind:
                allowed = re.fullmatch(LEARNING_NAMES[kind] + r"-[A-Z0-9]+(?:-[A-Z0-9]+)*", path.stem) is not None
        else:
            allowed = parts[0] == "questions" and path.suffix == ".jsonl" and not any(p.startswith(".") for p in parts)
        destination = self.root / relative
        if not allowed or destination.resolve() != destination:
            raise ValueError(f"文件不在提案允许范围内：{relative}")
        return destination

    def _record(self, identifier):
        if re.fullmatch(r"[a-f0-9]{32}", identifier) is None:
            raise ValueError("提案 ID 无效")
        return self.directory / (identifier + ".json")

    def stage(self, title, changes):
        if not isinstance(title, str) or not title.strip() or not isinstance(changes, dict) or not changes:
            raise ValueError("提案需要标题和文件变更")
        if len(changes) > 40:
            raise ValueError("提案文件过多")
        files = {}
        for relative, content in changes.items():
            path = self._path(relative)
            if not isinstance(content, str) or len(content.encode()) > MAX_FILE:
                raise ValueError("提案超出单文件大小限制")
            former = path.read_bytes() if path.exists() else None
            files[relative] = {"before": sha(former) if former is not None else None, "content": content}
        identifier = uuid4().hex
        proposal = dict(id=identifier, title=title.strip(), status="draft", files=files)
        self.directory.mkdir(parents=True, exist_ok=True)
        replace(self._record(identifier), canonical(proposal).encode("utf-8"))
        return identifier

    def records(self):
        return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(self.directory.glob("*.json"))]

    def get(self, identifier):
        return json.loads(self._record(identifier).read_text(encoding="utf-8"))

    def _snapshot(self, proposal):
        originals, changes = {}, {}
        for relative, entry in proposal["files"].items():
            path = self._path(relative)
            former = path.read_bytes() if path.exists() else None
            if (sha(former) if former is not None else None) != entry["before"]:
                raise ValueError(f"源文件已更新，请重新生成提案：{relative}")
            originals[relative], changes[relative] = former, entry["content"].encode("utf-8")
        return originals, changes

    def inspect(self, identifier):
        proposal = self.get(identifier)
        if proposal["status"] != "draft":
            return proposal, "", ()
        originals, changes = self._snapshot(proposal)
        differences = []
        for name, content in changes.items():
            differences.extend(difflib.unified_diff((originals[name] or b"").decode("utf-8").splitlines(),
                                                   content.decode("utf-8").splitlines(), name, name, lineterm=""))
        result = ValidationService(self.root).validate(changes)
        return proposal, "\n".join(differences), tuple(result.errors)

    def approve(self, identifier):
        proposal, _, errors = self.inspect(identifier)
        if proposal["status"] != "draft" or errors:
            raise ValueError("提案状态不可发布或资料校验未通过")
        originals, changes = self._snapshot(proposal)
        journal = self.directory.parent / 'file-transactions'
        proposal["status"] = "applying"
        replace(self._record(identifier), canonical(proposal).encode("utf-8"))
        try:
            apply(self.root, changes, originals, journal)
        except BaseException:
            if not pending(journal):
                proposal["status"] = "draft"
                replace(self._record(identifier), canonical(proposal).encode("utf-8"))
            raise
        proposal["status"] = "approved"
        replace(self._record(identifier), canonical(proposal).encode("utf-8"))

    def reconciliation(self, identifier):
        proposal = self.get(identifier)
        if proposal['status'] != 'applying':
            raise ValueError('只有状态未确认的提案需要核对。')
        if pending(self.directory.parent / 'file-transactions'):
            raise ValueError('请先检查并恢复未完成的文件事务。')
        if not isinstance(proposal.get('files'), dict) or not proposal['files']:
            raise ValueError('提案文件清单无效。')
        before, after = [], []
        for relative, entry in proposal['files'].items():
            path = self._path(relative)
            current = sha(path.read_bytes()) if path.exists() else None
            before.append(current == entry['before'])
            after.append(current == sha(entry['content'].encode('utf-8')))
        if all(before):
            return 'draft'
        if all(after):
            return 'approved'
        raise ValueError('文件与提案前后状态均不一致，请保留记录并人工核对。')

    def reconcile(self, identifier):
        state = self.reconciliation(identifier)
        proposal = self.get(identifier)
        if proposal['status'] != 'applying':
            raise ValueError('提案状态已变化，请重新核对。')
        proposal['status'] = state
        replace(self._record(identifier), canonical(proposal).encode('utf-8'))
        return state

    def reject(self, identifier):
        record = self._record(identifier)
        proposal = self.get(identifier)
        if proposal["status"] != "draft":
            raise ValueError("只能退回待审核提案")
        proposal["status"] = "rejected"
        replace(record, canonical(proposal).encode("utf-8"))
