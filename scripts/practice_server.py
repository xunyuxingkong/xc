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
import json
import re
import secrets
import sys
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

if __package__:
    from .draft_store import ROOT, DraftError, DraftStore, Forbidden, NotFound, Unavailable, find_xournalpp
else:
    from draft_store import ROOT, DraftError, DraftStore, Forbidden, NotFound, Unavailable, find_xournalpp

STATIC_TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
                '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8',
                '.png': 'image/png', '.svg': 'image/svg+xml', '.ico': 'image/x-icon'}
WEB_FILES = frozenset(f'/frontend/{name}' for name in (
    'index.html', 'practice.html', 'app.js', 'data.js', 'styles.css', 'practice.js', 'practice.css',
))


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
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        if download:
            self.send_header('Content-Disposition', f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(body)

    def require_local(self, changes=False):
        port = self.server.server_address[1]
        host = self.headers.get('Host')
        if host not in {f'127.0.0.1:{port}', f'localhost:{port}'}:
            raise Forbidden('无效的本地服务地址')
        origin = self.headers.get('Origin')
        if origin is not None and origin != f'http://{host}':
            raise Forbidden('拒绝跨来源请求')
        if changes:
            token = self.headers.get('X-Xingce-Session', '')
            if not secrets.compare_digest(token.encode(), self.server.session_token.encode()):
                raise Forbidden('草稿会话已失效，请刷新页面')

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        path = unquote(urlparse(self.path).path)
        try:
            self.require_local()
            if path == '/api/status':
                self.send_json({'xournalpp': str(self.store.exe) if self.store.exe else None,
                                'available': bool(self.store.exe),
                                'session_token': self.server.session_token})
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
            self.require_local(changes=True)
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
        if path not in WEB_FILES:
            raise NotFound('文件不存在')
        target = (ROOT / path.lstrip('/')).resolve()
        if target != ROOT and ROOT not in target.parents:
            raise NotFound('路径不在项目内')
        if not target.is_file() or target.suffix.lower() not in STATIC_TYPES:
            raise NotFound('文件不存在')
        self.send_bytes(target.read_bytes(), STATIC_TYPES[target.suffix.lower()])


def create_server(host: str, port: int, store: DraftStore) -> ThreadingHTTPServer:
    if host not in {'127.0.0.1', 'localhost'}:
        raise ValueError('草稿服务只监听 IPv4 回环地址')
    handler = type('BoundHandler', (Handler,), {'store': store})
    server = ThreadingHTTPServer((host, port), handler)
    server.session_token = secrets.token_urlsafe(32)
    server.daemon_threads = True
    return server


def main() -> int:
    parser = argparse.ArgumentParser(description='专项训练本地草稿服务（Xournal++ .xopp）')
    parser.add_argument('--host', default='127.0.0.1', choices=['127.0.0.1', 'localhost'])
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
