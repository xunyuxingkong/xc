import json
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from scripts.backup_v2_baseline import extract_archive, snapshot
from scripts.catalog import ROOT, knowledge_paths, markdown
from scripts.migrate_learning_v3 import preview
from scripts.validation import ValidationService
from xc.learning.catalog import LearningCatalog
from xc.learning.scope import LearningScope
from xc.proposals import ProposalService
from xc.repository import Repository


def visible_nodes(validation):
    """Validator keeps deprecated nodes for format checks; the learning catalog does not.

    Only published/draft/verified nodes are visible to the catalog snapshot, so
    scope tests must apply the same status filter before comparing counts.
    """
    return {nid: entry for nid, entry in validation.nodes.items()
            if entry["meta"].get("status") in {"published", "draft", "verified"}}


class LearningV3Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.catalog = LearningCatalog(self.repo)
        self.book = self.root / "knowledge/learning/curricula/BOOK-QR-FOUNDATION.yaml"
        self.demo = self.root / "knowledge/learning/demos/DEMO-QR-EQUAL-SUM-001.yaml"

    def test_meta_schemas_and_migration_preview(self):
        for name in ("knowledge", "curriculum", "comparison", "demo"):
            schema = json.loads((self.root / f"schemas/{name}.schema.json").read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
        before = preview(self.root)
        nodes = ValidationService(self.root).validate().nodes
        self.assertEqual({row["id"] for row in before},
                         {key for key, item in nodes.items() if item["meta"].get("schema_version") == 2})
        self.assertEqual(before, preview(self.root))
        self.assertTrue(all(row["before"] != row["after"] for row in before))

    def test_learning_fields_require_v3(self):
        validation = ValidationService(self.root)
        entry = next(iter(validation.validate().nodes.values()))
        meta = dict(entry["meta"], schema_version=2, learning={"objectives": ["识别适用条件"]})
        meta.pop("source_locators", None)
        self.assertFalse(validation.schemas["knowledge"].is_valid(meta))
        meta["schema_version"] = 3
        self.assertTrue(validation.schemas["knowledge"].is_valid(meta))
        meta["learning"]["unknown"] = True
        self.assertFalse(validation.schemas["knowledge"].is_valid(meta))
        del meta["learning"]["unknown"]
        raw = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
        note = self.root / entry["path"]
        note.write_text(f"---\n{raw}---\n{entry['body']}\n", encoding="utf-8")
        self.assertTrue(self.repo.refresh().updated)
        self.assertEqual(self.repo.get("node", meta["id"], drafts=True)["meta"]["learning"], meta["learning"])

    def test_scope_filters_share_snapshot_and_keep_chapter_order(self):
        self.assertTrue(self.repo.refresh().updated)
        current = self.catalog.snapshot()
        expected = visible_nodes(ValidationService(self.root).validate())
        self.assertEqual(len(current.nodes(LearningScope(drafts=True))), len(expected))
        self.assertFalse(current.nodes(LearningScope()))
        for field, key in (("module", "quantitative"), ("category_id", "NUM"),
                           ("model_id", "NUM-01"), ("node_id", "QR-NUM-01-004"),
                           ("chapter_id", "CH-QR-FOUNDATION-01")):
            with self.subTest(field=field):
                self.assertIsNotNone(current.node("QR-NUM-01-004", LearningScope(drafts=True, **{field: key})))
        chapter = LearningScope(drafts=True, chapter_id="CH-QR-FOUNDATION-01")
        self.assertEqual([item["meta"]["id"] for item in current.nodes(chapter)], current.chapter(chapter)["node_ids"])
        self.assertEqual(current.reference_page(chapter, limit=1)["revision"], current.revision)
        exercises = current.exercises(LearningScope(drafts=True))
        self.assertTrue(exercises)
        self.assertTrue(all("correct_answer" not in item and "solutions" not in item for item in exercises))
        page = current.exercise_page(LearningScope(drafts=True), offset=1, limit=1)
        self.assertEqual(page["rows"], exercises[1:2])
        self.assertEqual(page["total"], len(exercises))
        self.assertEqual(page["revision"], current.revision)
        self.assertEqual(len({item["id"] for item in exercises}), len(exercises))
        with self.assertRaises(ValueError):
            current.exercise_page(chapter, limit=0)
        self.assertFalse(current.curricula(LearningScope()))

    def test_invalid_declaration_preserves_valid_index(self):
        self.assertTrue(self.repo.refresh().updated)
        before = self.catalog.snapshot()
        original = self.book.read_bytes()
        invalid = yaml.safe_load(original)
        invalid["chapters"][0]["prerequisite_chapter_ids"] = ["CH-QR-FOUNDATION-02"]
        self.book.write_text(yaml.safe_dump(invalid, allow_unicode=True), encoding="utf-8")
        self.assertTrue(self.repo.refresh().errors)
        self.assertEqual(self.catalog.snapshot(), before)
        self.book.write_bytes(original)
        self.assertFalse(self.repo.refresh().errors)
        self.book.unlink()
        self.assertTrue(self.repo.refresh().updated)
        self.assertFalse(self.catalog.snapshot().curricula(LearningScope(module="quantitative", drafts=True)))

    def test_schema_rejects_unknown_keys_model_and_reference(self):
        validator = ValidationService(self.root)
        item = yaml.safe_load(self.demo.read_bytes())
        relative = self.demo.relative_to(self.root).as_posix()
        for change in ({"model_key": "module.run"}, {"path": "../notes"},
                       {"reference_id": "F-ENG-01-001-01"}, {"status": "published"}):
            with self.subTest(change=change):
                data = yaml.safe_dump(dict(item, **change)).encode()
                self.assertTrue(validator.validate({relative: data}).errors)

    def test_bad_model_parameters_preserve_previous_demo_snapshot(self):
        self.assertTrue(self.repo.refresh().updated)
        before = self.catalog.snapshot()
        path = self.demo.with_name("DEMO-QR-SETS-001.yaml")
        item = yaml.safe_load(path.read_bytes())
        item["parameters"]["common"]["default"] = 0
        path.write_text(yaml.safe_dump(item, allow_unicode=True), encoding="utf-8")
        refused = self.repo.refresh()
        self.assertTrue(refused.errors)
        self.assertEqual(self.catalog.snapshot(), before)

    def test_proposal_and_backup_preserve_learning_declaration(self):
        service = ProposalService(self.root, self.root / "data/review-queue")
        with self.assertRaises(ValueError):
            service._path("knowledge/learning/demos/../arbitrary.yaml")
        relative = self.book.relative_to(self.root).as_posix()
        item = yaml.safe_load(self.book.read_bytes())
        item["version"] += 1
        proposal = service.stage("test", {relative: yaml.safe_dump(item, allow_unicode=True)})
        invalid_relative = self.demo.relative_to(self.root).as_posix()
        invalid = yaml.safe_load(self.demo.read_bytes())
        invalid["model_key"] = "module.run"
        failed = service.stage("invalid", {relative: yaml.safe_dump(item),
                                          invalid_relative: yaml.safe_dump(invalid)})
        with self.assertRaises(ValueError):
            service.approve(failed)
        self.assertEqual(yaml.safe_load(self.book.read_bytes())["version"], item["version"] - 1)
        service.approve(proposal)
        restored = self.root / "restored"
        extract_archive(snapshot(self.root, self.root / "backups"), restored)
        self.assertEqual(yaml.safe_load((restored / relative).read_bytes()), item)

    def test_pre_v3_data_root_with_no_learning_schemas(self):
        shutil.rmtree(self.root / "knowledge/learning")
        for kind in ("curriculum", "comparison", "demo"):
            (self.root / f"schemas/{kind}.schema.json").unlink()
        for _, path in knowledge_paths(self.root):
            meta, body = markdown(path.read_text(encoding="utf-8"))
            if meta.get("schema_version") != 3:
                continue
            meta["schema_version"] = 2
            for field in ("learning", "source_locators"):
                meta.pop(field, None)
            for formula in meta["formulas"]:
                for field in ("variables", "exceptions"):
                    formula.pop(field, None)
            raw = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
            path.write_text(f"---\n{raw}---\n{body}\n", encoding="utf-8")
        self.assertTrue(self.repo.refresh().updated)
        self.assertEqual(len(self.catalog.snapshot().nodes(LearningScope(drafts=True))),
                         len(visible_nodes(ValidationService(self.root).validate())))
