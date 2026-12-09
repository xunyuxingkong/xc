"""Obsidian 联动适配器的单元测试：注册表解析、Vault 归属判定与 URI 生成。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from xc.obsidian import Link, LinkFailure, ObsidianLink, note_is_open  # noqa: E402


class ObsidianLinkTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.vault_a = self.root / "Obsidian 中文 Vault" / "knowledge"
        self.vault_b = self.root / "第二 Vault" / "knowledge"
        for vault in (self.vault_a, self.vault_b):
            (vault / "quantitative" / "CMB" / "CMB-02").mkdir(parents=True)
            (vault / "quantitative" / "CMB" / "CMB-02" / "QR-CMB-02-001.md").write_text("x", encoding="utf-8")
        self.outside = self.root / "plain" / "knowledge"
        (self.outside / "quantitative").mkdir(parents=True)
        (self.outside / "quantitative" / "QR-OTHER-000001.md").write_text("x", encoding="utf-8")
        self.registry = self.root / "obsidian.json"
        self.write_registry([
            {"key": "aaaa1111aaaa1111", "path": str(self.vault_a), "open": True},
            {"key": "bbbb2222bbbb2222", "path": str(self.vault_b), "open": False},
        ])
        self.link = ObsidianLink(self.registry)

    def tearDown(self):
        self.temp.cleanup()

    def write_registry(self, vaults):
        self.registry.write_text(json.dumps({"vaults": {
            entry["key"]: {"path": entry["path"], "ts": 1, "open": entry["open"]} for entry in vaults
        }}, ensure_ascii=False), encoding="utf-8")

    def test_two_vaults_with_the_same_name_are_read(self):
        names = sorted(vault.name for vault in self.link.vaults())
        self.assertEqual(names, ["knowledge", "knowledge"])
        self.assertTrue(self.link.vaults()[0].is_open or self.link.vaults()[1].is_open)

    def test_uri_uses_absolute_path_and_picks_the_owning_vault(self):
        note = self.vault_b / "quantitative" / "CMB" / "CMB-02" / "QR-CMB-02-001.md"
        result = self.link.uri(note)
        self.assertIsInstance(result, Link)
        self.assertEqual(result.vault.path, self.vault_b)
        self.assertTrue(result.uri.startswith("obsidian://open?path="))
        self.assertNotIn("vault=", result.uri)
        self.assertIn("QR-CMB-02-001.md", result.uri)
        self.assertNotIn(" ", result.uri)

    def test_uri_encodes_chinese_and_spaces(self):
        note = self.vault_a / "quantitative" / "CMB" / "CMB-02" / "QR-CMB-02-001.md"
        uri = self.link.uri(note).uri
        self.assertIn("%E4%B8%AD%E6%96%87", uri)
        self.assertIn("%20", uri)

    def test_file_outside_every_registered_vault_is_refused(self):
        result = self.link.uri(self.outside / "quantitative" / "QR-OTHER-000001.md")
        self.assertIsInstance(result, LinkFailure)
        self.assertIn("不属于任何已在 Obsidian 注册的 Vault", result.reason)

    def test_missing_file_is_refused(self):
        result = self.link.uri(self.vault_a / "quantitative" / "nope.md")
        self.assertIsInstance(result, LinkFailure)
        self.assertIn("找不到该文件", result.reason)

    def test_missing_registry_is_refused(self):
        result = ObsidianLink(self.root / "absent.json").uri(
            self.vault_a / "quantitative" / "CMB" / "CMB-02" / "QR-CMB-02-001.md")
        self.assertIsInstance(result, LinkFailure)
        self.assertIn("未检测到 Obsidian 配置", result.reason)

    def test_broken_registry_is_refused(self):
        self.registry.write_text("{not json", encoding="utf-8")
        result = self.link.uri(self.vault_a / "quantitative" / "CMB" / "CMB-02" / "QR-CMB-02-001.md")
        self.assertIsInstance(result, LinkFailure)
        self.assertIn("注册表为空或无法解析", result.reason)

    def test_longest_prefix_wins_for_nested_vaults(self):
        nested = self.vault_a / "quantitative"
        (nested / "note.md").write_text("x", encoding="utf-8")
        self.write_registry([
            {"key": "aaaa1111aaaa1111", "path": str(self.vault_a), "open": True},
            {"key": "cccc3333cccc3333", "path": str(nested), "open": False},
        ])
        result = self.link.uri(nested / "note.md")
        self.assertEqual(result.vault.path, nested)

    def test_status_reports_knowledge_vault(self):
        (self.vault_b / "taxonomy.yaml").write_text("x", encoding="utf-8")
        status = self.link.status(self.vault_b)
        self.assertTrue(status["registry_exists"])
        self.assertEqual(len(status["vaults"]), 2)
        self.assertEqual(status["knowledge_vault"].path, self.vault_b)

    def test_note_is_open_matches_obsidian_window_title(self):
        titles = ["QR-CMB-02-001 - knowledge - Obsidian 1.15.1", "行测研习室"]
        self.assertTrue(note_is_open("QR-CMB-02-001", titles))
        self.assertFalse(note_is_open("QR-ENG-01-001", titles))
        self.assertFalse(note_is_open("QR-CMB-02-001", ["QR-CMB-02-001 - knowledge"]))


if __name__ == "__main__":
    unittest.main()
