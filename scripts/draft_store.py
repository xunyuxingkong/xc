"""Shared Xournal++ file adapter used by the desktop app and legacy server."""
from __future__ import annotations

import gzip
import os
import re
import shutil
import subprocess
import threading
import time
from http import HTTPStatus
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

ROOT = Path(__file__).resolve().parent.parent
ID_PATTERN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
PAGE_WIDTH = 842
PAGE_HEIGHT = 595
PREVIEW_WIDTH = 1400
TEMPLATE = f'''<?xml version="1.0" standalone="no"?>
<xournal creator="Xournal++ 1.3.8" fileversion="4">
<title>{{title}}</title>
<page width="{PAGE_WIDTH}.00" height="{PAGE_HEIGHT}.00">
<background type="solid" color="#ffffffff" style="graph"/>
<layer/>
</page>
</xournal>
'''
class DraftError(Exception):
    status = HTTPStatus.INTERNAL_SERVER_ERROR


class NotFound(DraftError):
    status = HTTPStatus.NOT_FOUND


class Forbidden(DraftError):
    status = HTTPStatus.FORBIDDEN


class Unavailable(DraftError):
    status = HTTPStatus.SERVICE_UNAVAILABLE


def find_xournalpp(explicit: str | None = None) -> Path | None:
    """按显式参数、环境变量、常见安装位置、PATH 顺序查找 Xournal++。"""
    candidates = [explicit, os.environ.get('XOURNALPP_EXE'),
                  ROOT / 'tools' / 'xournalpp' / 'bin' / 'xournalpp.exe',
                  Path('D:/Xournal++/xournalpp-1.3.8-windows-portable-AMD64/bin/xournalpp.exe'),
                  Path('C:/Program Files/Xournal++/bin/xournalpp.exe'),
                  Path('/usr/bin/xournalpp'),
                  Path('/Applications/Xournal++/bin/xournalpp')]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate).resolve()
    found = shutil.which('xournalpp')
    return Path(found).resolve() if found else None


class DraftStore:
    """草稿文件与预览图的管理，不依赖 HTTP，便于单独测试。"""

    def __init__(self, drafts: Path, previews: Path, exe: Path | None):
        self.drafts = Path(drafts)
        self.previews = Path(previews)
        self.exe = Path(exe) if exe else None
        self.lock = threading.RLock()
        self.drafts.mkdir(parents=True, exist_ok=True)
        self.previews.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def validate(question_id: str) -> str:
        if not isinstance(question_id, str) or not ID_PATTERN.fullmatch(question_id):
            raise NotFound('无效的题目 ID')
        return question_id

    def path(self, question_id: str) -> Path:
        return self.drafts / f'{self.validate(question_id)}.xopp'

    def preview_path(self, question_id: str, page: int = 1) -> Path:
        if type(page) is not int or not 1 <= page <= 1000:
            raise NotFound('无效的草稿页码')
        suffix = '' if page == 1 else f'-page-{page:04d}'
        return self.previews / f'{self.validate(question_id)}{suffix}.png'

    @staticmethod
    def template(question_id: str) -> bytes:
        return gzip.compress(TEMPLATE.format(title=question_id).encode('utf-8'), mtime=0)

    def ensure(self, question_id: str) -> Path:
        path = self.path(question_id)
        with self.lock:
            if not path.exists():
                try:
                    self.write_bytes(path, self.template(question_id), create_only=True)
                except FileExistsError:
                    pass  # The other client created the same draft first.
        return path

    @staticmethod
    def write_bytes(path, data, create_only=False):
        with NamedTemporaryFile(dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            output.write(data)
        try:
            if create_only:
                if os.name == 'nt':
                    os.rename(temporary, path)
                else:
                    os.link(temporary, path)
            else:
                os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def state(self, question_id: str, page: int = 1) -> dict:
        path = self.path(question_id)
        preview = self.preview_path(question_id, page)
        exists = path.exists()
        updated = int(path.stat().st_mtime * 1000) if exists else None
        preview_updated = int(preview.stat().st_mtime * 1000) if preview.exists() else None
        stale = bool(exists and (preview_updated is None or preview_updated < updated))
        return {'question_id': question_id, 'exists': exists, 'updated_at': updated,
                'preview_updated_at': preview_updated, 'stale': stale,
                'preview_url': f'/previews/{preview.name}' if preview_updated else None,
                'size': path.stat().st_size if exists else 0,
                'xournalpp': str(self.exe) if self.exe else None}

    def run_export(self, command: list[str]) -> tuple[int, str]:
        """执行一次导出，返回退出码与最后一行输出；单独抽出来便于测试替换。"""
        try:
            done = subprocess.run(command, cwd=str(self.exe.parent), capture_output=True,
                                  text=True, timeout=60, encoding='utf-8', errors='replace')
        except subprocess.TimeoutExpired:
            return 124, '导出超时'
        except OSError as error:
            return 1, str(error)
        lines = [line for line in (done.stderr or done.stdout or '').splitlines() if line.strip()]
        return done.returncode, lines[-1] if lines else ''

    def render(self, question_id: str, page: int = 1) -> dict:
        if not self.exe:
            raise Unavailable('未找到 Xournal++，请用 --xournalpp 指定 xournalpp.exe 路径')
        target = self.preview_path(question_id, page)
        temp = target.with_name(f'{target.stem}.{uuid4().hex}.tmp.png')
        message = ''
        with self.lock:
            path = self.ensure(question_id)
            command = [str(self.exe), '-i', str(temp), f'--export-range={page}',
                       f'--export-png-width={PREVIEW_WIDTH}', str(path)]
            try:
                for _ in range(3):
                    temp.unlink(missing_ok=True)
                    revision = path.stat().st_mtime_ns
                    code, message = self.run_export(command)
                    if code == 0 and temp.exists() and temp.stat().st_size > 0:
                        if path.stat().st_mtime_ns == revision:
                            os.replace(temp, target)
                            return self.state(question_id, page)
                        message = '导出时草稿已变化，请重试'
                    if code == 124:
                        break
                    time.sleep(0.4)
            finally:
                temp.unlink(missing_ok=True)
        raise DraftError(f'导出预览失败：{message or "Xournal++ 未生成图片"}')

    def launch_editor(self, question_id: str):
        if not self.exe:
            raise Unavailable('未找到 Xournal++，请用 --xournalpp 指定 xournalpp.exe 路径')
        path = self.ensure(question_id)
        try:
            return subprocess.Popen([str(self.exe), str(path)], cwd=str(self.exe.parent),
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        except OSError as error:
            raise DraftError(f'无法启动 Xournal++：{error}') from error

    def open_in_xournalpp(self, question_id: str) -> dict:
        self.launch_editor(question_id)
        return self.state(question_id)

    def reset(self, question_id: str) -> dict:
        path = self.path(question_id)
        with self.lock:
            self.backup(question_id)
            self.write_bytes(path, self.template(question_id))
            self.clear_previews(question_id)
        return self.state(question_id)

    def backup(self, question_id):
        path = self.path(question_id)
        if path.exists():
            backup = self.drafts / '.backup'
            backup.mkdir(exist_ok=True)
            name = f'{question_id}-{time.strftime("%Y%m%d-%H%M%S")}-{uuid4().hex[:8]}.xopp'
            self.write_bytes(backup / name, path.read_bytes())

    def clear_previews(self, question_id):
        self.preview_path(question_id).unlink(missing_ok=True)
        for preview in self.previews.glob(f'{self.validate(question_id)}-page-[0-9][0-9][0-9][0-9].png'):
            preview.unlink(missing_ok=True)

    def backups(self, question_id):
        return sorted((self.drafts / '.backup').glob(f'{self.validate(question_id)}-*.xopp'), reverse=True)

    def restore(self, question_id, name):
        with self.lock:
            selected = next((item for item in self.backups(question_id) if item.name == name), None)
            if selected is None or selected.resolve().parent != (self.drafts / '.backup').resolve():
                raise NotFound('备份文件不存在')
            data = selected.read_bytes()
            self.backup(question_id)
            self.write_bytes(self.path(question_id), data)
            self.clear_previews(question_id)
        return self.state(question_id)


