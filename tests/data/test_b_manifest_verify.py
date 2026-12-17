"""A 侧交接清单校验器：节点/题位映射真实结构与跨模块白名单负例。"""
import contextlib
import hashlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.catalog import ROOT
from scripts.verify_b_manifest import main, verify_manifest

NODES = (
    ("QR-ECO-01-001", "knowledge/quantitative/ECO/ECO-01/QR-ECO-01-001.md",
     "quantitative", "draft"),
    ("GK-SCI-01-002", "knowledge/general_knowledge/GK-SCI/GK-SCI-01/GK-SCI-01-002.md",
     "general_knowledge", "draft"),
    ("PT-READ-01-001", "knowledge/political_theory/PT-READ/PT-READ-01/PT-READ-01-001.md",
     "political_theory", "draft"),
    ("GK-SCI-01-001", "knowledge/general_knowledge/GK-SCI/GK-SCI-01/GK-SCI-01-001.md",
     "general_knowledge", "deprecated"),
    ("M-001", "knowledge/methods/M-001.md", None, "draft"),
)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def slot(question_key, *, module="quantitative", primary="QR-ECO-01-001", number=1,
         paper_key="PAPER-CHECK-001", basis="rule", cross=False, answer=("A",), **overrides):
    item = {
        "paper_key": paper_key, "number": number, "question_key": question_key,
        "module": module, "kaodian_raw": "标签示例", "kaodian_applied": "标签示例",
        "override_reason": "覆盖理由" if basis == "slot_override" else "",
        "primary_node_id": primary, "basis": basis, "cross_module": cross,
        "matched_label": "标签示例", "answer": list(answer), "answer_status": "provided",
        "content_sha256": "a" * 64, "source_inline": "某年某卷 第 1 题", "start_line": 10,
    }
    item.update(overrides)
    return item


class HandoffManifestTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.root = base / "root"
        shutil.copytree(ROOT / "knowledge", self.root / "knowledge",
                        ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        self.handoff = base / "handoff"
        self.handoff.mkdir()

    def node_records(self, identifiers=NODES):
        records = []
        for node_id, relative, module, status in identifiers:
            records.append({
                "id": node_id, "module": module, "status": status,
                "file": relative, "file_sha256": sha256(self.root / relative),
            })
        return records

    def write_handoff(self, *, nodes=None, rows=None, counts=None, files=None):
        node_data = self.node_records() if nodes is None else nodes
        row_data = [
            slot("Q-CHECK-001"),
            slot("Q-CHECK-002", module="general_knowledge", primary="PT-READ-01-001",
                 number=2, basis="cross_module_politics", cross=True),
            slot("Q-CHECK-003", module="general_knowledge", primary="GK-SCI-01-002",
                 number=3, basis="slot_override"),
        ] if rows is None else rows
        (self.handoff / "nodes.jsonl").write_text(
            "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in node_data),
            encoding="utf-8")
        (self.handoff / "slot_map.jsonl").write_text(
            "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in row_data),
            encoding="utf-8")
        statuses = {}
        for item in node_data:
            statuses[item.get("status")] = statuses.get(item.get("status"), 0) + 1
        basis = {}
        for item in row_data:
            if item.get("basis"):
                basis[item["basis"]] = basis.get(item["basis"], 0) + 1
        default_counts = {
            "nodes": len(node_data), "nodes_by_status": statuses,
            "slots_total": len(row_data) + 1, "slot_with_label": len(row_data),
            "slot_empty_label": 1, "mapped": len(row_data), "basis": basis,
            "cross_module": sum(1 for item in row_data if item.get("cross_module")),
            "override": basis.get("slot_override", 0), "no_rule": 0, "node_missing": 0,
        }
        if counts:
            default_counts.update(counts)
        default_files = {
            "nodes.jsonl": {"sha256": sha256(self.handoff / "nodes.jsonl"),
                            "bytes": (self.handoff / "nodes.jsonl").stat().st_size},
            "slot_map.jsonl": {"sha256": sha256(self.handoff / "slot_map.jsonl"),
                               "bytes": (self.handoff / "slot_map.jsonl").stat().st_size},
            "knowledge/taxonomy.yaml": {"sha256": sha256(self.root / "knowledge/taxonomy.yaml"),
                                        "bytes": (self.root / "knowledge/taxonomy.yaml").stat().st_size},
        }
        if files is not None:
            default_files = files
        manifest = {"label": "INT-TEST-001", "role": "Agent B", "counts": default_counts,
                    "files": default_files}
        (self.handoff / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        return row_data

    def codes(self, report):
        return {error["code"] for error in report["errors"]}

    def test_accepts_valid_handoff_with_whitelisted_cross_module(self):
        self.write_handoff()
        report = verify_manifest(self.handoff, self.root)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["label"], "INT-TEST-001")
        self.assertEqual(report["files_checked"], 3)
        self.assertEqual((report["nodes"], report["knowledge_nodes"], report["methods"]), (5, 4, 1))
        self.assertEqual(report["slots"], 3)
        self.assertEqual((report["slots_total"], report["slot_empty_label"]), (4, 1))
        self.assertEqual(report["basis"], {"rule": 1, "slot_override": 1,
                                           "cross_module_politics": 1})
        self.assertEqual(report["cross_module"], 1)
        self.assertEqual(report["distinct_papers"], 1)

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exit_code = main(["--manifest-dir", str(self.handoff), "--root", str(self.root),
                              "--json"])
        self.assertEqual(exit_code, 0)
        self.assertTrue(json.loads(output.getvalue())["ok"])

    def test_missing_counts_cannot_hide_unlabelled_slots(self):
        self.write_handoff()
        path = self.handoff / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        del manifest["counts"]["slot_empty_label"]
        path.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertIn("manifest_invalid", self.codes(verify_manifest(self.handoff, self.root)))

    def test_invalid_count_types_and_override_drift(self):
        for key, value in (("mapped", True), ("nodes_by_status", []), ("basis", {"rule": False}),
                           ("slot_empty_label", -1), ("slots_total", "4"), ("override", 0)):
            with self.subTest(key=key):
                self.write_handoff(counts={key: value})
                report = verify_manifest(self.handoff, self.root)
                self.assertFalse(report["ok"])
                self.assertTrue(self.codes(report) & {"manifest_invalid", "count_mismatch"})

    def test_invalid_nested_fields_return_structured_errors(self):
        for name, field in (("nodes", "status"), ("nodes", "module"), ("slot_map", "paper_key"),
                            ("slot_map", "basis"), ("slot_map", "module"), ("slot_map", "primary_node_id")):
            with self.subTest(field=field):
                self.write_handoff()
                path = self.handoff / (name + ".jsonl")
                rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
                rows[0][field] = []
                path.write_text(chr(10).join(map(json.dumps, rows)), encoding="utf-8")
                report = verify_manifest(self.handoff, self.root)
                self.assertTrue(self.codes(report) & {"node_field_invalid", "slot_module_invalid",
                                                      "slot_field_invalid", "slot_basis_invalid"})

    def test_invalid_encoding_is_rejected_without_traceback(self):
        self.write_handoff()
        (self.handoff / "slot_map.jsonl").write_bytes(bytes([255]))
        self.assertIn("handoff_read_error", self.codes(verify_manifest(self.handoff, self.root)))

    def test_rejects_file_hash_size_and_manifest_drift(self):
        self.write_handoff()
        with (self.handoff / "nodes.jsonl").open("a", encoding="utf-8") as handle:
            handle.write("\n")
        report = verify_manifest(self.handoff, self.root)
        self.assertFalse(report["ok"])
        self.assertIn("file_hash_mismatch", self.codes(report))
        self.assertIn("file_size_mismatch", self.codes(report))

        self.write_handoff(counts={"mapped": 9, "basis": {"rule": 2},
                                   "cross_module": 5, "no_rule": 1})
        report = verify_manifest(self.handoff, self.root)
        self.assertFalse(report["ok"])
        self.assertEqual(self.codes(report), {"count_mismatch"})
        self.assertGreaterEqual(len(report["errors"]), 4)
        self.assertIn("slot_map.jsonl", (self.handoff / "manifest.json").read_text(encoding="utf-8"))

    def test_rejects_missing_unlisted_and_unsafe_manifest_paths(self):
        self.write_handoff(files={"nodes.jsonl": {"sha256": "0" * 64, "bytes": 1},
                                  "../escape.txt": {"sha256": "0" * 64, "bytes": 1}})
        report = verify_manifest(self.handoff, self.root)
        self.assertFalse(report["ok"])
        codes = self.codes(report)
        self.assertIn("unsafe_path", codes)
        self.assertIn("manifest_file_unlisted", codes)

        (self.handoff / "manifest.json").write_text("{bad", encoding="utf-8")
        report = verify_manifest(self.handoff, self.root)
        self.assertIn("manifest_invalid", self.codes(report))
        (self.handoff / "manifest.json").unlink()
        report = verify_manifest(self.handoff, self.root)
        self.assertIn("manifest_missing", self.codes(report))

    def test_rejects_unknown_deprecated_and_wrong_module_nodes(self):
        rows = [
            slot("Q-OK-001"),
            slot("Q-UNKNOWN-001", number=2, primary="NOT-A-NODE"),
            slot("Q-DEPRECATED-001", number=3, module="general_knowledge",
                 primary="GK-SCI-01-001"),
            slot("Q-WRONG-MODULE-001", number=4, primary="PT-READ-01-001"),
            slot("Q-METHOD-001", number=5, primary="M-001"),
        ]
        self.write_handoff(rows=rows)
        report = verify_manifest(self.handoff, self.root)
        self.assertFalse(report["ok"])
        messages = "\n".join(error["message"] for error in report["errors"])
        self.assertIn("node_missing", self.codes(report))
        self.assertIn("node_deprecated", self.codes(report))
        self.assertGreaterEqual(messages.count("主知识节点模块不一致"), 2)

    def test_rejects_reverse_cross_module_and_cross_flag_or_basis_mismatch(self):
        rows = [
            slot("Q-REVERSE-001", module="political_theory",
                 primary="GK-SCI-01-002", cross=True, basis="cross_module_politics"),
            slot("Q-FLAG-001", number=2, module="general_knowledge",
                 primary="PT-READ-01-001", cross=False, basis="cross_module_politics"),
            slot("Q-BASIS-001", number=3, module="general_knowledge",
                 primary="PT-READ-01-001", cross=True, basis="rule"),
            slot("Q-FLAG2-001", number=4, cross=True),
        ]
        self.write_handoff(rows=rows)
        report = verify_manifest(self.handoff, self.root)
        self.assertFalse(report["ok"])
        messages = [error["message"] for error in report["errors"]]
        self.assertTrue(any("主知识节点模块不一致" in message for message in messages), messages)
        self.assertEqual([error["code"] for error in report["errors"]].count("cross_flag_mismatch"), 2)
        self.assertIn("cross_basis_mismatch", self.codes(report))

    def test_rejects_duplicate_and_incomplete_slot_rows(self):
        rows = [
            slot("Q-DUP-001"),
            slot("Q-DUP-001", number=1),
            slot("Q-OTHER-001", number=1),
            slot("Q-DUP-001", number=3, answer=()),
            slot("Q-DUP-001", number=4, answer=[""]),
            slot("Q-DUP-001", number=5, content_sha256="xyz"),
            slot("Q-DUP-001", number=6, module="unknown"),
            slot("Q-DUP-001", number=7, basis="slot_override", primary="QR-ECO-01-001"),
        ]
        rows[-1]["override_reason"] = ""
        rows.append(slot("Q-DUP-001", number=8, primary=""))
        del rows[-1]["matched_label"]
        self.write_handoff(rows=rows)
        report = verify_manifest(self.handoff, self.root)
        self.assertFalse(report["ok"])
        codes = self.codes(report)
        for code in ("slot_duplicate", "slot_answer_invalid", "content_sha_invalid",
                     "slot_module_invalid", "override_reason_missing", "slot_field_missing"):
            self.assertIn(code, codes)

    def test_rejects_malformed_jsonl_and_node_metadata_mismatch(self):
        self.write_handoff()
        with (self.handoff / "nodes.jsonl").open("a", encoding="utf-8") as handle:
            handle.write("{broken\n")
        report = verify_manifest(self.handoff, self.root)
        self.assertIn("invalid_jsonl", self.codes(report))

        nodes = self.node_records()
        nodes[0]["status"] = "verified"
        nodes[1]["module"] = "quantitative"
        nodes.append(dict(nodes[0]))
        self.write_handoff(nodes=nodes)
        report = verify_manifest(self.handoff, self.root)
        codes = self.codes(report)
        self.assertIn("node_status_mismatch", codes)
        self.assertIn("node_module_mismatch", codes)
        self.assertIn("node_duplicate", codes)

    def test_rejects_node_file_hash_and_path_escape(self):
        nodes = self.node_records()
        nodes[0]["file_sha256"] = "0" * 64
        nodes[1]["file"] = "knowledge/../escape.md"
        self.write_handoff(nodes=nodes)
        report = verify_manifest(self.handoff, self.root)
        self.assertFalse(report["ok"])
        self.assertIn("node_file_hash_mismatch", self.codes(report))
        self.assertIn("unsafe_path", self.codes(report))

        nodes = self.node_records()
        nodes[0]["file"] = "schemas/question.schema.json"
        self.write_handoff(nodes=nodes)
        report = verify_manifest(self.handoff, self.root)
        self.assertIn("node_file_invalid", self.codes(report))

    def test_allows_canonical_question_reuse_across_papers_and_slots(self):
        rows = [
            slot("Q-SHARED-001", paper_key="PAPER-A", number=1),
            slot("Q-SHARED-001", paper_key="PAPER-B", number=1),
            slot("Q-SHARED-001", paper_key="PAPER-A", number=2),
        ]
        self.write_handoff(rows=rows)
        report = verify_manifest(self.handoff, self.root)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["slots"], 3)
        self.assertEqual(report["distinct_questions"], 1)
        self.assertEqual(report["distinct_papers"], 2)

    def test_rejects_duplicate_paper_number_slot_for_same_or_different_question(self):
        for second_key in ("Q-SHARED-001", "Q-DIFFERENT-002"):
            with self.subTest(second_key=second_key):
                rows = [
                    slot("Q-SHARED-001", paper_key="PAPER-A", number=1),
                    slot(second_key, paper_key="PAPER-A", number=1),
                ]
                self.write_handoff(rows=rows)
                report = verify_manifest(self.handoff, self.root)
                self.assertFalse(report["ok"])
                self.assertIn("slot_duplicate", self.codes(report))

    def test_rejects_invalid_manifest_file_keys_and_entries_without_crashing(self):
        self.write_handoff()
        manifest_path = self.handoff / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"][""] = {"sha256": "0" * 64, "bytes": 0}
        manifest["files"]["bad_entry"] = "not-an-object"
        manifest["files"]["nodes.jsonl"]["sha256"] = "not-a-sha"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        report = verify_manifest(self.handoff, self.root)
        self.assertFalse(report["ok"])
        self.assertIn("manifest_file_invalid", self.codes(report))

        # Direct dict with integer / None keys (in-memory caller or YAML/Python dict)
        from scripts.verify_b_manifest import verify_files
        errors = []
        verify_files(self.handoff, self.root, {"files": {1: {}, None: {}, "": {}, "nodes.jsonl": []}}, errors)
        self.assertTrue(any(e["code"] == "manifest_file_invalid" for e in errors))

    def test_rejects_backslash_and_drive_paths(self):
        self.write_handoff(files={
            "nodes.jsonl": {"sha256": "0" * 64, "bytes": 1},
            "slot_map.jsonl": {"sha256": "0" * 64, "bytes": 1},
            "sub\\escape.txt": {"sha256": "0" * 64, "bytes": 1},
            "C:/abs.txt": {"sha256": "0" * 64, "bytes": 1},
        })
        report = verify_manifest(self.handoff, self.root)
        self.assertFalse(report["ok"])
        self.assertIn("unsafe_path", self.codes(report))


    def test_accepts_explicit_unclassified_slot_r5(self):
        rows = [
            slot("Q-CHECK-001"),
            slot("Q-CHECK-060", number=60, primary=None, basis="unclassified",
                 classification_status="unclassified", matched_label=None),
        ]
        self.write_handoff(rows=rows, counts={"slot_with_label": 1, "unclassified": 1})
        report = verify_manifest(self.handoff, self.root)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["unclassified"], 1)
        self.assertEqual(report["basis"], {"rule": 1, "unclassified": 1})

    def test_rejects_null_primary_without_unclassified_declaration(self):
        rows = [slot("Q-CHECK-060", number=60, primary=None, matched_label=None)]
        self.write_handoff(rows=rows, counts={"slot_with_label": 0})
        report = verify_manifest(self.handoff, self.root)
        self.assertFalse(report["ok"])
        self.assertIn("slot_field_invalid", self.codes(report))

    def test_rejects_unclassified_slot_with_primary_node(self):
        rows = [slot("Q-CHECK-060", number=60, basis="unclassified",
                     classification_status="unclassified", matched_label=None)]
        self.write_handoff(rows=rows, counts={"slot_with_label": 0, "unclassified": 1})
        report = verify_manifest(self.handoff, self.root)
        self.assertFalse(report["ok"])
        self.assertIn("slot_classification_mismatch", self.codes(report))


if __name__ == "__main__":
    unittest.main()
