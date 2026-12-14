"""保存 v2 迁移前的本地数据快照，或校验已有快照。"""
import argparse
import hashlib
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = ("knowledge", "questions", "schemas", "drafts")


def digest(stream):
    sha = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        sha.update(chunk)
    return sha.hexdigest()


def file_digest(path):
    with path.open("rb") as stream:
        return digest(stream)


def verify(path):
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        expected = manifest["sha256"]
        if sorted(archive.namelist()) != sorted([*expected, "manifest.json"]):
            raise ValueError("归档文件清单不匹配")
        for name, sha in expected.items():
            with archive.open(name) as stream:
                if digest(stream) != sha:
                    raise ValueError(f"SHA256 不匹配：{name}")
    return manifest


def snapshot(root, output_dir, legacy_answers=None, data_dir=None):
    root, output_dir = Path(root).resolve(), Path(output_dir).resolve()
    data_dir = Path(data_dir).resolve() if data_dir is not None else root / 'data'
    protected = [root / directory for directory in DIRECTORIES] + [data_dir / 'review-queue', data_dir / 'file-transactions']
    if any(output_dir.is_relative_to(base.resolve()) for base in protected):
        raise ValueError('备份目录不能位于被备份的资料、草稿或提案目录内')
    now = datetime.now(timezone.utc)
    manifest = {"version": 1, "created_at": now.isoformat(), "sha256": {}, "omitted": []}
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir) as scratch_dir:
        scratch = Path(scratch_dir)
        temporary = scratch / "snapshot.zip"
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
            for directory in DIRECTORIES:
                base = root / directory
                if not base.exists() and directory == "drafts":
                    manifest["omitted"].append(directory)
                    continue
                if not base.is_dir() or base.resolve() != base:
                    raise ValueError(f"无效的源目录：{base}")
                for path in sorted(base.rglob("*")):
                    relative = path.relative_to(base)
                    if ".obsidian" in relative.parts or path.name.startswith(".env"):
                        continue
                    if path.resolve() != path:
                        raise ValueError(f"源文件包含链接：{path}")
                    if path.is_file():
                        name = path.relative_to(root).as_posix()
                        sha = file_digest(path)
                        archive.write(path, name)
                        if file_digest(path) != sha:
                            raise ValueError(f"备份时文件被修改，请关闭编辑器后重试：{name}")
                        manifest["sha256"][name] = sha
            db = data_dir / "user.sqlite3"
            if db.exists():
                local_copy = scratch / "user.sqlite3"
                with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as source:
                    with closing(sqlite3.connect(local_copy)) as target:
                        source.backup(target)
                        if target.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                            raise ValueError("个人数据库快照未通过 SQLite 完整性校验")
                archive.write(local_copy, "data/user.sqlite3")
                manifest["sha256"]["data/user.sqlite3"] = file_digest(local_copy)
            else:
                manifest["omitted"].append("data/user.sqlite3")
            for relative in ("data/desktop.ini", "data/review-queue", "data/file-transactions"):
                source = data_dir / relative.removeprefix('data/')
                if not source.exists():
                    manifest["omitted"].append(relative)
                    continue
                paths = sorted(source.rglob("*")) if source.is_dir() else [source]
                for path in paths:
                    if relative == 'data/file-transactions' and path.name == '.lock':
                        continue
                    if path.is_symlink() or path.resolve() != path:
                        raise ValueError(f"无效的配置或提案文件：{path}")
                    if path.is_dir():
                        continue
                    if not path.is_file():
                        raise ValueError(f"无效的配置或提案文件：{path}")
                    name = (relative + '/' + path.relative_to(source).as_posix()) if source.is_dir() else relative
                    checksum = file_digest(path)
                    archive.write(path, name)
                    if file_digest(path) != checksum:
                        raise ValueError(f"备份时文件被修改：{name}")
                    manifest["sha256"][name] = checksum
            if legacy_answers:
                content = legacy_answers.read_bytes()
                json.loads(content)
                archive.writestr("legacy/answers.json", content)
                manifest["sha256"]["legacy/answers.json"] = hashlib.sha256(content).hexdigest()
            else:
                manifest["omitted"].append("legacy/answers.json（未提供浏览器记录导出）")
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        verify(temporary)
        destination = output_dir / f"baseline-{now:%Y%m%dT%H%M%S%fZ}.zip"
        os.replace(temporary, destination)
    return destination


def extract_archive(archive_path, destination, *, expected_manifest=None):
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError('恢复目标目录已存在，请选择新目录。')
    manifest = verify(archive_path)
    if expected_manifest is not None and manifest != expected_manifest:
        raise ValueError('备份内容在确认后发生变化，请重新选择并检查备份。')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        staged = Path(scratch) / 'restored'
        staged.mkdir()
        with ZipFile(archive_path) as archive:
            for name in manifest['sha256']:
                relative = PurePosixPath(name)
                if relative.is_absolute() or '..' in relative.parts or ':' in name or '\\' in name:
                    raise ValueError(f'归档路径不安全：{name}')
                target = staged / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as source, target.open('xb') as output:
                    for block in iter(lambda: source.read(1024 * 1024), b''):
                        output.write(block)
                if file_digest(target) != manifest['sha256'][name]:
                    raise ValueError(f'恢复时 SHA256 不匹配：{name}')
        database = staged / 'data/user.sqlite3'
        if database.exists():
            try:
                if not database.stat().st_size:
                    raise ValueError('备份中的学习数据库为空。')
                with closing(sqlite3.connect(database.as_uri() + '?mode=ro&immutable=1', uri=True)) as conn:
                    if conn.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                        raise ValueError('恢复前学习数据库完整性校验失败。')
            except sqlite3.DatabaseError as exc:
                raise ValueError('备份中的学习数据库无法通过 SQLite 校验。') from exc
        os.rename(staged, destination)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--verify", type=Path, help="校验归档清单和 SHA256")
    action.add_argument("--legacy-answers", type=Path, help="一并备份已导出的浏览器答题记录 JSON")
    action.add_argument("--extract", type=Path, help="校验并解包归档到新目录")
    parser.add_argument("--destination", type=Path, help="与 --extract 一起指定尚不存在的目标目录")
    args = parser.parse_args()
    if args.extract:
        if not args.destination or args.destination.exists():
            parser.error("--extract 需要尚不存在的 --destination 目录")
        manifest = extract_archive(args.extract, args.destination)
        print(f"{len(manifest['sha256'])} 个文件已恢复到新目录 {args.destination.resolve()}")
        return
    if args.destination:
        parser.error("--destination 仅用于 --extract")
    path = args.verify or snapshot(ROOT, ROOT / "data" / "backups" / "v2-baseline", args.legacy_answers)
    manifest = verify(path)
    print(f"{path}: {len(manifest['sha256'])} 个文件通过 SHA256 校验")
    for name in manifest["omitted"]:
        print(f"未纳入：{name}")


if __name__ == "__main__":
    main()
