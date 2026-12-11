"""Compare visible knowledge from the same validated revision."""
from dataclasses import dataclass, replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout,
                               QLabel, QListWidget, QListWidgetItem, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from ..rich_text import RichText
from ..ui_common import ROLE
from .scope import LearningScope


@dataclass(frozen=True)
class Cell:
    text: str
    formula: bool = False


@dataclass(frozen=True)
class Column:
    identifier: str
    title: str
    cells: tuple
    available: bool


def comparison_columns(snapshot, scope, config):
    by_id = {node["meta"]["id"]: node["meta"]
             for node in snapshot.nodes(LearningScope(module=scope.module, drafts=scope.drafts))}
    columns = []
    for position, item in enumerate(config["items"]):
        identifier = item["node_id"]
        meta = by_id.get(identifier)
        if not meta:
            columns.append(Column(identifier, "当前不可见", (), False))
            continue
        records = (*meta.get("formulas", ()), *meta.get("rules", ()))
        record = (next((entry for entry in records if entry["id"] == item["reference_id"]), {})
                  if item.get("reference_id") else (records[0] if records else {}))
        cells = []
        for dimension in config["dimensions"]:
            mode = dimension["mode"]
            if mode == "curated":
                cell = Cell(dimension["values"][position])
            elif mode == "reference_expression":
                cell = Cell(record.get("latex") or record.get("statement", ""), bool(record.get("latex")))
            elif mode == "reference_conditions":
                cell = Cell("\n".join("- " + text for text in record.get("conditions", [])))
            else:
                cell = Cell("\n".join("- " + text for text in meta.get("learning", {}).get("signals", [])))
            cells.append((dimension["title"], mode, cell))
        columns.append(Column(identifier, meta["title"], tuple(cells), True))
    return tuple(columns)


class ComparisonPanel(QWidget):
    def __init__(self, open_node, settings):
        super().__init__()
        self.open_node, self.settings = open_node, settings
        self.snapshot = self.scope = None
        self.temporary_ids = ()
        self.groups = QComboBox()
        self.groups.setAccessibleName("对比组")
        self.groups.currentIndexChanged.connect(self.render)
        self.select = QPushButton("临时对比")
        self.select.clicked.connect(self.select_nodes)
        self.hide_expressions = QCheckBox("隐藏公式和规则")
        self.hide_expressions.setChecked(settings.value("learning/comparison/hide", False, type=bool))
        self.hide_expressions.toggled.connect(self.render)
        self.hide_expressions.toggled.connect(lambda value: settings.setValue("learning/comparison/hide", value))
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        controls = QHBoxLayout()
        controls.addWidget(self.groups, 1)
        controls.addWidget(self.select)
        controls.addWidget(self.hide_expressions)
        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(self.notice)
        layout.addWidget(self.scroll, 1)

    def set_context(self, snapshot, scope):
        if self.scope != scope:
            self.temporary_ids = ()
        self.snapshot, self.scope = snapshot, scope
        selected = self.groups.currentData()
        self.groups.blockSignals(True)
        self.groups.clear()
        for config in snapshot.comparisons(scope):
            suffix = " · 待审核" if config["status"] != "published" else ""
            self.groups.addItem(config["title"] + suffix, config)
        if self.temporary_ids:
            self.groups.addItem("临时对比", self.temporary_config())
        stored = self.settings.value("learning/comparison/id", "")
        key = selected["id"] if selected else stored
        for index in range(self.groups.count()):
            if self.groups.itemData(index)["id"] == key:
                self.groups.setCurrentIndex(index)
                break
        self.groups.blockSignals(False)
        self.select.setEnabled(len(self.comparison_candidates()) >= 2)
        self.render()

    def comparison_candidates(self):
        # With a single node selected, use its chapter when available.
        scope = self.scope
        if scope.node_id:
            scope = replace(scope, node_id=None, category_id=None, model_id=None)
        return self.snapshot.nodes(scope)

    def temporary_config(self):
        return {"id": "", "items": [{"node_id": key} for key in self.temporary_ids],
                "dimensions": ({"title": "识别提示", "mode": "node_summary"},
                               {"title": "首条公式或规则", "mode": "reference_expression"},
                               {"title": "适用条件", "mode": "reference_conditions"})}

    def select_nodes(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("选择 2–4 个知识点")
        listing = QListWidget()
        listing.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        for entry in self.comparison_candidates():
            meta = entry["meta"]
            row = QListWidgetItem(meta["title"], listing)
            row.setData(ROLE, meta["id"])
            row.setSelected(meta["id"] in self.temporary_ids or meta["id"] == self.scope.node_id)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        listing.itemSelectionChanged.connect(lambda: ok.setEnabled(2 <= len(listing.selectedItems()) <= 4))
        ok.setEnabled(2 <= len(listing.selectedItems()) <= 4)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        layout.addWidget(listing)
        layout.addWidget(buttons)
        if dialog.exec():
            self.temporary_ids = tuple(row.data(ROLE) for row in listing.selectedItems())
            self.set_context(self.snapshot, self.scope)
            self.groups.setCurrentIndex(self.groups.count() - 1)

    def render(self, *_):
        config = self.groups.currentData()
        content = QWidget()
        columns_layout = QHBoxLayout(content)
        if not config:
            self.notice.setText("当前范围没有可见对比组。可在有两个知识点的范围内临时对比。")
        else:
            if config["id"]:
                self.settings.setValue("learning/comparison/id", config["id"])
            columns = comparison_columns(self.snapshot, self.scope, config)
            self.notice.setText(f"{len(columns)} 列 · 双方条件来自原知识"
                                + (" · 含当前不可见的知识" if any(not column.available for column in columns) else ""))
            for column in columns:
                pane = QWidget()
                pane.setMinimumWidth(230)
                layout = QVBoxLayout(pane)
                title = QPushButton(column.title)
                title.setEnabled(column.available)
                title.clicked.connect(lambda checked=False, key=column.identifier: self.open_node(key))
                layout.addWidget(title)
                body = RichText()
                parts = []
                for label, mode, cell in column.cells:
                    value = cell.text or "原知识未填写"
                    if mode == "reference_expression" and self.hide_expressions.isChecked():
                        value = "已隐藏"
                    elif cell.formula:
                        value = "$$\n" + cell.text + "\n$$"
                    parts.append("### " + label + "\n\n" + value)
                body.markdown("\n\n".join(parts) or "此列在当前可见范围之外。")
                layout.addWidget(body, 1)
                columns_layout.addWidget(pane, 1)
        self.scroll.setWidget(content)
