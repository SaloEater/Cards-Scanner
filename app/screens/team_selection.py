from __future__ import annotations

import re
import cv2
import numpy as np
from PySide6.QtCore import Qt, QSize, QTimer, Signal
from PySide6.QtGui import QIcon, QIntValidator, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import config, state
from app.models import Photo, Series, parse_price
from app.teams import CANONICAL_NFL_TEAMS, ICONS_BASE, MAX_SPOT_LABEL, MISCELLANEOUS

_BOX_CODE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,9}$")

_ACTIVE_STYLE = "background: #4caf50; color: white; font-weight: bold;"
_INACTIVE_STYLE = ""
_ROW_H = 80  # px — drives both grid row height and icon size


def _own_icon(sport: str, name: str) -> QIcon | None:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    for ext in ("png", "jpg", "svg", "webp"):
        p = ICONS_BASE / "images" / sport / f"{slug}.{ext}"
        if p.exists():
            return QIcon(str(p))
    return None


def _icon_for(sport: str, team_name: str) -> QIcon | None:
    own = _own_icon(sport, team_name)
    if own:
        return own
    for ext in ("png", "jpg", "svg", "webp"):
        p = ICONS_BASE / "images" / f"default-team.{ext}"
        if p.exists():
            return QIcon(str(p))
    return None


def _scale_bounds(b, sx: float, sy: float, max_w: int, max_h: int):
    if b is None:
        return None
    x, y, w, h = b
    x0, y0 = int(round(x * sx)), int(round(y * sy))
    x1, y1 = int(round((x + w) * sx)), int(round((y + h) * sy))
    x0, y0 = max(0, min(x0, max_w - 1)), max(0, min(y0, max_h - 1))
    x1, y1 = max(x0 + 1, min(x1, max_w)), max(y0 + 1, min(y1, max_h))
    return (x0, y0, x1 - x0, y1 - y0)


class TeamSelectionScreen(QWidget):
    navigate_to_scanning = Signal(object)  # Series

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._series: Series | None = None
        self._final_bgr: np.ndarray | None = None
        self._name: str = ""
        self._price: str = ""
        self._rotation: int = 0
        self._art_bounds: tuple[int, int, int, int] | None = None
        self._label_bounds: tuple[int, int, int, int] | None = None
        self._label_text: dict | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(10)

        title = QLabel("Select team / spot — double-click to confirm, or type a custom spot  [Esc: discard]")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 15px; color: #ccc;")
        layout.addWidget(title)

        cancel_btn = QPushButton("Cancel  [Esc]")
        cancel_btn.clicked.connect(self._on_cancel)
        layout.addWidget(cancel_btn)

        dest_row = QHBoxLayout()
        self._break_label = QLabel("Break number:")
        dest_row.addWidget(self._break_label)
        self._break_combo = QComboBox()
        self._break_combo.setEditable(True)
        self._break_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._break_combo.lineEdit().setValidator(QIntValidator(1, 99, self))
        self._break_combo.lineEdit().setPlaceholderText("pool")
        self._break_combo.editTextChanged.connect(lambda t: self._exclusive(t, self._box_combo))
        dest_row.addWidget(self._break_combo)
        self._box_combo = QComboBox()
        self._box_combo.setEditable(True)
        self._box_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._box_combo.lineEdit().setPlaceholderText("e.g. A12")
        self._box_combo.editTextChanged.connect(lambda t: self._exclusive(t, self._break_combo))
        # Box codes are not used when scanning: the combo stays off screen so old batches still load.
        self._box_combo.hide()
        dest_row.addStretch()
        layout.addLayout(dest_row)

        self._filter = QLineEdit()
        self._filter.setPlaceholderText("Filter teams...")
        self._filter.setClearButtonEnabled(True)
        self._filter.textChanged.connect(self._apply_filter)
        layout.addWidget(self._filter)

        self._list = QListWidget()
        self._list.setFlow(QListWidget.Flow.LeftToRight)
        self._list.setWrapping(True)
        self._list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self._list.setIconSize(QSize(_ROW_H, _ROW_H))
        self._list.setStyleSheet("font-size: 21px; QListWidget::item { padding: 0px; }")
        self._list.itemDoubleClicked.connect(self._on_team_selected)
        layout.addWidget(self._list)

        custom_row = QHBoxLayout()
        custom_row.addWidget(QLabel("Custom spot:"))
        self._custom_edit = QLineEdit()
        self._custom_edit.setMaxLength(MAX_SPOT_LABEL)
        self._custom_edit.setPlaceholderText("Any other spot name (1 to 100 characters)")
        self._custom_edit.returnPressed.connect(self._on_custom_spot)
        custom_row.addWidget(self._custom_edit, stretch=1)
        custom_btn = QPushButton("Use custom spot")
        custom_btn.clicked.connect(self._on_custom_spot)
        custom_row.addWidget(custom_btn)
        layout.addLayout(custom_row)

        self._error_label = QLabel()
        self._error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._error_label.setStyleSheet("color: red; font-size: 13px;")
        self._error_label.hide()
        layout.addWidget(self._error_label)

        QShortcut(QKeySequence(Qt.Key.Key_Escape), self).activated.connect(self._on_cancel)

        self._populate_list()

    def _exclusive(self, text: str, other: QComboBox) -> None:
        # Exactly one of break number / box code: typing in one clears the other.
        if text.strip() and other.currentText():
            other.setCurrentText("")

    def _populate_list(self) -> None:
        self._list.clear()
        for display_name in sorted((*CANONICAL_NFL_TEAMS, MISCELLANEOUS), key=str.lower):
            item = QListWidgetItem(display_name)
            item.setData(Qt.ItemDataRole.UserRole, display_name)
            icon = _icon_for("nfl", display_name)
            if icon:
                item.setIcon(icon)
            self._list.addItem(item)
        self._apply_filter(self._filter.text())

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        for i in range(self._list.count()):
            item = self._list.item(i)
            item.setHidden(bool(needle) and needle not in item.text().lower())
        QTimer.singleShot(0, self._update_grid)

    def load(
        self,
        series: Series,
        final_bgr: np.ndarray,
        name: str,
        price: str = "",
        rotation: int = 0,
        art_bounds: tuple[int, int, int, int] | None = None,
        label_bounds: tuple[int, int, int, int] | None = None,
        label_text: dict | None = None,
    ) -> None:
        self._series = series
        self._final_bgr = final_bgr
        self._name = name
        self._price = price
        self._rotation = rotation
        self._art_bounds = art_bounds
        self._label_bounds = label_bounds
        self._label_text = label_text
        self._error_label.hide()
        self._filter.clear()
        self._custom_edit.clear()  # never sticky
        self._list.clearSelection()
        pool = series.mode == "series"
        per_break = series.mode == "per_break"
        self._break_label.setVisible(not pool)
        self._break_combo.setVisible(not pool)
        if per_break:
            self._break_label.setText(f"Break number (1 to {series.breaks}):")
            self._break_combo.lineEdit().setValidator(QIntValidator(1, max(series.breaks, 1), self))
            self._break_combo.lineEdit().setPlaceholderText(f"1-{series.breaks}")
            suggestions = [str(n) for n in range(1, series.breaks + 1)]
        else:
            self._break_label.setText("Break number (empty = the show's pool):")
            self._break_combo.lineEdit().setValidator(QIntValidator(1, 99, self))
            self._break_combo.lineEdit().setPlaceholderText("pool")
            suggestions = [str(n) for n in sorted(series.break_numbers)]
        self._fill_combo(self._break_combo, suggestions)
        self._fill_combo(self._box_combo, list(series.box_codes))
        # Sticky: start from the last value used; only one of the two is ever set.
        if pool:
            pass
        elif series.last_break_number is not None and not series.destination_error(series.last_break_number):
            self._break_combo.setCurrentText(str(series.last_break_number))
        elif series.last_box_code:
            self._box_combo.setCurrentText(series.last_box_code)

    @staticmethod
    def _fill_combo(combo: QComboBox, items: list[str]) -> None:
        combo.clear()
        combo.addItems(items)
        combo.setCurrentText("")

    def _on_team_selected(self, item: QListWidgetItem) -> None:
        if self._series is None or self._final_bgr is None:
            return
        market = item.data(Qt.ItemDataRole.UserRole)
        if market is None:
            return
        self._commit(str(market))

    def _on_custom_spot(self) -> None:
        label = self._custom_edit.text().strip()
        if not 1 <= len(label) <= MAX_SPOT_LABEL:
            self._show_error(f"Custom spot must be 1 to {MAX_SPOT_LABEL} characters.")
            return
        self._commit(label)

    def _commit(self, team: str) -> None:
        if self._series is None or self._final_bgr is None:
            return
        pool = self._series.mode == "series"
        break_text = "" if pool else self._break_combo.currentText().strip()
        box_code = ""
        break_number = int(break_text) if break_text else None
        if break_number is not None and not 1 <= break_number <= 99:
            self._show_error("Break number must be 1 to 99.")
            return
        msg = self._series.destination_error(break_number)
        if msg:
            self._show_error(msg)
            return
        if box_code and not _BOX_CODE_RE.match(box_code):
            self._show_error("Box code must start with a letter, then letters/digits, max 10 characters (e.g. A12).")
            return
        try:
            parse_price(self._price)
        except ValueError:
            self._show_error("Enter a valid price on the previous screen before choosing a spot.")
            return
        index = self._series.next_photo_seq()
        series_dir = state.ensure_series_dir(self._series.series_id)
        img = self._final_bgr
        h, w = img.shape[:2]
        scale = min(config.CARD_OUTPUT_W / w, config.CARD_OUTPUT_H / h)
        art_bounds, label_bounds = self._art_bounds, self._label_bounds
        if scale < 1.0:
            nw, nh = int(w * scale), int(h * scale)
            img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
            # Bounds must stay in the stored file's pixel space.
            art_bounds = _scale_bounds(art_bounds, nw / w, nh / h, nw, nh)
            label_bounds = _scale_bounds(label_bounds, nw / w, nh / h, nw, nh)
        if config.RAW:
            filename = f"c{index}.png"
            ok = cv2.imwrite(str(series_dir / filename), img)
        else:
            filename = f"c{index}.jpg"
            ok = cv2.imwrite(str(series_dir / filename), img, [cv2.IMWRITE_JPEG_QUALITY, config.JPEG_QUALITY])
        if not ok:
            self._show_error(f"Failed to save {series_dir / filename}")
            return
        self._series.photos.append(
            Photo(
                index=index,
                filename=filename,
                name=self._name,
                team=team,
                price=self._price,
                rotation=self._rotation,
                art_bounds=art_bounds,
                label_bounds=label_bounds,
                label_text=self._label_text,
                break_number=break_number,
                box_code=box_code,
            )
        )
        self._series.last_break_number = break_number
        self._series.last_box_code = box_code
        if break_number is not None and break_number not in self._series.break_numbers:
            self._series.break_numbers.append(break_number)
        if box_code and box_code not in self._series.box_codes:
            self._series.box_codes.append(box_code)
        state.save_series(self._series)
        self.navigate_to_scanning.emit(self._series)

    def _show_error(self, msg: str) -> None:
        self._error_label.setText(msg)
        self._error_label.show()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self._update_grid)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._update_grid)

    def _update_grid(self) -> None:
        vp_w = self._list.viewport().width()
        if vp_w <= 0:
            return
        fm = self._list.fontMetrics()
        max_text_w = max(
            (fm.horizontalAdvance(self._list.item(i).text()) for i in range(self._list.count())),
            default=0,
        )
        needed_w = _ROW_H + 8 + max_text_w  # icon + gap + text
        self._list.setGridSize(QSize(min(vp_w // 3, needed_w), _ROW_H))

    def _on_cancel(self) -> None:
        if self._filter.text():
            self._filter.clear()
            return
        if self._series is not None:
            self.navigate_to_scanning.emit(self._series)
