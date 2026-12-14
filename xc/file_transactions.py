"""Durable rollback records for multi-file content changes."""
import hashlib
import json
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from uuid import uuid4


class RelocatedTransaction(ValueError):
    def __init__(self, original_root):
        super().__init__(f'事务原资料根目录为 {original_root}，与当前目录不同。')
        self.original_root = original_root


@contextmanager
def transaction_lock(directory):
    """Serialize this application's writers; OS releases the lock on crash."""
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / '.lock').open('a+b') as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b'\0')
            stream.flush()
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError('其他内容写入或恢复正在进行，请稍后重试。') from error
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def checksum(content):
    return hashlib.sha256(content).hexdigest() if content is not None else None


def target_path(root, name):
    relative = PurePosixPath(name)
    if (not isinstance(name, str) or not name or relative.is_absolute() or '..' in relative.parts
            or '\\' in name or ':' in name or not relative.parts or relative.parts[0] not in {'knowledge', 'questions'}
            or any(part.startswith('.') for part in relative.parts)):
        raise ValueError(f'事务路径无效：{name}')
    target = root / name
    if not target.resolve().is_relative_to(root) or target.resolve() != target:
        raise ValueError(f'事务路径越界或包含链接：{name}')
    return target


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def pending(directory):
    directory = Path(directory)
    if not directory.exists():
        return []
    found = []
    for folder in sorted(directory.glob('txn-*')):
        if not folder.is_dir() or folder.is_symlink() or not re.fullmatch(r'txn-[a-f0-9]{32}', folder.name):
            continue
        try:
            manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            found.append((folder.name, 'unreadable'))
            continue
        if not isinstance(manifest, dict):
            found.append((folder.name, 'unreadable'))
        elif manifest.get('state') != 'committed':
            found.append((folder.name, manifest.get('state', 'unreadable')))
    return found


def create(root, directory, changes, originals):
    root, directory = Path(root).resolve(), Path(directory).resolve()
    if set(changes) != set(originals):
        raise ValueError('事务缺少原始文件快照。')
    if not changes or len(changes) > 10000:
        raise ValueError('事务文件数量无效。')
    previous = pending(directory)
    if previous:
        raise ValueError(f'存在未完成的文件事务 {previous[0][0]}，请先检查并恢复。')
    directory.mkdir(parents=True, exist_ok=True)
    folder = directory / ('txn-' + uuid4().hex)
    folder.mkdir()
    entries = []
    try:
        for index, (name, data) in enumerate(changes.items()):
            if not isinstance(data, bytes) or (originals[name] is not None and not isinstance(originals[name], bytes)):
                raise ValueError('事务内容必须是字节数据。')
            target = target_path(root, name)
            original = originals[name]
            actual = target.read_bytes() if target.exists() else None
            if actual != original:
                raise ValueError(f'迁移期间文件已变更：{name}')
            backup = f'{index:04d}.original' if original is not None else None
            if backup:
                _write(folder / backup, original)
            entries.append(dict(path=name, before=checksum(original), after=checksum(data), backup=backup))
        manifest = dict(version=1, root=str(root), state='prepared', entries=entries)
        _write(folder / 'manifest.json', json.dumps(manifest, ensure_ascii=False).encode('utf-8'))
        return folder
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def commit(folder):
    manifest_path = folder / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    manifest['state'] = 'committed'
    _write(manifest_path, json.dumps(manifest, ensure_ascii=False).encode('utf-8'))
    shutil.rmtree(folder, ignore_errors=True)


def inspect(root, directory, identifier, *, allow_relocation=False):
    root, directory = Path(root).resolve(), Path(directory).resolve()
    if not re.fullmatch(r'txn-[a-f0-9]{32}', identifier):
        raise ValueError('事务 ID 无效。')
    folder = directory / identifier
    if folder.is_symlink() or folder.resolve().parent != directory:
        raise ValueError('事务目录无效。')
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('version') != 1 or manifest.get('state') != 'prepared' or not isinstance(manifest.get('root'), str):
        raise ValueError('事务状态或资料根目录无效，不能自动回滚。')
    if manifest['root'] != str(root) and not allow_relocation:
        raise RelocatedTransaction(manifest['root'])
    entries = manifest.get('entries')
    if not isinstance(entries, list) or len(entries) > 10000:
        raise ValueError('事务清单无效。')
    result, seen = [], set()
    for entry in entries:
        name = entry['path']
        if name in seen:
            raise ValueError('事务包含重复路径。')
        seen.add(name)
        target = target_path(root, name)
        backup = entry['backup']
        if backup is not None and (not isinstance(backup, str) or not re.fullmatch(r'\d{4}\.original', backup)):
            raise ValueError('事务备份文件名无效。')
        if backup is not None and ((folder / backup).is_symlink() or (folder / backup).resolve().parent != folder):
            raise ValueError('事务备份路径无效。')
        original = (folder / backup).read_bytes() if backup is not None else None
        if (checksum(original) != entry['before'] or not isinstance(entry['after'], str)
                or not re.fullmatch(r'[a-f0-9]{64}', entry['after'])):
            raise ValueError(f'事务原件校验失败：{name}')
        current = target.read_bytes() if target.exists() else None
        state = ('original' if checksum(current) == entry['before'] else
                 'changed_by_transaction' if checksum(current) == entry['after'] else 'conflict')
        result.append((name, state, original, entry['after']))
    return folder, result


def rollback_unlocked(root, directory, identifier, *, allow_relocation=False):
    root = Path(root).resolve()
    folder, entries = inspect(root, directory, identifier, allow_relocation=allow_relocation)
    conflicts = []
    for name, state, original, after in reversed(entries):
        target = target_path(root, name)
        current = target.read_bytes() if target.exists() else None
        if checksum(current) == checksum(original):
            continue
        if state == 'conflict' or checksum(current) != after:
            conflicts.append(name)
            continue
        if original is None:
            target.unlink(missing_ok=True)
        else:
            _write(target, original)
    if not conflicts:
        shutil.rmtree(folder)
    return conflicts


def rollback(root, directory, identifier, *, allow_relocation=False):
    with transaction_lock(directory):
        return rollback_unlocked(root, directory, identifier, allow_relocation=allow_relocation)
