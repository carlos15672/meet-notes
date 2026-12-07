"""Check that recording controls do not depend on a delayed backend poll."""
import importlib.util
import os
import sys
import time
import unittest
from pathlib import Path


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 no está instalado")
class FloatingWindowResponsivenessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
        from PySide6.QtWidgets import QApplication
        from floating_window import FloatingWindow
        cls.application = QApplication.instance() or QApplication([])
        cls.window_type = FloatingWindow

    def test_clock_advances_and_old_poll_cannot_undo_an_action(self):
        window = self.window_type(preview=True)
        window.show()
        state = {"id": "test", "status": "capturando", "duration": 0,
                 "segmentos": [], "marcas": [], "meeting_id": None, "error": ""}
        window._apply(state)
        window._clock_started = time.monotonic() - 2
        window._tick_clock()
        self.assertEqual(window.rec_text.text(), "Grabando 00:02")

        callbacks = []
        window.preview = False
        window._run = lambda operation, success, failure=None: callbacks.append(success)
        window._poll()
        window._action("marcar")
        callbacks[0]({**state, "status": "pausada"})
        self.assertTrue(window.pending)
        self.assertEqual(window.current["status"], "capturando")
        callbacks[1](state)
        self.assertFalse(window.pending)
        self.assertEqual(window.current["status"], "capturando")
        window.preview = True
        window.close()

    def test_finish_and_discard_ask_first_and_discard_returns_to_setup(self):
        window = self.window_type(preview=True)
        window.show()
        calls = []
        window._run = lambda operation, success, failure=None: calls.append(success)
        window._ask = lambda *args, **kwargs: None
        window._confirm_finish()
        window._confirm_discard()
        self.assertEqual(calls, [])
        self.assertEqual(window.current["status"], "capturando")

        window._ask = lambda *args, **kwargs: "accept"
        window._confirm_discard()
        self.assertTrue(window.pending)
        calls[0]({"id": "vista-previa", "descartada": True})
        self.assertFalse(window.pending)
        self.assertIsNone(window.session_id)
        self.assertEqual(window.pages.currentIndex(), 0)
        self.assertIn("descartada", window.notice.text())
        window.close()

    def test_time_limit_warning_and_mark_count_are_visible(self):
        window = self.window_type(preview=True)
        window.show()
        window._apply({"id": "limite", "status": "capturando", "duration": 41 * 60, "title": "Diseño",
                       "user_name": "Ana", "segmentos": [], "marcas": [{"id": "1", "second": 5}],
                       "meeting_id": None, "error": ""})
        self.assertIn("Quedan 4 min", window.state_line.text())
        self.assertEqual(window.marks_label.text(), "Para Ana · 1 momento marcado")
        self.assertIn("Diseño", window.subtitle.toolTip())
        window.close()

    def test_interrupted_capture_is_compact_and_can_open_new_setup(self):
        window = self.window_type(preview=True)
        window.show()
        window._show_setup()
        self.application.processEvents()
        setup_height = window.height()
        interrupted = {"id": "previous", "status": "interrumpida", "duration": 75.6,
                       "segmentos": [], "marcas": [], "meeting_id": None,
                       "error": "La aplicación se reinició. La captura guardada puede finalizarse."}
        window._existing_session([interrupted])
        self.assertIsNone(window.session_id)
        window._apply(interrupted)
        self.application.processEvents()
        self.assertLess(window.height(), setup_height)
        self.assertEqual(window.height(), 18 + window.shell.height())
        self.assertTrue(window.new_button.isVisible())
        window.new_button.click()
        self.assertIsNone(window.session_id)
        self.assertEqual(window.pages.currentIndex(), 0)
        window.close()
