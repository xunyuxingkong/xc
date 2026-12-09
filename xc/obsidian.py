"""Obsidian 联动：读取已注册 Vault，判定目标文件归属，生成不会跳错仓库的 URI。

实机结论（Obsidian 1.15.1，2026-12-09，见 docs/decisions/0005-obsidian-xournal-linkage.md）：

- ``obsidian://open?path=<绝对路径>`` 在冷启动、热启动、中文路径与含空格路径下都准确。
- ``obsidian://open?vault=<名称>&file=<相对路径>`` 在两个同名 Vault 时会打开错误的那个。
- 目标文件不在任何已注册 Vault 时，Obsidian 完全静默，不报错也不提示。

因此这里只用 ``path`` 形式，并且在文件不属于任何已注册 Vault 时拒绝发起 URI，
由调用方提示用户或改用本地入口。
"""
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode


def default_registry():
    """Obsidian 默认配置目录中的 Vault 注册表。"""
    if sys.platform != "win32":
        return None
    appdata = os.environ.get("APPDATA")
    return Path(appdata) / "obsidian" / "obsidian.json" if appdata else None


@dataclass(frozen=True)
class Vault:
    key: str
    path: Path
    name: str
    is_open: bool


@dataclass(frozen=True)
class Link:
    uri: str
    vault: Vault


@dataclass(frozen=True)
class LinkFailure:
    reason: str


def _norm(path):
    """比较用路径：解析符号链接并统一大小写，Windows 下不区分大小写。"""
    try:
        resolved = Path(path).resolve()
    except OSError:
        resolved = Path(path)
    text = str(resolved)
    return text.lower() if sys.platform == "win32" else text


class ObsidianLink:
    def __init__(self, registry=None):
        self.registry_path = Path(registry) if registry else default_registry()

    def vaults(self):
        """返回已注册 Vault；注册表缺失或损坏时返回空列表。"""
        if not self.registry_path or not self.registry_path.is_file():
            return []
        try:
            data = json.loads(self.registry_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        result = []
        for key, entry in (data.get("vaults") or {}).items():
            raw = entry.get("path") if isinstance(entry, dict) else None
            if not raw:
                continue
            path = Path(raw)
            result.append(Vault(key, path, path.name, bool(entry.get("open"))))
        return result

    def locate(self, target):
        """返回包含 target 的已注册 Vault；多个命中时取路径最长（最具体）的一个。"""
        target_norm = _norm(target)
        best = None
        for vault in self.vaults():
            root = _norm(vault.path)
            if target_norm == root or target_norm.startswith(root.rstrip("\\/") + os.sep):
                if best is None or len(root) > len(_norm(best.path)):
                    best = vault
        return best

    def uri(self, target):
        """生成打开 target 的结果：成功返回 Link，失败返回 LinkFailure。"""
        path = Path(target)
        if not path.is_file():
            return LinkFailure("找不到该文件")
        if not self.registry_path:
            return LinkFailure("当前系统不支持 Obsidian URI 唤起")
        if not self.registry_path.is_file():
            return LinkFailure("未检测到 Obsidian 配置，可能未安装或使用了自定义配置目录")
        vaults = self.vaults()
        if not vaults:
            return LinkFailure("Obsidian 注册表为空或无法解析，请先在 Obsidian 中打开一次仓库")
        vault = self.locate(path)
        if vault is None:
            return LinkFailure("该文件不属于任何已在 Obsidian 注册的 Vault")
        query = urlencode({"path": str(path.resolve())}, quote_via=quote)
        return Link("obsidian://open?" + query, vault)

    def status(self, knowledge_root):
        """连接检查所需的事实，供界面展示。"""
        vaults = self.vaults()
        root = Path(knowledge_root)
        return {
            "registry": self.registry_path,
            "registry_exists": bool(self.registry_path and self.registry_path.is_file()),
            "vaults": vaults,
            "knowledge_vault": self.locate(root / "taxonomy.yaml") if (root / "taxonomy.yaml").is_file() else None,
        }


def window_titles():
    """枚举可见窗口标题；仅 Windows 可用，其他平台返回空列表。"""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    found = []

    @callback_type
    def collect(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buffer = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buffer, len(buffer))
            if buffer.value:
                found.append(buffer.value)
        return True

    user32.EnumWindows(collect, 0)
    return found


def note_is_open(stem, titles=None):
    """Obsidian 窗口标题形如「<笔记名> - <Vault 名> - Obsidian <版本>」。"""
    for title in window_titles() if titles is None else titles:
        if title.startswith(stem + " - ") and "Obsidian" in title:
            return True
    return False
