"""批量导入器：dry-run、单事务写入与整批拒绝。"""
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import yaml

from scripts.catalog import ROOT
from scripts.import_batch import FORMAT, _split_front_matter, main, prepare
from scripts.validation import ValidationService

BATCH = "K6-TEST-001"


def repair_missing_source_refs(root):
    """只修一次性测试副本，不碰正式知识文件。

    B8 之后有两份真实节点缺 schema v3 必填的 source_refs，导致导入器前置校验
    在测试夹具里先失败（已出数据缺陷单）。这里补齐空列表，使本测试仍只测 A 的
    导入行为；正式数据的修复归 B。
    """
    repaired = []
    for path in (root / "knowledge").rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        if not text.startswith("---\n") or "schema_version:" not in text:
            continue
        header, body = text[4:].split("\n---\n", 1)
        if "source_refs:" in header:
            continue
        lines = header.splitlines()
        for index, line in enumerate(lines):
            if line.startswith("schema_version:"):
                lines.insert(index + 1, "source_refs: []")
                break
        else:
            continue
        path.write_text("---\n" + "\n".join(lines) + "\n---\n" + body, encoding="utf-8")
        repaired.append(str(path.relative_to(root)))
    return repaired


def question(**overrides):
    item = {
        "schema_version": 2, "revision": 1, "id": "Q-BATCH-NA-000001",
        "module": "quantitative",
        "source": {"type": "exam", "exam": "四川省考", "region": "四川", "year": 2024, "paper": "统考",
                   "number": 46, "reference": "第三方题库整理版本", "verified": False,
                   "verification_state": "unverified"},
        "source_ref": None,
        "stem": "甲乙合作完成一项工程，甲单独做需 10 天，乙单独做需 15 天，两人合作需多少天？",
        "options": [{"key": "A", "text": "5 天"}, {"key": "B", "text": "6 天"},
                    {"key": "C", "text": "7 天"}, {"key": "D", "text": "8 天"}],
        "correct_answer": ["B"], "question_type": "single_choice",
        "primary_node_id": "QR-ECO-01-001", "related_node_ids": [], "method_ids": [],
        "difficulty": 3, "target_time_seconds": 60,
        "solutions": [{"type": "standard", "content": "取 30 为工作总量，甲效率 3、乙效率 2，合作 6 天。"}],
        "pitfalls": [], "assets": [], "group_id": None, "material_ids": [], "paper_refs": [],
        "explanation_status": "draft", "status": "draft",
        "answer_status": "provided", "answer_dispute_reason": None,
    }
    item.update(overrides)
    return item


def paper(**overrides):
    item = {
        "id": "PAPER-BATCH-000001", "profile_id": "PROFILE-ORIGINAL-000001", "revision": 1,
        "group_ids": [], "question_ids": ["Q-BATCH-NA-000001"], "sequence": ["Q-BATCH-NA-000001"],
        "source_refs": [], "status": "draft",
        "exam_series": "provincial", "region_code": "CN-SC", "exam_year": 2024,
        "exam_date": None, "session_label": None, "variant_raw": "统考", "variant_normalized": "tongkao",
        "source_nature": "第三方题库整理版本，未认证为原卷",
        "question_number_basis": "source_order", "expected_slots": 1, "observed_slots": 1,
        "completeness": "complete",
    }
    item.update(overrides)
    return item


def occurrence(**overrides):
    item = {
        "schema_version": 1, "id": "OCC-BATCH-000001-001",
        "paper_id": "PAPER-BATCH-000001", "slot_key": "S001", "ordinal": 1,
        "source_number": "46", "number_basis": "source_order",
        "module": "quantitative", "module_basis": "overview_table",
        "question_id": "Q-BATCH-NA-000001", "question_revision": 1,
        "completeness": "present", "reason": None,
        "option_key_map": {"A": "A", "B": "B", "C": "C", "D": "D"},
        "answer_in_paper": ["B"], "material_ids": [], "group_id": None, "source_locator": None,
        "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def source(**overrides):
    item = {
        "id": "SRC-BATCH-000001", "title": "第三方题库整理版本",
        "publisher": "整理者未署名", "reference": "固定上游 commit 9ebfb7ca",
        "locator": "省考/四川/2024/行测-统考.md", "license": "再分发权限未核实",
        "verified": False, "verified_at": None, "published_at": None,
    }
    item.update(overrides)
    return item


class BatchImportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / "repo"
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        repair_missing_source_refs(self.root)
        self.batch = self.base / "batch"
        self.batch.mkdir()

    def write_manifest(self, files, assets=(), **metadata):
        (self.batch / "manifest.json").write_text(json.dumps(
            {"format": FORMAT, "batch_id": BATCH, "files": files, "assets": list(assets), **metadata},
            ensure_ascii=False), encoding="utf-8")

    def write_jsonl(self, name, items):
        (self.batch / name).write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
                                       encoding="utf-8")

    def seed(self, **overrides):
        files = {"question": "questions.jsonl", "paper": "papers.jsonl",
                 "occurrence": "occurrences.jsonl", "source": "sources.jsonl"}
        files.update(overrides.pop("files", {}))
        self.write_manifest(files, overrides.pop("assets", ()))
        self.write_jsonl("questions.jsonl", overrides.pop("questions", [question()]))
        self.write_jsonl("papers.jsonl", overrides.pop("papers", [paper()]))
        self.write_jsonl("occurrences.jsonl", overrides.pop("occurrences", [occurrence()]))
        self.write_jsonl("sources.jsonl", overrides.pop("sources", [source()]))
        return overrides

    def snapshot(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in sorted(self.root.rglob("*")) if path.is_file()}

    def set_node_status(self, node_id, status):
        """分类表与知识文件必须同时改，结构校验才不会报状态不一致。"""
        taxonomy_path = self.root / "knowledge/taxonomy.yaml"
        taxonomy = yaml.safe_load(taxonomy_path.read_text(encoding="utf-8"))
        for module in taxonomy["modules"]:
            for category in module["categories"]:
                for model in category["models"]:
                    for node in model["nodes"]:
                        if node["id"] == node_id:
                            node["status"] = status
        taxonomy_path.write_text(yaml.safe_dump(taxonomy, allow_unicode=True, sort_keys=False), encoding="utf-8")
        for path in sorted((self.root / "knowledge").rglob(f"{node_id}.md")):
            text = path.read_text(encoding="utf-8")
            header, body = text[4:].split("\n---\n", 1)
            meta = yaml.safe_load(header)
            meta["status"] = status
            path.write_text("---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
                            + "---\n" + body, encoding="utf-8")

    def publish_node(self, node_id):
        """发布状态即审核结论，必须同时写入审核痕迹（见 scripts/validation.py）。"""
        self.set_node_status(node_id, "published")
        for path in sorted((self.root / "knowledge").rglob(f"{node_id}.md")):
            text = path.read_text(encoding="utf-8")
            header, body = text[4:].split("\n---\n", 1)
            meta = yaml.safe_load(header)
            meta["verified_at"] = "2026-12-14"
            meta["reviewer_note"] = "测试夹具：仅验证导入不改已发布正文与状态。"
            dumped = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
            dumped = dumped.replace("verified_at: 2026-12-14", 'verified_at: "2026-12-14"')
            path.write_text("---\n" + dumped + "---\n" + body, encoding="utf-8")

    # ---------- 正常批次 ----------

    def run_cli(self, *flags):
        with patch("sys.argv", ["import_batch", str(self.batch), *flags]), redirect_stdout(StringIO()):
            main()

    def test_unclassified_exam_batch_needs_explicit_target_to_write(self):
        self.seed()
        before = self.snapshot()
        with patch("scripts.import_batch.ROOT", self.root):
            self.run_cli()
            with self.assertRaisesRegex(SystemExit, "须指定 --private-root"):
                self.run_cli("--apply")
            with self.assertRaisesRegex(SystemExit, "代码仓库之外"):
                self.run_cli("--private-root", str(self.root), "--apply")
        self.assertEqual(self.snapshot(), before)
        self.run_cli("--private-root", str(self.root), "--apply")
        self.assertIn("Q-BATCH-NA-000001", ValidationService(self.root).validate().questions)

    def test_public_approval_allows_authorized_batch_but_not_private_batch(self):
        self.seed()
        manifest_path = self.batch / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        flags = ("--root", str(self.root), "--public-approved", "--apply")
        manifest["distribution"] = "private"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "私有批次"):
            self.run_cli(*flags)
        manifest["distribution"] = "public"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.run_cli(*flags)
        self.assertIn("Q-BATCH-NA-000001", ValidationService(self.root).validate().questions)

    def test_target_hashes_pin_the_reviewed_dry_run(self):
        self.seed()
        _, _, report = prepare(self.root, self.batch)
        manifest_path = self.batch / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["target_hashes"] = {file["path"]: file["before"] for file in report["files"]}
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertEqual(prepare(self.root, self.batch)[2], report)
        path = self.root / "knowledge/sources.yaml"
        path.write_bytes(path.read_bytes() + b"\n")
        before = self.snapshot()
        with self.assertRaisesRegex(SystemExit, "目标根文件哈希"):
            self.run_cli("--private-root", str(self.root), "--apply")
        self.assertEqual(self.snapshot(), before)

    def test_dry_run_reports_diff_without_writing(self):
        self.seed()
        before = self.snapshot()
        changes, originals, report = prepare(self.root, self.batch)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(report["counts"], {"question": 1, "paper": 1, "occurrence": 1, "source": 1})
        self.assertEqual(report["node_references"], {"QR-ECO-01-001": 1})
        paths = {item["path"] for item in report["files"]}
        self.assertIn(f"questions/imported/{BATCH}.jsonl", paths)
        self.assertIn("knowledge/sources.yaml", paths)
        self.assertIn("knowledge/quantitative/ECO/ECO-01/QR-ECO-01-001.md", paths)
        for item in report["files"]:
            self.assertEqual(item["action"], "modify" if item["before"] else "create")
            self.assertEqual(len(item["after"]), 64)

    def test_batch_carries_multiple_strategy_and_variation_declarations(self):
        self.seed(files={"strategy": ["STR-BATCH-001.yaml", "STR-BATCH-002.yaml"],
                         "variation": ["VAR-BATCH-001.yaml", "VAR-BATCH-002.yaml"]})
        for index in (1, 2):
            strategy = {"schema_version": 1, "id": f"STR-BATCH-00{index}",
                        "module": "quantitative", "title": f"合成套路{index}",
                        "method_ids": ["M-001"], "node_ids": ["QR-ENG-01-001"],
                        "reference_ids": ["F-ENG-01-001-01"], "conditions": ["合成条件"],
                        "exclusions": [], "steps": ["合成步骤"], "counterexamples": [],
                        "source_refs": [], "status": "draft", "version": 1}
            (self.batch / f"STR-BATCH-00{index}.yaml").write_text(
                yaml.safe_dump(strategy, allow_unicode=True, sort_keys=False), encoding="utf-8")
            variation = {"schema_version": 1, "id": f"VAR-BATCH-00{index}",
                         "module": "quantitative", "title": f"合成变式{index}",
                         "origin": "original",
                         "members": [{"kind": "question", "id": "Q-ORIGINAL-NA-000011",
                                      "relation": "original", "note": None},
                                     {"kind": "node", "id": "QR-CMB-02-001",
                                      "relation": "variant", "note": None}],
                         "changed_conditions": ["合成变化"], "source_refs": [],
                         "status": "draft", "version": 1}
            (self.batch / f"VAR-BATCH-00{index}.yaml").write_text(
                yaml.safe_dump(variation, allow_unicode=True, sort_keys=False), encoding="utf-8")
        _, _, report = prepare(self.root, self.batch)
        self.assertEqual(report["counts"]["strategy"], 2)
        self.assertEqual(report["counts"]["variation"], 2)

    def test_dry_run_plan_validates_as_a_whole(self):
        self.seed()
        changes, originals, _ = prepare(self.root, self.batch)
        self.assertEqual(ValidationService(self.root).validate(changes).errors, [])

    def test_apply_writes_everything_and_stays_valid(self):
        self.seed()
        from scripts.migrate_v1_to_v2 import apply
        changes, originals, _ = prepare(self.root, self.batch)
        apply(self.root, changes, originals)
        result = ValidationService(self.root).validate()
        self.assertEqual(result.errors, [])
        self.assertIn("Q-BATCH-NA-000001", result.questions)
        self.assertIn("OCC-BATCH-000001-001", result.records["occurrence"])
        self.assertIn("SRC-BATCH-000001", result.records["source"])
        node = result.nodes["QR-ECO-01-001"]["meta"]
        self.assertIn("Q-BATCH-NA-000001", node["question_ids"])

    def test_interrupted_install_precedes_duplicate_diagnostic_and_can_retry(self):
        from scripts.migrate_v1_to_v2 import replace
        from xc.file_transactions import create, rollback
        self.seed()
        changes, originals, _ = prepare(self.root, self.batch)
        journal = self.root / 'data/file-transactions'
        folder = create(self.root, journal, changes, originals)
        for path, data in changes.items():
            replace(self.root / path, data)
        with self.assertRaisesRegex(ValueError, folder.name):
            prepare(self.root, self.batch)
        self.assertEqual(rollback(self.root, journal, folder.name), [])
        self.assertEqual(prepare(self.root, self.batch)[0], changes)

    def test_invalid_transaction_manifest_blocks_preflight(self):
        self.seed()
        folder = self.root / 'data/file-transactions' / ('txn-' + 'a' * 32)
        folder.mkdir(parents=True)
        (folder / 'manifest.json').write_text('[]', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'unreadable'):
            prepare(self.root, self.batch)

    def test_missing_write_fails_before_commit_and_restores_originals(self):
        from scripts.migrate_v1_to_v2 import apply, replace
        from xc.file_transactions import pending
        self.seed()
        changes, originals, _ = prepare(self.root, self.batch)
        omitted = next(self.root / name for name, value in originals.items() if value is not None
                       and value != changes[name])
        def skip_one(path, data):
            if path != omitted:
                replace(path, data)
        with patch('scripts.migrate_v1_to_v2.replace', side_effect=skip_one):
            with self.assertRaisesRegex(ValueError, '提交前文件内容'):
                apply(self.root, changes, originals, validate_candidate=True)
        self.assertEqual(pending(self.root / 'data/file-transactions'), [])
        for name, original in originals.items():
            path = self.root / name
            self.assertEqual(path.read_bytes() if path.exists() else None, original)

    def test_source_registry_keeps_existing_entries(self):
        self.seed()
        from scripts.migrate_v1_to_v2 import apply
        before = yaml.safe_load((self.root / "knowledge/sources.yaml").read_text(encoding="utf-8"))
        changes, originals, _ = prepare(self.root, self.batch)
        apply(self.root, changes, originals)
        after = yaml.safe_load((self.root / "knowledge/sources.yaml").read_text(encoding="utf-8"))
        self.assertEqual(after[:len(before)], before)
        self.assertEqual(after[-1]["id"], "SRC-BATCH-000001")

    def test_unverified_exam_question_is_accepted_as_draft(self):
        """真实题必须能填考试信息，只要仍是草稿。"""
        self.seed()
        changes, _, _ = prepare(self.root, self.batch)
        self.assertEqual(ValidationService(self.root).validate(changes).errors, [])

    def test_disputed_answer_question_imports(self):
        self.seed(questions=[question(answer_status="disputed", correct_answer=[],
                                      answer_dispute_reason="来源给出两个字母答案")],
                  occurrences=[occurrence(option_key_map=None, answer_in_paper=None)])
        changes, _, _ = prepare(self.root, self.batch)
        self.assertEqual(ValidationService(self.root).validate(changes).errors, [])

    def test_missing_slot_imports_without_a_question(self):
        self.seed(questions=[], occurrences=[occurrence(
            question_id=None, question_revision=None, completeness="missing",
            reason="来源未收录本题", option_key_map=None, answer_in_paper=None)],
            papers=[paper(question_ids=[], sequence=[], expected_slots=1, observed_slots=1,
                          completeness="partial")])
        # 批次不允许空文件，这里改为只保留卷与题位。
        self.write_manifest({"paper": "papers.jsonl", "occurrence": "occurrences.jsonl"})
        changes, _, _ = prepare(self.root, self.batch)
        self.assertEqual(ValidationService(self.root).validate(changes).errors, [])

    # ---------- 整批拒绝 ----------

    def test_rejects_id_conflict_with_existing_content(self):
        self.seed(questions=[question(id="Q-ORIGINAL-NA-000011")])
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("ID 与现有内容冲突", str(caught.exception))

    def test_rejects_duplicate_id_inside_the_batch(self):
        self.seed(questions=[question(), question()])
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("批次内 ID 重复", str(caught.exception))

    def test_rejects_unknown_knowledge_reference(self):
        self.seed(questions=[question(primary_node_id="QR-NOPE-01-001")])
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("知识节点不存在", str(caught.exception))

    def test_links_published_knowledge_without_editing_it(self):
        """已发布节点可以挂新题，但正文与发布状态保持原样。"""
        self.publish_node("QR-ECO-01-001")
        self.seed(questions=[question(primary_node_id="QR-ECO-01-001")])
        changes, originals, _ = prepare(self.root, self.batch)
        relative = "knowledge/quantitative/ECO/ECO-01/QR-ECO-01-001.md"
        self.assertIn(relative, changes)
        before_meta, before_body, _ = _split_front_matter(originals[relative])
        after_meta, after_body, _ = _split_front_matter(changes[relative])
        self.assertEqual(after_meta["status"], "published")
        self.assertEqual(after_body, before_body)
        self.assertIn("Q-BATCH-NA-000001", after_meta["question_ids"])
        self.assertEqual(after_meta["question_ids"][:len(before_meta["question_ids"])],
                         before_meta["question_ids"])

    def test_crlf_knowledge_file_is_linked_and_stays_crlf(self):
        """Windows 编辑过的节点文件是 CRLF，导入不能因此失败或改行尾。"""
        path = self.root / "knowledge/quantitative/ECO/ECO-01/QR-ECO-01-001.md"
        meta, body, _ = _split_front_matter(path.read_bytes())
        lf = "---\n" + yaml.safe_dump(meta, sort_keys=False, allow_unicode=True) + "---\n" + body
        path.write_bytes(lf.replace("\n", "\r\n").encode("utf-8"))
        self.seed(questions=[question(primary_node_id="QR-ECO-01-001")])
        changes, _, _ = prepare(self.root, self.batch)
        written = changes["knowledge/quantitative/ECO/ECO-01/QR-ECO-01-001.md"]
        self.assertIn(b"\r\n---\r\n", written)
        self.assertNotIn(b"\n\n", written.replace(b"\r\n\r\n", b""))

    def test_rejects_reference_to_deprecated_knowledge(self):
        self.set_node_status("QR-ECO-01-001", "deprecated")
        self.seed(questions=[question(primary_node_id="QR-ECO-01-001")])
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("知识节点状态不可关联", str(caught.exception))

    def test_rejects_published_record(self):
        self.seed(papers=[paper(status="published")])
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("只导入草稿或已核验记录", str(caught.exception))

    def test_rejects_verified_source(self):
        self.seed(sources=[source(verified=True)])
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("不能直接标记为已核实", str(caught.exception))

    def test_rejects_unknown_entity_kind(self):
        self.write_manifest({"question": "questions.jsonl", "mystery": "mystery.jsonl"})
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("未知实体", str(caught.exception))

    def test_rejects_wrong_manifest_format(self):
        (self.batch / "manifest.json").write_text(json.dumps({"format": "other", "batch_id": BATCH,
                                                              "files": {"question": "q.jsonl"}}),
                                                  encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn(FORMAT, str(caught.exception))

    def test_rejects_path_escape_in_manifest(self):
        self.write_manifest({"question": "../outside.jsonl"})
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("越界", str(caught.exception))

    def test_rejects_path_escape_in_asset_target(self):
        self.seed(assets=[{"source": "logo.png", "target": "questions/assets/../../evil.png"}])
        (self.batch / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("越界", str(caught.exception))

    def test_rejects_asset_outside_assets_folder(self):
        self.seed(assets=[{"source": "logo.png", "target": "questions/imported/logo.png"}])
        (self.batch / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("questions/assets", str(caught.exception))

    def test_rejects_asset_checksum_mismatch(self):
        self.seed(assets=[{"source": "logo.png", "target": "questions/assets/logo.png",
                           "sha256": "0" * 64}])
        (self.batch / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("校验值不符", str(caught.exception))

    def test_rejects_dangling_reference_in_whole_validation(self):
        self.seed(occurrences=[occurrence(question_id="Q-BATCH-NA-999999")])
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("整批拒绝", str(caught.exception))

    def test_rejects_when_existing_content_is_invalid(self):
        path = self.root / "questions/original/learning-v3.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines()
        item = json.loads(lines[0])
        self.assertEqual(item["id"], "Q-ORIGINAL-NA-000011")
        item["correct_answer"] = ["Z"]
        lines[0] = json.dumps(item, ensure_ascii=False)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.seed()
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertIn("现有内容未通过校验", str(caught.exception))

    def test_nothing_is_written_when_the_batch_is_rejected(self):
        self.seed(questions=[question(primary_node_id="QR-NOPE-01-001")])
        before = self.snapshot()
        with self.assertRaises(ValueError):
            prepare(self.root, self.batch)
        self.assertEqual(self.snapshot(), before)

    # ---------- 重复导入、约束与大批量 ----------

    def test_second_import_of_same_batch_does_not_duplicate_records(self):
        from scripts.migrate_v1_to_v2 import apply
        self.seed()
        changes, originals, _ = prepare(self.root, self.batch)
        apply(self.root, changes, originals)
        before = self.snapshot()
        with self.assertRaises(ValueError) as caught:
            prepare(self.root, self.batch)
        self.assertTrue(any(word in str(caught.exception)
                            for word in ('ID', '重复', '现有内容未通过校验')))
        self.assertEqual(self.snapshot(), before)

    def test_index_constraints_are_consistent_after_apply(self):
        import sqlite3
        from contextlib import closing

        from xc.repository import Repository

        from scripts.migrate_v1_to_v2 import apply
        self.seed()
        changes, originals, _ = prepare(self.root, self.batch)
        apply(self.root, changes, originals)
        repo = Repository(self.root, self.root / 'data/index.sqlite3')
        self.assertFalse(repo.refresh().errors)
        with closing(repo._connect()) as conn:
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual([row[0] for row in conn.execute('PRAGMA integrity_check')], ['ok'])
            rows = conn.execute("SELECT count(*) FROM entries WHERE kind='question' AND id=?",
                                ('Q-BATCH-NA-000001',)).fetchone()[0]
            self.assertEqual(rows, 1)

    def test_large_batch_prepare_validates_without_writing(self):
        import time

        count = 300
        questions = [question(id=f'Q-BATCH-NA-{index:06d}') for index in range(count)]
        occurrences = [occurrence(id=f'OCC-BATCH-{index:06d}-001',
                                  paper_id='PAPER-BATCH-000001',
                                  slot_key=f'S{index + 1:06d}', ordinal=index + 1,
                                  question_id=f'Q-BATCH-NA-{index:06d}')
                       for index in range(count)]
        identifiers = [item['id'] for item in questions]
        papers = [paper(question_ids=identifiers, sequence=identifiers,
                        expected_slots=count, observed_slots=count)]
        self.seed(questions=questions, occurrences=occurrences, papers=papers)
        before = self.snapshot()
        started = time.perf_counter()
        changes, _, report = prepare(self.root, self.batch)
        prepare_seconds = time.perf_counter() - started
        self.assertEqual(report['counts']['question'], count)
        self.assertEqual(report['counts']['occurrence'], count)
        questions_path = f'questions/imported/{BATCH}.jsonl'
        self.assertEqual(len(changes[questions_path].decode('utf-8').splitlines()), count)
        self.assertEqual(self.snapshot(), before)
        started = time.perf_counter()
        result = ValidationService(self.root).validate(changes)
        validate_seconds = time.perf_counter() - started
        self.assertEqual(result.errors, [])
        self.assertTrue({f'Q-BATCH-NA-{index:06d}' for index in range(count)}
                        <= set(result.questions))
        self.assertGreaterEqual(len(result.questions), count)
        # 大批量只记录耗时，不设绝对门槛（无稳定历史基线）。
        self.assertLess(prepare_seconds, 300)
        self.assertLess(validate_seconds, 300)


if __name__ == "__main__":
    unittest.main()


class RevisionCompanionTests(BatchImportTests):
    """伴随修订文件：paper/question 全量替换记录，revision 必须 +1。"""

    def seed_root(self):
        self.seed()
        prepare_changes = prepare(self.root, self.batch)
        from scripts.migrate_v1_to_v2 import apply as apply_changes
        apply_changes(self.root, prepare_changes[0], prepare_changes[1], validate_candidate=True)

    def second_batch(self, files):
        self.batch = self.base / "batch2"
        self.batch.mkdir()
        self.write_manifest(files)

    def test_paper_and_question_revisions_replace_in_place(self):
        self.seed_root()
        self.second_batch({"source": "sources.jsonl"})
        self.write_jsonl("sources.jsonl", [source(id="SRC-BATCH-000002")])
        self.write_jsonl("paper_revision.jsonl", [paper(revision=2, completeness="complete")])
        self.write_jsonl("question_revisions.jsonl",
                         [question(revision=2, stem="修订后的题干：甲乙合作需多少天？")])
        changes, originals, report = prepare(self.root, self.batch)
        self.assertEqual(report["counts"].get("paper_revision"), 1)
        self.assertEqual(report["counts"].get("question_revision"), 1)
        from scripts.migrate_v1_to_v2 import apply as apply_changes
        apply_changes(self.root, changes, originals, validate_candidate=True)
        result = ValidationService(self.root).validate()
        self.assertEqual(result.errors, [])
        self.assertEqual(result.questions["Q-BATCH-NA-000001"]["revision"], 2)
        self.assertEqual(result.records["paper"]["PAPER-BATCH-000001"]["revision"], 2)

    def test_companion_declared_in_manifest_files(self):
        # K6-ZT-039 style: revision-only batch declaring the companion file.
        self.seed_root()
        self.second_batch({"question_revisions": ["question_revisions.jsonl"]})
        self.write_jsonl("question_revisions.jsonl",
                         [question(revision=2, stem="修订后的题干：甲乙合作需多少天？")])
        changes, originals, report = prepare(self.root, self.batch)
        self.assertEqual(report["counts"].get("question_revision"), 1)

    def test_revision_must_increment_and_target_must_exist(self):
        self.seed_root()
        self.second_batch({"source": "sources.jsonl"})
        self.write_jsonl("sources.jsonl", [source(id="SRC-BATCH-000002")])
        self.write_jsonl("paper_revision.jsonl", [paper(revision=1)])
        with self.assertRaisesRegex(ValueError, "revision\\+1"):
            prepare(self.root, self.batch)
        self.write_jsonl("paper_revision.jsonl", [paper(id="PAPER-NOPE-000001", revision=2)])
        with self.assertRaisesRegex(ValueError, "修订目标不存在"):
            prepare(self.root, self.batch)



class StrategyLinkRevisionTests(RevisionCompanionTests):
    def test_strategy_link_revision_replaces_in_place(self):
        # seed strategy + link on the seeded question
        self.seed(files={"strategy": ["STR-BATCH-001.yaml"],
                         "strategy_link": "strategy_links.jsonl"})
        strategy = {"schema_version": 1, "id": "STR-BATCH-001",
                    "module": "quantitative", "title": "合成套路",
                    "method_ids": ["M-001"], "node_ids": ["QR-ENG-01-001"],
                    "reference_ids": ["F-ENG-01-001-01"], "conditions": ["合成条件"],
                    "exclusions": [], "steps": ["合成步骤"], "counterexamples": [],
                    "source_refs": [], "status": "draft", "version": 1}
        (self.batch / "STR-BATCH-001.yaml").write_text(
            yaml.safe_dump(strategy, allow_unicode=True, sort_keys=False), encoding="utf-8")
        link = {"schema_version": 1, "id": "QSL-BATCH-001",
                "question_id": "Q-BATCH-NA-000001", "question_revision": 1,
                "strategy_id": "STR-BATCH-001", "solution_key": None,
                "role": "preferred", "applicability": "applicable",
                "matched_conditions": ["合成"], "evidence": {"kind": "manual_review", "ref": "test"},
                "verification": "verified", "status": "draft", "revision": 1}
        self.write_jsonl("strategy_links.jsonl", [link])
        changes, originals, _ = prepare(self.root, self.batch)
        from scripts.migrate_v1_to_v2 import apply as apply_changes
        apply_changes(self.root, changes, originals, validate_candidate=True)
        # revision-only batch declaring companion in files (209 style)
        self.second_batch({"strategy_link_revision": "strategy_link_revision.jsonl"})
        self.write_jsonl("strategy_link_revision.jsonl",
                         [dict(link, revision=2, matched_conditions=["合成修订"])])
        changes, originals, report = prepare(self.root, self.batch)
        self.assertEqual(report["counts"].get("strategy_link_revision"), 1)
        apply_changes(self.root, changes, originals, validate_candidate=True)
        result = ValidationService(self.root).validate()
        self.assertEqual(result.errors, [])
        got = result.records["strategy_link"]["QSL-BATCH-001"]
        self.assertEqual(got["revision"], 2)
        self.assertEqual(got["matched_conditions"], ["合成修订"])
