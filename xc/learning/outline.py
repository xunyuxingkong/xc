"""Build the native learning outline from one catalogue revision."""
from dataclasses import replace

from PySide6.QtWidgets import QTreeWidgetItem

from ..ui_common import ROLE

SCOPE_ROLE = ROLE + 1


def populate(tree, snapshot, scope, available, textbooks, searched):
    items = {}

    def row(parent, title, child_scope, key, enabled=True, tooltip=None):
        item = QTreeWidgetItem([title])
        item.setToolTip(0, tooltip or title + ("\n" + child_scope.node_id if child_scope.node_id else ""))
        item.setData(0, SCOPE_ROLE, child_scope)
        if child_scope.node_id and enabled:
            item.setData(0, ROLE, child_scope.node_id)
        item.setDisabled(not enabled)
        if enabled:
            items.setdefault(key, item)
        parent.addChild(item) if parent else tree.addTopLevelItem(item)
        return item

    def node(parent, key, title, child_scope, status):
        enabled = key in available
        if enabled or (status == "candidate" and scope.drafts and not searched):
            suffix = {"published": "", "candidate": " · 候选"}.get(status, " · 待审核")
            # A candidate is a taxonomy placeholder with no readable node
            # yet, so it is disabled by design -- say so, otherwise the
            # greyed row reads as a frozen click.
            tooltip = (f"{title} · 候选\n尚无可读教材内容，暂不可打开；不是界面卡死。"
                       if not enabled and status == "candidate" else None)
            row(parent, title + suffix, replace(child_scope, node_id=key),
                (child_scope.chapter_id, key), enabled, tooltip)

    module = next((entry for entry in snapshot.taxonomy if entry["id"] == scope.module), None)
    if module is None:
        return items
    root = row(None, module["name"], scope, (None, None))
    books = snapshot.curricula(scope) if textbooks else ()
    if books and available and not any(key in available for book in books
                                       for chapter in book["chapters"] for key in chapter["node_ids"]):
        books = ()
    if books:
        for book in books:
            chapters = [chapter for chapter in book["chapters"] if not searched or
                        any(key in available for key in chapter["node_ids"])]
            if not chapters:
                continue
            book_scope = replace(scope, curriculum_id=book["id"])
            book_item = row(root, book["title"] + (" · 待审核" if book["status"] != "published" else ""),
                            book_scope, (None, book["id"]))
            for chapter in chapters:
                chapter_scope = replace(book_scope, chapter_id=chapter["id"])
                chapter_item = row(book_item, chapter["title"], chapter_scope, (chapter["id"], None))
                for key in chapter["node_ids"]:
                    if key in available:
                        meta = available[key]["meta"]
                        node(chapter_item, key, meta["title"],
                             replace(chapter_scope, category_id=meta["category_id"], model_id=meta["model_id"]),
                             meta["status"])
    else:
        for category in module["categories"]:
            category_scope = replace(scope, category_id=category["id"])
            cat = row(root, category["name"], category_scope, (None, category["id"]))
            for model in category["models"]:
                model_scope = replace(category_scope, model_id=model["id"])
                mod = row(cat, model["name"], model_scope, (None, model["id"]))
                for leaf in model["nodes"]:
                    node(mod, leaf["id"], leaf["name"], model_scope, leaf["status"])
                if not mod.childCount():
                    cat.removeChild(mod)
                    items.pop((None, model["id"]), None)
            if not cat.childCount():
                root.removeChild(cat)
                items.pop((None, category["id"]), None)
    return items
