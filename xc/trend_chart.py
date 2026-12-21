"""Two aligned, native charts with explicit percentage and count scales."""
from datetime import date
from math import ceil, floor, log10

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget, QToolTip

from .learning_metrics import daily_trend
from . import theme


def count_axis(maximum):
    """A readable integer count scale, anchored at zero."""
    rough = max(1, maximum / 3)
    power = 10 ** floor(log10(rough))
    step = next(multiplier * power for multiplier in (1, 2, 5, 10)
                if multiplier * power >= rough)
    step = max(1, int(step))
    top = int(ceil(max(1, maximum) / step) * step)
    return list(range(0, top + 1, step))


def date_labels(length, available_width, minimum_spacing=64):
    """Keep shared tick labels readable and retain first and last observation."""
    if length <= 1:
        return list(range(length))
    capacity = max(2, int(available_width / minimum_spacing))
    step = max(1, int(ceil((length - 1) / (capacity - 1))))
    indices = list(range(0, length - 1, step))
    if len(indices) > 1 and length - 1 - indices[-1] < step / 2:
        indices.pop()
    return indices + [length - 1]


class TrendChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.labels = []
        self.regions = []
        self.setMinimumHeight(250)
        self.setMouseTracking(True)
        self.setAccessibleName('每日正确率与作答数量趋势')

    def set_history(self, records):
        self.rows = daily_trend(records)
        self.labels = []
        self.regions = []
        for row in self.rows:
            elapsed = ('暂无用时' if row['average_elapsed_ms'] is None
                       else '{:.1f} 秒平均用时'.format(row['average_elapsed_ms'] / 1000))
            self.labels.append(f"{row['date']} · {row['correct']}/{row['attempts']} 正确 · {elapsed}")
        message = '\n'.join(self.labels) if self.labels else '当前筛选没有已提交作答记录。'
        self.setAccessibleDescription(message)
        self.setToolTip(message)
        self.update()

    def mouseMoveEvent(self, event):
        for index, region in enumerate(self.regions):
            if region.contains(event.position()):
                QToolTip.showText(event.globalPosition().toPoint(), self.labels[index], self, region.toRect())
                break
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        values = theme.tokens(theme.current_dark())
        ink, muted = QColor(values['text']), QColor(values['text_muted'])
        grid, primary = QColor(values['border']), QColor(values['primary'])
        bars = QColor(values['primary'])
        bars.setAlphaF(.58)
        painter.setPen(QPen(grid, 1))
        painter.setBrush(QColor(values['surface']))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 10, 10)
        painter.setPen(ink)
        painter.drawText(14, 22, '作答趋势')
        self.regions = []
        plot_width = self.width() - 78
        if plot_width < 90 or self.height() < 230:
            return
        if not self.rows:
            painter.setPen(muted)
            painter.drawText(self.rect().adjusted(15, 32, -15, -15), Qt.AlignmentFlag.AlignCenter,
                             '暂无已提交记录，完成练习后查看实际趋势。')
            return

        painter.setPen(muted)
        painter.drawText(14, 40, '仅显示有作答记录的日期，非连续日期不连线')
        split = (self.height() - 86) / 2
        accuracy_rect = QRectF(56, 60, plot_width, split - 12)
        counts_rect = QRectF(56, 60 + split + 8, plot_width, split - 12)
        ticks = count_axis(max(row['attempts'] for row in self.rows))
        for rect, axis, suffix in ((accuracy_rect, (0, 50, 100), '%'), (counts_rect, ticks, '')):
            maximum = axis[-1]
            for tick in axis:
                y = rect.bottom() - tick / maximum * rect.height()
                painter.setPen(QPen(grid, 1, Qt.PenStyle.DotLine if tick else Qt.PenStyle.SolidLine))
                painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
                painter.setPen(muted)
                painter.drawText(QRectF(6, y - 9, 44, 18), Qt.AlignmentFlag.AlignRight |
                                 Qt.AlignmentFlag.AlignVCenter, f'{tick}{suffix}')
        painter.setPen(ink)
        painter.drawText(QPointF(accuracy_rect.left(), accuracy_rect.top() - 6), '正确率')
        painter.drawText(QPointF(counts_rect.left(), counts_rect.top() - 6), '作答数量（题次）')

        step = plot_width / len(self.rows)
        bar_width = min(20.0, step * .65)
        points = []
        for index, row in enumerate(self.rows):
            x = accuracy_rect.left() + step * (index + .5)
            height = counts_rect.height() * row['attempts'] / ticks[-1]
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bars)
            painter.drawRoundedRect(QRectF(x - bar_width/2, counts_rect.bottom() - height,
                                           bar_width, height), 2, 2)
            y = accuracy_rect.bottom() - row['accuracy'] * accuracy_rect.height()
            points.append(QPointF(x, y))
            self.regions.append(QRectF(x - step/2, accuracy_rect.top(), step,
                                       counts_rect.bottom() - accuracy_rect.top()))
        painter.setPen(QPen(primary, 2))
        for i, (left, right) in enumerate(zip(points, points[1:])):
            if (date.fromisoformat(self.rows[i+1]['date']) -
                    date.fromisoformat(self.rows[i]['date'])).days == 1:
                painter.drawLine(left, right)
        painter.setBrush(primary)
        painter.setPen(QPen(QColor(values['surface']), 1.5))
        for point in points:
            painter.drawEllipse(point, 4, 4)
        painter.setPen(muted)
        for index in date_labels(len(self.rows), plot_width):
            x = points[index].x()
            painter.drawText(QRectF(x-30, counts_rect.bottom()+5, 60, 18),
                             Qt.AlignmentFlag.AlignCenter, self.rows[index]['date'][5:])
        # Last observation shows denominator, including small samples; tooltip covers all days.
        row = self.rows[-1]
        painter.setPen(ink)
        text = f"{row['date']}  {row['correct']}/{row['attempts']} 正确（{row['accuracy']:.0%}）"
        if self.width() >= painter.fontMetrics().horizontalAdvance(text) + 115:
            painter.drawText(QRectF(0, 6, self.width()-14, 21),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
