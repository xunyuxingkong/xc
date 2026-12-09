#!/usr/bin/env python
"""专项训练的本地草稿服务。

草稿以 Xournal++ 的 .xopp 文件保存在 drafts/ 目录，由 Xournal++ 原生编辑；
本服务负责静态页面、草稿文件状态、调用 Xournal++ 打开草稿，以及把草稿导出成
预览图片供页面显示。只监听回环地址，不提供任何账号或远程访问能力。

用法：
    python scripts/practice_server.py [--port 8765] [--xournalpp PATH]
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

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
STATIC_TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
                '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8',
                '.png': 'image/png', '.svg': 'image/svg+xml', '.ico': 'image/x-icon'}


class DraftError(Exception):
    status = HTTPStatus.INTERNAL_SERVER_ERROR


class NotFound(DraftError):
    status = HTTPStatus.NOT_FOUND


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
        self.lock = threading.Lock()
        self.drafts.mkdir(parents=True, exist_ok=True)
        self.previews.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def validate(question_id: str) -> str:
        if not isinstance(question_id, str) or not ID_PATTERN.fullmatch(question_id):
            raise NotFound('无效的题目 ID')
        return question_id

    def path(self, question_id: str) -> Path:
        return self.drafts / f'{self.validate(question_id)}.xopp'

    def preview_path(self, question_id: str) -> Path:
        return self.previews / f'{self.validate(question_id)}.png'

    @staticmethod
    def template(question_id: str) -> bytes:
        return gzip.compress(TEMPLATE.format(title=question_id).encode('utf-8'), mtime=0)

    def ensure(self, question_id: str) -> Path:
        path = self.path(question_id)
        if not path.exists():
            path.write_bytes(self.template(question_id))
        return path

    def state(self, question_id: str) -> dict:
        path = self.path(question_id)
        preview = self.preview_path(question_id)
        exists = path.exists()
        updated = int(path.stat().st_mtime * 1000) if exists else None
        preview_updated = int(preview.stat().st_mtime * 1000) if preview.exists() else None
        stale = bool(exists and (preview_updated is None or preview_updated < updated))
        return {'question_id': question_id, 'exists': exists, 'updated_at': updated,
                'preview_updated_at': preview_updated, 'stale': stale,
                'preview_url': f'/previews/{question_id}.png' if preview_updated else None,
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

    def render(self, question_id: str) -> dict:
        path = self.ensure(question_id)
        if not self.exe:
            raise Unavailable('未找到 Xournal++，请用 --xournalpp 指定 xournalpp.exe 路径')
        target = self.preview_path(question_id)
        temp = target.with_name(f'{target.stem}.tmp.png')
        command = [str(self.exe), '-i', str(temp), '--export-range=1',
                   f'--export-png-width={PREVIEW_WIDTH}', str(path)]
        message = ''
        with self.lock:
            for _ in range(3):
                if temp.exists():
                    temp.unlink()
                code, message = self.run_export(command)
                if temp.exists() and temp.stat().st_size > 0:
                    os.replace(temp, target)
                    return self.state(question_id)
                if code == 124:
                    break
                time.sleep(0.4)
        raise DraftError(f'导出预览失败：{message or "Xournal++ 未生成图片"}')

    def open_in_xournalpp(self, question_id: str) -> dict:
        path = self.ensure(question_id)
        if not self.exe:
            raise Unavailable('未找到 Xournal++，请用 --xournalpp 指定 xournalpp.exe 路径')
        try:
            subprocess.Popen([str(self.exe), str(path)], cwd=str(self.exe.parent),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError as error:
            raise DraftError(f'无法启动 Xournal++：{error}') from error
        return self.state(question_id)

    def reset(self, question_id: str) -> dict:
        path = self.path(question_id)
        preview = self.preview_path(question_id)
        if path.exists():
            backup = self.drafts / '.backup'
            backup.mkdir(exist_ok=True)
            shutil.move(str(path), backup / f'{question_id}-{time.strftime("%Y%m%d-%H%M%S")}.xopp')
        if preview.exists():
            preview.unlink()
        path.write_bytes(self.template(question_id))
        return self.state(question_id)


class Handler(BaseHTTPRequestHandler):
    store: DraftStore
    server_version = 'XingcePractice/1.0'

    def log_message(self, fmt: str, *args) -> None:
        sys.stdout.write(f'{time.strftime("%H:%M:%S")} {fmt % args}\n')

    def send_json(self, data: dict, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body: bytes, content_type: str, download: str | None = None) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        if download:
            self.send_header('Content-Disposition', f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        path = unquote(urlparse(self.path).path)
        try:
            if path == '/api/status':
                self.send_json({'xournalpp': str(self.store.exe) if self.store.exe else None,
                                'available': bool(self.store.exe),
                                'drafts': str(self.store.drafts), 'previews': str(self.store.previews)})
                return
            match = re.fullmatch(r'/api/drafts/([^/]+)', path)
            if match:
                self.send_json(self.store.state(match.group(1)))
                return
            match = re.fullmatch(r'/previews/([^/]+)\.png', path)
            if match:
                file = self.store.preview_path(match.group(1))
                if not file.is_file():
                    raise NotFound('预览不存在')
                self.send_bytes(file.read_bytes(), 'image/png')
                return
            match = re.fullmatch(r'/drafts/([^/]+)\.xopp', path)
            if match:
                file = self.store.path(match.group(1))
                if not file.is_file():
                    raise NotFound('草稿不存在')
                self.send_bytes(file.read_bytes(), 'application/x-xopp', f'{match.group(1)}.xopp')
                return
            self.send_static(path)
        except DraftError as error:
            self.send_json({'error': str(error)}, error.status)

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        path = unquote(urlparse(self.path).path)
        try:
            match = re.fullmatch(r'/api/drafts/([^/]+)/(create|open|render|reset)', path)
            if not match:
                raise NotFound('接口不存在')
            question_id, action = match.group(1), match.group(2)
            if action == 'create':
                self.store.ensure(question_id)
                self.send_json(self.store.state(question_id))
            elif action == 'open':
                self.send_json(self.store.open_in_xournalpp(question_id))
            elif action == 'render':
                self.send_json(self.store.render(question_id))
            else:
                self.send_json(self.store.reset(question_id))
        except DraftError as error:
            self.send_json({'error': str(error)}, error.status)

    def send_static(self, path: str) -> None:
        if path in ('', '/'):
            path = '/frontend/index.html'
        target = (ROOT / path.lstrip('/')).resolve()
        if target != ROOT and ROOT not in target.parents:
            raise NotFound('路径不在项目内')
        if not target.is_file() or target.suffix.lower() not in STATIC_TYPES:
            raise NotFound('文件不存在')
        self.send_bytes(target.read_bytes(), STATIC_TYPES[target.suffix.lower()])


def create_server(host: str, port: int, store: DraftStore) -> ThreadingHTTPServer:
    handler = type('BoundHandler', (Handler,), {'store': store})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def main() -> int:
    parser = argparse.ArgumentParser(description='专项训练本地草稿服务（Xournal++ .xopp）')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--xournalpp', default=None, help='xournalpp 可执行文件路径')
    parser.add_argument('--drafts', default=str(ROOT / 'drafts'), help='.xopp 草稿目录')
    parser.add_argument('--previews', default=str(ROOT / 'previews'), help='预览图目录')
    args = parser.parse_args()

    exe = find_xournalpp(args.xournalpp)
    store = DraftStore(Path(args.drafts), Path(args.previews), exe)
    server = create_server(args.host, args.port, store)
    address = f'http://{args.host}:{server.server_address[1]}'
    print(f'草稿目录：{store.drafts}')
    print(f'预览目录：{store.previews}')
    print(f'Xournal++：{exe if exe else "未找到，草稿预览与打开不可用"}')
    print(f'请在浏览器打开：{address}/frontend/practice.html')
    print('按 Ctrl+C 停止服务。')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n已停止。')
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
