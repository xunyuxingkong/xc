"""Generate Obsidian navigation notes from the verified index, never a second copy.

Rules this tool keeps:

- dry-run by default; ``--apply`` is required to touch the output directory.
- only files carrying the generator marker may be replaced or removed;
  a hand-written note with the same name is reported as a conflict and kept.
- every note is written to a temporary file in the same directory and then
  swapped in with ``os.replace``, so a half-written note never appears.
- a note states the index revision and its own body hash, so a stale view can
  be recognised after the underlying content changes.
"""
import argparse
import hashlib
import json
import os
import sys
from tempfile import NamedTemporaryFile
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.catalog import MODULES, ROOT
from xc.learning.browse import COMPLETENESS_LABELS, paper_label, slot_number_label
from xc.repository import Repository

GENERATOR = "export_obsidian_views"
VERSION = 1
MARKER = "xc_generated"
STATUS_NOTE = "投影状态.md"
AXES = ("paper", "module", "knowledge", "method", "question")
# ``question`` stays opt-in: it multiplies the note count by the size of the bank.
DEFAULT_AXES = ("paper", "module", "knowledge", "method")


def header(revision, digest, axis, fingerprint=None):
    return "\n".join([
        "---",
        f"{MARKER}: true",
        f"xc_generator: {GENERATOR}",
        f"xc_version: {VERSION}",
        f"xc_axis: {axis}",
        f"xc_revision: {revision}",
        *([f"xc_source_fingerprint: {fingerprint}"] if fingerprint else []),
        f"xc_sha256: {digest}",
        "---",
        "",
    ])


def front_matter(text):
    """The YAML block at the top of a note, or an empty string."""
    text = text.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return ""
    end = text.find("\n---\n", 4)
    return text[4:end] if end > 0 else ""


def is_generated(text):
    """A file is ours only when the marker sits in its front matter."""
    return f"{MARKER}: true" in [line.strip() for line in front_matter(text).splitlines()]


def revision_of(text):
    """Revision stamped in the front matter, or None when absent."""
    for line in front_matter(text).splitlines():
        if line.startswith("xc_revision:"):
            try:
                return int(line.split(":", 1)[1].strip())
            except ValueError:
                return None
    return None


def desktop_status(repository):
    """Compare content across the exporter and desktop's independent indexes."""
    output = repository.root / "knowledge/private/generated"
    path = output / STATUS_NOTE
    try:
        if path.resolve() != path or not path.is_file():
            return ""
        with path.open(encoding="utf-8", errors="replace") as file:
            text = file.read(2048)
    except OSError:
        return "无法读取 Obsidian 投影状态。"
    if not is_generated(text):
        return ""
    _, fingerprint = repository.index_stamp()
    if fingerprint and f"xc_source_fingerprint: {fingerprint}" not in front_matter(text).splitlines():
        return "Obsidian 投影已过期，请重新生成。"
    return ""


def safe_name(identifier):
    """One path segment per identifier; refuse anything that could escape."""
    if not identifier or any(char in identifier for char in "/\\:") or identifier.startswith("."):
        raise ValueError(f"标识不能用作文件名：{identifier!r}")
    return identifier


def note(body, revision, axis, fingerprint=None):
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return header(revision, digest, axis, fingerprint) + body


class Links:
    """Relative, offline-readable links from one note to the asset root."""

    def __init__(self, output):
        self.output = Path(output)

    def image(self, repository, note_relative, identifier):
        """Markdown image path, relative to the note's own folder."""
        path = repository.asset_path(identifier)
        if not path:
            return None
        base = (self.output / note_relative).parent
        try:
            return Path(os.path.relpath(Path(path), base)).as_posix()
        except ValueError:
            return None

    def images(self, repository, note_relative, identifiers):
        found = []
        for identifier in dict.fromkeys(identifiers):
            path = self.image(repository, note_relative, identifier)
            if path:
                found.append(f"![]({path})")
        return found


def paper_notes(repository, drafts, links=None):
    """One note per paper, plus a paper index; missing slots stay visible."""
    files, warnings = {}, []
    papers = repository.search("paper", drafts=drafts, limit=-1)
    index = ["# 原卷索引", "", f"共 {len(papers)} 卷。", ""]
    for paper in sorted(papers, key=lambda item: (item.get("exam_year") or 0, item["id"]), reverse=True):
        try:
            name = safe_name(paper["id"])
        except ValueError as exc:
            warnings.append(str(exc))
            continue
        relative = f"原卷/{name}.md"
        slots = repository.paper_slots(paper["id"], drafts=drafts, limit=None)["slots"]
        lines = [f"# {paper_label(paper)}", "", f"- 卷号：{paper['id']}",
                 f"- 题位：{len(slots)} 个", f"- 状态：{paper.get('status', '未标注')}", ""]
        for item in slots:
            slot, question = item["slot"], item["question"]
            number = slot_number_label(slot)
            if question:
                stem = " ".join(question.get("stem", "").split())[:60]
                lines.append(f"{slot['ordinal']}. {number} · {stem}")
                if links is not None:
                    pictures = links.images(repository, relative,
                                            list(question.get("assets", [])))
                    lines.extend(pictures)
                warnings.extend(_missing_images(repository, question))
            else:
                status = ("题目未公开" if slot["completeness"] == "present"
                          else COMPLETENESS_LABELS[slot["completeness"]])
                lines.append(f"{slot['ordinal']}. {number} · {status}：{slot.get('reason') or '来源未说明原因'}")
        files[relative] = ("paper", "\n".join(lines) + "\n")
        index.append(f"- [[{name}]] · {paper_label(paper)}")
    files["原卷索引.md"] = ("paper", "\n".join(index) + "\n")
    return files, warnings


def question_notes(repository, drafts, links=None):
    """Optional one-note-per-question projection; never a second authoritative copy."""
    files, warnings = {}, []
    questions = repository.search("question", drafts=drafts, limit=-1)
    index = ["# 题目投影索引", "", f"共 {len(questions)} 题。", ""]
    for question in sorted(questions, key=lambda item: item["id"]):
        try:
            name = safe_name(question["id"])
        except ValueError as exc:
            warnings.append(str(exc))
            continue
        relative = f"题目/{name}.md"
        lines = [f"# {question['id']}", "", f"- 模块：{question.get('module')}",
                 f"- 状态：{question.get('status', '未标注')}", ""]
        lines += ["## 题干", "", question.get("stem", ""), ""]
        if links is not None:
            lines += links.images(repository, relative, list(question.get("assets", [])))
            lines += [""]
        lines += ["## 选项", ""]
        for option in question.get("options", []):
            lines.append(f"- {option.get('key')}. {option.get('text', '')}")
            if links is not None:
                lines += links.images(repository, relative, list(option.get("asset_ids", [])))
        lines += ["", "## 出处", ""]
        rows = repository.question_occurrences(question["id"], drafts=drafts)
        if rows:
            # Obsidian resolves a link by file name; the readable label goes after
            # the pipe, otherwise the link would create an empty note.
            lines += [f"- [[{row['paper']['id']}|{paper_label(row['paper'])}]] "
                      f"{slot_number_label(row['slot'])}"
                      for row in rows]
        else:
            lines.append("- 尚未登记原卷题位；题目仍可阅读，但不冒充某卷的原题。")
        nodes = [question.get("primary_node_id"), *question.get("related_node_ids", [])]
        lines += ["", "## 知识位置", ""]
        lines += [f"- [[{node}]]" for node in nodes if node] or ["- 未关联知识节点。"]
        warnings.extend(_missing_images(repository, question))
        files[relative] = ("question", "\n".join(lines) + "\n")
        index.append(f"- [[{name}]] · {question.get('stem', '')[:40]}")
    files["题目索引.md"] = ("question", "\n".join(index) + "\n")
    return files, warnings


def node_notes(repository, drafts, links=None):
    """One note per knowledge node, grouped by module with its methods."""
    files, warnings = {}, []
    nodes = repository.search("node", drafts=drafts, limit=-1)
    for module, (label, _, _) in MODULES.items():
        members = [node["meta"] for node in nodes if node["meta"].get("module") == module]
        lines = [f"# {label}", "", f"共 {len(members)} 个知识节点。", ""]
        for meta in sorted(members, key=lambda item: item["id"]):
            try:
                name = safe_name(meta["id"])
            except ValueError as exc:
                warnings.append(str(exc))
                continue
            lines.append(f"- [[{name}]] · {meta.get('title', '')}（{meta.get('status')}）")
            files[f"知识点/{name}.md"] = ("knowledge", _node_body(meta))
        files[f"模块/{module}.md"] = ("module", "\n".join(lines) + "\n")
    return files, warnings


def _missing_images(repository, question):
    """Assets registered in the index but gone from disk."""
    identifiers = list(question.get("assets", []))
    for option in question.get("options", []):
        identifiers.extend(option.get("asset_ids", []))
    missing = []
    for identifier in dict.fromkeys(identifiers):
        try:
            path = repository.asset_path(identifier)
        except (OSError, ValueError):
            path = None
        if not path:
            missing.append(f"{question['id']} 缺图 {identifier}")
    return missing


def _node_body(meta):
    lines = [f"# {meta.get('title', meta['id'])}", "", f"- 节点：{meta['id']}",
             f"- 状态：{meta.get('status')}", ""]
    for formula in meta.get("formulas", []):
        lines.append(f"- 公式 {formula['id']}：{formula.get('expression', '')}")
    for rule in meta.get("rules", []):
        lines.append(f"- 规则 {rule['id']}：{rule.get('statement', '')}")
    for method in meta.get("methods", []):
        lines.append(f"- 方法 {method}")
    return "\n".join(lines) + "\n"


def method_notes(repository, drafts, links=None):
    """One note per strategy: applied questions and counterexamples apart."""
    files, warnings = {}, []
    strategies = repository.search("strategy", drafts=drafts, limit=-1)
    index = ["# 速解套路索引", "", f"共 {len(strategies)} 条。", ""]
    for strategy in sorted(strategies, key=lambda item: item["id"]):
        try:
            name = safe_name(strategy["id"])
        except ValueError as exc:
            warnings.append(str(exc))
            continue
        lines = [f"# {strategy.get('title', strategy['id'])}", "",
                 f"- 套路：{strategy['id']}", f"- 状态：{strategy.get('status')}", "",
                 "## 适用条件", ""]
        lines += [f"- {item}" for item in strategy.get("conditions", [])] or ["- 未登记。"]
        lines += ["", "## 反例", ""]
        lines += [f"- {item}" for item in strategy.get("counterexamples", [])] or ["- 未登记。"]
        links = repository.strategy_questions(strategy["id"], drafts=drafts)
        applied = [item for item in links if item["question"] and item["link"].get("role") != "rejected"]
        rejected = [item for item in links if item["link"].get("role") == "rejected"]
        lines += ["", "## 适用题位", ""]
        lines += [f"- {item['question']['id']} · {item['link'].get('role')}" for item in applied] or ["- 暂无。"]
        if rejected:
            lines += ["", "## 反例题位", ""]
            lines += [f"- {item['question']['id']} · {item['link'].get('reason') or '不适用'}"
                      for item in rejected]
        files[f"方法/{name}.md"] = ("method", "\n".join(lines) + "\n")
        index.append(f"- [[{name}]] · {strategy.get('title', '')}")
    files["速解套路索引.md"] = ("method", "\n".join(index) + "\n")
    return files, warnings


def build(repository, *, axes=DEFAULT_AXES, drafts=False, output=None, per_question=False):
    """All planned notes for the current index revision, built in memory."""
    revision, fingerprint = repository.index_stamp()
    payload = {"paper": paper_notes, "module": node_notes,
               "knowledge": node_notes, "method": method_notes, "question": question_notes}
    produced_axes = {"module", "knowledge"}
    files, warnings, seen = {}, [], set()
    if produced_axes.issubset(set(axes)):
        axes = [axis for axis in axes if axis != "knowledge"]
    elif "knowledge" in axes:
        axes = ["module" if axis == "knowledge" else axis for axis in axes]
    axes = list(dict.fromkeys(axes))
    if per_question and "question" not in axes:
        axes.append("question")
    links = Links(output) if output is not None else None
    for axis in axes:
        if axis not in payload:
            raise ValueError(f"未知生成轴 {axis}")
        produced, notes = payload[axis](repository, drafts, links)
        for relative, (owner, body) in produced.items():
            if relative in seen:
                continue
            seen.add(relative)
            files[relative] = note(body, revision, owner)
        warnings.extend(notes)
    if repository.index_stamp() != (revision, fingerprint):
        raise ValueError("生成期间索引已更新，请重试。")
    files[STATUS_NOTE] = note("# Obsidian 投影状态\n\n此文件由导出工具维护。\n",
                             revision, "status", fingerprint)
    return files, warnings


def plan(output, files):
    """Diff against the existing directory without touching it."""
    output = Path(output)
    changes = {"added": [], "updated": [], "removed": [], "conflicts": [], "unchanged": []}
    for relative, content in sorted(files.items()):
        target = output / relative
        if not target.exists():
            changes["added"].append(relative)
            continue
        existing = target.read_text(encoding="utf-8", errors="replace")
        if not is_generated(existing):
            changes["conflicts"].append(relative)
        elif existing == content:
            changes["unchanged"].append(relative)
        else:
            changes["updated"].append(relative)
    if output.is_dir():
        for path in sorted(output.rglob("*.md")):
            relative = path.relative_to(output).as_posix()
            if relative in files:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if is_generated(text):
                changes["removed"].append(relative)
    return changes


def apply(output, files, changes):
    """Stage new notes and rollback copies before changing any visible file."""
    output = Path(output).absolute()
    staged, backups, applied = {}, {}, []
    keep = set()

    def stage(target, content):
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, suffix=".xc-tmp", delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(content)
                stream.flush()
            except OSError:
                stream.close()
                temporary.unlink(missing_ok=True)
                raise
        return temporary

    added = set(changes["added"])
    removed = set(changes["removed"])
    paths = changes["added"] + changes["updated"] + changes["removed"]
    originals = {}
    try:
        for relative in paths:
            target = output / relative
            if target.resolve() != target or not target.is_relative_to(output):
                raise OSError(f"投影路径越界或包含链接：{target}")
            original = target.read_bytes() if target.exists() else None
            if relative in added:
                if original is not None:
                    raise OSError(f"目标已出现新文件：{target}")
            elif original is None or not is_generated(original.decode("utf-8", errors="replace")):
                raise OSError(f"目标已变更或不是生成笔记：{target}")
            originals[relative] = original
            if original is not None:
                backups[relative] = stage(target, original)
            if relative not in removed:
                staged[relative] = stage(target, files[relative].encode("utf-8"))
        for relative in paths:
            target = output / relative
            current = target.read_bytes() if target.exists() else None
            if target.resolve() != target or current != originals[relative]:
                raise OSError(f"写入前目标已变更：{target}")
            if relative in removed:
                target.unlink()
            else:
                os.replace(staged[relative], target)
            applied.append(relative)
    except OSError as error:
        failures = []
        for relative in reversed(applied):
            target = output / relative
            backup = backups.get(relative)
            try:
                if target.resolve() != target:
                    raise OSError("目标路径已变更")
                if relative in removed:
                    if target.exists():
                        raise OSError("目标文件已被其他程序恢复")
                elif target.read_bytes() != files[relative].encode("utf-8"):
                    raise OSError("目标文件已被其他程序修改")
                if backup:
                    os.replace(backup, target)
                else:
                    target.unlink()
            except OSError as rollback_error:
                if backup:
                    keep.add(backup)
                location = f"，原件保存在 {backup}" if backup else ""
                failures.append(f"{target}：{rollback_error}{location}")
        if failures:
            raise OSError(f"{error}；回滚未完成：{'；'.join(failures)}") from error
        raise
    finally:
        for temporary in (*staged.values(), *backups.values()):
            if temporary not in keep:
                temporary.unlink(missing_ok=True)
    return list(staged)


def outdated(output, revision):
    """Generated notes stamped with another revision: the view is behind."""
    output = Path(output)
    stale = []
    if not output.is_dir():
        return stale
    for path in sorted(output.rglob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if is_generated(text) and revision_of(text) not in (None, revision):
            stale.append(path.relative_to(output).as_posix())
    return stale


def clear(output):
    """Remove generated notes only; return their relative paths."""
    output = Path(output)
    removed = []
    if not output.is_dir():
        return removed
    for path in sorted(output.rglob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if is_generated(text):
            path.unlink()
            removed.append(path.relative_to(output).as_posix())
    return removed


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成 Obsidian 导航投影（默认只做 dry-run）")
    parser.add_argument("--root", default=str(ROOT), help="资料根目录")
    parser.add_argument("--output", default=None, help="生成目录，默认 knowledge/private/generated")
    parser.add_argument("--axis", action="append", choices=AXES, help="只生成指定轴，可重复")
    parser.add_argument("--drafts", action="store_true", help="包含待审核内容")
    parser.add_argument("--per-question", action="store_true", help="额外生成逐题投影")
    parser.add_argument("--apply", action="store_true", help="实际写入，默认只输出 Diff")
    parser.add_argument("--clear", action="store_true", help="删除全部带生成标识的笔记")
    parser.add_argument("--json", action="store_true", help="输出机器可读报告")
    arguments = parser.parse_args(argv)
    root = Path(arguments.root).resolve()
    output = Path(arguments.output).resolve() if arguments.output else root / "knowledge/private/generated"
    if not (root / "schemas").is_dir():
        print(f"资料根无效：{root}", file=sys.stderr)
        return 2
    if arguments.clear:
        removed = clear(output)
        print(f"已删除 {len(removed)} 个生成笔记。")
        return 0
    repository = Repository(root, root / "data/generated-index.sqlite3")
    status = repository.refresh()
    if status.errors:
        print(f"索引未通过校验，未生成任何文件：{status.errors[0]}", file=sys.stderr)
        return 1
    try:
        files, warnings = build(repository, axes=tuple(arguments.axis or DEFAULT_AXES),
                                drafts=arguments.drafts, output=output,
                                per_question=arguments.per_question)
    except (OSError, ValueError) as exc:
        print(f"无法生成投影：{exc}", file=sys.stderr)
        return 1
    changes = plan(output, files)
    stale = outdated(output, repository.revision())
    written, failure = [], None
    if arguments.apply:
        try:
            written = apply(output, files, changes)
        except OSError as exc:
            failure = str(exc)
    report = {"output": str(output), "revision": repository.revision(), "files": len(files),
              "changes": changes, "warnings": warnings, "written": written,
              "outdated": stale, "failure": failure, "applied": bool(arguments.apply)}
    if arguments.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1 if failure else 0
    if failure:
        print(f"生成失败：{failure}", file=sys.stderr)
        return 1
    print(f"目标目录：{output}")
    for key, label in (("added", "新增"), ("updated", "更新"), ("removed", "删除"),
                       ("conflicts", "跳过（同名人工笔记）"), ("unchanged", "未变")):
        print(f"{label}：{len(changes[key])}")
        for relative in changes[key][:20]:
            print(f"  - {relative}")
    if stale:
        print(f"过期（索引版本 {repository.revision()}，投影为旧版）：{len(stale)}")
        for relative in stale[:20]:
            print(f"  - {relative}")
    for warning in warnings:
        print(f"警告：{warning}")
    print("已写入。" if arguments.apply else "这是 dry-run；确认后加 --apply 写入。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
