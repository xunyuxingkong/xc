"""Read-only compatibility preview for upgrading v2 knowledge metadata."""
import argparse
import hashlib
import json
import re
from pathlib import Path

if __package__:
    from .catalog import ROOT
    from .validation import ValidationService
else:
    from catalog import ROOT
    from validation import ValidationService


def preview(root):
    validator = ValidationService(root)
    current = validator.validate()
    if current.errors:
        raise ValueError("\n".join(current.errors))
    changes, rows = {}, []
    for identifier, node in sorted(current.nodes.items()):
        if node["meta"].get("schema_version") != 2:
            continue
        relative = node["path"]
        original = (root / relative).read_bytes()
        header, separator, body = re.split(rb"(\r?\n---\r?\n)", original, maxsplit=1)
        header, count = re.subn(rb"(?m)^schema_version:[ \t]*2(?=[ \t]*(?:#.*)?\r?$)",
                                b"schema_version: 3", header)
        if count != 1:
            raise ValueError(f"{relative}: schema_version 需要人工转换")
        updated = header + separator + body
        changes[relative] = updated
        rows.append({"id": identifier, "path": relative, "before": hashlib.sha256(original).hexdigest(),
                     "after": hashlib.sha256(updated).hexdigest(), "schema_version": [2, 3]})
    staged = validator.validate(changes)
    if staged.errors:
        raise ValueError("\n".join(staged.errors))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--dry-run", action="store_true", help="默认只预览，不写文件")
    args = parser.parse_args()
    try:
        print(json.dumps(preview(args.root.resolve()), ensure_ascii=False, indent=2))
    except (ValueError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
