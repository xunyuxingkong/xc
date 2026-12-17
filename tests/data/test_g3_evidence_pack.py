"""A-N04：G3 证据包骨架、封存与通过门槛负例。"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.g3_evidence_pack import (
    CHECK_IDS, init_pack, load_pack, seal_pack, verify_pack, write_pack)

A_COMMIT = "e457d6132c1aa155550142afbba395d6f32d89f0"
B_COMMIT = "5b613583d889dd9fd6ca38a6488ae0387344f621"
HASH = "a" * 64


def make_pack(root):
    pack_dir = Path(root) / "INT-20261217-120000"
    init_pack(
        pack_dir,
        integration_run_id="INT-20261217-120000",
        agent_a_commit=A_COMMIT,
        agent_b_commit=B_COMMIT,
        common_head=A_COMMIT,
        contract_version="G1-D1-R4",
        batch_ids=["K6-ZT-004"],
    )
    return pack_dir


def fill_pass(pack_dir):
    """把骨架填成一份可通过 require-pass 的最小完整证据包。"""
    pack = load_pack(pack_dir)
    for field in ("contract_package_sha256", "schema_sha256", "registry_digest",
                  "taxonomy_sha256", "target_root_fingerprint"):
        pack["baseline"][field] = HASH
    pack["batches"][0].update(
        revision="r1", manifest_sha256=HASH, source_commit=B_COMMIT)
    pack["environment"].update(os="Windows-11", python="3.13.14")
    pack["isolated_root"].update(path_label="isolated/g3-20261217", fresh=True)
    pack["counts"].update(papers=2, occurrences=233, questions=245,
                          expected_slots=235, observed_slots=233)
    pack["snapshots"].update(before_sha256=HASH, after_sha256="b" * 64,
                             index_revision_before="1", index_revision_after="2",
                             diff_summary="新增 233 题位，无冲突")
    pack["rollback"].update(performed=True, method="删除隔离根并恢复快照",
                            restored_sha256=HASH, verified=True)
    for check in pack["checks"]:
        log = pack_dir / "logs" / (check["id"] + ".log")
        log.write_text(check["id"] + " ok\n", encoding="utf-8")
        check.update(status="PASS", command="python scripts/example.py",
                     summary="通过",
                     evidence=[{"path": "logs/%s.log" % check["id"],
                                "sha256": "", "bytes": 0}])
    for role in ("agent_a", "agent_b"):
        pack["signoff"][role].update(
            name=role, status="PASS", signed_at="2026-12-17T12:00:00+00:00")
    pack["conclusion"] = "PASS"
    write_pack(pack_dir, pack)
    seal_pack(pack_dir)
    return pack_dir


class G3EvidencePackTests(unittest.TestCase):
    def test_init_skeleton_is_not_run_and_not_passable(self):
        with tempfile.TemporaryDirectory() as root:
            pack_dir = make_pack(root)
            pack = load_pack(pack_dir)
            self.assertEqual([c["id"] for c in pack["checks"]], list(CHECK_IDS))
            self.assertTrue(all(c["status"] == "NOT_RUN" for c in pack["checks"]))
            self.assertEqual(verify_pack(pack_dir), [])
            errors = verify_pack(pack_dir, require_pass=True)
            self.assertTrue(any("conclusion" in e for e in errors), errors)

    def test_init_refuses_nonempty_output_and_bad_run_id(self):
        with tempfile.TemporaryDirectory() as root:
            pack_dir = make_pack(root)
            with self.assertRaises(ValueError):
                make_pack(root)
            with self.assertRaises(ValueError):
                init_pack(Path(root) / "x", integration_run_id="G3-1",
                          agent_a_commit=A_COMMIT, agent_b_commit=B_COMMIT,
                          common_head=A_COMMIT, contract_version="G1-D1-R4",
                          batch_ids=["K6-ZT-004"])
            self.assertTrue((pack_dir / "evidence.json").is_file())

    def test_complete_pass_pack_seals_and_verifies(self):
        with tempfile.TemporaryDirectory() as root:
            pack_dir = fill_pass(make_pack(root))
            self.assertEqual(verify_pack(pack_dir, require_pass=True), [])
            pack = load_pack(pack_dir)
            entry = pack["checks"][0]["evidence"][0]
            expected = hashlib.sha256(
                (pack_dir / entry["path"]).read_bytes()).hexdigest()
            self.assertEqual(entry["sha256"], expected)
            self.assertEqual(entry["bytes"], (pack_dir / entry["path"]).stat().st_size)

    def test_tampered_evidence_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            pack_dir = fill_pass(make_pack(root))
            (pack_dir / "logs" / "G3-01.log").write_text("tampered\n", encoding="utf-8")
            errors = verify_pack(pack_dir, require_pass=True)
            self.assertTrue(any("哈希不符" in e for e in errors), errors)

    def test_pass_without_evidence_or_command_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            pack_dir = fill_pass(make_pack(root))
            pack = load_pack(pack_dir)
            pack["checks"][0]["evidence"] = []
            pack["checks"][1]["command"] = ""
            write_pack(pack_dir, pack)
            errors = verify_pack(pack_dir)
            self.assertTrue(any("至少有一份证据" in e for e in errors), errors)
            self.assertTrue(any("command" in e for e in errors), errors)

    def test_conclusion_must_match_check_statuses(self):
        with tempfile.TemporaryDirectory() as root:
            pack_dir = fill_pass(make_pack(root))
            pack = load_pack(pack_dir)
            pack["checks"][3]["status"] = "BLOCKED"
            pack["checks"][3]["summary"] = "等 B 新批次"
            write_pack(pack_dir, pack)  # conclusion 仍为 PASS
            errors = verify_pack(pack_dir)
            self.assertTrue(any("不一致" in e for e in errors), errors)

    def test_unsafe_evidence_path_and_formal_root_touch_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            pack_dir = fill_pass(make_pack(root))
            pack = load_pack(pack_dir)
            pack["checks"][0]["evidence"][0]["path"] = "../outside.log"
            pack["isolated_root"]["formal_root_touched"] = True
            write_pack(pack_dir, pack)
            errors = verify_pack(pack_dir)
            self.assertTrue(any("越界" in e for e in errors), errors)
            self.assertTrue(any("正式资料根" in e for e in errors), errors)

    def test_missing_check_and_unsigned_signoff_block_pass(self):
        with tempfile.TemporaryDirectory() as root:
            pack_dir = fill_pass(make_pack(root))
            pack = load_pack(pack_dir)
            pack["checks"] = pack["checks"][:-1]
            pack["signoff"]["agent_b"] = {"name": "", "status": "NOT_RUN",
                                          "signed_at": ""}
            write_pack(pack_dir, pack)
            errors = verify_pack(pack_dir, require_pass=True)
            self.assertTrue(any("G3-01..G3-10" in e for e in errors), errors)
            self.assertTrue(any("agent_b" in e for e in errors), errors)

    def test_observed_slots_cannot_exceed_expected(self):
        with tempfile.TemporaryDirectory() as root:
            pack_dir = make_pack(root)
            pack = load_pack(pack_dir)
            pack["counts"].update(expected_slots=100, observed_slots=101)
            write_pack(pack_dir, pack)
            errors = verify_pack(pack_dir)
            self.assertTrue(any("observed_slots" in e for e in errors), errors)

    def test_evidence_json_roundtrip_is_utf8(self):
        with tempfile.TemporaryDirectory() as root:
            pack_dir = make_pack(root)
            raw = (pack_dir / "evidence.json").read_text(encoding="utf-8")
            self.assertIn("manifest 和文件校验", raw)
            self.assertEqual(json.loads(raw)["kind"], "g3_evidence_pack")


if __name__ == "__main__":
    unittest.main()
