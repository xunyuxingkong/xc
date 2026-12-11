"""Native chart and accessible numerical results for the allowlisted demos."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import (QComboBox, QFormLayout, QHBoxLayout, QLabel, QListWidget, QPushButton,
                               QSlider, QVBoxLayout, QWidget)

from scripts.demo_registry import check_parameters, display


class Bars(QWidget):
    def __init__(self):
        super().__init__()
        self.rows = ()
        self.setMinimumHeight(140)
        self.setAccessibleName("演示柱图")

    def set_rows(self, rows):
        self.rows = rows
        self.setAccessibleDescription("；".join(f"{name} {display(value)}" for name, value in rows))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        palette = self.palette()
        area = self.rect().adjusted(15, 12, -15, -24)
        painter.fillRect(self.rect(), palette.color(QPalette.ColorRole.Base))
        if not self.rows:
            return
        maximum = max(float(value) for _, value in self.rows) or 1
        width = area.width() / len(self.rows)
        accent = palette.color(QPalette.ColorRole.Highlight)
        painter.setPen(palette.color(QPalette.ColorRole.Text))
        painter.drawLine(area.bottomLeft(), area.bottomRight())
        for index, (name, value) in enumerate(self.rows):
            height = area.height() * float(value) / maximum
            start = area.left() + index * width
            painter.fillRect(QRectF(start + width * .15, area.bottom() - height, width * .7, height), accent)
            if len(self.rows) < 16 or index % 4 == 0:
                painter.drawText(QRectF(start, area.bottom() + 3, width, 20), Qt.AlignmentFlag.AlignHCenter, name)


class DemoPanel(QWidget):
    def __init__(self, settings, open_node):
        super().__init__()
        self.settings, self.open_node = settings, open_node
        self.controls = {}
        self.demo = None
        self.result = None
        self.saved = {}
        self.choices = QComboBox()
        self.choices.setAccessibleName("选择演示")
        self.choices.currentIndexChanged.connect(self.configure)
        self.caption = QLabel()
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.caption.setWordWrap(True)
        self.form = QFormLayout()
        self.summary = QLabel()
        self.summary.setObjectName("SectionTitle")
        self.summary.setWordWrap(True)
        self.axis = QLabel()
        self.chart = Bars()
        self.values = QListWidget()
        self.values.setAccessibleName("演示精确数值")
        self.reset = QPushButton("复位参数")
        self.reset.clicked.connect(self.reset_parameters)
        self.source = QPushButton("打开原知识")
        self.source.clicked.connect(self.follow_source)
        buttons = QHBoxLayout()
        buttons.addWidget(self.choices, 1)
        buttons.addWidget(self.reset)
        buttons.addWidget(self.source)
        layout = QVBoxLayout(self)
        layout.addLayout(buttons)
        layout.addWidget(self.caption)
        layout.addLayout(self.form)
        layout.addWidget(self.summary)
        layout.addWidget(self.axis)
        layout.addWidget(self.chart, 2)
        layout.addWidget(self.values, 1)
        self.configure()

    def set_context(self, snapshot, scope):
        selected = self.choices.currentData()
        key = selected["id"] if selected else self.settings.value("learning/demo/id", "")
        self.choices.blockSignals(True)
        self.choices.clear()
        for demo in snapshot.demos(scope):
            self.choices.addItem(demo["title"] + (" · 待审核" if demo["status"] != "published" else ""), demo)
            if demo["id"] == key:
                self.choices.setCurrentIndex(self.choices.count() - 1)
        self.choices.blockSignals(False)
        self.configure()

    def configure(self, *_):
        demo = self.choices.currentData()
        if demo == self.demo and self.controls:
            return
        self.controls.clear()
        while self.form.rowCount():
            self.form.removeRow(0)
        self.demo = demo
        self.reset.setEnabled(bool(demo))
        self.source.setEnabled(bool(demo))
        self.chart.setVisible(bool(demo))
        self.values.setVisible(bool(demo))
        self.caption.setText(demo["caption"] if demo else "当前范围没有可见演示。可阅读手册中的原理和例题。")
        if demo:
            self.settings.setValue("learning/demo/id", demo["id"])
            parameters, self.calculate = check_parameters(demo)
            for key, field in parameters.items():
                spec = demo["parameters"][key]
                slider = QSlider(Qt.Orientation.Horizontal)
                slider.setAccessibleName(field.name)
                slider.setRange(0, (spec["max"] - spec["min"]) // spec["step"])
                saved_value = self.saved.get((demo["id"], demo["version"], key), spec["default"])
                slider.setValue((saved_value - spec["min"]) // spec["step"])
                number = QLabel()
                number.setMinimumWidth(52)
                inline = QHBoxLayout()
                inline.addWidget(slider, 1)
                inline.addWidget(number)
                label = QLabel(field.name)
                label.setBuddy(slider)
                self.form.addRow(label, inline)
                self.controls[key] = (slider, number, spec)
                slider.valueChanged.connect(self.render)
        self.render()

    def follow_source(self):
        if self.demo:
            self.open_node(self.demo["node_id"])

    def reset_parameters(self):
        for slider, _, spec in self.controls.values():
            slider.blockSignals(True)
            slider.setValue((spec["default"] - spec["min"]) // spec["step"])
            slider.blockSignals(False)
        self.render()

    def render(self, *_):
        self.result = None
        self.values.clear()
        self.chart.set_rows(())
        self.axis.clear()
        self.summary.clear()
        if not self.demo:
            return
        args = {}
        for key, (slider, label, spec) in self.controls.items():
            value = spec["min"] + slider.value() * spec["step"]
            args[key] = value
            label.setText(str(value))
            slider.setAccessibleDescription(f"当前值 {value}，步长 {spec['step']}")
            self.saved[(self.demo["id"], self.demo["version"], key)] = value
        try:
            self.result = self.calculate(**args)
        except ValueError as exc:
            self.summary.setText(str(exc))
            return
        self.summary.setText(self.result.summary)
        self.axis.setText(self.result.axis)
        self.chart.set_rows(self.result.rows)
        self.values.addItems([f"{name} · {display(value)}" for name, value in self.result.rows])
