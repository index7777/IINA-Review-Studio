import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
import tempfile
import time
import unittest
from pathlib import Path
from fractions import Fraction
from unittest.mock import patch

import av
import numpy as np
from PySide6.QtCore import Qt, QPointF, QSettings
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtTest import QTest
from PySide6.QtMultimedia import QMediaPlayer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import Studio


class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.video = self.root / 'review.mov'
        # Long GOP with B frames exercises seeking and presentation order.
        with av.open(str(self.video), 'w') as container:
            stream = container.add_stream('mpeg4', rate=25)
            stream.width = 64
            stream.height = 48
            stream.pix_fmt = 'yuv420p'
            stream.codec_context.gop_size = 25
            stream.codec_context.max_b_frames = 2
            for i in range(80):
                pixels = np.full((48, 64, 3), i * 3, dtype=np.uint8)
                frame = av.VideoFrame.from_ndarray(pixels, format='rgb24')
                frame.pts = i
                frame.time_base = Fraction(1, 25)
                for packet in stream.encode(frame):
                    container.mux(packet)
            for packet in stream.encode():
                container.mux(packet)
        self.window = Studio()
        self.window.settings = QSettings(str(self.root / 'settings.ini'), QSettings.IniFormat)
        self.window.source = self.video
        self.window.folder = self.root / 'project'
        self.window.canvas.image = QImage(64, 48, QImage.Format_RGB32)
        self.window.canvas.image.fill(Qt.black)
        self.errors = patch.object(QMessageBox, 'warning')
        self.warning = self.errors.start()
        self.info = patch.object(QMessageBox, 'information').start()

    def tearDown(self):
        self.window.close()
        patch.stopall()
        self.tmp.cleanup()

    def test_forward_backward_across_keyframe_and_cache(self):
        self.window.frame_ms = 960
        self.window.step(1)
        self.assertAlmostEqual(self.window.frame_ms, 1000)
        self.window.step(1)
        self.assertAlmostEqual(self.window.frame_ms, 1040)
        self.window.step(-1)
        self.assertAlmostEqual(self.window.frame_ms, 1000)
        self.window.step(-1)
        self.assertAlmostEqual(self.window.frame_ms, 960)
        self.window.step(1)
        self.assertAlmostEqual(self.window.frame_ms, 1000)
        self.warning.assert_not_called()

    def test_first_and_last_frame_boundaries(self):
        self.window.step(-1)
        self.assertEqual(self.window.frame_ms, 0)
        self.window.frame_ms = 3160
        self.window.step(1)
        self.assertEqual(self.window.frame_ms, 3160)
        self.window.step(-1)
        self.assertAlmostEqual(self.window.frame_ms, 3120)
        self.warning.assert_not_called()

    def test_review_freezes_clock_and_exports_marks_and_history(self):
        self.window.frame_ms = 1240
        self.window.begin_review()
        self.window.position(9000)
        self.assertTrue(self.window.reviewing)
        self.assertIn('00:00:01.240', self.window.clock.text())
        self.window.canvas.marks.append(('箭頭', [QPointF(.1,.1), QPointF(.8,.8)], QColor('red'), 10, ''))
        self.window.note.setPlainText('修改光線\n保留中文意見')
        self.window.save()
        self.warning.assert_not_called()
        images = list(self.window.folder.glob('*.png'))
        self.assertEqual(len(images), 1)
        image = QImage(str(images[0]))
        self.assertEqual((image.width(), image.height()), (64, 48))
        self.assertTrue(any(image.pixelColor(x, y).red() > 100
                            for y in range(image.height()) for x in range(image.width())))
        self.assertEqual(self.window.history_list.count(), 1)
        item = self.window.history_list.item(0)
        self.assertEqual(item.data(Qt.UserRole), 1240)
        self.assertEqual(item.toolTip(), '修改光線\n保留中文意見')
        self.window.refresh_history()
        self.assertEqual(self.window.history_list.count(), 1)

    def test_annotation_undo_redo_clear(self):
        mark = ('畫筆', [QPointF(.1,.1), QPointF(.5,.5)], QColor('red'), 4, '')
        self.window.canvas.marks.append(mark)
        self.window.undo()
        self.assertFalse(self.window.canvas.marks)
        self.window.redo()
        self.assertEqual(self.window.canvas.marks, [mark])
        self.window.canvas.active = mark
        self.window.clear()
        self.assertFalse(self.window.canvas.marks)
        self.assertIsNone(self.window.canvas.active)

    def test_timecode(self):
        self.assertEqual(Studio.tc(3723456), '01:02:03.456')
        self.assertEqual(Studio.tc(-1), '00:00:00.000')

    def test_mov_playback_and_n_shortcut(self):
        self.window.show()
        self.window.load_source(str(self.video))
        deadline = time.monotonic() + 10
        while self.window.canvas.image.isNull() and time.monotonic() < deadline:
            QTest.qWait(50)
        self.assertFalse(self.window.canvas.image.isNull(), 'MOV playback did not deliver a video frame')
        self.window.activateWindow()
        self.window.canvas.setFocus()
        QTest.qWait(100)
        QTest.keyClick(self.window.canvas, Qt.Key_N)
        self.assertTrue(self.window.reviewing)
        self.assertEqual(self.window.player.playbackState(), QMediaPlayer.PausedState)
        timestamp = self.window.frame_ms
        QTest.qWait(100)
        self.assertEqual(self.window.frame_ms, timestamp)
        self.warning.assert_not_called()


if __name__ == '__main__':
    unittest.main()
