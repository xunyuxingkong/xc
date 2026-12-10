"""A compact offline chart of observed daily accuracy and attempt volume."""
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .learning_metrics import daily_trend


class TrendChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.setMinimumHeight(220)
        self.setAccessibleName('每日正确率与作答数量趋势')

    def set_history(self, records):
        self.rows = daily_trend(records)
        if self.rows:
            lines = []
            for row in self.rows:
                elapsed = ('暂无用时' if row['average_elapsed_ms'] is None
                           else '{:.1f} 秒平均用时'.format(row['average_elapsed_ms'] / 1000))
                lines.append(f"{row['date']} · {row['correct']}/{row['attempts']} 正确 · {elapsed}")
            self.setToolTip('\n'.join(lines))
        else:
            self.setToolTip('当前筛选没有已提交作答记录。')
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self.palette().base())
        rect = self.rect().adjusted(46, 20, -18, -34)
        if rect.width() < 90 or rect.height() < 80:
            return
        axis = self.palette().color(self.foregroundRole())
        painter.setPen(QPen(axis, 1))
        if not self.rows:
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, '暂无可用趋势数据')
            return

        for ratio in (0.0, 0.5, 1.0):
            y = rect.bottom() - ratio * rect.height()
            painter.setPen(QPen(QColor('#cbd5df'), 1, Qt.PenStyle.DashLine))
            painter.drawLine(int(rect.left()), int(y), int(rect.right()), int(y))
            painter.setPen(axis)
            painter.drawText(0, int(y - 8), 40, 16, Qt.AlignmentFlag.AlignRight,
                             f'{int(ratio * 100)}%')

        max_count = max(row['attempts'] for row in self.rows) or 1
        step = rect.width() / len(self.rows)
        bar_width = max(3.0, min(16.0, step * 0.42))
        points = []
        for index, row in enumerate(self.rows):
            x = rect.left() + step * (index + 0.5)
            bar_height = rect.height() * row['attempts'] / max_count * 0.28
            painter.fillRect(int(x - bar_width / 2), int(rect.bottom() - bar_height),
                             int(bar_width), int(bar_height), QColor('#78a9c7'))
            if row['accuracy'] is not None:
                points.append(QPointF(x, rect.bottom() - row['accuracy'] * rect.height()))
        if points:
            painter.setPen(QPen(QColor('#d66a3a'), 2))
            for left, right in zip(points, points[1:]):
                painter.drawLine(left, right)
            painter.setBrush(QColor('#d66a3a'))
            for point in points:
                painter.drawEllipse(point, 3.2, 3.2)

        painter.setPen(axis)
        first = self.rows[0]['date'][5:]
        last = self.rows[-1]['date'][5:]
        painter.drawText(int(rect.left()), self.height() - 8, first)
        painter.drawText(int(rect.right() - 45), self.height() - 8, last)
        painter.drawText(int(rect.left()), 14, '橙线：正确率 · 蓝柱：每日题量')
