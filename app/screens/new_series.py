from __future__ import annotations

import traceback

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import backend, config, state
from app.models import Series
from app.spreadsheet import SpreadsheetProvider


class _CallWorker(QThread):
    """Runs one blocking call off the GUI thread and emits its result."""

    loaded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, parent=None) -> None:
        super().__init__(parent)
        self._fn = fn
        self._args = args

    def run(self) -> None:
        try:
            self.loaded.emit(self._fn(*self._args))
        except Exception as e:
            print(f"[NewSeries worker] error:\n{traceback.format_exc()}")
            self.failed.emit(str(e))


class NewSeriesScreen(QWidget):
    navigate_to_scanning = Signal(object)  # Series
    navigate_to_launch = Signal()

    def __init__(self, provider: SpreadsheetProvider | None = None, parent=None) -> None:
        super().__init__(parent)
        self._provider = provider
        self._workers: set[QThread] = set()
        self._channels: list[dict] = []
        self._all_templates: list[dict] = []  # every usable template from the server
        self._templates: list[dict] = []      # those of the chosen channel, in combo order
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("New Series")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 22px; font-weight: bold; margin-bottom: 12px;")
        layout.addWidget(title)

        def centered(w: QWidget) -> None:
            w.setMaximumWidth(520)
            layout.addWidget(w, alignment=Qt.AlignmentFlag.AlignCenter)

        if self._provider is not None:
            self._load_btn = QPushButton("Load series from spreadsheet")
            self._load_btn.clicked.connect(self._load_sheets)
            centered(self._load_btn)
            self._sheet_status = QLabel()
            self._sheet_status.setWordWrap(True)
            self._sheet_status.hide()
            centered(self._sheet_status)
            self._sheet_combo = QComboBox()
            self._sheet_combo.setPlaceholderText("Select sheet first")
            self._sheet_combo.setEnabled(False)
            self._sheet_combo.currentTextChanged.connect(self._on_sheet_changed)
            centered(self._sheet_combo)
            self._col_combo = QComboBox()
            self._col_combo.setPlaceholderText("Select series column")
            self._col_combo.setEnabled(False)
            self._col_combo.currentTextChanged.connect(self._on_column_changed)
            centered(self._col_combo)
            self._series_list = QListWidget()
            self._series_list.setMaximumHeight(160)
            self._series_list.itemClicked.connect(lambda item: self._name_edit.setText(item.text()))
            centered(self._series_list)
        else:
            note = QLabel(
                "Spreadsheet not configured (EXCEL_FILE_URL in .env). Type the series name by hand; "
                "card names and prices will not be filled from a sheet."
            )
            note.setWordWrap(True)
            note.setStyleSheet("color: gray;")
            centered(note)

        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("Series name")
        self._name_edit.returnPressed.connect(self._on_create)
        self._name_edit.textChanged.connect(lambda _t: self._update_create_enabled())
        centered(self._name_edit)

        # The channel comes first: the template list below shows only that channel's templates.
        ch_row = QHBoxLayout()
        ch_row.addWidget(QLabel("Channel:"))
        self._channel_combo = QComboBox()
        self._channel_combo.setPlaceholderText("Loading channels…")
        self._channel_combo.currentIndexChanged.connect(lambda _i: self._refill_templates())
        ch_row.addWidget(self._channel_combo, stretch=1)
        self._reload_btn = QPushButton("Reload")
        self._reload_btn.clicked.connect(self._load_channels)
        ch_row.addWidget(self._reload_btn)
        self._ch_w = QWidget()
        self._ch_w.setLayout(ch_row)
        centered(self._ch_w)

        tpl_row = QHBoxLayout()
        tpl_row.addWidget(QLabel("Template:"))
        self._template_combo = QComboBox()
        self._template_combo.setPlaceholderText("Pick a channel first")
        self._template_combo.currentIndexChanged.connect(self._on_template_changed)
        tpl_row.addWidget(self._template_combo, stretch=1)
        self._tpl_reload_btn = QPushButton("Reload")
        self._tpl_reload_btn.clicked.connect(self._load_templates)
        tpl_row.addWidget(self._tpl_reload_btn)
        tpl_w = QWidget()
        tpl_w.setLayout(tpl_row)
        centered(tpl_w)

        self._error_label = QLabel()
        self._error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._error_label.setWordWrap(True)
        self._error_label.setStyleSheet("color: red;")
        self._error_label.hide()
        centered(self._error_label)

        row = QHBoxLayout()
        self._create_btn = QPushButton("Create")
        self._create_btn.clicked.connect(self._on_create)
        self._create_btn.setEnabled(False)
        row.addWidget(self._create_btn)
        back = QPushButton("Back")
        back.clicked.connect(self.navigate_to_launch)
        row.addWidget(back)
        row_w = QWidget()
        row_w.setLayout(row)
        centered(row_w)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._error_label.hide()
        self._load_templates()
        self._load_channels()

    def _run(self, fn, *args, on_ok, on_err) -> None:
        w = _CallWorker(fn, *args, parent=self)
        self._workers.add(w)
        w.loaded.connect(on_ok)
        w.failed.connect(on_err)
        w.finished.connect(lambda w=w: self._workers.discard(w))
        w.start()

    def _show_error(self, msg: str) -> None:
        self._error_label.setStyleSheet("color: red;")
        self._error_label.setText(msg)
        self._error_label.show()

    # ── Templates ────────────────────────────────────────────────────────────

    @staticmethod
    def _mode_text(t: dict) -> str:
        if t.get("mode") == "per_break":
            n = int(t.get("breaks") or 0)
            return f"Per break, {n} break{'' if n == 1 else 's'}"
        return "Pool"

    def _load_templates(self) -> None:
        self._tpl_reload_btn.setEnabled(False)
        self._run(backend.list_templates, on_ok=self._on_templates, on_err=self._on_templates_failed)

    def _on_templates(self, templates: list) -> None:
        self._tpl_reload_btn.setEnabled(True)
        self._all_templates = [t for t in templates if t.get("mode") in ("per_break", "series")]
        if not self._all_templates:
            self._show_error("The server has no templates.")
        self._refill_templates()

    def _refill_templates(self) -> None:
        """Show only the templates that belong to the chosen channel."""
        ch_id = self._channel_combo.currentData()
        keep = self._template_combo.currentData()  # stay on the same template when it is still listed
        self._templates = [] if ch_id is None else [t for t in self._all_templates if t.get("channel_id") == ch_id]
        self._template_combo.blockSignals(True)
        self._template_combo.clear()
        for t in self._templates:
            self._template_combo.addItem(f"{t.get('name', '')} - {self._mode_text(t)}", int(t["id"]))
        idx = self._template_combo.findData(keep) if keep is not None else -1
        if idx < 0 and config.SCANNER_TEMPLATE_ID.isdigit():
            idx = self._template_combo.findData(int(config.SCANNER_TEMPLATE_ID))
        if idx < 0 and len(self._templates) == 1:
            idx = 0
        self._template_combo.setCurrentIndex(idx)  # -1 = nothing chosen
        if ch_id is None:
            self._template_combo.setPlaceholderText("Pick a channel first")
        elif not self._templates:
            self._template_combo.setPlaceholderText("No templates for this channel")
        else:
            self._template_combo.setPlaceholderText("Pick a template")
        self._template_combo.blockSignals(False)
        self._on_template_changed()

    def _on_templates_failed(self, msg: str) -> None:
        self._tpl_reload_btn.setEnabled(True)
        self._template_combo.setPlaceholderText("Templates not loaded")
        self._show_error(f"Could not load templates: {msg}")

    def _current_template(self) -> dict | None:
        i = self._template_combo.currentIndex()
        return self._templates[i] if 0 <= i < len(self._templates) else None

    def _on_template_changed(self, _i: int = 0) -> None:
        self._update_create_enabled()

    def _update_create_enabled(self) -> None:
        t = self._current_template()
        ok = t is not None and bool(self._name_edit.text().strip()) and self._channel_combo.currentData() is not None
        self._create_btn.setEnabled(ok)

    # ── Channels ─────────────────────────────────────────────────────────────

    def _load_channels(self) -> None:
        self._reload_btn.setEnabled(False)
        self._run(backend.list_channels, on_ok=self._on_channels, on_err=self._on_channels_failed)

    def _on_channels(self, channels: list) -> None:
        self._reload_btn.setEnabled(True)
        self._channels = channels
        self._channel_combo.clear()
        for ch in channels:
            self._channel_combo.addItem(str(ch.get("name") or ch.get("key") or ch["id"]), int(ch["id"]))
        self._channel_combo.blockSignals(True)
        idx = self._channel_combo.findData(int(config.SCANNER_CHANNEL_ID)) if config.SCANNER_CHANNEL_ID.isdigit() else -1
        self._channel_combo.setCurrentIndex(idx)  # -1 = nothing chosen: the operator picks the channel first
        self._channel_combo.setPlaceholderText("Pick a channel")
        self._channel_combo.blockSignals(False)
        if not channels:
            self._show_error("The server has no channels.")
        self._refill_templates()

    def _on_channels_failed(self, msg: str) -> None:
        self._reload_btn.setEnabled(True)
        self._channel_combo.setPlaceholderText("Channels not loaded")
        self._show_error(f"Could not load channels: {msg}")

    # ── Spreadsheet ──────────────────────────────────────────────────────────

    def _sheet_msg(self, text: str, error: bool = False) -> None:
        self._sheet_status.setStyleSheet("color: #c66;" if error else "color: gray;")
        self._sheet_status.setText(text)
        self._sheet_status.setVisible(bool(text))

    def _load_sheets(self) -> None:
        self._load_btn.setEnabled(False)
        self._sheet_msg("Loading… (a sign-in prompt may open)")
        self._run(self._provider.get_worksheets, on_ok=self._on_sheets, on_err=self._on_sheet_error)

    def _on_sheets(self, sheets: list) -> None:
        self._load_btn.setEnabled(True)
        self._sheet_msg("")
        self._sheet_combo.blockSignals(True)
        self._sheet_combo.clear()
        self._sheet_combo.addItems(sheets)
        self._sheet_combo.setCurrentIndex(-1)
        self._sheet_combo.blockSignals(False)
        self._sheet_combo.setEnabled(True)
        self._col_combo.clear()
        self._col_combo.setEnabled(False)
        self._series_list.clear()
        if config.EXCEL_SHEET in sheets:
            self._sheet_combo.setCurrentText(config.EXCEL_SHEET)

    def _on_sheet_error(self, msg: str) -> None:
        self._load_btn.setEnabled(True)
        self._sheet_msg(msg, error=True)

    def _on_sheet_changed(self, sheet: str) -> None:
        self._col_combo.blockSignals(True)
        self._col_combo.clear()
        self._col_combo.blockSignals(False)
        self._series_list.clear()
        if not sheet:
            return
        self._col_combo.setEnabled(False)
        self._sheet_msg("Loading columns…")
        self._run(self._provider.get_columns, sheet,
                  on_ok=lambda cols, sheet=sheet: self._on_columns(sheet, cols),
                  on_err=self._on_sheet_error)

    def _on_columns(self, sheet: str, cols: list) -> None:
        if sheet != self._sheet_combo.currentText():
            return  # stale reply
        self._sheet_msg("")
        self._col_combo.blockSignals(True)
        self._col_combo.addItems(cols)
        self._col_combo.setCurrentIndex(-1)
        self._col_combo.blockSignals(False)
        self._col_combo.setEnabled(True)
        if config.EXCEL_SERIES_COLUMN in cols:
            self._col_combo.setCurrentText(config.EXCEL_SERIES_COLUMN)

    def _on_column_changed(self, column: str) -> None:
        sheet = self._sheet_combo.currentText()
        self._series_list.clear()
        if not sheet or not column:
            return
        self._sheet_msg("Loading series names…")
        self._run(self._provider.get_unique_values, sheet, column,
                  on_ok=lambda names, sheet=sheet, column=column: self._on_names(sheet, column, names),
                  on_err=self._on_sheet_error)

    def _on_names(self, sheet: str, column: str, names: list) -> None:
        if sheet != self._sheet_combo.currentText() or column != self._col_combo.currentText():
            return
        self._sheet_msg("" if names else "No series names in that column.")
        self._series_list.clear()
        self._series_list.addItems([str(n) for n in names])

    # ── Create ───────────────────────────────────────────────────────────────

    def _on_create(self) -> None:
        name = self._name_edit.text()
        if not name.strip():
            self._show_error("Enter or pick a series name.")
            return
        if len(name.strip()) > 300:
            self._show_error("Series name is too long.")
            return
        ch_id = self._channel_combo.currentData()
        if ch_id is None:
            self._show_error("Pick a channel (Reload if the list is empty).")
            return
        ch_id = int(ch_id)
        t = self._current_template()
        if t is None:
            self._show_error("Pick a template of that channel (Reload if the list is empty).")
            return
        self._error_label.hide()
        self._create_btn.setEnabled(False)
        self._create_btn.setText("Creating…")
        self._run(backend.create_planned_show, int(t["id"]), name.strip(), ch_id,
                  on_ok=lambda show, name=name, t=t, ch_id=ch_id: self._on_created(show, name, t, ch_id),
                  on_err=self._on_create_failed)

    def _on_create_failed(self, msg: str) -> None:
        self._create_btn.setText("Create")
        self._update_create_enabled()
        self._show_error(msg)

    def _on_created(self, show: dict, name: str, t: dict, channel_id: int | None) -> None:
        self._create_btn.setText("Create")
        self._update_create_enabled()
        try:
            show_id = int(show["id"])
        except (KeyError, TypeError, ValueError):
            self._show_error("Unexpected response from the server (no show id).")
            return
        self._remember("SCANNER_TEMPLATE_ID", str(int(t["id"])))
        if channel_id is not None:
            self._remember("SCANNER_CHANNEL_ID", str(channel_id))
        if self._provider is not None:
            sheet, col = self._sheet_combo.currentText(), self._col_combo.currentText()
            if sheet and col:  # review matches rows with these
                self._remember("EXCEL_SHEET", sheet)
                self._remember("EXCEL_SERIES_COLUMN", col)
        series: Series = state.create_series(
            name,
            planned_show_id=show_id,
            show_title=str(show.get("title") or name.strip()),
            show_channel=self._channel_combo.currentText() or str(t.get("channel") or ""),
            template_id=int(t["id"]),
            template_name=str(t.get("name") or ""),
            mode=str(t["mode"]),
            breaks=int(t.get("breaks") or 0) if t["mode"] == "per_break" else 0,
        )
        self._name_edit.clear()
        self.navigate_to_scanning.emit(series)

    @staticmethod
    def _remember(key: str, value: str) -> None:
        setattr(config, key, value)  # config values are read once at import
        try:
            config.save(key, value)
        except Exception:
            print(f"[NewSeries] could not save {key}")
