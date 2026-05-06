#!/usr/bin/env python3
"""桌面番茄钟 - Pomodoro Timer (PySide6)"""

import json
import os
import subprocess
import sys
from datetime import date

from PySide6.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve, Property, QRectF
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QBrush, QFontDatabase
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QFrame, QMessageBox, QGridLayout, QSizePolicy,
)

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pomodoro_data.json")

DEFAULT_SETTINGS = {"pomodoro": 25, "short_break": 5, "long_break": 15}

# ── Persistence ───────────────────────────────────────────────────────────
def load_data():
    try:
        with open(DATA_FILE) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"settings": dict(DEFAULT_SETTINGS), "tasks": [], "stats": {"date": "", "count": 0}}


def save_data(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)


def notify(title, text):
    subprocess.run(["osascript", "-e",
                    f'display notification "{text}" with title "{title}" sound name "default"'],
                   capture_output=True)


# ── Circular Progress Widget ──────────────────────────────────────────────
class ProgressCircle(QWidget):
    """Custom widget that draws a circular progress arc."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._progress = 0.0  # 0..1
        self._color = QColor("#e74c3c")
        self.setMinimumSize(220, 220)
        self.setMaximumSize(300, 300)

    def set_color(self, color):
        self._color = QColor(color)
        self.update()

    def set_progress(self, value):
        self._progress = max(0.0, min(1.0, value))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        h = self.height()
        side = min(w, h)
        pen_width = 8

        rect = QRectF(
            (w - side) / 2 + pen_width,
            (h - side) / 2 + pen_width,
            side - 2 * pen_width,
            side - 2 * pen_width,
        )

        # background ring
        pen = QPen(QColor("#2a2a3e"), pen_width, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, 0, 360 * 16)

        # foreground progress ring
        pen = QPen(self._color, pen_width, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        span = int(360 * self._progress * 16)
        if span > 0:
            painter.drawArc(rect, 90 * 16, -span)

        painter.end()


# ── Main Window ───────────────────────────────────────────────────────────
class PomodoroWindow(QMainWindow):
    MODES = [
        ("pomodoro",    "🍅 专注"),
        ("short_break", "☕ 短休息"),
        ("long_break",  "🌙 长休息"),
    ]
    THEMES = {
        "pomodoro":    "#e74c3c",
        "short_break": "#27ae60",
        "long_break":  "#2980b9",
    }

    def __init__(self):
        super().__init__()
        self.data = load_data()
        self._init_stats()

        self.setWindowTitle("番茄钟")
        self.setFixedSize(400, 560)
        self.setStyleSheet("background-color: #1a1a2e;")

        # State
        self.mode = "pomodoro"
        self.status = "idle"
        self.remain = self._get_duration() * 60
        self.total = self.remain
        self.timer = QTimer()
        self.timer.timeout.connect(self._tick)

        self._build_ui()
        self._reset_display()
        self._apply_theme()

    def _get_duration(self):
        return self.data["settings"].get(self.mode, DEFAULT_SETTINGS[self.mode])

    def _init_stats(self):
        today = str(date.today())
        if self.data["stats"]["date"] != today:
            self.data["stats"] = {"date": today, "count": 0}
            save_data(self.data)

    # ── UI Building ───────────────────────────────────────────────────────
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(30, 40, 30, 16)
        layout.setSpacing(6)

        # Mode tabs
        tab_bar = QFrame()
        tab_bar.setStyleSheet("background: transparent;")
        tab_layout = QHBoxLayout(tab_bar)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        tab_layout.setSpacing(8)

        self.mode_btns = []
        for key, label in self.MODES:
            btn = QPushButton(label)
            btn.setFixedHeight(32)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(self._tab_style(False))
            btn.clicked.connect(lambda _, k=key: self._switch_mode(k))
            tab_layout.addWidget(btn)
            btn._mode = key
            self.mode_btns.append(btn)

        layout.addWidget(tab_bar, alignment=Qt.AlignCenter)

        # Timer circle
        self.progress = ProgressCircle()
        layout.addWidget(self.progress, alignment=Qt.AlignCenter)

        # Timer label
        self.timer_label = QLabel("25:00")
        self.timer_label.setAlignment(Qt.AlignCenter)
        self.timer_label.setStyleSheet("color: #ffffff; font-size: 52px; font-weight: bold; background: transparent;")
        layout.addWidget(self.timer_label)

        # Status label
        self.status_label = QLabel("准备就绪")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("color: #888888; font-size: 12px; background: transparent;")
        layout.addWidget(self.status_label)

        # Controls
        ctrl = QFrame()
        ctrl.setStyleSheet("background: transparent;")
        ctrl_layout = QHBoxLayout(ctrl)
        ctrl_layout.setContentsMargins(0, 0, 0, 0)
        ctrl_layout.setSpacing(14)

        self.start_btn = QPushButton("开始")
        self.start_btn.setFixedSize(120, 40)
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setStyleSheet(self._btn_style("#e74c3c"))
        self.start_btn.clicked.connect(self._toggle_timer)
        ctrl_layout.addWidget(self.start_btn)

        reset_btn = QPushButton("重置")
        reset_btn.setFixedSize(90, 40)
        reset_btn.setCursor(Qt.PointingHandCursor)
        reset_btn.setStyleSheet(self._sec_btn_style())
        reset_btn.clicked.connect(self._reset_timer)
        ctrl_layout.addWidget(reset_btn)

        layout.addWidget(ctrl, alignment=Qt.AlignCenter)

        # Stats
        self.stats_label = QLabel()
        self.stats_label.setAlignment(Qt.AlignCenter)
        self.stats_label.setStyleSheet("color: #666666; font-size: 12px; background: transparent;")
        layout.addWidget(self.stats_label)
        self._update_stats_label()

        # Settings toggle
        self.settings_visible = False
        self.settings_toggle = QPushButton("⚙ 时长设置")
        self.settings_toggle.setCursor(Qt.PointingHandCursor)
        self.settings_toggle.setStyleSheet(self._toggle_style())
        self.settings_toggle.clicked.connect(self._toggle_settings)
        layout.addWidget(self.settings_toggle, alignment=Qt.AlignCenter)

        # Settings panel
        self.settings_panel = QFrame()
        self.settings_panel.setStyleSheet("background-color: #222236; border-radius: 8px;")
        self.settings_panel.setVisible(False)
        settings_layout = QVBoxLayout(self.settings_panel)
        settings_layout.setContentsMargins(16, 10, 16, 10)
        settings_layout.setSpacing(6)

        self.setting_inputs = {}
        fields = [("pomodoro", "专注 (分)"), ("short_break", "短休息 (分)"), ("long_break", "长休息 (分)")]
        for key, label_text in fields:
            row = QHBoxLayout()
            row.setSpacing(12)
            lbl = QLabel(label_text)
            lbl.setStyleSheet("color: #aaaaaa; font-size: 12px; background: transparent;")
            inp = QLineEdit()
            inp.setFixedWidth(60)
            inp.setFixedHeight(26)
            inp.setText(str(self.data["settings"].get(key, DEFAULT_SETTINGS[key])))
            inp.setAlignment(Qt.AlignCenter)
            inp.setStyleSheet("background-color: #333355; color: #ffffff; border: none; border-radius: 4px; padding: 2px 6px;")
            row.addWidget(lbl)
            row.addWidget(inp)
            settings_layout.addLayout(row)
            self.setting_inputs[key] = inp

        save_btn = QPushButton("保存设置")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setStyleSheet(self._small_btn_style())
        save_btn.clicked.connect(self._save_settings)
        settings_layout.addWidget(save_btn, alignment=Qt.AlignCenter)

        layout.addWidget(self.settings_panel)

        # Task section
        task_section = QFrame()
        task_section.setStyleSheet("background: transparent;")
        task_layout = QVBoxLayout(task_section)
        task_layout.setContentsMargins(0, 4, 0, 0)
        task_layout.setSpacing(4)

        task_header = QLabel("待办任务")
        task_header.setStyleSheet("color: #555555; font-size: 11px; background: transparent;")
        task_layout.addWidget(task_header)

        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self.task_input = QLineEdit()
        self.task_input.setPlaceholderText("添加新任务...")
        self.task_input.setStyleSheet("background-color: #2a2a3e; color: #dddddd; border: none; border-radius: 6px; padding: 6px 10px; font-size: 13px;")
        self.task_input.returnPressed.connect(self._add_task)
        input_row.addWidget(self.task_input)

        add_task_btn = QPushButton("添加")
        add_task_btn.setFixedHeight(30)
        add_task_btn.setCursor(Qt.PointingHandCursor)
        add_task_btn.setStyleSheet(self._small_btn_style())
        add_task_btn.clicked.connect(self._add_task)
        input_row.addWidget(add_task_btn)
        task_layout.addLayout(input_row)

        self.task_list = QListWidget()
        self.task_list.setFixedHeight(100)
        self.task_list.setStyleSheet("""
            QListWidget {
                background-color: #222236;
                border: none;
                border-radius: 6px;
                padding: 4px;
                font-size: 13px;
                color: #cccccc;
                outline: none;
            }
            QListWidget::item {
                padding: 4px 8px;
                border-radius: 4px;
            }
            QListWidget::item:hover {
                background-color: #2a2a3e;
            }
            QListWidget::item:selected {
                background-color: #3a3a5e;
                color: #ffffff;
            }
        """)
        self.task_list.itemClicked.connect(self._toggle_task)
        task_layout.addWidget(self.task_list)

        del_task_btn = QPushButton("✕ 删除选中")
        del_task_btn.setFixedHeight(26)
        del_task_btn.setCursor(Qt.PointingHandCursor)
        del_task_btn.setStyleSheet("color: #666666; font-size: 11px; background: transparent; border: none;")
        del_task_btn.clicked.connect(self._delete_task)
        task_layout.addWidget(del_task_btn, alignment=Qt.AlignRight)

        layout.addWidget(task_section)

    # ── Styles ────────────────────────────────────────────────────────────
    def _tab_style(self, active):
        if active:
            return "QPushButton { background-color: #3a3a5e; color: #ffffff; border: none; border-radius: 8px; padding: 4px 14px; font-size: 13px; }"
        return "QPushButton { background-color: transparent; color: #666666; border: none; border-radius: 8px; padding: 4px 14px; font-size: 13px; } QPushButton:hover { color: #aaaaaa; }"

    def _btn_style(self, color):
        hover = QColor(color).darker(120).name()
        return (f"QPushButton {{ background-color: {color}; color: #ffffff; border: none; "
                f"border-radius: 8px; font-size: 14px; font-weight: bold; }}"
                f"QPushButton:hover {{ background-color: {hover}; }}"
                f"QPushButton:pressed {{ background-color: {QColor(color).darker(140).name()}; }}")

    def _sec_btn_style(self):
        return ("QPushButton { background-color: #333355; color: #aaaaaa; border: none; "
                "border-radius: 8px; font-size: 14px; }"
                "QPushButton:hover { background-color: #444466; color: #cccccc; }")

    def _toggle_style(self):
        return ("QPushButton { background-color: transparent; color: #666666; border: 1px solid #333355; "
                "border-radius: 6px; padding: 4px 12px; font-size: 11px; }"
                "QPushButton:hover { color: #aaaaaa; border-color: #555577; }")

    def _small_btn_style(self):
        return ("QPushButton { background-color: #3a3a5e; color: #cccccc; border: none; "
                "border-radius: 5px; padding: 4px 12px; font-size: 11px; }"
                "QPushButton:hover { background-color: #4a4a6e; color: #ffffff; }")

    # ── Apply theme ───────────────────────────────────────────────────────
    def _apply_theme(self):
        color = self.THEMES[self.mode]
        self.progress.set_color(color)
        self.start_btn.setStyleSheet(self._btn_style(color if self.status != "running" else "#f39c12"))
        for btn in self.mode_btns:
            btn.setStyleSheet(self._tab_style(btn._mode == self.mode))

    # ── Display ───────────────────────────────────────────────────────────
    def _update_timer_label(self):
        m = self.remain // 60
        s = self.remain % 60
        self.timer_label.setText(f"{m:02d}:{s:02d}")

    def _update_progress(self):
        frac = self.remain / self.total if self.total > 0 else 0
        self.progress.set_progress(1 - frac)

    def _reset_display(self):
        dur = self._get_duration()
        self.total = dur * 60
        self.remain = self.total
        self._update_timer_label()
        self._update_progress()
        self.status = "idle"
        self.status_label.setText("准备就绪")
        self.start_btn.setText("开始")

    def _update_stats_label(self):
        self.stats_label.setText(f"今日完成 {self.data['stats']['count']} 个番茄")

    # ── Timer ─────────────────────────────────────────────────────────────
    def _tick(self):
        self.remain -= 1
        self._update_timer_label()
        self._update_progress()
        if self.remain <= 0:
            self._timer_complete()

    def _toggle_timer(self):
        if self.remain <= 0:
            self._reset_display()
            return
        if self.status == "running":
            self.timer.stop()
            self.status = "paused"
            self.status_label.setText("已暂停")
            self.start_btn.setText("继续")
        else:
            self.timer.start(1000)
            self.status = "running"
            self.status_label.setText("进行中")
            self.start_btn.setText("暂停")
            self.start_btn.setStyleSheet(self._btn_style("#f39c12"))

    def _reset_timer(self):
        self.timer.stop()
        self._reset_display()
        self._apply_theme()

    def _timer_complete(self):
        self.timer.stop()
        self.status = "idle"
        self.start_btn.setText("开始")
        self._apply_theme()

        if self.mode == "pomodoro":
            self.data["stats"]["count"] += 1
            save_data(self.data)
            self._update_stats_label()
            notify("番茄钟", "🎉 专注完成！该休息一下了。")
        else:
            notify("番茄钟", "休息结束，该开始专注了！")

    # ── Mode switching ────────────────────────────────────────────────────
    def _switch_mode(self, mode):
        self.timer.stop()
        self.mode = mode
        self._reset_display()
        self._apply_theme()

    # ── Settings ──────────────────────────────────────────────────────────
    def _toggle_settings(self):
        self.settings_visible = not self.settings_visible
        self.settings_panel.setVisible(self.settings_visible)

    def _save_settings(self):
        try:
            for key in ("pomodoro", "short_break", "long_break"):
                val = int(self.setting_inputs[key].text().strip())
                if val < 1:
                    raise ValueError
                self.data["settings"][key] = val
        except ValueError:
            QMessageBox.warning(self, "无效输入", "请输入大于 0 的整数。")
            return
        save_data(self.data)
        self._reset_display()
        self._apply_theme()

    # ── Tasks ─────────────────────────────────────────────────────────────
    def _add_task(self):
        text = self.task_input.text().strip()
        if not text:
            return
        self.data["tasks"].append({"text": text, "done": False})
        save_data(self.data)
        self.task_input.clear()
        self._render_tasks()

    def _toggle_task(self, item):
        row = self.task_list.row(item)
        if row < 0 or row >= len(self.data["tasks"]):
            return
        self.data["tasks"][row]["done"] = not self.data["tasks"][row]["done"]
        save_data(self.data)
        self._render_tasks()

    def _delete_task(self):
        row = self.task_list.currentRow()
        if row < 0 or row >= len(self.data["tasks"]):
            return
        del self.data["tasks"][row]
        save_data(self.data)
        self._render_tasks()

    def _render_tasks(self):
        self.task_list.clear()
        for task in self.data["tasks"]:
            prefix = "✓ " if task["done"] else "○ "
            item = QListWidgetItem(prefix + task["text"])
            if task["done"]:
                item.setForeground(QColor("#555555"))
            else:
                item.setForeground(QColor("#cccccc"))
            self.task_list.addItem(item)

    # ── Close ─────────────────────────────────────────────────────────────
    def closeEvent(self, event):
        self.timer.stop()
        event.accept()


# ── Entry ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = PomodoroWindow()
    window.show()
    sys.exit(app.exec())
