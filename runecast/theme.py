"""Colour palette and Qt stylesheet.

The rune colours below are taken from Hex Casting's PatternColors
(inner/outer stroke, starting dot, grid dots) and its WIP stroke.
"""

from __future__ import annotations

from PySide6.QtGui import QColor

# --- Hex Casting palette -------------------------------------------------
START_DOT = QColor("#5b7bd7")
GRID_DOTS = QColor("#d2c8c8")
GUIDE_DOT = (0.5, 1.0, 0.9)          # mint-white dots around the cursor

WIP_TAIL = QColor("#64c8ff")
WIP_HEAD = QColor("#fecbe6")
EVAL_TAIL = QColor("#7385de")
EVAL_HEAD = QColor("#fecbe6")
UNRESOLVED_TAIL = QColor("#7f7f7f")
UNRESOLVED_HEAD = QColor("#cccccc")
ERROR_TAIL = QColor("#de6262")
ERROR_HEAD = QColor("#ffc7a0")

# --- UI ----------------------------------------------------------------
BG = "#08060e"
PANEL = "#0d0917"
PANEL_2 = "#100b1b"
PANEL_3 = "#171024"
BORDER = "#2a2040"
BORDER_SOFT = "#211934"
TEXT = "#ece6ff"
MUTED = "#9689b9"
DIM = "#6c6089"
ACCENT = "#cfa0f3"
ACCENT_BRIGHT = "#e3c2ff"
CYAN = "#64c8ff"
PINK = "#fecbe6"
DANGER = "#de6262"
OK = "#7ee0b8"


def qss(check_icon: str = "") -> str:
    checked_image = f'image: url("{check_icon}");' if check_icon else ""
    return f"""
* {{
    font-family: "Segoe UI", "Inter", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 13px;
    color: {TEXT};
    outline: none;
}}
QWidget {{
    background: transparent;
}}
QToolTip {{
    background: {PANEL_3};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 8px;
}}
QFrame#Panel {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 18px;
}}
QFrame#Card {{
    background: {PANEL_2};
    border: 1px solid {BORDER_SOFT};
    border-radius: 13px;
}}
QFrame#Card:hover {{
    background: #130d20;
    border-color: #3b2c5b;
}}
QFrame#SideCard {{
    background: {PANEL_2};
    border: 1px solid {BORDER_SOFT};
    border-radius: 13px;
}}
QFrame#Separator {{
    background: {BORDER_SOFT};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QLabel#Title {{
    font-size: 19px;
    font-weight: 700;
    letter-spacing: 2px;
    color: {TEXT};
}}
QLabel#Subtitle {{
    font-size: 11px;
    color: {MUTED};
    letter-spacing: 0px;
}}
QLabel#SectionTitle {{
    font-size: 10px;
    font-weight: 700;
    color: {MUTED};
    letter-spacing: 2px;
}}
QLabel#Muted {{
    color: {MUTED};
}}
QLabel#Dim {{
    color: {DIM};
    font-size: 11px;
}}
QLabel#Chip {{
    background: #1a1229;
    border: 1px solid #34264f;
    border-radius: 10px;
    padding: 4px 9px;
    color: #cbb8ee;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#ChipAccent {{
    background: rgba(207, 160, 243, 0.13);
    border: 1px solid rgba(207, 160, 243, 0.45);
    border-radius: 10px;
    padding: 4px 9px;
    color: {ACCENT_BRIGHT};
    font-size: 11px;
    font-weight: 600;
}}
QLabel#CardName {{
    font-size: 15px;
    font-weight: 600;
    color: {TEXT};
}}
QLabel#CardTarget {{
    font-size: 11px;
    color: {MUTED};
}}
QLabel#Error {{
    color: #ff9a9a;
    font-size: 11px;
}}
QLabel#Success {{
    color: {OK};
    font-size: 11px;
}}
QPushButton {{
    background: {PANEL_3};
    border: 1px solid #33264d;
    border-radius: 9px;
    padding: 8px 13px;
    color: {TEXT};
}}
QPushButton:hover {{
    background: #1f1733;
    border-color: #4b3a70;
}}
QPushButton:pressed {{
    background: #120d1f;
}}
QPushButton:disabled {{
    color: #5c5373;
    border-color: #241c37;
    background: #0f0b19;
}}
QPushButton#Primary {{
    background: {ACCENT};
    color: #150d20;
    border: 1px solid {ACCENT};
    font-weight: 700;
}}
QPushButton#Primary:hover {{
    background: {ACCENT_BRIGHT};
    border-color: {ACCENT_BRIGHT};
}}
QPushButton#Primary:disabled {{
    background: #4b3a60;
    border-color: #4b3a60;
    color: #a996c4;
}}
QPushButton#Ghost {{
    background: transparent;
    border: 1px solid transparent;
    padding: 6px 9px;
    color: {MUTED};
}}
QPushButton#Ghost:hover {{
    background: #1a1328;
    color: {TEXT};
    border-color: #2f2448;
}}
QPushButton#Danger {{
    background: transparent;
    border: 1px solid transparent;
    padding: 6px 9px;
    color: #c77b7b;
}}
QPushButton#Danger:hover {{
    background: rgba(222, 98, 98, 0.12);
    border-color: rgba(222, 98, 98, 0.35);
    color: #ff9a9a;
}}
QPushButton#WindowButton {{
    background: transparent;
    border: none;
    border-radius: 7px;
    padding: 4px 8px;
    color: {MUTED};
    font-size: 15px;
}}
QPushButton#WindowButton:hover {{
    background: #1e1630;
    color: {TEXT};
}}
QPushButton#CloseButton:hover {{
    background: rgba(222, 98, 98, 0.25);
    color: #ffd5d5;
}}
QLineEdit {{
    background: #0c0815;
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 9px 11px;
    color: {TEXT};
    selection-background-color: #5b4a86;
    selection-color: #ffffff;
}}
QLineEdit:focus {{
    border-color: #7d5fb3;
    background: #0e0a18;
}}
QLineEdit:disabled {{
    color: {DIM};
}}
QComboBox {{
    background: #0c0815;
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 8px 11px;
    color: {TEXT};
}}
QComboBox:hover {{
    border-color: #3b2c5b;
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background: {PANEL_3};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 4px;
    selection-background-color: #2a2040;
    selection-color: {TEXT};
}}
QCheckBox {{
    spacing: 9px;
    color: {TEXT};
}}
QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid #3a2d55;
    background: #0c0815;
}}
QCheckBox::indicator:hover {{
    border-color: #6b54a0;
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
    {checked_image}
}}
QMenu {{
    background: {PANEL_2};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{
    padding: 8px 26px 8px 18px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background: #241a38;
    color: {TEXT};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER_SOFT};
    margin: 5px 8px;
}}
QMessageBox {{
    background: {PANEL};
}}
QMessageBox QLabel {{
    color: {TEXT};
}}
QMessageBox QPushButton {{
    min-width: 84px;
}}
QFileDialog {{
    background: {PANEL};
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: #2a2040;
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 14px;
    margin: -6px 0;
    border-radius: 7px;
    background: {ACCENT_BRIGHT};
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #32264a;
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: #4a3969;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    height: 0;
}}
"""
