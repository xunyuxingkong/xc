"""Read the shared Vault and question sources without writing to them."""
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODULES = {
    "political_theory": ("政治理论", "PT", {"theory", "concept", "fact", "rule"}),
    "general_knowledge": ("常识判断", "GK", {"concept", "fact", "rule"}),
    "verbal_reasoning": ("言语理解与表达", "VR", {"rule", "strategy", "concept"}),
    "quantitative": ("数量关系", "QR", {"math_model", "strategy"}),
    "logical_reasoning": ("判断推理", "LR", {"rule", "logic_model", "strategy"}),
    "data_analysis": ("资料分析", "DA", {"indicator", "math_model", "strategy"}),
}
RECORD_TYPES = ("material", "group", "paper", "profile", "asset", "occurrence", "analyses", "strategy_links")
# Directories whose name differs from the schema and record kind they hold.
RECORD_SCHEMAS = {"analyses": "analysis", "strategy_links": "strategy_link"}
NODE_NAME = re.compile(r"[A-Z]{2}-[A-Z0-9]+-[A-Z0-9]+-\d{3,}\.md$")


def record_schema(record_type):
    return RECORD_SCHEMAS.get(record_type, record_type)


def markdown(text):
    if not text.startswith("---\n"):
        raise ValueError("缺少 front matter")
    raw, body = text[4:].split("\n---\n", 1)
    return yaml.safe_load(raw), body.strip()


def module_tree(taxonomy):
    if taxonomy["version"] == 1:
        return [{"id": "quantitative", "name": MODULES["quantitative"][0],
                 "categories": taxonomy["categories"]}]
    return taxonomy["modules"]


def knowledge_paths(root):
    for module in MODULES:
        folder = root / "knowledge" / module
        for path in sorted(folder.rglob("*.md")):
            # Generated Vault navigation and templates have no knowledge ID.
            if NODE_NAME.fullmatch(path.name):
                yield module, path


def record_paths(root, record_type):
    questions = root / "questions"
    if record_type == "question":
        return sorted(path for path in questions.rglob("*.jsonl")
                      if path.relative_to(questions).parts[0] not in RECORD_TYPES)
    return sorted((questions / record_type).rglob("*.jsonl"))


LEARNING_TYPES = dict(curricula="curriculum", comparisons="comparison", demos="demo",
                      strategies="strategy", variations="variation")
LEARNING_NAMES = dict(curriculum="BOOK", comparison="CMP", demo="DEMO", strategy="STR", variation="VAR")
KNOWLEDGE_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
MAX_KNOWLEDGE_ASSET = 10 * 1024 * 1024


def learning_kind(relative):
    parts = relative.parts
    if len(parts) != 4 or parts[:2] != ("knowledge", "learning"):
        return None
    return LEARNING_TYPES.get(parts[2]) if relative.suffix == ".yaml" else None


def learning_paths(root):
    for folder in LEARNING_TYPES:
        yield from sorted((root / "knowledge/learning" / folder).glob("*.yaml"))


def knowledge_assets(root):
    base = root / "knowledge/assets"
    return sorted(path for path in base.rglob("*")
                  if path.suffix.lower() in KNOWLEDGE_IMAGE_SUFFIXES and (path.is_file() or path.is_symlink()))


def read_jsonl(text):
    for line_no, line in enumerate(text.splitlines(), 1):
        if line.strip():
            try:
                yield line_no, json.loads(line), None
            except ValueError as error:
                yield line_no, None, error
