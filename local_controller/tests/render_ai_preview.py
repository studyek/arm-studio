"""Render this application's own native window without connecting hardware."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PyQt5.QtCore import QTimer,QSettings
from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QFontDatabase
import native_app
from app.robot import Robot
ROOT=Path(__file__).resolve().parents[1]
app=QApplication([]);app.setStyle('Fusion');app.setStyleSheet(native_app.STYLE)
native_app.QSettings=lambda *args:QSettings(str(ROOT/'data/render.ini'),QSettings.IniFormat)
native_app.MainWindow.find_ports=lambda self:None
r=Robot();r.action('demo',{'enabled':True});r.action('demo_scene',{});r.action('preview',{})
w=native_app.MainWindow(r);w.resize(1280,1000);w.tabs.setCurrentIndex(1);w.show()
def capture():
 out=ROOT/'docs';out.mkdir(exist_ok=True);w.grab().save(str(out/'ai_native_preview.png'))
 scroll=w.tabs.widget(1);scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
 QTimer.singleShot(300,finish)
def finish():
 w.grab().save(str(ROOT/'docs/ai_native_controls.png'))
 print(json.dumps({'fonts':len(QFontDatabase().families()),'tabs':w.tabs.count(),'objects':len(r.objects),'stages':len(r.plan),'connected':bool(r.link),'armed':r.status()['armed']}))
 w.timer.stop();w.camera_timer.stop();r.close();w.pool.waitForDone(5000);w.hide();app.quit()
QTimer.singleShot(1200,capture)
app.exec_()
