"""Always-on-top meeting controls. The backend owns recording and analysis."""
import argparse
import sys
import time
import webbrowser
from pathlib import Path

from PySide6.QtCore import QLockFile, QSize, QSettings, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGraphicsDropShadowEffect,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy, QStackedWidget,
    QVBoxLayout, QWidget)

import floating_api as api

ROOT = Path(__file__).resolve().parents[1]
MAX_SECONDS = 45 * 60
WARNING_SECONDS = 5 * 60
HEADER_HEIGHT = 64

# Same palette as the web interface, so both surfaces read as one product.
ACCENT = "#2563EB"
TEXT = "#111827"
MUTED = "#475569"
NOTICE_STYLES = {
    "error": "color:#991B1B; background:#FEF2F2; border:1px solid #FECACA;",
    "success": "color:#166534; background:#F0FDF4; border:1px solid #BBF7D0;",
    "info": "color:#1E40AF; background:#EFF6FF; border:1px solid #BFDBFE;",
}
NOTICE_ICONS = {"error": "⚠ ", "success": "✓ ", "info": ""}
REC_STYLES = {
    "capturando": ("QFrame#rec { background:#FEE2E2; border-radius:14px; }", "#991B1B", "●", "Grabando "),
    "pausada": ("QFrame#rec { background:#E2E8F0; border-radius:14px; }", "#334155", "❚❚", "En pausa "),
}


def clock(seconds):
    value = max(0, int(seconds or 0))
    return f"{value // 60:02d}:{value % 60:02d}"


class ApiWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, operation):
        super().__init__()
        self.operation = operation

    def run(self):
        try:
            self.succeeded.emit(self.operation())
        except Exception as exc:
            self.failed.emit(str(exc))


class MicBadge(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(34, 34)
        self.setAccessibleName("meet-notes")

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(ACCENT))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(0, 0, 34, 34, 10, 10)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(QColor("white"), 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawRoundedRect(14, 7, 6, 13, 3, 3)
        painter.drawArc(10, 11, 14, 14, 180 * 16, 180 * 16)
        painter.drawLine(17, 25, 17, 29)
        painter.drawLine(13, 29, 21, 29)


class CompactStack(QStackedWidget):
    def sizeHint(self):
        return self.currentWidget().sizeHint() if self.currentWidget() else super().sizeHint()

    def minimumSizeHint(self):
        return QSize(0, 0)

    def setCurrentIndex(self, index):
        super().setCurrentIndex(index)
        self.updateGeometry()


def link_button(text, danger=False):
    button = QPushButton(text)
    button.setObjectName("dangerLink" if danger else "link")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    font = button.font()
    font.setUnderline(True)
    button.setFont(font)
    return button


def hint_label(text, name="hint"):
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    return label


class FloatingWindow(QWidget):
    def __init__(self, preview=False):
        super().__init__()
        self.preview = preview
        self.session_id = None
        self.current = None
        self.pending = False
        self.polling = False
        self.close_when_done = False
        self.last_action = None
        self.workers = set()
        self.drag_offset = None
        self._desired_height = None
        self._resize_queued = False
        self._request_generation = 0
        self._shown_duration = 0.0
        self._clock_base = 0.0
        self._clock_started = None
        self._poll_failed = False
        self.settings = QSettings("meet-notes", "floating-window")
        self.setWindowTitle("meet-notes · Grabación en vivo")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowMinimizeButtonHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAccessibleName("Ventana flotante de meet-notes")
        self.notice_timer = QTimer(self)
        self.notice_timer.setSingleShot(True)
        self.notice_timer.timeout.connect(self._clear_notice)
        self._build()
        self._show_setup()
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - self.width() - 24, screen.top() + 32)
        self.timer = QTimer(self)
        self.timer.setInterval(1500)
        self.timer.timeout.connect(self._poll)
        self.timer.start()
        self.clock_timer = QTimer(self)
        self.clock_timer.setInterval(250)
        self.clock_timer.timeout.connect(self._tick_clock)
        self.clock_timer.start()
        if preview:
            self._apply({"id": "vista-previa", "status": "capturando", "duration": 1421,
                "title": "Revisión semanal", "user_name": "Juan",
                "segmentos": [{"texto": "Estamos revisando el diseño de la pantalla de registro."}],
                "marcas": [], "meeting_id": None, "error": ""})
        else:
            self._load_devices(check_sessions=True)

    # ------------------------------------------------------------------ layout
    def _build(self):
        self.setStyleSheet(f"""
            QWidget {{ font-family: 'Segoe UI'; color: {TEXT}; font-size: 12px; }}
            QFrame#shell {{ background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 16px; }}
            QFrame#header {{ background: #FFFFFF; border-top-left-radius: 15px; border-top-right-radius: 15px; }}
            QFrame#body {{ background: #F8FAFC; border-bottom-left-radius: 15px; border-bottom-right-radius: 15px; }}
            QLabel#brand {{ color: #1D4ED8; font-size: 14px; font-weight: 700; }}
            QLabel#sub {{ color: {MUTED}; font-size: 11px; }}
            QLabel#hint {{ color: {MUTED}; font-size: 12px; }}
            QLabel#small {{ color: {MUTED}; font-size: 11px; }}
            QLabel#heading {{ color: {TEXT}; font-size: 13px; font-weight: 600; }}
            QLabel#preview {{ color: {TEXT}; font-size: 12px; }}
            QLabel#notice {{ font-size: 12px; border-radius: 8px; padding: 6px 8px; }}
            QLabel#field {{ color: #334155; font-size: 12px; font-weight: 600; }}
            QPushButton {{ min-height: 36px; border-radius: 9px; padding: 2px 8px; color: {TEXT};
                font-size: 12px; font-weight: 600; background: white; border: 1px solid #64748B; }}
            QPushButton:hover {{ background: #F1F5F9; }}
            QPushButton:focus {{ border: 2px solid {ACCENT}; }}
            QPushButton#primary {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: white; }}
            QPushButton#primary:hover {{ background: #1D4ED8; }}
            QPushButton#primary:focus {{ border: 2px solid {TEXT}; }}
            QPushButton:disabled, QPushButton#primary:disabled {{ color: {MUTED}; background: #E2E8F0; border: 1px solid #CBD5E1; }}
            QPushButton#link, QPushButton#dangerLink {{ min-height: 28px; border: none; background: transparent;
                padding: 0 2px; font-weight: 500; }}
            QPushButton#link {{ color: #1D4ED8; }}
            QPushButton#dangerLink {{ color: #B91C1C; }}
            QPushButton#link:hover, QPushButton#dangerLink:hover {{ background: #F1F5F9; }}
            QPushButton#link:disabled, QPushButton#dangerLink:disabled {{ color: #94A3B8; background: transparent; border: none; }}
            QPushButton#window {{ min-height: 28px; min-width: 28px; max-width: 28px; border: none;
                background: transparent; font-size: 16px; color: {MUTED}; padding: 0; }}
            QPushButton#window:hover {{ background: #E2E8F0; }}
            QPushButton#window:focus {{ border: 2px solid {ACCENT}; }}
            QLineEdit, QComboBox {{ background: white; border: 1px solid #64748B;
                border-radius: 8px; padding: 5px 8px; min-height: 24px; font-size: 12px; }}
            QLineEdit:focus, QComboBox:focus {{ border: 2px solid {ACCENT}; }}
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 10)
        outer.setSpacing(0)
        self.shell = QFrame()
        self.shell.setObjectName("shell")
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(14)
        shadow.setOffset(0, 3)
        shadow.setColor(QColor(15, 23, 42, 60))
        self.shell.setGraphicsEffect(shadow)
        outer.addWidget(self.shell)
        shell_layout = QVBoxLayout(self.shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("header")
        header.setFixedHeight(HEADER_HEIGHT)
        header.setToolTip("Arrastra desde aquí para mover la ventana.")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 8, 8, 8)
        header_layout.setSpacing(8)
        header_layout.addWidget(MicBadge())
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.brand = QLabel("meet-notes")
        self.brand.setObjectName("brand")
        self.subtitle = QLabel("Grabación local de reuniones")
        self.subtitle.setObjectName("sub")
        titles.addWidget(self.brand)
        titles.addWidget(self.subtitle)
        header_layout.addLayout(titles, 1)
        self.rec = QFrame()
        self.rec.setObjectName("rec")
        rec_layout = QHBoxLayout(self.rec)
        rec_layout.setContentsMargins(9, 4, 9, 4)
        rec_layout.setSpacing(5)
        self.rec_dot = QLabel("●")
        self.rec_text = QLabel("Grabando 00:00")
        self.rec_text.setAccessibleName("Estado y duración de la grabación")
        rec_layout.addWidget(self.rec_dot)
        rec_layout.addWidget(self.rec_text)
        pill_font = QFont("Segoe UI")
        pill_font.setPixelSize(12)
        pill_font.setBold(True)
        # Reserve the widest label so the timer never gets clipped.
        self.rec_text.setMinimumWidth(QFontMetrics(pill_font).horizontalAdvance("Grabando 00:00") + 6)
        self.rec.setFixedHeight(28)
        self.rec.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        header_layout.addWidget(self.rec, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.minimize_button = QPushButton("–")
        self.minimize_button.setObjectName("window")
        self.minimize_button.setToolTip("Minimizar (la grabación continúa)")
        self.minimize_button.setAccessibleName("Minimizar ventana flotante")
        self.minimize_button.clicked.connect(self.showMinimized)
        header_layout.addWidget(self.minimize_button, alignment=Qt.AlignmentFlag.AlignTop)
        self.close_button = QPushButton("×")
        self.close_button.setObjectName("window")
        self.close_button.setToolTip("Cerrar ventana")
        self.close_button.setAccessibleName("Cerrar ventana flotante")
        self.close_button.clicked.connect(self.close)
        header_layout.addWidget(self.close_button, alignment=Qt.AlignmentFlag.AlignTop)
        shell_layout.addWidget(header)

        body = QFrame()
        self.body = body
        body.setObjectName("body")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(12, 9, 12, 11)
        body_layout.setSpacing(6)
        self.body_layout = body_layout
        self.notice = QLabel("")
        self.notice.setObjectName("notice")
        self.notice.setWordWrap(True)
        self.notice.setAccessibleName("Aviso")
        self.notice.hide()
        body_layout.addWidget(self.notice)
        self.pages = CompactStack()
        # The stack must not keep the setup page's old height after a state change.
        self.pages.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.pages.setMinimumHeight(0)
        body_layout.addWidget(self.pages)
        self._build_setup()
        self._build_recording()
        self._build_finished()
        shell_layout.addWidget(body)
        self.setFixedWidth(380)

    def _build_setup(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        prompt = QLabel("Prepara tu reunión")
        prompt.setObjectName("heading")
        layout.addWidget(prompt)
        label = QLabel(f'Tu nombre <span style="font-weight:400; color:{MUTED}">· obligatorio</span>')
        label.setObjectName("field")
        layout.addWidget(label)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Ej. Juan")
        self.name_input.setAccessibleName("Tu nombre")
        self.name_input.setText(self.settings.value("userName", ""))
        self.name_input.setMaxLength(80)
        self.name_input.returnPressed.connect(self._start)
        label.setBuddy(self.name_input)
        layout.addWidget(self.name_input)
        layout.addWidget(hint_label("Escríbelo como te mencionan; así encontramos tus tareas.", "small"))
        label = QLabel(f'Título <span style="font-weight:400; color:{MUTED}">· opcional</span>')
        label.setObjectName("field")
        layout.addWidget(label)
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Ej. Revisión semanal")
        self.title_input.setAccessibleName("Título de la reunión, opcional")
        self.title_input.setMaxLength(120)
        self.title_input.returnPressed.connect(self._start)
        label.setBuddy(self.title_input)
        layout.addWidget(self.title_input)
        row = QHBoxLayout()
        row.setSpacing(10)
        devices = (("Audio de la reunión", "system_combo",
                    "Salida de sonido por la que escuchas la reunión (bocinas o audífonos)."),
                   ("Tu micrófono", "microphone_combo", "Micrófono con el que hablas en la reunión."))
        for title, attr, tip in devices:
            column = QVBoxLayout()
            label = QLabel(title)
            label.setObjectName("field")
            label.setToolTip(tip)
            combo = QComboBox()
            combo.setAccessibleName(title)
            combo.setToolTip(tip)
            combo.addItem("Buscando dispositivos…", None)
            label.setBuddy(combo)
            setattr(self, attr, combo)
            column.addWidget(label)
            column.addWidget(combo)
            row.addLayout(column, 1)
        layout.addLayout(row)
        self.refresh_button = link_button("↻ Actualizar dispositivos")
        self.refresh_button.setToolTip("Vuelve a buscar los dispositivos, por ejemplo si conectaste audífonos.")
        self.refresh_button.clicked.connect(lambda: self._load_devices())
        layout.addWidget(self.refresh_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.start_button = QPushButton("Iniciar grabación")
        self.start_button.setObjectName("primary")
        self.start_button.setAccessibleName("Iniciar grabación en vivo")
        self.start_button.setToolTip("Empieza a grabar el audio de la reunión y tu micrófono (Enter).")
        self.start_button.clicked.connect(self._start)
        layout.addWidget(self.start_button)
        self.pages.addWidget(page)

    def _build_recording(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.state_line = QLabel("● Grabando el audio de la reunión y tu micrófono")
        self.state_line.setObjectName("hint")
        layout.addWidget(self.state_line)
        self.preview_line = QLabel("")
        self.preview_line.setObjectName("preview")
        self.preview_line.setWordWrap(True)
        self.preview_line.setMinimumHeight(24)
        self.preview_line.setAccessibleName("Último fragmento transcrito")
        layout.addWidget(self.preview_line)
        buttons = QHBoxLayout()
        buttons.setSpacing(5)
        self.pause_button = QPushButton("&Pausar")
        self.pause_button.setToolTip("Detiene la grabación sin terminarla. Podrás reanudarla (Alt+P).")
        self.pause_button.clicked.connect(self._pause_or_resume)
        self.mark_button = QPushButton("&Marcar momento")
        self.mark_button.setToolTip("Guarda este instante para encontrarlo después en la transcripción (Alt+M).")
        self.mark_button.clicked.connect(lambda: self._action("marcar"))
        self.finish_button = QPushButton("&Terminar y resumir")
        self.finish_button.setObjectName("primary")
        self.finish_button.setToolTip("Termina la grabación y prepara el resumen y tus pendientes (Alt+T).")
        self.finish_button.clicked.connect(self._confirm_finish)
        for button in (self.pause_button, self.mark_button, self.finish_button):
            buttons.addWidget(button, 1)
        layout.addLayout(buttons)
        footer = QHBoxLayout()
        footer.setSpacing(6)
        self.marks_label = QLabel("Sin momentos marcados")
        self.marks_label.setObjectName("small")
        footer.addWidget(self.marks_label, 1)
        self.discard_button = link_button("Descartar grabación", danger=True)
        self.discard_button.setToolTip("Borra lo grabado sin generar resumen.")
        self.discard_button.clicked.connect(self._confirm_discard)
        footer.addWidget(self.discard_button)
        layout.addLayout(footer)
        self.pages.addWidget(page)

    def _build_finished(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.finish_heading = QLabel("Procesando la reunión…")
        self.finish_heading.setObjectName("heading")
        self.finish_heading.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.finish_heading)
        self.finish_detail = hint_label("La grabación se conserva mientras termina el procesamiento.")
        self.finish_detail.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.finish_detail)
        self.close_hint = hint_label("Puedes cerrar esta ventana: el procesamiento continúa y los "
                                     "resultados se abrirán en meet-notes.", "small")
        layout.addWidget(self.close_hint)
        row = QHBoxLayout()
        self.results_button = QPushButton("Abrir resultados")
        self.results_button.setObjectName("primary")
        self.results_button.clicked.connect(self._results_or_retry)
        self.new_button = QPushButton("Nueva reunión")
        self.new_button.setToolTip("Prepara otra grabación.")
        self.new_button.clicked.connect(self._show_setup)
        row.addWidget(self.results_button)
        row.addWidget(self.new_button)
        layout.addLayout(row)
        self.pages.addWidget(page)

    # ------------------------------------------------------------- utilities
    def _run(self, operation, success, failure=None):
        worker = ApiWorker(operation)
        self.workers.add(worker)
        worker.succeeded.connect(success)
        worker.failed.connect(failure or self._error)
        worker.finished.connect(lambda: self.workers.discard(worker))
        worker.start()

    def _notify(self, message, tone="error"):
        self.notice_timer.stop()
        self.notice.setStyleSheet(NOTICE_STYLES[tone])
        self.notice.setText(NOTICE_ICONS[tone] + message)
        self.notice.show()
        self._fit_page()
        if tone == "success":
            self.notice_timer.start(4000)

    def _error(self, message):
        self.pending = False
        self.polling = False
        self._buttons_enabled(True)
        self.start_button.setText("Iniciar grabación")
        if self.current:
            if self.current["status"] in ("capturando", "pausada"):
                self._update_state_line()
                self.mark_button.setEnabled(self.current["status"] == "capturando")
            elif self.current["status"] in ("interrumpida", "error"):
                self.results_button.setText("Reintentar procesamiento")
                self.results_button.setEnabled(True)
                self.new_button.setText("Nueva reunión")
                self.new_button.setEnabled(True)
        self._notify(message, "error")
        self.close_when_done = False
        self.last_action = None

    def _clear_notice(self):
        self.notice_timer.stop()
        self.notice.hide()
        self.notice.setText("")
        self.notice.setStyleSheet("")
        self._fit_page()

    def _fit_page(self):
        page = self.pages.currentWidget()
        page.layout().invalidate()
        page.layout().activate()
        page_height = page.sizeHint().height()
        extra = 0
        if self.notice.isVisible():
            extra = self.notice.heightForWidth(self.width() - 42) + self.body_layout.spacing()
            extra = max(extra, self.notice.sizeHint().height() + self.body_layout.spacing())
        # Fix each nested layer. Otherwise the stack can retain the height of
        # the setup screen even when the top-level window requests a shrink.
        self.pages.setFixedHeight(page_height)
        self.body.setFixedHeight(22 + page_height + extra)
        self.shell.setFixedHeight(HEADER_HEIGHT + self.body.height())
        height = 18 + self.shell.height()
        self._desired_height = height
        self.setFixedHeight(height)
        self.setGeometry(self.x(), self.y(), self.width(), height)
        # On Windows the native frameless window can apply the old stack size
        # once more after this call. Enforce the new geometry in the next turn.
        QTimer.singleShot(0, self._enforce_height)
        QTimer.singleShot(80, self._enforce_height)

    def _enforce_height(self):
        self._resize_queued = False
        if self._desired_height is None:
            return
        if self.height() != self._desired_height:
            self.setFixedHeight(self._desired_height)
            self.setGeometry(self.x(), self.y(), self.width(), self._desired_height)

    def _set_subtitle(self, text, tooltip=None):
        self.subtitle.setToolTip(tooltip or text)
        width = 105 if not self.rec.isHidden() else 230
        self.subtitle.setText(self.subtitle.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, width))

    def _ask(self, title, text, detail, accept, reject, destructive=None):
        """Spanish confirmation dialog. Returns 'accept', 'destructive' or None."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning if destructive or "Descartar" in accept else QMessageBox.Icon.Question)
        box.setWindowTitle(title)
        box.setText(text)
        box.setInformativeText(detail)
        accept_button = box.addButton(accept, QMessageBox.ButtonRole.AcceptRole)
        destructive_button = box.addButton(destructive, QMessageBox.ButtonRole.DestructiveRole) if destructive else None
        reject_button = box.addButton(reject, QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(reject_button)
        box.setEscapeButton(reject_button)
        box.exec()
        clicked = box.clickedButton()
        if clicked is accept_button:
            return "accept"
        if destructive_button is not None and clicked is destructive_button:
            return "destructive"
        return None

    # --------------------------------------------------------------- devices
    def _load_devices(self, check_sessions=False):
        for combo in (self.system_combo, self.microphone_combo):
            combo.clear()
            combo.addItem("Buscando dispositivos…", None)
        self.refresh_button.setEnabled(False)
        self.refresh_button.setText("Buscando dispositivos…")
        self._run(api.devices, lambda response: self._devices_ready(response, check_sessions),
                  self._devices_failed)

    def _devices_ready(self, response, check_sessions=False):
        saved = {"sistema": self.settings.value("systemDevice", ""),
                 "microfono": self.settings.value("microphoneDevice", "")}
        for combo, kind, default in ((self.system_combo, "sistema", response["sistema_predeterminado"]),
                                     (self.microphone_combo, "microfono", response["microfono_predeterminado"])):
            combo.clear()
            for item in response["dispositivos"]:
                if item["tipo"] == kind:
                    combo.addItem(item["nombre"], item["id"])
            if not combo.count():
                combo.addItem("No se encontró ninguno", None)
            # The last device used is easier to recognize than the system default.
            index = combo.findText(saved[kind]) if saved[kind] else -1
            if index < 0:
                index = combo.findData(default)
            if index >= 0:
                combo.setCurrentIndex(index)
        self.refresh_button.setEnabled(True)
        self.refresh_button.setText("↻ Actualizar dispositivos")
        if check_sessions:
            self._run(api.sessions, self._existing_session, self._error)
        elif self.notice.isVisible() and not self.current:
            self._clear_notice()

    def _devices_failed(self, message):
        for combo in (self.system_combo, self.microphone_combo):
            combo.clear()
            combo.addItem("No disponible", None)
        self.refresh_button.setEnabled(True)
        self.refresh_button.setText("↻ Reintentar")
        self._error(message + " Después pulsa Reintentar.")

    def _existing_session(self, sessions):
        current = next((item for item in sessions if item["status"] in
            ("capturando", "pausada", "finalizando", "analizando")), None)
        if current:
            self._apply(current)

    def _buttons_enabled(self, enabled):
        for button in (self.start_button, self.pause_button, self.mark_button, self.finish_button,
                       self.discard_button):
            button.setEnabled(enabled)

    # --------------------------------------------------------------- actions
    def _start(self):
        if self.pending:
            return
        name = self.name_input.text().strip()
        if not name:
            self.name_input.setFocus()
            self._error("Escribe el nombre con el que te mencionan en la reunión.")
            return
        if self.system_combo.currentData() is None or self.microphone_combo.currentData() is None:
            self._error("Elige el audio de la reunión y tu micrófono. Si no aparecen, pulsa Actualizar dispositivos.")
            return
        self.settings.setValue("userName", name)
        self.settings.setValue("systemDevice", self.system_combo.currentText())
        self.settings.setValue("microphoneDevice", self.microphone_combo.currentText())
        self.pending = True
        self._request_generation += 1
        self.last_action = None
        self._buttons_enabled(False)
        self._clear_notice()
        self.start_button.setText("Iniciando…")
        self._run(lambda: api.start(name, self.title_input.text().strip() or "Reunión en vivo",
            self.system_combo.currentData(), self.microphone_combo.currentData()), self._action_done)

    def _pause_or_resume(self):
        self._action("reanudar" if self.current and self.current["status"] == "pausada" else "pausar")

    def _confirm_finish(self):
        if not self.session_id or self.pending:
            return
        answer = self._ask("Terminar grabación", "¿Terminar la grabación?",
                           "Ya no podrás reanudarla. Se transcribirá el audio y se prepararán "
                           "el resumen y tus pendientes.", "Terminar y resumir", "Seguir grabando")
        if answer == "accept":
            self._action("finalizar")

    def _confirm_discard(self):
        if not self.session_id or self.pending:
            return
        answer = self._ask("Descartar grabación", "¿Descartar esta grabación?",
                           "Se borrará el audio grabado y no se generarán resumen ni pendientes. "
                           "Esta acción no se puede deshacer.", "Descartar grabación", "Seguir grabando")
        if answer == "accept":
            self._discard()

    def _discard(self):
        self.pending = True
        self._request_generation += 1
        self.last_action = None
        self._buttons_enabled(False)
        self._clear_notice()
        self.state_line.setText("Descartando grabación…")
        session_id = self.session_id
        self._run(lambda: api.cancel(session_id), self._discarded)

    def _discarded(self, _result):
        self.pending = False
        close = self.close_when_done
        self.close_when_done = False
        self._show_setup()
        if close:
            self.close()
            return
        self._notify("Grabación descartada. No se guardó nada.", "success")

    def _action(self, verb):
        if not self.session_id or self.pending:
            return
        self.pending = True
        self._request_generation += 1
        self.last_action = verb
        self._buttons_enabled(False)
        self._clear_notice()
        self.state_line.setText({"pausar": "Pausando grabación…", "reanudar": "Reanudando grabación…",
                                 "marcar": "Guardando momento…", "finalizar": "Terminando grabación…"}[verb])
        if verb == "finalizar":
            self.results_button.setText("Reintentando…")
            self.results_button.setEnabled(False)
        session_id = self.session_id
        self._run(lambda: api.action(session_id, verb), self._action_done)

    def _action_done(self, state):
        action = self.last_action
        self.last_action = None
        self.pending = False
        self._clear_notice()
        self._apply(state)
        if action == "marcar":
            self._notify(f"Momento guardado en el minuto {clock(self._shown_duration)}.", "success")
        if self.close_when_done and state["status"] in ("finalizando", "analizando", "lista"):
            self.close_when_done = False
            self.close()

    def _poll(self):
        if not self.session_id or self.polling or self.pending or self.preview:
            return
        self.polling = True
        generation = self._request_generation
        session_id = self.session_id
        def done(state):
            self.polling = False
            if generation == self._request_generation and not self.pending and session_id == self.session_id:
                if self._poll_failed:
                    # The connection is back: an old "no connection" warning would mislead.
                    self._poll_failed = False
                    self._clear_notice()
                self._apply(state)
        def failed(message):
            self.polling = False
            if generation == self._request_generation and not self.pending:
                self._poll_failed = True
                self._notify(message + " Seguiremos intentando.", "error")
        self._run(lambda: api.session(session_id), done, failed)

    # ----------------------------------------------------------------- state
    def _update_state_line(self):
        if not self.current or self.current["status"] not in ("capturando", "pausada"):
            return
        remaining = MAX_SECONDS - self._shown_duration
        if remaining <= WARNING_SECONDS:
            minutes = max(0, int(remaining // 60) + (1 if remaining % 60 else 0))
            text = f"⚠ Queda{'' if minutes == 1 else 'n'} {minutes} min · el límite es de 45 minutos"
        elif self.current["status"] == "pausada":
            text = "❚❚ En pausa · lo grabado se conserva"
        else:
            text = "● Grabando el audio de la reunión y tu micrófono"
        if self.state_line.text() != text:
            self.state_line.setText(text)

    def _tick_clock(self):
        if self.current and self.current["status"] == "capturando" and self._clock_started is not None:
            self._shown_duration = max(self._shown_duration, self._clock_base + time.monotonic() - self._clock_started)
            self.rec_text.setText("Grabando " + clock(self._shown_duration))
            if not self.pending:
                self._update_state_line()

    def _apply(self, state):
        new_session = state["id"] != self.session_id
        self.session_id = state["id"]
        self.current = state
        status = state["status"]
        if new_session:
            self._shown_duration = 0.0
        self._shown_duration = max(float(state["duration"]), self._shown_duration)
        self._clock_base = self._shown_duration
        self._clock_started = time.monotonic() if status == "capturando" else None
        if status in REC_STYLES:
            style, color, dot, label = REC_STYLES[status]
            self.rec.setStyleSheet(style)
            self.rec_dot.setText(dot)
            self.rec_dot.setStyleSheet(f"color:{color}; font-size:10px;")
            self.rec_text.setStyleSheet(f"color:{color}; font-size:12px; font-weight:700;")
            self.rec_text.setText(label + clock(self._shown_duration))
        self.rec.setVisible(status in REC_STYLES)
        title = state.get("title") or "Reunión en vivo"
        owner = state.get("user_name")
        self._set_subtitle(title, f"{title} · pendientes para {owner}" if owner else title)
        if status in ("capturando", "pausada"):
            if self.pages.currentIndex() != 1:
                self.pages.setCurrentIndex(1)
                # Enter or Space now marks a moment, the most frequent action while recording.
                self.mark_button.setFocus()
            self.pause_button.setText("Re&anudar" if status == "pausada" else "&Pausar")
            self.pause_button.setToolTip("Continúa grabando (Alt+A)." if status == "pausada" else
                                         "Detiene la grabación sin terminarla. Podrás reanudarla (Alt+P).")
            self._buttons_enabled(True)
            self.start_button.setText("Iniciar grabación")
            self.mark_button.setEnabled(status == "capturando")
            self._update_state_line()
            marks = len(state.get("marcas") or [])
            marks_text = ("Sin momentos marcados" if not marks else
                          f"{marks} momento{'' if marks == 1 else 's'} marcado{'' if marks == 1 else 's'}")
            self.marks_label.setText(f"Para {owner} · {marks_text}" if owner else marks_text)
            segments = state.get("segmentos") or []
            self.preview_line.setText("Último fragmento: " + segments[-1]["texto"] if segments else
                "La transcripción aparecerá aquí en unos segundos.")
        else:
            self.pages.setCurrentIndex(2)
            labels = {"finalizando": "Transcribiendo la reunión…", "analizando": "Preparando resumen y tareas…",
                      "lista": "Resumen listo", "interrumpida": "Grabación interrumpida",
                      "error": "No se pudo terminar el procesamiento"}
            self.finish_heading.setText("Transcripción guardada" if status == "lista" and state.get("error")
                else labels.get(status, "Procesando la reunión…"))
            self.finish_detail.setText(state.get("error") or
                ("Abre los resultados para revisar la transcripción y las tareas." if status == "lista"
                 else "Paso 1 de 2: convertir el audio en texto." if status == "finalizando"
                 else "Paso 2 de 2: buscar acuerdos y tus pendientes." if status == "analizando"
                 else "La grabación se conserva mientras termina el procesamiento."))
            self.finish_detail.setVisible(status != "lista" or bool(state.get("error")))
            self.close_hint.setVisible(status in ("finalizando", "analizando"))
            self.results_button.setText("Reintentar procesamiento" if status in ("interrumpida", "error") else "Abrir resultados")
            self.results_button.setToolTip("Vuelve a procesar el audio guardado." if status in ("interrumpida", "error")
                                           else "Abre el resumen en el navegador.")
            self.results_button.setVisible(status in ("lista", "interrumpida", "error"))
            self.results_button.setEnabled(status in ("lista", "interrumpida", "error") and
                (status != "lista" or bool(state.get("meeting_id"))))
            self.new_button.setText("Nueva reunión")
            self.new_button.setVisible(status == "lista" or (status in ("interrumpida", "error") and not state.get("meeting_id")))
            self.new_button.setEnabled(True)
        self._fit_page()

    def _show_setup(self):
        self._request_generation += 1
        self.session_id = None
        self.current = None
        self._shown_duration = 0.0
        self._clock_started = None
        self._poll_failed = False
        self.pages.setCurrentIndex(0)
        self.rec.hide()
        self._set_subtitle("Grabación local de reuniones")
        self._clear_notice()
        self._buttons_enabled(True)
        self.start_button.setText("Iniciar grabación")
        self._fit_page()
        self.name_input.setFocus()

    def _results_or_retry(self):
        if self.current and self.current["status"] in ("interrumpida", "error"):
            self._action("finalizar")
        else:
            self._open_results()

    def _open_results(self):
        meeting_id = self.current.get("meeting_id") if self.current else None
        if meeting_id:
            webbrowser.open(f"http://127.0.0.1:5173/#/resultados/{meeting_id}")

    # ---------------------------------------------------------------- window
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < HEADER_HEIGHT:
            self.drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if (self._desired_height is not None and event.size().height() != self._desired_height
                and self.isVisible() and not self._resize_queued):
            self._resize_queued = True
            QTimer.singleShot(0, self._enforce_height)

    def mouseMoveEvent(self, event):
        if self.drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.drag_offset = None
        super().mouseReleaseEvent(event)

    def closeEvent(self, event):
        if self.preview:
            super().closeEvent(event)
            return
        if self.pending:
            event.ignore()
            self._notify("Espera un momento: se está completando la acción anterior.", "info")
            return
        if self.current and self.current["status"] in ("capturando", "pausada"):
            answer = self._ask("Grabación en curso", "La reunión se sigue grabando.",
                               "¿Qué quieres hacer antes de cerrar? Descartar borra el audio grabado.",
                               "Terminar y resumir", "Seguir grabando", destructive="Descartar grabación")
            event.ignore()
            if answer is None:
                return
            self.close_when_done = True
            if answer == "accept":
                self._action("finalizar")
            else:
                self._discard()
            return
        super().closeEvent(event)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", metavar="PNG", help="Guardar una vista de prueba sin conectarse a la API")
    parser.add_argument("--preview-setup", action="store_true", help="Mostrar la configuración en la vista de prueba")
    parser.add_argument("--preview-finished", action="store_true", help="Mostrar el resultado en la vista de prueba")
    parser.add_argument("--preview-transition", action="store_true", help="Probar el cambio de configuración a pausa")
    parser.add_argument("--preview-transition-finished", action="store_true", help="Probar el cambio de pausa a resultado")
    args = parser.parse_args()
    app = QApplication(sys.argv)
    app.setApplicationName("meet-notes")
    app.setFont(QFont("Segoe UI", 10))
    lock = None
    if not args.preview:
        location = ROOT / "backend/data"
        location.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(location / "ventana-flotante.lock"))
        if not lock.tryLock(100):
            return 0
    window = FloatingWindow(preview=bool(args.preview))
    if args.preview_setup or args.preview_transition or args.preview_transition_finished:
        window._show_setup()
    elif args.preview_finished:
        window._apply({"id": "vista-previa", "status": "lista", "duration": 1421,
            "segmentos": [], "marcas": [], "meeting_id": "vista-previa", "error": ""})
    window.show()
    if args.preview:
        if args.preview_transition or args.preview_transition_finished:
            QTimer.singleShot(150, lambda: window._apply({"id": "vista-previa", "status": "pausada",
                "duration": 3, "segmentos": [], "marcas": [], "meeting_id": None, "error": ""}))
        if args.preview_transition_finished:
            QTimer.singleShot(350, lambda: window._apply({"id": "vista-previa", "status": "lista",
                "duration": 3, "segmentos": [], "marcas": [], "meeting_id": "vista-previa", "error": ""}))
        def capture_preview():
            print("Ventana:", window.width(), window.height(), "página:", window.pages.height(),
                  "contenido:", window.pages.currentWidget().sizeHint().height(),
                  "mínimo:", window.minimumHeight(), "máximo:", window.maximumHeight(),
                  "mín. sugerido:", window.minimumSizeHint().height(),
                  "pila mín.:", window.pages.minimumSizeHint().height(),
                  "marco mín.:", window.shell.minimumSizeHint().height())
            window.grab().save(args.preview)
            window.close()
        QTimer.singleShot(700 if args.preview_transition_finished else 500 if args.preview_transition else 250,
                          capture_preview)
    try:
        return app.exec()
    finally:
        if lock:
            lock.unlock()


if __name__ == "__main__":
    raise SystemExit(main())
