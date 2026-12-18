import sys, re, math, uuid
from pathlib import Path
import av
from fractions import Fraction
from PySide6.QtCore import Qt, QTimer, QPointF, QRectF, QSettings, QUrl, QObject, QEvent
from PySide6.QtGui import QFont, QIcon, QPainter, QPainterPath, QPen, QColor, QPixmap, QImage, QShortcut, QKeySequence, QFontMetricsF
from PySide6.QtWidgets import *
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QVideoSink
from player_features import PlayerFeatures
from production_tools import ProductionTools
from transport import TransportOverlay
from review_dock import ReviewDock
from recording_mode import RecordingMode
from updater import Updater

APP_VERSION = '1.2.11'
ASSETS = Path(__file__).resolve().parent / 'assets'


TOOL_TIPS={
    '畫筆':'畫筆：在畫面上拖曳畫線',
    '箭頭':'箭頭：拖曳畫出箭頭',
    '圓圈':'圓圈：拖曳畫出圓圈',
    '方框':'方框：拖曳畫出方框',
    '文字':'文字：點空白處新增；拖曳已有文字移動；雙擊重新編輯；拖曳四個角縮放；按 × 或 Delete 刪除',
    '橡皮擦':'橡皮擦：點一下刪除最後一筆標註',
}

class Canvas(QWidget):
    @property
    def tool(self):return self._tool
    @tool.setter
    def tool(self,value):
        # The hint follows the selected annotation tool.
        self._tool=value;self.setToolTip(TOOL_TIPS.get(value,''))
    def __init__(self):
        super().__init__()
        self.empty_logo = QSvgRenderer(str(ASSETS / 'cheer.svg'), self)
        self.empty_icon = QImage(str(ASSETS / 'review-studio-icon.png'))
        self.image=QImage(); self.marks=[]; self.redo=[]; self.active=None
        self.history=[];self.selected=None;self.drag_origin=None;self.drag_points=None;self.drag_changed=False
        self.tool='畫筆'; self.color=QColor('red'); self.pen_width=4
        self.setMinimumSize(480,300)
    def rect_image(self):
        if self.image.isNull(): return QRectF(self.rect())
        s=min(self.width_px()/self.image.width(),self.height()/self.image.height())
        w,h=self.image.width()*s,self.image.height()*s
        return QRectF((self.width_px()-w)/2,(self.height()-h)/2,w,h)
    def width_px(self): return QWidget.width(self)
    def point(self,e):
        r=self.rect_image(); p=e.position()
        return QPointF(max(0,min(1,(p.x()-r.x())/r.width())),max(0,min(1,(p.y()-r.y())/r.height())))
    def snapshot(self):
        return [(k,[QPointF(v) for v in pts],QColor(c),w,t) for k,pts,c,w,t in self.marks]
    def checkpoint(self):
        self.history.append(self.snapshot());self.redo.clear()
    def reset_selection(self):
        self.selected=None;self.drag_origin=None;self.drag_points=None;self.drag_changed=False;self.active=None;self.resizing=None
    def selection_rect(self):
        if self.selected is None or self.selected>=len(self.marks) or self.marks[self.selected][0]!='文字':return None
        return self.text_rect(self.marks[self.selected],self.rect_image()).adjusted(-4,-4,4,4)
    def handle_points(self,box):
        return [box.topLeft(),box.topRight(),box.bottomRight(),box.bottomLeft()]
    def hit_handle(self,pos):
        box=self.selection_rect()
        if box is None:return None
        for i,corner in enumerate(self.handle_points(box)):
            if abs(pos.x()-corner.x())<=8 and abs(pos.y()-corner.y())<=8:return i
        return None
    def delete_center(self,box):
        return QPointF(box.right()+12,box.top()-12)
    def hit_delete(self,pos):
        box=self.selection_rect()
        if box is None:return False
        c=self.delete_center(box);return math.hypot(pos.x()-c.x(),pos.y()-c.y())<=11
    def delete_selected(self):
        if self.selection_rect() is None:return False
        self.checkpoint();self.marks.pop(self.selected);self.reset_selection();self.unsetCursor();self.update();return True
    def keyPressEvent(self,e):
        if e.key() in (Qt.Key_Delete,Qt.Key_Backspace) and self.delete_selected():e.accept();return
        super().keyPressEvent(e)
    def resize_text(self,pos):
        index,anchor_index,anchor,start_width,start_points,start_distance=self.resizing
        distance=max(1.0,math.hypot(pos.x()-anchor.x(),pos.y()-anchor.y()))
        width=max(1.0,min(200.0,start_width*distance/start_distance))
        kind,_,color,_,label=self.marks[index]
        mark=(kind,[QPointF(v) for v in start_points],color,width,label)
        r=self.rect_image()
        corner=self.handle_points(self.text_rect(mark,r).adjusted(-4,-4,4,4))[anchor_index]
        shift=QPointF((anchor.x()-corner.x())/r.width(),(anchor.y()-corner.y())/r.height())
        self.marks[index]=(kind,[v+shift for v in start_points],color,width,label)
    def undo_action(self):
        if not self.history and not self.marks:return
        self.redo.append(self.snapshot());self.marks=self.history.pop() if self.history else self.marks[:-1];self.reset_selection();self.update()
    def redo_action(self):
        if not self.redo:return
        self.history.append(self.snapshot());self.marks=self.redo.pop();self.reset_selection();self.update()
    def text_font(self,width,r):
        font=self.font();font.setPixelSize(max(1,round(max(12,width*5)*r.width()/900)));return font
    def text_rect(self,mark,r):
        _,pts,_,width,label=mark
        a=QPointF(r.x()+pts[0].x()*r.width(),r.y()+pts[0].y()*r.height())
        fm=QFontMetricsF(self.text_font(width,r));lines=label.split('\n')
        return QRectF(a.x(),a.y()-fm.ascent(),max(fm.horizontalAdvance(line or ' ') for line in lines),fm.ascent()+fm.descent()+(len(lines)-1)*fm.lineSpacing())
    def hit_text(self,pos):
        r=self.rect_image()
        for i in range(len(self.marks)-1,-1,-1):
            if self.marks[i][0]=='文字' and self.text_rect(self.marks[i],r).adjusted(-5,-5,5,5).contains(pos):return i
        return None
    def draw(self,p,r,marks):
        p.drawImage(r,self.image)
        for kind,pts,color,width,label in marks:
            ps=[QPointF(r.x()+v.x()*r.width(),r.y()+v.y()*r.height()) for v in pts]
            a,b=ps[0],ps[-1]; p.setPen(QPen(color,max(1,width*r.width()/900),Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
            if kind=='文字':
                p.setFont(self.text_font(width,r));fm=QFontMetricsF(p.font())
                for i,line in enumerate(label.split('\n')):p.drawText(QPointF(a.x(),a.y()+i*fm.lineSpacing()),line)
            elif kind=='圓圈': p.drawEllipse(QRectF(a,b).normalized())
            elif kind=='方框': p.drawRect(QRectF(a,b).normalized())
            elif kind=='箭頭':
                p.drawLine(a,b);angle=math.atan2(b.y()-a.y(),b.x()-a.x());l=max(12,width*4*r.width()/900)
                for d in (-.55,.55): p.drawLine(b,QPointF(b.x()-l*math.cos(angle+d),b.y()-l*math.sin(angle+d)))
            else:
                for x,y in zip(ps,ps[1:]): p.drawLine(x,y)
    def paintEvent(self,e):
        p=QPainter(self);p.fillRect(self.rect(),Qt.black);p.setRenderHint(QPainter.Antialiasing)
        # Splash only before any video is loaded; switching clips stays black.
        if self.image.isNull() and getattr(self.window(),'source',None) is None: self.paint_splash(p)
        if not self.image.isNull(): self.draw(p,self.rect_image(),self.marks+([self.active] if self.active else []))
        box=self.selection_rect()
        if box is not None:
            p.setPen(QPen(QColor('#8db8ef'),1,Qt.DashLine));p.setBrush(Qt.NoBrush);p.drawRect(box)
            p.setPen(QPen(QColor('#3d7fd9'),1.5));p.setBrush(QColor('#ffffff'))
            for corner in self.handle_points(box):p.drawRect(QRectF(corner.x()-4,corner.y()-4,8,8))
            c=self.delete_center(box)
            p.setPen(QPen(QColor('#ffffff'),1.5));p.setBrush(QColor('#e5484d'));p.drawEllipse(c,9,9)
            p.setPen(QPen(QColor('#ffffff'),2,Qt.SolidLine,Qt.RoundCap))
            p.drawLine(c+QPointF(-3.5,-3.5),c+QPointF(3.5,3.5));p.drawLine(c+QPointF(3.5,-3.5),c+QPointF(-3.5,3.5))
        countdown = getattr(self, 'countdown', 0)
        if countdown:
            font = p.font()
            font.setBold(True)
            font.setPixelSize(max(48, min(120, self.height() // 5)))
            digit = QPainterPath()
            digit.addText(QPointF(), font, str(countdown))
            center = self.rect_image().center() - digit.boundingRect().center()
            digit.translate(center)
            p.strokePath(digit, QPen(QColor(0, 0, 0, 190), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.fillPath(digit, QColor('#f9fafb'))
    def paint_splash(self,p):
        # Empty-player splash: app icon beside the Cheer wordmark and product name.
        size=max(56,min(124,self.height()*.17,self.width()*.13))
        name=QFont(self.font());name.setBold(True);name.setPixelSize(round(size*.34))
        name_width=QFontMetricsF(name).horizontalAdvance('Review Studio Pro')
        logo=self.empty_logo.viewBoxF() if self.empty_logo.isValid() else QRectF(0,0,1,1)
        logo_height=size*.2;logo_width=logo_height*logo.width()/logo.height()
        gap=size*.2;total=size+gap+max(name_width,logo_width)
        x=(self.width()-total)/2;y=(self.height()-size)/2-size*.18
        if not self.empty_icon.isNull():p.drawImage(QRectF(x-size*.06,y-size*.06,size*1.12,size*1.12),self.empty_icon)
        text_x=x+size+gap
        if self.empty_logo.isValid():self.empty_logo.render(p,QRectF(text_x,y+size*.14,logo_width,logo_height))
        p.setFont(name);p.setPen(QColor('#f4f5f7'))
        p.drawText(QPointF(text_x,y+size*.8),'Review Studio Pro')
        info=QFont(self.font());info.setBold(False);info.setPixelSize(max(12,round(size*.13)))
        p.setFont(info);p.setPen(QColor('#a9adb6'))
        p.drawText(QRectF(0,y+size*1.25,self.width(),size*.3),Qt.AlignHCenter|Qt.AlignTop,f'Review Studio Pro  v{APP_VERSION}  by cheer')
    def mousePressEvent(self,e):
        if e.button()!=Qt.LeftButton:return
        if self.tool=='文字' and self.hit_delete(e.position()):
            self.delete_selected();return
        handle=self.hit_handle(e.position()) if self.tool=='文字' else None
        if handle is not None:
            index=self.selected;box=self.selection_rect();corners=self.handle_points(box)
            anchor_index=(handle+2)%4;anchor=QPointF(corners[anchor_index])
            distance=max(1.0,math.hypot(e.position().x()-anchor.x(),e.position().y()-anchor.y()))
            self.resizing=(index,anchor_index,anchor,float(self.marks[index][3]),[QPointF(v) for v in self.marks[index][1]],distance)
            self.drag_changed=False;return
        if self.image.isNull() or not self.rect_image().contains(e.position()): return
        self.window().player.pause();self.window().reviewing=True;self.window().position(round(self.window().frame_ms)); a=self.point(e)
        if self.tool=='橡皮擦':
            if self.marks:self.checkpoint();self.marks.pop();self.reset_selection();self.update()
            return
        self.reset_selection()
        label=''
        if self.tool=='文字':
            index=self.hit_text(e.position())
            if index is not None:
                self.selected=index;self.drag_origin=a;self.drag_points=[QPointF(v) for v in self.marks[index][1]];self.update();return
            label,ok=QInputDialog.getMultiLineText(self,'圖片文字標註','輸入要顯示在圖片上的文字（可換行）')
            if not ok or not label.strip():return
            self.checkpoint();self.marks.append((self.tool,[a,a],QColor(self.color),self.pen_width,label));self.selected=len(self.marks)-1;self.update();return
        self.active=(self.tool,[a,a],QColor(self.color),self.pen_width,label)
    def mouseDoubleClickEvent(self,e):
        if e.button()!=Qt.LeftButton or self.tool!='文字':return
        index=self.hit_text(e.position())
        if index is None:return
        self.drag_origin=None;self.drag_points=None
        kind,pts,color,width,label=self.marks[index]
        text,ok=QInputDialog.getMultiLineText(self,'編輯圖片文字','修改文字（可換行）',label)
        if ok and text.strip() and text!=label:
            self.checkpoint();self.marks[index]=(kind,pts,color,width,text)
        self.selected=index;self.update()
    def mouseMoveEvent(self,e):
        if getattr(self,'resizing',None):
            if not self.drag_changed:self.checkpoint();self.drag_changed=True
            self.resize_text(e.position());self.update();return
        if not e.buttons() and self.drag_origin is None and not self.active:
            handle=self.hit_handle(e.position()) if self.tool=='文字' else None
            if self.tool=='文字' and self.hit_delete(e.position()):self.setCursor(Qt.PointingHandCursor)
            elif handle is None:self.unsetCursor()
            else:self.setCursor(Qt.SizeFDiagCursor if handle in (0,2) else Qt.SizeBDiagCursor)
            return
        if self.drag_origin is not None and self.selected is not None:
            delta=self.point(e)-self.drag_origin
            if abs(delta.x())+abs(delta.y())<.0001:return
            if not self.drag_changed:self.checkpoint();self.drag_changed=True
            mark=self.marks[self.selected];origin=self.drag_points[0]
            delta=QPointF(max(-origin.x(),min(1-origin.x(),delta.x())),max(-origin.y(),min(1-origin.y(),delta.y())))
            self.marks[self.selected]=(mark[0],[v+delta for v in self.drag_points],mark[2],mark[3],mark[4]);self.update();return
        if self.active:
            pts=self.active[1]
            if self.tool=='畫筆':pts.append(self.point(e))
            else:pts[-1]=self.point(e)
            self.update()
    def mouseReleaseEvent(self,e):
        if e.button()!=Qt.LeftButton:return
        if getattr(self,'resizing',None):
            self.mouseMoveEvent(e);self.resizing=None;self.drag_changed=False;return
        if self.drag_origin is not None:
            self.mouseMoveEvent(e);self.drag_origin=None;self.drag_points=None;return
        if self.active:self.mouseMoveEvent(e);self.checkpoint();self.marks.append(self.active);self.active=None;self.update()
    def export(self):
        out=self.image.copy();p=QPainter(out);p.setRenderHint(QPainter.Antialiasing);self.draw(p,QRectF(out.rect()),self.marks);p.end();return out

class Studio(ReviewDock,RecordingMode,Updater,ProductionTools,PlayerFeatures,QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle(f'Review Studio Pro v{APP_VERSION} by cheer');self.resize(1100,800)
        self.setWindowIcon(QIcon(str(ASSETS / 'review-studio-icon.png')))
        self.settings=QSettings('ReviewStudio','Pro');self.source=None;self.folder=None;self.fps=0;self.frame_ms=0;self.exact=False;self.frame_index=None;self.decoder=None;self.iterator=None;self.pending=None;self.frame_cache={};self.reviewing=False
        self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.player.setAudioOutput(self.audio)
        self.sink=QVideoSink(self);self.player.setVideoSink(self.sink);self.sink.videoFrameChanged.connect(self.frame)
        self.canvas=Canvas();self.canvas.setFocusPolicy(Qt.StrongFocus);self.clock=QLabel('00:00:00.000');self.duration_clock=QLabel('00:00:00.000');self.path=QLabel('尚未選擇專案');self.note=QPlainTextEdit();self.note.setPlaceholderText('輸入修改意見（支援中文）');self.note.setMaximumHeight(100)
        self.slider=QSlider(Qt.Horizontal)
        self.slider.setTracking(False)
        self.scrub_timer=QTimer(self)
        self.scrub_timer.setSingleShot(True)
        self.scrub_timer.setInterval(65)
        self.scrub_timer.timeout.connect(self.seek_to_slider)
        self.slider.sliderMoved.connect(self.schedule_scrub)
        self.slider.sliderReleased.connect(self.seek_to_slider)
        self.slider.actionTriggered.connect(self.timeline_action)
        self.player.durationChanged.connect(lambda n:self.slider.setMaximum(min(n,2147483647)))
        self.player.positionChanged.connect(self.position)
        w=QWidget();self.setCentralWidget(w);v=QVBoxLayout(w)
        v.setContentsMargins(14,10,14,10)
        v.setSpacing(8)
        header=QHBoxLayout()
        self.media_name=QLabel();self.media_name.setObjectName('mediaName')
        self.media_name.setTextFormat(Qt.PlainText)
        self.media_name.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        header.addWidget(self.media_name,1);v.addLayout(header)
        self.media_name.hide()
        self.player_surface=QWidget()
        surface=QVBoxLayout(self.player_surface);surface.setContentsMargins(0,0,0,0);surface.setSpacing(6)
        surface.addWidget(self.canvas,1)
        self.transport=TransportOverlay(self.canvas,self.player)
        self.work_panel=QWidget();self.work_panel.setObjectName('reviewPanel')
        self.work_split=QSplitter(Qt.Vertical)
        self.work_split.setHandleWidth(8);self.work_split.setChildrenCollapsible(False)
        self.work_split.addWidget(self.player_surface);self.work_split.addWidget(self.work_panel)
        self.work_split.setStretchFactor(0,1);v.addWidget(self.work_split,1)
        self.history_dock=QDockWidget('修改紀錄',self)
        self.history_list=QListWidget()
        self.history_list.setWordWrap(True)
        self.history_list.itemDoubleClicked.connect(self.jump_history)
        self.history_dock.setWidget(self.history_list)
        self.addDockWidget(Qt.RightDockWidgetArea,self.history_dock)
        self.history_dock.hide()
        self.setup_player_features()
        self.setup_production_tools()
        self.setup_review_dock()
        self.setup_recording_mode()
        self.app_version=APP_VERSION
        self.setup_updater()
        self.setStyleSheet("""
            QWidget { background: #15171c; color: #ecedf1; font-size: 13px; }
            QMenuBar { background: #15171c; color: #dfe2e8; font-size: 14px; padding: 3px 6px; }
            QMenuBar::item { background: transparent; color: #dfe2e8; padding: 6px 12px; border-radius: 6px; }
            QMenuBar::item:selected { background: #2e323c; color: #ffffff; }
            QMenuBar::item:pressed { background: #3b3d45; color: #ffffff; }
            QMenu { background: #2a2b30; color: #ececef; font-size: 14px; border: 1px solid #3d3f47; border-radius: 10px; padding: 5px; }
            QMenu::item { background: transparent; color: #ececef; padding: 7px 30px 7px 14px; margin: 1px 0; border-radius: 6px; }
            QMenu::item:selected { background: #3b3d45; color: #ffffff; }
            QMenu::item:disabled { color: #6c7280; }
            QMenu::separator { height: 1px; background: #3d3f47; margin: 5px 8px; }
            QMenu::indicator { width: 14px; height: 14px; left: 6px; }
            QMenu::right-arrow { width: 10px; height: 10px; right: 8px; }
            QComboBox QAbstractItemView { background: #2a2b30; color: #eceef2; border: 1px solid #3d3f47; selection-background-color: #3b3d45; selection-color: #ffffff; outline: 0; padding: 4px; }
            QComboBoxPrivateContainer { background: #2a2b30; border: 1px solid #3d3f47; }
            QToolTip { background: #2a2b30; color: #ececef; border: 1px solid #3d3f47; border-radius: 6px; padding: 5px 8px; font-size: 13px; }
            QWidget#reviewPanel, QDockWidget { background: #202229; }
            QWidget#reviewPanel { border-radius: 9px; }
            QDockWidget::title { background: #22242b; padding: 6px; }
            QLabel#mediaName { color: #d7dae2; font-size: 14px; font-weight: 600; }
            QPushButton#primaryAction { background: #e4e7ed; color: #17191f; }
            QPushButton#primaryAction:hover { background: #ffffff; }
            QToolButton { background: transparent; border: none; border-radius: 6px; padding: 4px; }
            QToolButton:hover { background: #354153; }
            QToolButton:checked { background: #304666; }
            QToolButton:disabled { color: #687586; }
            QListWidget { background: #1b1d23; border: 0; outline: none; padding: 4px; }
            QListWidget::item { padding: 6px 8px; border-radius: 7px; color: #c9ccd3; }
            QListWidget::item:hover { background: #262930; }
            QListWidget::item:selected { background: #31353e; color: #ffffff; }
            QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 1px 2px 0; }
            QScrollBar::handle:vertical { background: #3f434c; min-height: 36px; border-radius: 4px; margin: 0 2px; }
            QScrollBar::handle:vertical:hover { background: #5a5f6b; }
            QScrollBar:horizontal { background: transparent; height: 10px; margin: 0 2px 1px 2px; }
            QScrollBar::handle:horizontal { background: #3f434c; min-width: 36px; border-radius: 4px; margin: 2px 0; }
            QScrollBar::handle:horizontal:hover { background: #5a5f6b; }
            QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: none; background: none; }
            QScrollBar::add-page, QScrollBar::sub-page { background: none; }
            QPushButton { background: #30323b; border: 1px solid #393c47; border-radius: 7px; padding: 6px 10px; }
            QPushButton:hover { background: #3b3e49; }
            QPushButton:pressed { background: #26374b; }
            QPlainTextEdit, QComboBox, QSpinBox { background: #151a21; border: 1px solid #505b69; border-radius: 4px; padding: 5px; }
            QSlider::groove:horizontal { height: 4px; background: #444750; border-radius: 2px; }
            QSlider::sub-page:horizontal { background: #a6adb9; border-radius: 2px; }
            QSlider::handle:horizontal { background: #edf0f5; width: 12px; margin: -4px 0; border-radius: 6px; }
        """)
        self.player.errorOccurred.connect(lambda e,s:QMessageBox.warning(self,'播放錯誤',s))
        # Rounded popup menus: frameless + translucent so the corners are clean.
        for menu in self.findChildren(QMenu):
            menu.setWindowFlags(menu.windowFlags()|Qt.FramelessWindowHint|Qt.NoDropShadowWindowHint)
            menu.setAttribute(Qt.WA_TranslucentBackground)
    def open(self):
        paths,_=QFileDialog.getOpenFileNames(self,'開啟影片（可多選）','',self.video_filter)
        if paths:self.add_media(paths,play=True)
    def load_source(self,p):
        p=str(Path(p).expanduser().resolve())
        if not Path(p).is_file():
            QMessageBox.warning(self,'找不到影片',p);return
        self.track_media(p)
        self.player.stop();self.close_decoder();self.frame_cache.clear();self.reviewing=False;self.exact=False;self.frame_ms=0;self.frame_index=None;self.source=Path(p);self.folder=Path(self.settings.value('folders/'+str(p),str(self.source.parent)));self.path.setText(str(self.folder));self.clear();self.note.clear();self.canvas.image=QImage();self.fps=0;self.player.setSource(QUrl.fromLocalFile(str(p)));self.player.play();self.canvas.setFocus();self.refresh_history();self.position(0)
    def frame(self,f):
        if self.exact or self.reviewing or not f.isValid():return
        im=f.toImage()
        if im.isNull():return
        self.canvas.image=im;self.frame_ms=f.startTime()/1000 if f.startTime()>=0 else self.player.position()
        if f.endTime()>f.startTime()>=0:self.fps=1000000/(f.endTime()-f.startTime())
        self.canvas.update();self.position(self.player.position())
    def position(self,n):
        if self.exact or self.reviewing:n=round(self.frame_ms)
        if not self.slider.isSliderDown():self.slider.setValue(n)
        if self.exact:n=round(self.frame_ms)
        name=self.source.name if self.source else ''
        self.media_name.setText(name+('  ·  審片' if self.reviewing else ''))
        self.media_name.setVisible(bool(name))
        self.media_name.setToolTip(name)
        self.clock.setText(self.tc(n))
        self.duration_clock.setText(self.tc(self.player.duration()))
        self.clock.setToolTip(f'估計 {self.fps:.2f} FPS' if self.fps else '')
    @staticmethod
    def tc(n):
        n=max(0,int(n));return f'{n//3600000:02}:{n//60000%60:02}:{n//1000%60:02}.{n%1000:03}'
    def close_decoder(self):
        try:
            if self.decoder:self.decoder.close()
        finally:
            self.decoder=None;self.iterator=None;self.pending=None
            handle=getattr(self,'decoder_input',None)
            if handle:handle.close()
            self.decoder_input=None
    def open_decoder(self):
        # Read through Python's Unicode-aware file API. Old MOV metadata may
        # contain Big5/other legacy bytes; these must not break frame decoding.
        self.decoder_input=self.source.open('rb')
        try:self.decoder=av.open(self.decoder_input,metadata_errors='replace')
        except Exception:
            self.decoder_input.close();self.decoder_input=None;raise
        return self.decoder
    def seek(self,n):
        self.close_decoder();self.reviewing=False;self.exact=False;self.clear();self.player.setPosition(n)
    def timeline_action(self,action):
        if action!=QSlider.SliderMove and not self.slider.isSliderDown():
            self.seek(self.slider.sliderPosition())
    def schedule_scrub(self,_position):
        if not self.scrub_timer.isActive():
            self.scrub_timer.start()
    def seek_to_slider(self):
        self.scrub_timer.stop()
        self.seek(self.slider.sliderPosition())
    def step(self,d):
        if not self.source:return
        self.player.pause()
        try:
            target=self.frame_ms
            cached=self.frame_cache.get((round(target,3),d))
            if cached is not None:
                self.canvas.image,self.frame_ms,self.frame_index=cached;self.exact=True;self.clear();self.canvas.update();self.position(round(self.frame_ms));return
            # Seek to a preceding keyframe, then decode in presentation order.
            # Fall back to decoding from the beginning when seeking is unsupported
            # or the seek did not expose a preceding frame.
            self.close_decoder()
            self.open_decoder()
            stream=self.decoder.streams.video[0]
            origin=stream.start_time or 0
            chosen=None;index=None
            for use_seek in (True,False):
                if use_seek:
                    try:
                        offset=origin+int(max(0,target-2000)/1000/float(stream.time_base))
                        self.decoder.seek(offset,stream=stream,backward=True,any_frame=False)
                    except Exception:
                        continue
                else:
                    self.close_decoder()
                    self.open_decoder()
                    stream=self.decoder.streams.video[0]
                    origin=stream.start_time or 0
                previous=None;previous_index=None;chosen=None;index=None
                for i,frame in enumerate(self.decoder.decode(stream)):
                    if frame.pts is None:continue
                    ms=float((frame.pts-origin)*stream.time_base)*1000
                    if d>0 and ms>target+0.5:
                        if not use_seek or previous is not None:
                            chosen=frame;index=None if use_seek else i
                        break
                    if d<0 and ms>=target-0.5:
                        chosen=previous;index=previous_index;break
                    previous=frame;previous_index=None if use_seek else i
                if chosen is not None:break
                if not use_seek and d<0 and previous is not None:
                    last_ms=float((previous.pts-origin)*stream.time_base)*1000
                    if last_ms<target-0.5:chosen=previous;index=previous_index
            if chosen is None:return
            arr=chosen.to_ndarray(format='rgb24')
            h,w,_=arr.shape
            self.exact=True;self.clear()
            self.canvas.image=QImage(arr.data,w,h,arr.strides[0],QImage.Format_RGB888).copy()
            self.frame_ms=float((chosen.pts-origin)*stream.time_base)*1000
            self.frame_index=index
            if len(self.frame_cache)>=24:self.frame_cache.clear()
            self.frame_cache[(round(target,3),d)]=(self.canvas.image,self.frame_ms,index)
            self.canvas.update();self.position(round(self.frame_ms))
        except Exception as e:QMessageBox.warning(self,'逐格解碼失敗',str(e))
        finally:self.close_decoder()

    def toggle(self):
        if self.player.playbackState()==QMediaPlayer.PlayingState:self.player.pause()
        else:
            if self.exact or self.reviewing:self.player.setPosition(round(self.frame_ms));self.exact=False
            self.reviewing=False;self.clear();self.player.play();self.canvas.setFocus();self.position(self.player.position())
    def begin_review(self):
        if not self.source or self.canvas.image.isNull():return
        self.enter_review_mode()
        self.player.pause();self.reviewing=True;self.canvas.setFocus();self.position(round(self.frame_ms))
    def color(self):
        c=QColorDialog.getColor(self.canvas.color,self)
        if c.isValid():self.canvas.color=c
    def undo(self):
        self.canvas.undo_action()
    def redo(self):
        self.canvas.redo_action()
    def clear(self):self.canvas.marks.clear();self.canvas.redo.clear();self.canvas.history.clear();self.canvas.reset_selection();self.canvas.update()
    def choose(self):
        p=QFileDialog.getExistingDirectory(self,'選擇專案資料夾',str(self.folder or Path.home()))
        if p:
            self.folder=Path(p);self.path.setText(p)
            if self.source:self.settings.setValue('folders/'+str(self.source),p)
            self.refresh_history()
    def records(self):return self.folder/(self.source.stem+'_修改註解.txt')
    def save(self):
        if not self.source or self.canvas.image.isNull():return
        self.player.pause();self.reviewing=True;self.position(round(self.frame_ms))
        try:
            self.folder.mkdir(parents=True,exist_ok=True)
            tc=self.tc(self.frame_ms);base=self.source.stem+'_'+tc.replace(':','-')+'_'+uuid.uuid4().hex[:8];img=base+'.png'
            if not self.canvas.export().save(str(self.folder/img)):raise IOError('PNG 儲存失敗')
            note=self.note.toPlainText() or '請參考畫面標示'
            with (self.folder/(self.source.stem+'_修改註解.txt')).open('a',encoding='utf8') as f:f.write(f'[{tc}] {note}\n圖片：{img}\n\n')
            self.settings.setValue('folders/'+str(self.source),str(self.folder));self.refresh_history();QMessageBox.information(self,'完成','已儲存修改紀錄；畫面標註與意見已保留，可繼續編輯或手動清除。')
        except Exception as e:QMessageBox.warning(self,'儲存失敗（可能留下部分檔案）',str(e))
    def history(self):
        self.history_dock.show()
        self.refresh_history()
    def refresh_history(self):
        self.history_list.clear()
        if not self.source or not self.folder:return
        try:
            if not self.records().exists():return
            pattern=r'^\[([0-9]+:[0-9]+:[0-9]+\.[0-9]+)\] ([\s\S]*?)\n圖片：([^\n]+)' + chr(36)
            for m in re.finditer(pattern,self.records().read_text(encoding='utf8'),re.M):
                t,note,img=m.groups()
                h,mi,s=map(float,t.split(':'))
                item=QListWidgetItem(t+'  '+note[:100])
                item.setToolTip(note)
                item.setData(Qt.UserRole,round((h*3600+mi*60+s)*1000))
                self.history_list.addItem(item)
        except Exception as e:
            self.history_list.addItem('讀取失敗：'+str(e))
    def jump_history(self,item):
        ms=item.data(Qt.UserRole)
        if ms is not None:
            self.player.pause();self.seek(ms);self.canvas.setFocus()
    def closeEvent(self,event):
        if not self.production_can_close():
            event.ignore()
            return
        self.close_player_features()
        self.player.stop();self.player.setSource(QUrl());self.close_decoder();super().closeEvent(event)
class FileOpenHandler(QObject):
    """macOS sends 'open this file' (Finder double-click / Open With) as an event,
    not as a command-line argument. Queue files until the window exists."""
    def __init__(self):
        super().__init__();self.window=None;self.pending=[]
    def eventFilter(self,watched,event):
        if event.type()==QEvent.FileOpen:
            path=event.file() or event.url().toLocalFile()
            if path:self.open_paths([path])
            return True
        return False
    def attach(self,window):
        self.window=window;paths,self.pending=self.pending,[];self.open_paths(paths)
    def open_paths(self,paths):
        if self.window is None:self.pending.extend(paths);return
        files=[p for p in paths if Path(p).is_dir() or Path(p).suffix.lower() in self.window.video_extensions]
        if not files:return
        added=[]
        for p in files:
            added+=self.window.add_folder(p,play=False) if Path(p).is_dir() else self.window.add_media([p])
        if added:self.window.load_source(added[0])
        self.window.showNormal();self.window.raise_();self.window.activateWindow()

if __name__=='__main__':
    if sys.platform == 'win32':
        from ctypes import windll

        windll.shell32.SetCurrentProcessExplicitAppUserModelID('Cheer.ReviewStudioPro')
    app=QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(ASSETS / 'review-studio-icon.png')))
    file_opener=FileOpenHandler();app.installEventFilter(file_opener)
    w=Studio()
    w.show()
    file_opener.attach(w)
    if '--smoke-test' in sys.argv:
        assert not w.canvas.empty_icon.isNull(), 'Review Studio splash icon missing from bundle'
        assert not w.windowIcon().isNull(), 'Review Studio app icon missing from bundle'
        assert w.canvas.empty_logo.isValid(), 'Cheer welcome logo missing from bundle'
        from PySide6.QtNetwork import QSslSocket
        assert QSslSocket.supportsSsl(), 'TLS backend missing: online update cannot reach GitHub'
        import subprocess
        from imageio_ffmpeg import get_ffmpeg_exe
        subprocess.run([get_ffmpeg_exe(), '-version'], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        # PyAV loads NumPy dynamically; verify it also works inside the bundle.
        pixels=av.VideoFrame(16,16,'rgb24').to_ndarray(format='rgb24')
        assert pixels.shape==(16,16,3)
        w.canvas.image=QImage(pixels.data,16,16,pixels.strides[0],QImage.Format_RGB888).copy()
        assert not w.canvas.export().isNull()
        QTimer.singleShot(500,app.quit)
    sys.exit(app.exec())
