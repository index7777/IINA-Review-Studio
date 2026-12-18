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
from PySide6.QtCore import Qt, QPointF, QPoint, QSettings, QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QMessageBox, QInputDialog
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
            container.metadata['title']='LEGACY_TITLE'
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

    def test_external_playlist_drop_and_merge_blocks_auto_next(self):
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDropEvent

        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(self.video))])
        event = QDropEvent(QPointF(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.playlist_list.dropEvent(event)
        self.assertTrue(event.isAccepted())
        self.assertEqual(self.window.playlist_paths, [str(self.video.resolve())])
        self.assertEqual(self.window.shortcuts['record'].key().toString(), 'F9')
        self.assertEqual(self.window.shortcuts['record_pause'].key().toString(), 'F10')
        self.assertFalse(self.window.record_pause_action.isEnabled())
        with patch.object(self.window, 'change_video') as change:
            self.window.playlist_index = 0
            self.window.merge_worker = object()
            try:
                self.window.media_finished(QMediaPlayer.EndOfMedia)
                change.assert_not_called()
            finally:
                self.window.merge_worker = None

    def test_legacy_metadata_and_chinese_path_frame_steps(self):
        marker=b'LEGACY_TITLE';data=self.video.read_bytes()
        self.assertIn(marker,data)
        legacy=self.root/'中文路徑_舊編碼影片.mov'
        legacy.write_bytes(data.replace(marker,b'AA\xb9'+b'X'*(len(marker)-3)))
        with legacy.open('rb') as handle:
            with self.assertRaises(UnicodeDecodeError):
                with av.open(handle) as movie:dict(movie.metadata)
        self.window.source=legacy
        self.window.step(1);self.assertAlmostEqual(self.window.frame_ms,40)
        self.window.step(-1);self.assertAlmostEqual(self.window.frame_ms,0)
        self.assertIsNone(self.window.decoder)
        self.assertIsNone(self.window.decoder_input)
        self.warning.assert_not_called()

    def test_save_retains_annotations_notes_and_undo_history(self):
        canvas=self.window.canvas
        canvas.checkpoint()
        canvas.marks.append(('文字',[QPointF(.2,.4),QPointF(.2,.4)],QColor('red'),4,'第一個意見'))
        self.window.note.setPlainText('同一格的意見')
        before=canvas.snapshot();history_length=len(canvas.history)
        self.window.save()
        self.assertEqual(canvas.snapshot(),before)
        self.assertEqual(self.window.note.toPlainText(),'同一格的意見')
        self.assertEqual(len(canvas.history),history_length)
        canvas.checkpoint();canvas.marks.append(('文字',[QPointF(.4,.7),QPointF(.4,.7)],QColor('red'),4,'第二個意見'))
        self.window.save()
        self.assertEqual(len(list(self.window.folder.glob('*.png'))),2)
        self.assertEqual(len(canvas.marks),2)
        self.window.undo();self.assertEqual(canvas.snapshot(),before)
        self.window.clear();self.assertFalse(canvas.marks)
        self.warning.assert_not_called()

    def test_shortcuts_default_custom_conflicts_and_text_input(self):
        self.window.apply_shortcuts({})
        self.window.show();self.window.activateWindow();self.window.canvas.setFocus();QTest.qWait(100)
        with patch.object(self.window,'step') as step:
            QTest.keyClick(self.window.canvas,Qt.Key_Left)
            step.assert_called_once_with(-1);step.reset_mock()
            self.window.slider.setFocus();QTest.qWait(30)
            QTest.keyClick(self.window.slider,Qt.Key_Right)
            step.assert_called_once_with(1);step.reset_mock()
            self.window.apply_shortcuts({'previous_frame':'A','next_frame':'D'})
            self.window.canvas.setFocus();QTest.qWait(30)
            QTest.keyClick(self.window.canvas,Qt.Key_A)
            step.assert_called_once_with(-1);step.reset_mock()
            self.window.note.setFocus();QTest.qWait(30)
            QTest.keyClick(self.window.note,Qt.Key_D)
            step.assert_not_called();self.assertIn('d',self.window.note.toPlainText().lower())
        self.assertEqual(self.window.read_shortcuts()['next_frame'],'D')
        with self.assertRaises(ValueError):self.window.apply_shortcuts({'previous_frame':'D','next_frame':'D'})
        self.assertEqual(self.window.shortcuts['previous_frame'].key().toString(),'A')

    def test_playlist_folder_paths_navigation_remove_and_visibility(self):
        folder=self.root/'影片資料夾';folder.mkdir()
        for name in ['b.MOV','a.mp4','c.webm']:(folder/name).write_bytes(self.video.read_bytes())
        (folder/'ignore.txt').write_text('not a video')
        with patch.object(self.window,'load_source') as load:
            added=self.window.add_folder(folder)
            self.assertEqual([Path(p).name for p in added],['a.mp4','b.MOV','c.webm'])
            load.assert_called_once_with(added[0])
            self.window.add_media([added[0]],play=False)
            self.assertEqual(self.window.playlist_list.count(),3)
            self.window.track_media(added[0]);load.reset_mock()
            self.window.change_video(1);load.assert_called_once_with(added[1])
            self.window.track_media(added[1]);load.reset_mock()
            self.window.change_video(-1);load.assert_called_once_with(added[0])
            self.window.playlist_list.setCurrentRow(1)
            self.window.remove_selected_media();self.assertEqual(self.window.playlist_list.count(),2)
        url=QUrl.fromLocalFile(str(folder/'a.mp4')).toString()
        self.assertEqual(self.window.normalized_path(url),(folder/'a.mp4').resolve())
        self.window.playlist_dock.hide();self.window.close_player_features()
        self.assertFalse(self.window.settings.value('player/playlist_visible',True,type=bool))

    def test_seek_relative_boundaries_and_auto_next(self):
        self.window.frame_ms=1240;self.window.exact=True
        with patch.object(self.window,'seek') as seek:
            self.window.seek_relative(5000);seek.assert_called_with(6240)
            self.window.seek_relative(-5000);seek.assert_called_with(0)
        with patch.object(self.window,'change_video') as change:
            self.window.playlist_index=0;self.window.exact=False;self.window.reviewing=False
            self.window.media_finished(QMediaPlayer.EndOfMedia);change.assert_called_once_with(1)
            change.reset_mock();self.window.reviewing=True
            self.window.media_finished(QMediaPlayer.EndOfMedia);change.assert_not_called()

    def prepare_text_canvas(self):
        canvas=self.window.canvas
        canvas.image=QImage(900,600,QImage.Format_RGB32);canvas.image.fill(Qt.black)
        canvas.tool='文字';canvas.pen_width=8
        self.window.show();QTest.qWait(50)
        return canvas

    def text_click(self,canvas,x,y,text):
        r=canvas.rect_image();pos=QPoint(round(r.x()+x*r.width()),round(r.y()+y*r.height()))
        with patch.object(QInputDialog,'getMultiLineText',return_value=(text,True)):
            QTest.mousePress(canvas,Qt.LeftButton,pos=pos)
        # Modal text entry can swallow mouse release. Saving must already work.

    def test_multiple_texts_saved_immediately_with_multiline(self):
        canvas=self.prepare_text_canvas()
        self.text_click(canvas,.1,.3,'調整光線\n保留陰影')
        self.assertEqual(len(canvas.marks),1)
        self.assertIsNone(canvas.active)
        self.text_click(canvas,.6,.7,'修改招牌')
        self.assertEqual(len(canvas.marks),2)
        self.assertFalse(self.window.note.toPlainText())
        self.window.save()
        self.warning.assert_not_called()
        image=QImage(str(next(self.window.folder.glob('*.png'))))
        pixels=np.frombuffer(image.constBits(),dtype=np.uint8).reshape(image.height(),image.bytesPerLine())
        # Both independently placed text blocks must be burned into the PNG.
        rgb=pixels[:,:image.width()*4].reshape(image.height(),image.width(),4)[:,:,:3]
        self.assertTrue(np.any(rgb[100:240,70:400]))
        self.assertTrue(np.any(rgb[340:460,500:850]))
        self.assertEqual(self.window.history_list.count(),1)

    def test_text_drag_edit_cancel_and_undo_redo(self):
        canvas=self.prepare_text_canvas()
        self.text_click(canvas,.2,.4,'原本的文字')
        QTest.mouseRelease(canvas,Qt.LeftButton)
        original=QPointF(canvas.marks[0][1][0])
        start=canvas.text_rect(canvas.marks[0],canvas.rect_image()).center().toPoint()
        self.assertEqual(canvas.hit_text(QPointF(start)),0)
        self.assertTrue(canvas.rect_image().contains(QPointF(start)))
        self.assertEqual(canvas.tool,'文字')
        end=start+QPoint(80,40)
        with patch.object(QInputDialog,'getMultiLineText') as dialog:
            QTest.mousePress(canvas,Qt.LeftButton,pos=start)
            self.assertEqual(canvas.selected,0)
            self.assertIsNotNone(canvas.drag_origin)
            QTest.mouseMove(canvas,end)
            QTest.mouseRelease(canvas,Qt.LeftButton,pos=end)
            dialog.assert_not_called()
        moved=QPointF(canvas.marks[0][1][0]);self.assertGreater(moved.x(),original.x())
        self.window.undo();self.assertEqual(canvas.marks[0][1][0],original)
        self.window.redo();self.assertEqual(canvas.marks[0][1][0],moved)
        center=canvas.text_rect(canvas.marks[0],canvas.rect_image()).center().toPoint()
        with patch.object(QInputDialog,'getMultiLineText',return_value=('改過的文字\n第二行',True)):
            QTest.mouseDClick(canvas,Qt.LeftButton,pos=center)
        self.assertEqual(len(canvas.marks),1)
        self.assertEqual(canvas.marks[0][4],'改過的文字\n第二行')
        self.window.undo();self.assertEqual(canvas.marks[0][4],'原本的文字')
        self.window.redo();self.assertEqual(canvas.marks[0][4],'改過的文字\n第二行')
        center=canvas.text_rect(canvas.marks[0],canvas.rect_image()).center().toPoint()
        with patch.object(QInputDialog,'getMultiLineText',return_value=('取消修改',False)):
            QTest.mouseDClick(canvas,Qt.LeftButton,pos=center)
        self.assertEqual(canvas.marks[0][4],'改過的文字\n第二行')

    def test_text_corner_resize_delete_button_and_del_key(self):
        canvas=self.prepare_text_canvas()
        self.text_click(canvas,.3,.4,'放大這段')
        QTest.mouseRelease(canvas,Qt.LeftButton)
        self.assertEqual(canvas.selected,0)
        before=canvas.selection_rect();width=canvas.marks[0][3]
        corner=before.bottomRight().toPoint();end=corner+QPoint(60,30)
        QTest.mousePress(canvas,Qt.LeftButton,pos=corner)
        self.assertIsNotNone(canvas.resizing)
        QTest.mouseMove(canvas,end)
        QTest.mouseRelease(canvas,Qt.LeftButton,pos=end)
        after=canvas.selection_rect()
        self.assertGreater(canvas.marks[0][3],width)
        self.assertGreater(after.width(),before.width())
        self.assertAlmostEqual(after.left(),before.left(),delta=1.5)
        self.assertAlmostEqual(after.top(),before.top(),delta=1.5)
        self.window.undo();self.assertEqual(canvas.marks[0][3],width)
        canvas.selected=0;canvas.update()
        QTest.mousePress(canvas,Qt.LeftButton,pos=canvas.delete_center(canvas.selection_rect()).toPoint())
        self.assertFalse(canvas.marks)
        self.window.undo();self.assertEqual(len(canvas.marks),1)
        canvas.selected=0;canvas.setFocus()
        QTest.keyClick(canvas,Qt.Key_Delete)
        self.assertFalse(canvas.marks)
        self.window.undo();self.assertEqual(canvas.marks[0][4],'放大這段')

    def test_record_mode_prepare_pip_drag_sizes_and_cancel(self):
        self.window.resize(1200,800);self.window.show();QTest.qWait(50)
        self.window.settings.setValue('record/folder',str(self.root/'錄影'))
        self.assertFalse(self.window.record_mode)
        self.window.toggle_recording()
        self.assertTrue(self.window.record_mode)
        self.assertTrue(self.window.record_bar.isVisible())
        self.assertIsNone(self.window.recorder)
        self.assertEqual(self.window.record_action.text(),'開始錄影')
        pip=self.window.pip
        pip.show();pip.show_image(QImage(640,360,QImage.Format_RGB32))
        for name,width in (('小',200),('中',300),('大',420)):
            pip.set_size_name(name);self.assertEqual(pip.width(),width)
            self.assertAlmostEqual(pip.width()/pip.height(),16/9,delta=.02)
        QTest.mousePress(pip,Qt.LeftButton,pos=QPoint(20,20))
        QTest.mouseMove(pip,QPoint(-5000,-5000))
        QTest.mouseRelease(pip,Qt.LeftButton,pos=QPoint(-5000,-5000))
        self.assertGreaterEqual(pip.x(),0);self.assertGreaterEqual(pip.y(),0)
        self.assertTrue(self.window.rect().contains(pip.geometry()))
        self.assertEqual(float(self.window.settings.value('record/pip_x')),0.0)
        pip.set_size_name('中');pip.move(500,300);pip.remember_position()
        g=pip.geometry();top_left=g.topLeft()
        QTest.mousePress(pip,Qt.LeftButton,pos=QPoint(pip.width()-3,pip.height()-3))
        self.assertIsNotNone(pip.resizing)
        QTest.mouseMove(pip,QPoint(pip.width()+97,pip.height()+50))
        QTest.mouseRelease(pip,Qt.LeftButton,pos=QPoint(pip.width()+97,pip.height()+50))
        self.assertGreater(pip.width(),300);self.assertEqual(pip.geometry().topLeft(),top_left)
        self.assertAlmostEqual(pip.width()/pip.height(),16/9,delta=.02)
        self.assertTrue(self.window.rect().contains(pip.geometry()))
        self.assertFalse(any(b.isChecked() for b in self.window.record_bar.size_buttons.values()))
        self.assertEqual(float(self.window.settings.value('record/pip_width')),pip.width())
        pip.set_size_name('小');self.assertTrue(self.window.record_bar.size_buttons['小'].isChecked())
        QTest.mousePress(pip,Qt.LeftButton,pos=QPoint(2,2))
        QTest.mouseMove(pip,QPoint(-3000,-3000))
        QTest.mouseRelease(pip,Qt.LeftButton,pos=QPoint(-3000,-3000))
        self.assertGreaterEqual(pip.x(),0);self.assertGreaterEqual(pip.y(),0)
        self.assertTrue(self.window.rect().contains(pip.geometry()))
        bar=self.window.record_bar
        bar.camera_on.setChecked(True);pip.show();pip.hovered=True
        QTest.mousePress(pip,Qt.LeftButton,pos=pip.close_center().toPoint())
        self.assertFalse(bar.camera_on.isChecked());self.assertFalse(pip.isVisible())
        self.assertEqual(self.window.settings.value('record/camera_on'),'false')
        self.assertEqual(bar.camera_on.text(),'關')
        from PySide6.QtMultimedia import QMediaRecorder
        self.window.record_state_changed(QMediaRecorder.RecordingState)
        ball=self.window.record_ball
        self.assertTrue(ball.isVisible());self.assertTrue(ball.isWindow());self.assertFalse(self.window.record_bar.isVisible())
        self.assertIsNot(ball.window(),self.window)
        self.assertFalse(self.window.transport.isVisible())
        ball.set_time('00:09');self.assertEqual(ball.time_text,'00:09')
        self.window.toggle_record_popup()
        popup=self.window.record_popup;bar=self.window.record_bar
        self.assertTrue(popup.isVisible());self.assertIs(bar.parentWidget(),popup)
        self.assertFalse(bar.start.isVisible());self.assertFalse(bar.audio.isEnabled())
        self.window.toggle_record_popup()
        self.assertFalse(popup.isVisible());self.assertIs(bar.parentWidget(),self.window.canvas)
        self.window.toggle_record_popup()
        self.window.record_state_changed(QMediaRecorder.PausedState);self.assertTrue(ball.paused)
        self.window.record_output=None
        self.window.record_state_changed(QMediaRecorder.StoppedState);self.assertFalse(ball.isVisible())
        self.assertFalse(popup.isVisible());self.assertIs(bar.parentWidget(),self.window.canvas)
        self.assertTrue(self.window.transport.isVisible());self.assertFalse(self.window.record_mode)
        self.window.toggle_recording();self.assertTrue(bar.isVisible())
        path=self.window.record_output_path()
        self.assertEqual(path.parent,self.root/'錄影')
        self.assertRegex(path.name,r'^ReviewStudioPro_\d{8}_\d{6}\.mp4$')
        self.window.escape_recording()
        self.assertFalse(self.window.record_mode)
        self.assertFalse(self.window.record_bar.isVisible())
        self.assertFalse(pip.isVisible())
        self.assertEqual(self.window.record_action.text(),'錄製模式')

    def test_recording_error_names_source_and_warns_on_permission(self):
        self.window.setup_recording()
        self.window.recording_error('Permission denied', '螢幕擷取')
        self.assertIn('螢幕擷取', self.window.statusBar().currentMessage())
        self.warning.assert_called()
        self.warning.reset_mock()
        with patch.object(self.window, 'start_recording', return_value=False) as start:
            self.window.toggle_recording()
            self.window.record_bar.audio.setCurrentIndex(0)
            self.window.toggle_recording()
            start.assert_called_once()
            self.assertIsNone(start.call_args[0][0])

    def test_tool_hint_ball_review_dock_record_and_dropdown_delegate(self):
        from PySide6.QtWidgets import QStyledItemDelegate
        canvas=self.window.canvas
        canvas.tool='畫筆';self.assertIn('拖曳畫線',canvas.toolTip())
        canvas.tool='文字';self.assertIn('點空白處新增',canvas.toolTip())
        names=[b.label for b in self.window.dock_actions]
        self.assertEqual(names[0],'錄影')
        for combo in (self.window.record_bar.audio,self.window.record_bar.scale):
            self.assertIsInstance(combo.itemDelegate(),QStyledItemDelegate)
        ball=self.window.record_ball
        self.window.toggle_review_from_ball()
        self.assertTrue(self.window.review_mode);self.assertTrue(ball.review.isChecked())
        self.window.exit_review_mode()
        self.assertFalse(ball.review.isChecked())

    def test_update_request_follows_redirects(self):
        from PySide6.QtNetwork import QNetworkRequest
        request=self.window.update_request('https://github.com/x/y/releases/latest/download/latest.json')
        self.assertIsNone(request.attribute(QNetworkRequest.RedirectPolicyAttribute))
        self.assertTrue(bytes(request.rawHeader('User-Agent')).startswith(b'ReviewStudioPro/'))

    def test_macos_open_with_file_event(self):
        from PySide6.QtGui import QFileOpenEvent
        from main import FileOpenHandler
        handler=FileOpenHandler();self.app.installEventFilter(handler)
        try:
            QApplication.sendEvent(self.app,QFileOpenEvent(str(self.video)))
            self.assertEqual(handler.pending,[str(self.video)])
            with patch.object(self.window,'load_source') as load:
                handler.attach(self.window)
                load.assert_called_once_with(str(self.video.resolve()))
                self.assertIn(str(self.video.resolve()),self.window.playlist_paths)
                load.reset_mock()
                QApplication.sendEvent(self.app,QFileOpenEvent(str(self.root/'notes.txt')))
                load.assert_not_called()
        finally:
            self.app.removeEventFilter(handler)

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
