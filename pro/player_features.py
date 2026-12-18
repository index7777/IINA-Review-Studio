import json
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QAction, QColor, QKeySequence, QShortcut
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QAbstractSpinBox, QComboBox, QDialog, QDialogButtonBox,
    QDockWidget, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog,
    QKeySequenceEdit, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPlainTextEdit, QPushButton, QTextEdit, QToolButton, QVBoxLayout, QWidget,
)


class PlaylistWidget(QListWidget):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setAcceptDrops(True)

    def local_paths(self, event):
        return [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]

    def dragEnterEvent(self, event):
        self.accept_files(event)

    def dragMoveEvent(self, event):
        self.accept_files(event)

    def accept_files(self, event):
        if self.local_paths(event):
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event):
        paths = self.local_paths(event)
        if not paths:
            event.ignore()
            return
        files = []
        for value in paths:
            path = Path(value)
            if path.is_dir():
                files.extend(self.studio.add_folder(path, play=False))
            elif path.suffix.lower() in self.studio.video_extensions:
                files.append(path)
        self.studio.add_media(files)
        event.setDropAction(Qt.CopyAction)
        event.accept()


def dock_title_bar(dock, title):
    """Roomy title bar with large float / collapse buttons."""
    from transport import glyph
    bar = QWidget(dock); bar.setObjectName('dockTitle')
    row = QHBoxLayout(bar); row.setContentsMargins(10, 4, 4, 4); row.setSpacing(2)
    label = QLabel(title, bar); label.setObjectName('dockTitleText'); row.addWidget(label, 1)

    def button(tip, name, callback):
        b = QToolButton(bar); b.setObjectName('dockTitleButton')
        b.setToolTip(tip); b.setAccessibleName(tip); b.setAutoRaise(True)
        b.setFixedSize(28, 28); b.setIconSize(QSize(16, 16)); b.setFocusPolicy(Qt.NoFocus)
        b.setIcon(glyph(name, 16, 16, QColor('#c9ccd3'))); b.clicked.connect(callback)
        row.addWidget(b); return b

    float_button = button('分離成獨立視窗', 'undock', lambda: dock.setFloating(not dock.isFloating()))

    def floating(state):
        tip = '停靠回主視窗' if state else '分離成獨立視窗'
        float_button.setToolTip(tip); float_button.setAccessibleName(tip)
        float_button.setIcon(glyph('dock' if state else 'undock', 16, 16, QColor('#c9ccd3')))
    dock.topLevelChanged.connect(floating)
    button('收起' + title, 'close', dock.hide)
    bar.setStyleSheet("""
        QWidget#dockTitle { background: #1b1d23; }
        QLabel#dockTitleText { color: #c9ccd3; font-size: 13px; font-weight: 600; background: transparent; }
        QToolButton#dockTitleButton { background: transparent; border: none; border-radius: 6px; }
        QToolButton#dockTitleButton:hover { background: #2e323c; }
        QToolButton#dockTitleButton:pressed { background: #3b3d45; }
    """)
    dock.setTitleBarWidget(bar)
    return bar


class PlayerFeatures:
    video_extensions={'.mov','.mp4','.m4v','.mkv','.avi','.mxf','.webm','.wmv','.mpg','.mpeg','.mts','.m2ts','.ts','.flv','.vob','.ogv'}
    video_filter='影片 ('+' '.join('*'+ext for ext in sorted(video_extensions))+');;所有檔案 (*)'
    default_shortcuts={
        'record':('開始／停止錄影','F9'),
        'record_pause':('暫停／繼續錄影','F10'),
        'previous_frame':('上一格','Left'), 'next_frame':('下一格','Right'),
        'toggle':('播放／暫停','Space'), 'review':('開始審片','N'),
        'seek_back':('倒退 5 秒','Shift+Left'), 'seek_forward':('快進 5 秒','Shift+Right'),
        'previous_video':('上一片','PgUp'), 'next_video':('下一片','PgDown'),
        'save_review':('儲存修改紀錄','Ctrl+S'),
    }
    # Shortcuts with Ctrl/Alt/Cmd that stay active while typing a note.
    typing_shortcuts={'save_review'}

    def setup_player_features(self):
        self.playlist_paths=[];self.playlist_index=-1;self.shortcuts={}
        self.playlist_dock=QDockWidget('播放清單',self)
        panel=QWidget();layout=QVBoxLayout(panel);row=QHBoxLayout();layout.addLayout(row)
        for title,fn in [('影片',self.open),('資料夾',self.open_folder),('路徑',self.open_path)]:
            button=QPushButton(title);button.clicked.connect(fn);row.addWidget(button)
        self.playlist_list=PlaylistWidget(self);self.playlist_list.setSelectionMode(QListWidget.ExtendedSelection)
        self.playlist_list.itemDoubleClicked.connect(lambda item:self.play_index(self.playlist_list.row(item)))
        self.playlist_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.playlist_list.setTextElideMode(Qt.ElideMiddle)
        self.playlist_list.setToolTip('拖入影片或資料夾，雙擊播放')
        layout.addWidget(self.playlist_list)
        remove=QPushButton('移除選取項目');remove.clicked.connect(self.remove_selected_media);layout.addWidget(remove)
        self.playlist_dock.setWidget(panel);self.addDockWidget(Qt.LeftDockWidgetArea,self.playlist_dock)
        dock_title_bar(self.playlist_dock,'播放清單');dock_title_bar(self.history_dock,'修改紀錄')
        self.resizeDocks([self.playlist_dock], [245], Qt.Horizontal)
        visible=str(self.settings.value('player/playlist_visible','true')).lower()=='true'
        self.playlist_dock.setVisible(visible)

        file_menu=self.menuBar().addMenu('檔案')
        for title,fn in [('開啟影片（可多選）',self.open),('加入資料夾內所有影片',self.open_folder),('輸入影片或資料夾路徑',self.open_path)]:
            action=QAction(title,self);action.triggered.connect(fn);file_menu.addAction(action)
        play_menu=self.menuBar().addMenu('播放')
        for title,fn in [('上一片',lambda:self.change_video(-1)),('下一片',lambda:self.change_video(1)),
                         ('倒退 5 秒',lambda:self.seek_relative(-5000)),('快進 5 秒',lambda:self.seek_relative(5000))]:
            action=QAction(title,self);action.triggered.connect(fn);play_menu.addAction(action)
        speed_menu=play_menu.addMenu('播放速度')
        for speed in (.25,.5,1,1.5,2,4):
            action=QAction(f'{speed:g} 倍',self);action.triggered.connect(lambda checked=False,value=speed:self.player.setPlaybackRate(value));speed_menu.addAction(action)
        view_menu=self.menuBar().addMenu('檢視');view_menu.addAction(self.playlist_dock.toggleViewAction());view_menu.addAction(self.history_dock.toggleViewAction())
        settings_menu=self.menuBar().addMenu('設定');self.settings_menu=settings_menu;action=QAction('自訂快捷鍵',self);action.triggered.connect(self.shortcut_dialog);settings_menu.addAction(action)

        self.player.mediaStatusChanged.connect(self.media_finished)
        self.player.playbackRateChanged.connect(lambda value:self.statusBar().showMessage(f'播放速度：{value:g} 倍',2500))
        try:self.apply_shortcuts(self.read_shortcuts(),persist=False)
        except ValueError:self.apply_shortcuts({},persist=False)
        QApplication.instance().focusChanged.connect(self.update_shortcut_state)
        self.update_shortcut_state()

    def read_shortcuts(self):
        try:
            value=json.loads(str(self.settings.value('player/shortcuts','{}')))
            return value if isinstance(value,dict) and all(isinstance(v,str) for v in value.values()) else {}
        except (ValueError,TypeError):return {}

    def apply_shortcuts(self,overrides,persist=True):
        bindings={name:overrides.get(name,default) for name,(_,default) in self.default_shortcuts.items()}
        sequences={name:QKeySequence(value) for name,value in bindings.items()}
        seen=[]
        for name,sequence in sequences.items():
            if sequence.isEmpty():
                if bindings[name]:raise ValueError('無法辨識快捷鍵：'+str(bindings[name]))
                continue
            for other in seen:
                if sequence.matches(other)!=QKeySequence.NoMatch or other.matches(sequence)!=QKeySequence.NoMatch:
                    raise ValueError('快捷鍵重複或互相衝突，請使用不同按鍵。')
            seen.append(sequence)
        for shortcut in self.shortcuts.values():shortcut.setEnabled(False);shortcut.deleteLater()
        callbacks={'record':self.toggle_recording,'record_pause':self.toggle_record_pause,
                   'previous_frame':lambda:self.step(-1),'next_frame':lambda:self.step(1),'toggle':self.toggle,'review':self.begin_review,
                   'seek_back':lambda:self.seek_relative(-5000),'seek_forward':lambda:self.seek_relative(5000),
                   'previous_video':lambda:self.change_video(-1),'next_video':lambda:self.change_video(1),
                   'save_review':self.save}
        self.shortcuts={}
        for name,sequence in sequences.items():
            shortcut=QShortcut(sequence,self);shortcut.setContext(Qt.WindowShortcut);shortcut.activated.connect(callbacks[name]);self.shortcuts[name]=shortcut
        if persist:self.settings.setValue('player/shortcuts',json.dumps(bindings))
        self.update_shortcut_state()
        if hasattr(self,'update_save_tip'):self.update_save_tip()

    def update_shortcut_state(self,*args):
        focus=QApplication.focusWidget()
        editing=isinstance(focus,(QLineEdit,QPlainTextEdit,QTextEdit,QAbstractSpinBox,QComboBox,QKeySequenceEdit))
        modifiers=Qt.ControlModifier|Qt.AltModifier|Qt.MetaModifier
        for name,shortcut in self.shortcuts.items():
            key=shortcut.key()
            typing_ok=(name in self.typing_shortcuts and not key.isEmpty()
                       and bool(key[0].keyboardModifiers()&modifiers))
            shortcut.setEnabled(not key.isEmpty() and (not editing or typing_ok))

    def shortcut_dialog(self):
        dialog=QDialog(self);dialog.setWindowTitle('自訂快捷鍵');layout=QVBoxLayout(dialog);form=QFormLayout();layout.addLayout(form)
        layout.addWidget(QLabel('點選欄位後按下新按鍵。輸入文字時不觸發播放快捷鍵。'))
        editors={}
        for name,(title,_) in self.default_shortcuts.items():
            editor=QKeySequenceEdit(self.shortcuts[name].key());form.addRow(title,editor);editors[name]=editor
        buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel|QDialogButtonBox.RestoreDefaults);layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)
        def defaults():
            for name,editor in editors.items():editor.setKeySequence(QKeySequence(self.default_shortcuts[name][1]))
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(defaults)
        def save():
            try:self.apply_shortcuts({name:editor.keySequence().toString(QKeySequence.PortableText) for name,editor in editors.items()})
            except ValueError as error:QMessageBox.warning(dialog,'快捷鍵設定',str(error));return
            dialog.accept()
        buttons.accepted.connect(save);dialog.exec();self.update_shortcut_state()

    def normalized_path(self,value):
        text=str(value).strip().strip('"').strip("'")
        if text.lower().startswith('file:'):text=QUrl(text).toLocalFile()
        return Path(text).expanduser().resolve()

    def track_media(self,path):
        path=str(self.normalized_path(path))
        if path not in self.playlist_paths:
            self.playlist_paths.append(path)
            item=QListWidgetItem(Path(path).name);item.setToolTip(path);self.playlist_list.addItem(item)
        self.playlist_index=self.playlist_paths.index(path);self.refresh_playlist()

    def refresh_playlist(self):
        for i in range(self.playlist_list.count()):
            item=self.playlist_list.item(i);font=item.font();font.setBold(i==self.playlist_index);item.setFont(font)
            item.setForeground(QColor('#ffffff') if i==self.playlist_index else QColor('#c9ccd3'))
        if self.playlist_index>=0:self.playlist_list.setCurrentRow(self.playlist_index)

    def add_media(self,paths,play=False):
        added=[];invalid=[]
        for value in paths:
            path=self.normalized_path(value)
            if not path.is_file():invalid.append(str(path));continue
            text=str(path);added.append(text)
            if text not in self.playlist_paths:
                self.playlist_paths.append(text);item=QListWidgetItem(path.name);item.setToolTip(text);self.playlist_list.addItem(item)
        if invalid:QMessageBox.warning(self,'找不到檔案','\n'.join(invalid[:10]))
        if play and added:self.load_source(added[0])
        return added

    def add_folder(self,folder,play=True):
        root=self.normalized_path(folder)
        if not root.is_dir():QMessageBox.warning(self,'找不到資料夾',str(root));return []
        paths=sorted((p for p in root.iterdir() if p.is_file() and p.suffix.lower() in self.video_extensions),key=lambda p:p.name.casefold())
        if not paths:self.statusBar().showMessage('資料夾內沒有支援的影片檔案',5000)
        return self.add_media(paths,play=play)

    def open_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'加入資料夾內所有影片')
        if folder:self.add_folder(folder)

    def open_path(self):
        text,ok=QInputDialog.getText(self,'開啟路徑','貼上影片檔案或資料夾路徑（支援 file:// 路徑）')
        if ok and text.strip():
            path=self.normalized_path(text)
            if path.is_dir():self.add_folder(path)
            else:self.add_media([path],play=True)

    def play_index(self,index):
        if 0<=index<len(self.playlist_paths):self.load_source(self.playlist_paths[index])

    def change_video(self,direction):
        index=(0 if direction>0 else len(self.playlist_paths)-1) if self.playlist_index<0 else self.playlist_index+direction
        if 0<=index<len(self.playlist_paths):self.play_index(index)
        else:self.statusBar().showMessage('已到播放清單的開頭或結尾',2500)

    def remove_selected_media(self):
        current=str(self.source) if self.source else None
        rows=sorted((self.playlist_list.row(item) for item in self.playlist_list.selectedItems()),reverse=True)
        for row in rows:self.playlist_paths.pop(row);self.playlist_list.takeItem(row)
        self.playlist_index=self.playlist_paths.index(current) if current in self.playlist_paths else -1
        self.refresh_playlist()

    def seek_relative(self,milliseconds):
        if not self.source:return
        current=round(self.frame_ms) if self.exact or self.reviewing else self.player.position()
        duration=self.player.duration();target=max(0,current+milliseconds)
        if duration>0:target=min(target,duration)
        self.seek(target);self.canvas.setFocus();self.position(target)

    def media_finished(self,status):
        if getattr(self,'merge_worker',None) is not None:
            return
        if status==QMediaPlayer.EndOfMedia and not self.reviewing and not self.exact and self.playlist_index>=0:
            self.change_video(1)

    def close_player_features(self):
        if getattr(self,'_features_closed',False):return
        self._features_closed=True
        self.settings.setValue('player/playlist_visible',not self.playlist_dock.isHidden())
        try:QApplication.instance().focusChanged.disconnect(self.update_shortcut_state)
        except (RuntimeError,TypeError):pass
