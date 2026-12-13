import os,sys,time
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pytest
from PyQt5.QtCore import Qt,QSettings
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication
import native_app
from app.robot import Robot

@pytest.fixture(scope='session')
def qt():
 app=QApplication.instance() or QApplication([]);app.setStyle('Fusion');app.setStyleSheet(native_app.STYLE);app.setQuitOnLastWindowClosed(False)
 return app

def wait_until(fn,timeout=4000):
 deadline=time.monotonic()+timeout/1000
 while time.monotonic()<deadline:
  QApplication.processEvents()
  if fn():return
  QTest.qWait(20)
 raise AssertionError('Timed out waiting for UI state')

@pytest.fixture
def window(qt,monkeypatch,tmp_path):
 monkeypatch.setattr(native_app.MainWindow,'find_ports',lambda self:None)
 monkeypatch.setattr(native_app,'QSettings',lambda *args:QSettings(str(tmp_path/'test.ini'),QSettings.IniFormat))
 r=Robot();monkeypatch.setattr(r,'persist_config',lambda:None)
 w=native_app.MainWindow(r);w.show();QTest.qWait(50)
 yield w
 r.cancel.set();r.close();w.timer.stop();w.camera_timer.stop();w.pool.waitForDone(5000);w.hide();w.deleteLater();qt.processEvents()

def test_startup_does_not_connect_or_move(window,monkeypatch):
 import webbrowser,urllib.request
 monkeypatch.setattr(webbrowser,'open',lambda *_:pytest.fail('Opened web browser'))
 monkeypatch.setattr(urllib.request,'urlopen',lambda *_:pytest.fail('Used HTTP control server'))
 QTest.qWait(250);window.refresh()
 assert not window.robot.link and not window.robot.running and window.state['armed']==0
 assert not window.minus.isEnabled() and not window.goto.isEnabled()
 assert window.joint.currentIndex()==5 and window.tabs.count()==4

def test_slider_only_selects_target(window,monkeypatch):
 calls=[];original=window.robot.action
 monkeypatch.setattr(window.robot,'action',lambda name,p:(calls.append(name),original(name,p))[1])
 window.slider.setValue(120);QTest.qWait(100)
 assert window.target.value()==120 and window.robot.angles()[5]==90 and not calls

def test_simulated_move_and_stop_through_buttons(window):
 QTest.mouseClick(window.demo,Qt.LeftButton);wait_until(lambda:window.robot.demo and not window.command_busy)
 window.step.setCurrentIndex(2);assert '+ 10' in window.plus.text()
 QTest.mouseClick(window.plus,Qt.LeftButton);wait_until(lambda:window.robot.angles()[5]==100 and not window.robot.running and window.goto.isEnabled())
 window.target.setValue(170);QTest.mouseClick(window.goto,Qt.LeftButton);wait_until(lambda:window.robot.running)
 window.stop();wait_until(lambda:not window.robot.running)
 assert window.robot.angles()[5]<170 and window.robot.cancel.is_set()

def test_wrong_com_does_not_freeze_event_loop(window,monkeypatch):
 def failed(name,p):time.sleep(.5);raise RuntimeError('COM test unavailable')
 monkeypatch.setattr(window.robot,'action',failed)
 window.ports.addItem('COM_TEST','COM_TEST');window.connect()
 assert window.command_busy
 window.tabs.setCurrentIndex(3);QTest.qWait(100)
 assert window.tabs.currentIndex()==3 and window.command_busy
 wait_until(lambda:not window.command_busy)
 assert 'COM test unavailable' in window.banner.text()

def test_chart_and_camera_render_without_hardware(window):
 window.robot.action('demo',{'enabled':True});window.tabs.setCurrentIndex(1);wait_until(lambda:window.camera_pixmap is not None)
 window.tabs.setCurrentIndex(2);window.refresh();QTest.qWait(50)
 assert len(window.plots)==4 and not window.grab().isNull()

def test_initial_channel_does_not_reset_other_angles(window,monkeypatch):
 window.robot.action('demo',{'enabled':True});window.robot.demo_angles=[11,22,33,44,55,66]
 monkeypatch.setattr(window,'confirm',lambda *args:True)
 window.initial.setValue(80);window.arm_output();wait_until(lambda:not window.command_busy)
 assert window.robot.angles()==[11,22,33,44,55,80]

def test_invalid_settings_preserves_active_config(window):
 window.limit_rows[5][0].setValue(160);window.limit_rows[5][1].setValue(100)
 window.apply_settings();wait_until(lambda:not window.command_busy)
 assert window.robot.config['servo'][5]['min_deg']==0
 assert window.banner.text()


def test_shutdown_disables_output_before_exit(window,qt,monkeypatch):
 events=[]
 class Link:
  alive=True;mask=32;halted=False;angles=[90]*6
  def stop(self):events.append('stop')
  def off(self):events.append('off');self.mask=0
  def close(self):events.append('close');self.alive=False
 window.robot.link=Link();window.refresh()
 monkeypatch.setattr(window,'confirm',lambda *args:True)
 monkeypatch.setattr(qt,'quit',lambda:events.append('quit'))
 window.close();wait_until(lambda:'quit' in events)
 assert events[:3]==['stop','off','close']


def test_close_cancel_keeps_window_open(window,monkeypatch):
 class Link:
  alive=True;mask=32;halted=False;angles=[90]*6
  def close(self):self.alive=False
 window.robot.link=Link();window.refresh();monkeypatch.setattr(window,'confirm',lambda *args:False)
 window.close()
 assert window.isVisible() and not window.closing

def test_settings_range_updates_target_controls(window):
 window.robot.config['servo'][5].update(min_deg=50,max_deg=120,initial_deg=90)
 window.refresh()
 assert window.slider.minimum()==50 and window.slider.maximum()==120
 window.target.setValue(160)
 assert window.target.value()==120

def test_ai_preview_and_demo_cycle_from_native_buttons(window,tmp_path):
 window.robot.trial_path=tmp_path/'trials.jsonl'
 QTest.mouseClick(window.demo,Qt.LeftButton);wait_until(lambda:window.robot.demo and not window.command_busy)
 window.tabs.setCurrentIndex(1);window.command('demo_scene');wait_until(lambda:not window.command_busy)
 window.robot.config['automation']['settle_s']=.1;window.refresh()
 assert window.objects_table.rowCount()==1
 QTest.mouseClick(window.preview_button,Qt.LeftButton);wait_until(lambda:not window.command_busy)
 assert 'S5A40' in window.plan_text.toPlainText() and not window.robot.running
 QTest.mouseClick(window.auto_run,Qt.LeftButton);wait_until(lambda:window.robot.running)
 wait_until(lambda:not window.robot.running,5000)
 assert window.robot.history[-1]['result']=='demo'
 assert window.robot.counts['pencil']==0 and not window.robot.link
