"""A2-05 素材、材料与题位引用的真实导入兼容验证。"""
import base64
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.catalog import ROOT
from scripts.import_batch import FORMAT, prepare
from scripts.migrate_v1_to_v2 import apply
from scripts.validation import ValidationService
from xc.learning.browse import slot_markdown
from xc.repository import Repository

from tests.data.test_d1_import_batch import occurrence, paper, question

BATCH = "K6-TEST-005"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
MATERIAL = "MAT-BATCH-001"
GROUP = "GRP-BATCH-001"
ASSET_SHARED = "ASSET-BATCH-001"
ASSET_OPTION = "ASSET-BATCH-002"


def asset(identifier, path, *, media_type="image/png"):
    return {"id": identifier, "path": path, "sha256": hashlib.sha256(PNG).hexdigest(),
            "media_type": media_type, "alt": "测试附图"}


def material(**overrides):
    item = {
        "id": MATERIAL, "module": "quantitative", "status": "draft", "revision": 1,
        "kind": "mixed", "title": "共享资料", "body_markdown": "根据以下资料回答问题。",
        "assets": [ASSET_SHARED], "source_ref": None,
    }
    item.update(overrides)
    return item


def group(**overrides):
    item = {
        "id": GROUP, "module": "quantitative", "status": "draft", "revision": 1,
        "material_ids": [MATERIAL],
        "question_ids": ["Q-BATCH-NA-000001", "Q-BATCH-NA-000002"],
    }
    item.update(overrides)
    return item


def question_one():
    return question(
        id="Q-BATCH-NA-000001", module="quantitative", primary_node_id="QR-ECO-01-001",
        group_id=GROUP, material_ids=[MATERIAL], assets=[ASSET_SHARED], correct_answer=["A"])


def question_two():
    return question(
        id="Q-BATCH-NA-000002", module="quantitative", primary_node_id="QR-ECO-01-001",
        group_id=GROUP, material_ids=[MATERIAL], assets=[],
        options=[{"key": "A", "asset_ids": [ASSET_OPTION], "alt": "图形选项 A"},
                 {"key": "B", "text": "乙"}, {"key": "C", "text": "丙"}, {"key": "D", "text": "丁"}],
        correct_answer=["A"])


class AssetBatchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / "repo"
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.batch = self.base / "batch"
        (self.batch / "images").mkdir(parents=True)
        (self.batch / "images/shared.png").write_bytes(PNG)
        (self.batch / "images/option.png").write_bytes(PNG)

    def write_manifest(self, files, assets=()):
        (self.batch / "manifest.json").write_text(json.dumps(
            {"format": FORMAT, "batch_id": BATCH, "files": files, "assets": list(assets),
             "distribution": "private"}, ensure_ascii=False), encoding="utf-8")

    def write_jsonl(self, name, items):
        (self.batch / name).write_text(
            "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")

    def seed(self, *, questions=None, materials=None, groups=None, assets=None):
        self.write_manifest({
            "question": "questions.jsonl", "paper": "papers.jsonl",
            "occurrence": "occurrences.jsonl", "material": "materials.jsonl",
            "group": "groups.jsonl", "asset": "assets.jsonl",
        }, assets=[
            {"source": "images/shared.png", "target": f"questions/assets/a2/shared.png",
             "sha256": hashlib.sha256(PNG).hexdigest()},
            {"source": "images/option.png", "target": f"questions/assets/a2/option.png",
             "sha256": hashlib.sha256(PNG).hexdigest()},
        ])
        self.write_jsonl("questions.jsonl", questions if questions is not None
                         else [question_one(), question_two()])
        self.write_jsonl("papers.jsonl", [paper(
            id="PAPER-BATCH-001", question_ids=[], group_ids=[GROUP], sequence=[GROUP],
            expected_slots=2, observed_slots=2, completeness="complete")])
        self.write_jsonl("occurrences.jsonl", [
            occurrence(id="OCC-BATCH-001-001", paper_id="PAPER-BATCH-001", slot_key="S001",
                       ordinal=1, source_number="1", module="quantitative",
                       question_id="Q-BATCH-NA-000001", question_revision=1,
                       material_ids=[MATERIAL], group_id=GROUP,
                       option_key_map={"A": "A", "B": "B", "C": "C", "D": "D"},
                       answer_in_paper=["A"]),
            occurrence(id="OCC-BATCH-001-002", paper_id="PAPER-BATCH-001", slot_key="S002",
                       ordinal=2, source_number="2", module="quantitative",
                       question_id="Q-BATCH-NA-000002", question_revision=1,
                       material_ids=[MATERIAL], group_id=GROUP,
                       option_key_map={"A": "A", "B": "B", "C": "C", "D": "D"},
                       answer_in_paper=["A"]),
        ])
        self.write_jsonl("materials.jsonl", materials if materials is not None else [material()])
        self.write_jsonl("groups.jsonl", groups if groups is not None else [group()])
        self.write_jsonl("assets.jsonl", assets if assets is not None else [
            asset(ASSET_SHARED, "a2/shared.png"), asset(ASSET_OPTION, "a2/option.png")])

    def test_multiple_encoded_formats_roundtrip(self):
        # Encoded 1x1 samples keep this test independent of installed image codecs.
        samples = {
            "jpeg": base64.b64decode(
                "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4n"
                "ICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIy"
                "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAABAAEDASIAAhEBAxEB/8QAFQABAQAAAAAA"
                "AAAAAAAAAAAAAAf/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEBAQAAAAAAAAAAAAAAAAAABQf/xAAUEQEA"
                "AAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCOALiMf//Z"),
            "gif": base64.b64decode(
                "R0lGODdhAQABAIEAAAAA/wAAAAAAAAAAACwAAAAAAQABAAAIBAABBAQAOw=="),
            "webp": base64.b64decode(
                "UklGRjoAAABXRUJQVlA4IC4AAACQAQCdASoBAAEAAUAmJaACdLoAA5gA/vtV4/+lwf/S4P/pcH/pcH8bss4b"
                "pAAA"),
        }
        self.seed()
        path = self.batch / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        records = []
        expected = {}
        manifest["assets"] = []
        for index, ext in enumerate(("jpg", "jpeg", "webp", "gif"), 1):
            fmt = "jpeg" if ext == "jpg" else ext
            data = samples[fmt]
            identifier = f"ASSET-BATCH-{index:03d}"
            filename = f"sample{index}.{ext}"
            digest = hashlib.sha256(data).hexdigest()
            (self.batch / "images" / filename).write_bytes(data)
            manifest["assets"].append({"source": "images/" + filename,
                                       "target": "questions/assets/a2/" + filename,
                                       "sha256": digest})
            record = asset(identifier, "a2/" + filename, media_type="image/" + fmt)
            record["sha256"] = digest
            records.append(record)
            expected[identifier] = data
        self.write_jsonl("assets.jsonl", records)
        self.write_manifest(manifest["files"], manifest["assets"])
        changes, originals, _ = prepare(self.root, self.batch)
        apply(self.root, changes, originals, validate_candidate=True)
        repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(repo.refresh().errors, ())
        for identifier, data in expected.items():
            self.assertEqual(repo.verified_asset(identifier)[2], data)

    def test_batch_imports_shared_material_and_image_options(self):
        self.seed()
        changes, originals, report = prepare(self.root, self.batch)
        self.assertEqual(report["counts"], {"asset": 2, "group": 1, "material": 1,
                                            "occurrence": 2, "paper": 1, "question": 2})
        self.assertTrue(any(path.startswith("questions/assets/a2/") for path in changes))
        apply(self.root, changes, originals, validate_candidate=True)
        result = ValidationService(self.root).validate()
        self.assertEqual(result.errors, [])
        self.assertEqual(result.questions["Q-BATCH-NA-000001"]["material_ids"], [MATERIAL])
        self.assertEqual(result.questions["Q-BATCH-NA-000002"]["options"][0]["asset_ids"],
                         [ASSET_OPTION])

        repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(repo.refresh().errors, ())
        for identifier, relative in ((ASSET_SHARED, "a2/shared.png"),
                                     (ASSET_OPTION, "a2/option.png")):
            verified = repo.verified_asset(identifier)
            self.assertIsNotNone(verified, identifier)
            path, digest, data = verified
            self.assertEqual(path, (self.root / "questions/assets" / relative).resolve())
            self.assertEqual(digest, hashlib.sha256(PNG).hexdigest())
            self.assertEqual(data, PNG)
            self.assertEqual(repo.asset_path(identifier), path)

        page = repo.paper_slots("PAPER-BATCH-001", drafts=True)
        self.assertEqual(page["total"], 2)
        self.assertEqual([slot["slot"]["material_ids"] for slot in page["slots"]],
                         [[MATERIAL], [MATERIAL]])
        self.assertEqual([slot["slot"]["group_id"] for slot in page["slots"]], [GROUP, GROUP])
        material_record = repo.get("material", MATERIAL, drafts=True)
        first, second = (slot["question"] for slot in page["slots"])
        self.assertEqual(first["assets"], [ASSET_SHARED])
        self.assertEqual(second["options"][0]["asset_ids"], [ASSET_OPTION])
        text = slot_markdown(page["slots"][1]["slot"], repo.get("paper", "PAPER-BATCH-001", drafts=True),
                             second, materials=[material_record])
        self.assertIn("根据以下资料回答问题。", text)
        self.assertIn(f"![选项 A 附图](xc-asset:{ASSET_OPTION})", text)

        # 索引完成后源图片缺失必须降级为可读的缺图提示，而不是坏图。
        (self.root / "questions/assets/a2/shared.png").unlink()
        self.assertIsNone(repo.verified_asset(ASSET_SHARED))
        self.assertIsNone(repo.asset_path(ASSET_SHARED))
        missing = slot_markdown(page["slots"][0]["slot"], repo.get("paper", "PAPER-BATCH-001", drafts=True),
                                first, materials=[material_record], missing_images=[ASSET_SHARED])
        self.assertIn("**缺图**", missing)
        self.assertIn(ASSET_SHARED, missing)
        self.assertIn("题干与选项文字照常显示", missing)

    def test_rejects_dangling_asset_references_as_a_whole(self):
        broken = question_one()
        broken["assets"] = ["ASSET-NOT-IN-BATCH"]
        self.seed(questions=[broken, question_two()])
        before = {path.relative_to(self.root).as_posix(): path.read_bytes()
                  for path in self.root.rglob("*") if path.is_file()}
        with self.assertRaisesRegex(ValueError, "素材不存在 ASSET-NOT-IN-BATCH"):
            prepare(self.root, self.batch)
        after = {path.relative_to(self.root).as_posix(): path.read_bytes()
                 for path in self.root.rglob("*") if path.is_file()}
        self.assertEqual(after, before)
        self.assertFalse((self.root / "questions/assets/a2").exists())

    def test_validation_rejects_missing_unsafe_or_mismatched_asset_files(self):
        folder = self.root / "questions/asset"
        folder.mkdir(parents=True, exist_ok=True)
        assets_dir = self.root / "questions/assets/a2"
        assets_dir.mkdir(parents=True, exist_ok=True)
        (assets_dir / "picture.jpg").write_bytes(PNG)
        cases = [
            (asset("ASSET-MISSING-001", "a2/missing.png"), "ASSET-MISSING-001"),
            (asset("ASSET-ESCAPE-001", "../outside.png"), "素材路径必须位于 questions/assets 内"),
            (asset("ASSET-SUFFIX-001", "a2/picture.jpg"), "素材路径或格式不受支持"),
        ]
        for item, expected in cases:
            with self.subTest(identifier=item["id"]):
                (folder / "bad.jsonl").write_text(json.dumps(item, ensure_ascii=False) + "\n",
                                                  encoding="utf-8")
                errors = ValidationService(self.root).validate().errors
                self.assertTrue(any(expected in message for message in errors), errors)
        # 正确路径但哈希不符也必须拒绝。
        target = assets_dir / "picture.png"
        target.write_bytes(PNG + b"tampered")
        (folder / "bad.jsonl").write_text(
            json.dumps(asset("ASSET-HASH-001", "a2/picture.png"), ensure_ascii=False) + "\n",
            encoding="utf-8")
        errors = ValidationService(self.root).validate().errors
        self.assertTrue(any("素材大小或 SHA256 不符合登记值" in message for message in errors), errors)

    def test_cross_batch_identical_asset_dedupes_but_different_conflicts(self):
        self.seed()
        changes, originals, _ = prepare(self.root, self.batch)
        apply(self.root, changes, originals, validate_candidate=True)
        # Second batch carrying the same figure (same id/sha/path) dedupes.
        self.write_manifest({"asset": "assets.jsonl"}, assets=[
            {"source": "images/shared.png", "target": "questions/assets/a2/shared.png",
             "sha256": hashlib.sha256(PNG).hexdigest()}])
        same = asset(ASSET_SHARED, "a2/shared.png"); same["alt"] = "另一卷配图"
        self.write_jsonl("assets.jsonl", [same])
        changes, originals, report = prepare(self.root, self.batch)
        self.assertEqual(report["counts"].get("asset_deduped"), 1)
        self.assertEqual(report["counts"].get("asset_file_deduped"), 1)
        self.assertNotIn("questions/assets/a2/shared.png", changes)
        apply(self.root, changes, originals, validate_candidate=True)
        self.assertEqual(ValidationService(self.root).validate().errors, [])
        # Same id with different content still conflicts.
        different = asset(ASSET_SHARED, "a2/shared.png")
        different["sha256"] = hashlib.sha256(PNG + b"x").hexdigest()
        self.write_jsonl("assets.jsonl", [different])
        with self.assertRaisesRegex(ValueError, "ID 与现有内容冲突"):
            prepare(self.root, self.batch)


if __name__ == "__main__":
    unittest.main()
