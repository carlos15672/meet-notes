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
        self.assertEqual(window.rec_text.text(), "REC 00:02")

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
