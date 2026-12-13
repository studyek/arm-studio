"""Native PyQt5 app using the repository controller directly, without HTTP."""
import copy,json,math,os,sys,threading,time,traceback,uuid
from pathlib import Path
from PyQt5.QtCore import Qt,QObject,QRunnable,QThreadPool,QTimer,pyqtSignal,pyqtSlot,QSettings
from PyQt5.QtGui import QColor,QIcon,QFont,QImage,QPainter,QPen,QPixmap,QKeySequence
from PyQt5.QtWidgets import QApplication,QMainWindow,QWidget,QFrame,QLabel,QPushButton,QComboBox,QSpinBox,QSlider,QCheckBox,QLineEdit,QPlainTextEdit,QTextBrowser,QTabWidget,QHBoxLayout,QVBoxLayout,QGridLayout,QGroupBox,QScrollArea,QMessageBox,QDialog,QDialogButtonBox,QFileDialog,QToolTip,QShortcut
from PyQt5.QtNetwork import QLocalServer,QLocalSocket
from serial.tools import list_ports
from app.robot import Robot,NAMES
from auto_ui import AutoUI
ROOT=Path(__file__).resolve().parent
REPO=ROOT.parent
COLORS=['#0d9488','#7c3aed','#e69b21','#e85c79','#2385d7','#596579']
STYLE='''
*{font-family:"Segoe UI";font-size:13px} QMainWindow,QWidget#Main{background:#f1f5f7;color:#233c49}
QLabel#Title{font-size:26px;font-weight:700;color:#163d47} QLabel#Muted{color:#6a818d} QLabel#Angle{font-size:44px;font-weight:700;color:#087f78}
QGroupBox{background:white;border:1px solid #dbe6ea;border-radius:12px;margin-top:12px;padding:18px 12px 12px;font-weight:600}QGroupBox::title{subcontrol-origin:margin;left:14px;padding:0 4px}
QPushButton{background:white;color:#2b4956;border:1px solid #ccdce2;border-radius:8px;padding:10px 16px;font-weight:600}QPushButton:hover{background:#e5f0f2}QPushButton:disabled{background:#edf2f4;color:#a3b1b8;border-color:#e1e8eb}
QPushButton#Primary{background:#087f78;color:white;border-color:#087f78}QPushButton#Primary:hover{background:#056d67}QPushButton#Primary:disabled{background:#cadeda;color:#7e9e98;border-color:#cadeda}
QPushButton#Stop{background:#bb3f48;color:white;border:0;font-size:15px;padding:13px 28px}QPushButton#Jog{font-size:24px;padding:14px}
QComboBox,QSpinBox,QLineEdit,QPlainTextEdit{background:white;color:#24414d;border:1px solid #cadbe2;border-radius:7px;padding:8px;selection-background-color:#bce3db}QComboBox QAbstractItemView{background:white;selection-background-color:#d7eee7}
QCheckBox{spacing:8px}QSlider::groove:horizontal{height:7px;background:#dce7ea;border-radius:3px}QSlider::sub-page:horizontal{background:#66b8ad}QSlider::handle:horizontal{background:#087f78;width:18px;margin:-6px 0;border-radius:9px}
QTabWidget::pane{border:0}QTabBar::tab{background:#e5ecef;color:#5c7481;padding:12px 20px;margin-right:5px;border-top-left-radius:8px;border-top-right-radius:8px}QTabBar::tab:selected{background:#087f78;color:white}
QLabel#Banner{background:#fff0da;color:#805a29;border:1px solid #ead1ac;border-radius:8px;padding:12px}QLabel#Badge{background:#e0eeeb;color:#32665d;border-radius:14px;padding:8px 16px}QStatusBar{background:white;color:#667e89}QTextBrowser{background:white;border:1px solid #dbe6ea;padding:12px}QToolTip{background:#183a46;color:white;padding:8px}
'''
def label(text='',name=None):
 w=QLabel(text);w.setWordWrap(True)
 if name:w.setObjectName(name)
 return w
def button(text,fn=None,name=None):
 w=QPushButton(text)
 if fn:w.clicked.connect(fn)
 if name:w.setObjectName(name)
 return w
class Signals(QObject):done=pyqtSignal(str,str,object,str)
class Job(QRunnable):
 def __init__(self,kind,fn):super().__init__();self.kind=kind;self.fn=fn;self.id=uuid.uuid4().hex;self.signals=Signals()
 def run(self):
  try:self.signals.done.emit(self.id,self.kind,self.fn(),'')
  except Exception as exc:self.signals.done.emit(self.id,self.kind,None,str(exc))
class Plot(QWidget):
 def __init__(self,title):
  super().__init__();self.title=title;self.series=[];self.labels=[];self.bars=False;self.hover=-1;self.setMinimumSize(280,195);self.setMouseTracking(True)
 def set_data(self,series,labels=None,bars=False):self.series=series;self.labels=labels or [];self.bars=bars;self.update()
 def paintEvent(self,event):
  p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);p.fillRect(self.rect(),QColor('white'));p.setPen(QColor('#264857'));p.setFont(QFont('Segoe UI',10,QFont.DemiBold));p.drawText(14,23,self.title)
  values=[v for _,arr in self.series for v in arr if math.isfinite(v)]
  if not values:p.setPen(QColor('#91a3ad'));p.drawText(self.rect(),Qt.AlignCenter,'Chưa có dữ liệu');p.end();return
  left,top,right,bottom=42,43,self.width()-16,self.height()-48;lo=min(0,min(values));hi=max(1,max(values));span=hi-lo;p.setFont(QFont('Segoe UI',8))
  for i in range(4):
   y=top+(bottom-top)*i/3;p.setPen(QColor('#e7eef1'));p.drawLine(left,int(y),right,int(y));p.setPen(QColor('#899ea9'));p.drawText(3,int(y)+4,f'{hi-span*i/3:.0f}')
  for k,(name,arr) in enumerate(self.series):
   color=QColor(COLORS[k%6]);p.setPen(QPen(color,2));points=[(left+i*(right-left)/max(1,len(arr)-1),bottom-(v-lo)/span*(bottom-top)) for i,v in enumerate(arr)]
   if self.bars:
    n=max(1,len(arr));bw=(right-left)/n*.4
    for i,v in enumerate(arr):
     x=left+(i+.5)*(right-left)/n;y=bottom-(v-lo)/span*(bottom-top);p.fillRect(int(x-bw/2),int(y),int(bw),max(1,int(bottom-y)),color);p.drawText(int(x-30),bottom+15,60,14,Qt.AlignCenter,self.labels[i])
   else:
    for a,b in zip(points,points[1:]):p.drawLine(int(a[0]),int(a[1]),int(b[0]),int(b[1]))
    if len(points)==1:p.drawEllipse(int(points[0][0])-2,int(points[0][1])-2,4,4)
   p.setPen(color);p.drawText(left+(k%3)*int((right-left)/3),self.height()-22+(k//3)*12,name)
  count=max((len(a) for _,a in self.series),default=0)
  if 0<=self.hover<count and not self.bars:
   x=left+self.hover*(right-left)/max(1,count-1);p.setPen(QPen(QColor('#9fb8c2'),1,Qt.DashLine));p.drawLine(int(x),top,int(x),bottom)
  p.end()
 def mouseMoveEvent(self,event):
  count=max((len(a) for _,a in self.series),default=0)
  if count and not self.bars:
   self.hover=max(0,min(count-1,round((event.x()-42)/max(1,self.width()-58)*(count-1))));QToolTip.showText(event.globalPos(),'\n'.join(f'{n}: {a[min(self.hover,len(a)-1)]:.1f}' for n,a in self.series if a),self);self.update()
 def leaveEvent(self,event):self.hover=-1;QToolTip.hideText();self.update()
class MainWindow(QMainWindow):
 build_auto_panel=AutoUI.build_auto_panel
 run_auto=AutoUI.run_auto
 refresh_auto=AutoUI.refresh_auto
 calibration_dialog=AutoUI.calibration_dialog
 automation_dialog=AutoUI.automation_dialog
 def __init__(self,robot=None):
  super().__init__();self.robot=robot or Robot();self.state=None;self.jobs={};self.command_busy=False;self.image_busy=False;self.closing=False;self.last_log='';self.camera_pixmap=None;self.action_lock=threading.Lock()
  self.pool=QThreadPool(self);self.pool.setMaxThreadCount(4);self.settings=QSettings('LocalRobot','ArmStudio');self.setWindowTitle('Arm Studio — Điều khiển robot');self.resize(1120,800);self.setMinimumSize(940,680);self.build_ui()
  self.timer=QTimer(self);self.timer.timeout.connect(self.refresh);self.timer.start(150);self.camera_timer=QTimer(self);self.camera_timer.timeout.connect(self.refresh_camera);self.camera_timer.start(700)
  self.shortcut=QShortcut(QKeySequence('Escape'),self);self.shortcut.activated.connect(self.stop);self.restoreGeometry(self.settings.value('geometry',b''));self.refresh();self.find_ports()
 def card(self,title):g=QGroupBox(title);l=QVBoxLayout(g);l.setSpacing(12);return g,l
 def build_ui(self):
  root=QWidget();root.setObjectName('Main');self.setCentralWidget(root);layout=QVBoxLayout(root);layout.setContentsMargins(24,20,24,12);layout.setSpacing(14)
  top=QHBoxLayout();heading=QVBoxLayout();heading.addWidget(label('Arm Studio','Title'));heading.addWidget(label('Điều khiển robot trên máy tính','Muted'));top.addLayout(heading,1);self.demo=QCheckBox('Mô phỏng');self.demo.toggled.connect(self.change_demo);top.addWidget(self.demo);self.badge=label('Chưa kết nối','Badge');top.addWidget(self.badge);top.addWidget(button('■  DỪNG',self.stop,'Stop'));layout.addLayout(top)
  self.banner=label('','Banner');self.banner.hide();layout.addWidget(self.banner);self.tabs=QTabWidget();layout.addWidget(self.tabs,1);self.tabs.addTab(self.control_page(),'Điều khiển');self.tabs.addTab(self.camera_page(),'Camera & AI');self.tabs.addTab(self.charts_page(),'Đồ thị & nhật ký');self.tabs.addTab(self.settings_page(),'Thiết lập');self.tabs.currentChanged.connect(self.refresh_camera)
  self.statusBar().showMessage('Ứng dụng cục bộ · đầu ra đang tắt')
 def control_page(self):
  page=QWidget();layout=QVBoxLayout(page);layout.setContentsMargins(0,12,0,0);connection,cl=self.card('Kết nối Arduino UNO');row=QHBoxLayout();self.ports=QComboBox();self.ports.setMinimumWidth(220);row.addWidget(self.ports,1);self.rescan=button('Tìm cổng',self.find_ports);row.addWidget(self.rescan);self.connect_button=button('Kết nối',self.connect,'Primary');row.addWidget(self.connect_button);self.disconnect_button=button('Ngắt kết nối',self.disconnect);row.addWidget(self.disconnect_button);cl.addLayout(row);layout.addWidget(connection)
  split=QHBoxLayout();left,ll=self.card('Di chuyển khớp');right,rl=self.card('Kẹp vật');split.addWidget(left,3);split.addWidget(right,2);layout.addLayout(split,1)
  ll.setSpacing(6);select=QHBoxLayout();select.addWidget(label('Khớp'));self.joint=QComboBox();self.joint.addItems(NAMES);self.joint.setCurrentIndex(5);select.addWidget(self.joint,1);self.channel_label=label('S5 → kênh PCA 5','Muted');select.addWidget(self.channel_label);ll.addLayout(select);self.angle=label('90°','Angle');self.angle.setAlignment(Qt.AlignCenter);ll.addWidget(self.angle)
  row=QHBoxLayout();self.minus=button('− 5°',lambda:self.jog(-1),'Jog');self.plus=button('+ 5°',lambda:self.jog(1),'Jog');row.addWidget(self.minus);stepbox=QVBoxLayout();stepbox.addWidget(label('Bước mỗi lần bấm','Muted'));self.step=QComboBox();self.step.addItems(['1°','5°','10°']);self.step.setCurrentIndex(1);self.step.currentIndexChanged.connect(self.update_step);stepbox.addWidget(self.step);row.addLayout(stepbox,1);row.addWidget(self.plus);self.minus.setFixedSize(80,58);self.plus.setFixedSize(80,58);self.step.setMinimumHeight(36);ll.addLayout(row)
  ll.addWidget(label('Chọn vị trí đích','Muted'));self.slider=QSlider(Qt.Horizontal);self.slider.setRange(0,180);self.slider.setValue(90);self.target=QSpinBox();self.target.setRange(0,180);self.target.setValue(90);self.target.setSuffix('°');self.slider.valueChanged.connect(self.target.setValue);self.target.valueChanged.connect(self.slider.setValue);ll.addWidget(self.slider);row=QHBoxLayout();row.addWidget(self.target);self.goto=button('Đi tới vị trí',self.go_target,'Primary');row.addWidget(self.goto,1);ll.addLayout(row);ll.addWidget(label('Kéo thanh chỉ chọn đích; bấm “Đi tới vị trí” mới chạy.','Muted'));ll.addStretch()
  row=QHBoxLayout();row.addWidget(label('Góc khởi đầu'));self.initial=QSpinBox();self.initial.setRange(0,180);self.initial.setValue(90);self.initial.setSuffix('°');row.addWidget(self.initial);row.addWidget(button('Lấy góc hiện tại',self.copy_current));ll.addLayout(row);self.all_channels=QCheckBox('Bật cả sáu khớp (nâng cao)');ll.addWidget(self.all_channels);row=QHBoxLayout();self.arm=button('Bật khớp đã chọn',self.arm_output,'Primary');self.off=button('Tắt lực giữ',self.off_output);row.addWidget(self.arm);row.addWidget(self.off);ll.addLayout(row);self.power_status=label('Đầu ra đang tắt','Muted');ll.addWidget(self.power_status);self.joint.currentIndexChanged.connect(self.select_joint);self.joint.setMinimumHeight(36);self.initial.setMinimumHeight(36);self.target.setMinimumHeight(36)
  self.grip_angle=label('90°','Angle');self.grip_angle.setAlignment(Qt.AlignCenter);rl.addWidget(self.grip_angle);rl.addWidget(label('Góc lệnh theo quy ước của mã gốc, không đo góc thực tế.','Muted'));self.grip_open=button('MỞ KẸP · 100°',lambda:self.command('grip_move',{'key':'open'}),'Primary');self.grip_close=button('ĐÓNG KẸP · 40°',lambda:self.command('grip_move',{'key':self.object_type.currentData()}));rl.addWidget(self.grip_open);rl.addWidget(self.grip_close);self.object_type=QComboBox();self.object_type.addItem('Bút chì','pencil');self.object_type.addItem('Tẩy','eraser');rl.addWidget(self.object_type);rl.addStretch();rl.addWidget(label('Hiệu chỉnh mốc kẹp','Muted'));rl.addWidget(label('Đưa kẹp tới vị trí phù hợp rồi ghi góc. Nút ghi không làm servo chạy.','Muted'));self.save_open=button('Ghi làm mức mở',lambda:self.command('grip_save',{'key':'open'}));self.save_close=button('Ghi làm mức giữ vật',lambda:self.command('grip_save',{'key':self.object_type.currentData()}));rl.addWidget(self.save_open);rl.addWidget(self.save_close)
  layout.addWidget(label('Servo nóng nhanh hoặc khớp bị bó: ngắt nguồn servo và kiểm tra cơ khí. Bước góc lớn hơn không làm servo khỏe hơn.','Muted'));page.setMinimumHeight(650);scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.NoFrame);scroll.setWidget(page);return scroll
 def camera_page(self):
  page=QWidget();layout=QVBoxLayout(page);g,l=self.card('ESP32-CAM');row=QHBoxLayout();self.camera_url=QLineEdit(self.robot.config['camera_url']);row.addWidget(self.camera_url,1);self.camera_connect=button('Kết nối camera',self.connect_camera,'Primary');row.addWidget(self.camera_connect);l.addLayout(row);self.camera_status=label('Chưa kết nối','Muted');l.addWidget(self.camera_status);layout.addWidget(g);self.camera_image=QLabel('Camera chưa kết nối');self.camera_image.setAlignment(Qt.AlignCenter);self.camera_image.setMinimumHeight(280);self.camera_image.setStyleSheet('background:#19313c;color:#b2c8d2;border-radius:12px');layout.addWidget(self.camera_image,1);layout.addWidget(label('Ảnh tự cập nhật trong ứng dụng. Điều khiển tay không cần bật camera.','Muted'));layout.addWidget(self.build_auto_panel());scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.NoFrame);scroll.setWidget(page);return scroll
 def charts_page(self):
  page=QWidget();layout=QVBoxLayout(page);grid=QGridLayout();self.plots=[Plot(t) for t in ['Góc lệnh sáu servo · °','Gắp đúng hộp đã xác nhận · thật','Thời gian chu trình · giây','Độ tin cậy nhận diện · %']]
  for i,p in enumerate(self.plots):grid.addWidget(p,i//2,i%2)
  layout.addLayout(grid,1);layout.addWidget(label('Góc là lệnh gửi tới servo, không phải góc đo. Các đồ thị gắp chưa có dữ liệu khi chỉ điều khiển tay.','Muted'));self.logs=QPlainTextEdit();self.logs.setReadOnly(True);self.logs.setMaximumHeight(140);self.logs.setPlaceholderText('Nhật ký hoạt động');layout.addWidget(self.logs);return page
 def settings_page(self):
  page=QWidget();layout=QVBoxLayout(page);g,l=self.card('Giới hạn và góc khởi đầu');l.addWidget(label('Chỉ lưu khi đầu ra đã tắt. Giữ logic gốc 9600 baud, lệnh S<số>A<góc>, 1° mỗi 100 ms.','Muted'));grid=QGridLayout();self.limit_rows=[]
  for j,t in enumerate(['Khớp','Nhỏ nhất','Lớn nhất','Khởi đầu']):grid.addWidget(label(t),0,j)
  for i,s in enumerate(self.robot.config['servo']):
   grid.addWidget(label(s['name']),i+1,0);row=[]
   for j,k in enumerate(['min_deg','max_deg','initial_deg']):
    spin=QSpinBox();spin.setRange(0,180);spin.setSuffix('°');spin.setValue(s[k]);grid.addWidget(spin,i+1,j+1);row.append(spin)
   self.limit_rows.append(row)
  l.addLayout(grid);row=QHBoxLayout();self.save_settings=button('Lưu cấu hình',self.apply_settings,'Primary');row.addWidget(self.save_settings);row.addWidget(button('Đọc lại',self.load_settings));row.addStretch();l.addLayout(row);layout.addWidget(g);g,l=self.card('Trợ giúp');l.addWidget(label('Nguồn: shxhulz/IOT-Robotic-Arm\nFirmware: local_controller/firmware/repo_uno/repo_uno.ino\nỨng dụng PyQt5 gọi trực tiếp bộ điều khiển, không mở trình duyệt.','Muted'));row=QHBoxLayout();row.addWidget(button('Hướng dẫn',self.show_help));row.addWidget(button('Lưu nhật ký…',self.export_logs));l.addLayout(row);layout.addWidget(g);layout.addStretch();return page
 def confirm(self,title,text):return QMessageBox.question(self,title,text,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes
 def show_error(self,text):self.banner.setText(text);self.banner.setVisible(bool(text))
 def submit(self,kind,fn):
  job=Job(kind,fn);job.signals.done.connect(self.job_done);self.jobs[job.id]=job;self.pool.start(job);return job.id
 def command(self,name,payload=None,urgent=False):
  if self.closing or self.command_busy and not urgent:return
  self.show_error('')
  if not urgent:self.command_busy=True
  def task():
   if urgent:return self.robot.action(name,payload or {})
   with self.action_lock:return self.robot.action(name,payload or {})
  self.submit('urgent' if urgent else 'command',task);self.refresh()
 @pyqtSlot(str,str,object,str)
 def job_done(self,job_id,kind,result,error):
  self.jobs.pop(job_id,None)
  if self.closing:return
  if kind=='command':self.command_busy=False
  if kind=='image':self.image_busy=False
  if error:self.show_error(error)
  elif kind=='ports':
   previous=self.ports.currentData();self.ports.clear()
   for port,description in result:self.ports.addItem(f'{port} · {description}',port)
   index=self.ports.findData(previous)
   if index>=0:self.ports.setCurrentIndex(index)
   if not result:self.ports.addItem('Không thấy cổng COM',None)
  elif kind=='image':
   image=QImage.fromData(result,'JPG')
   if not image.isNull():self.camera_pixmap=QPixmap.fromImage(image);self.fit_image()
  self.refresh()
 def find_ports(self):self.submit('ports',lambda:[(p.device,p.description) for p in list_ports.comports()])
 def connect(self):
  port=self.ports.currentData()
  if not port:self.show_error('Chọn cổng COM của UNO. Đóng Serial Monitor trước khi kết nối.');return
  self.command('connect',{'port':port})
 def disconnect(self):
  if self.confirm('Ngắt kết nối','Đã đỡ cánh tay? Ngắt kết nối sẽ tắt lực giữ.'):self.command('disconnect',{'confirmed':True})
 def change_demo(self,enabled):
  if self.state and self.state['armed'] and not self.confirm('Chuyển chế độ','Đã đỡ tay? Chuyển chế độ sẽ ngắt kết nối điều khiển.'):
   self.demo.blockSignals(True);self.demo.setChecked(not enabled);self.demo.blockSignals(False);return
  self.command('demo',{'enabled':enabled})
 def select_joint(self,index):
  if not hasattr(self,'target'):return
  s=self.robot.config['servo'][index];self.channel_label.setText(f"S{s['logical_id']} → kênh PCA {s['channel']}")
  for w in [self.slider,self.target,self.initial]:w.setRange(s['min_deg'],s['max_deg'])
  self.initial.setValue(s['initial_deg']);self.target.setValue(self.robot.angles()[index]);self.refresh()
 def update_step(self):self.minus.setText('− '+self.step.currentText());self.plus.setText('+ '+self.step.currentText())
 def jog(self,direction):self.command('jog',{'joint':self.joint.currentIndex(),'delta':direction*[1,5,10][self.step.currentIndex()]})
 def go_target(self):self.command('target',{'joint':self.joint.currentIndex(),'angle':self.target.value()})
 def copy_current(self):
  a=self.robot.angles()[self.joint.currentIndex()];self.initial.setValue(a);self.target.setValue(a)
 def arm_output(self):
  i=self.joint.currentIndex();angles=self.robot.angles();angles[i]=self.initial.value();mask=63 if self.all_channels.isChecked() else 1<<i
  if mask==63:angles=[s['initial_deg'] for s in self.robot.config['servo']];angles[i]=self.initial.value()
  description='cả sáu khớp' if mask==63 else NAMES[i]
  if self.confirm('Bật đầu ra',f'Bật {description} với góc khởi đầu đã chọn?\n\nĐỡ chắc tay, giữ vùng chuyển động trống. Servo có thể quay ngay. Góc nhập là lệnh, chưa phải vị trí đo thực tế.'):
   self.command('arm',{'confirmed':True,'mask':mask,'angles':angles})
 def off_output(self):
  if not self.confirm('Tắt lực giữ','Đã đỡ tay? Tắt lực giữ có thể làm các khớp rơi xuống.'):return
  def task():
   self.robot.cancel.set()
   if self.robot.link and self.robot.link.alive:self.robot.link.off()
   self.robot.phase='Đã tắt lực giữ'
  self.submit('urgent',task)
 def stop(self):self.command('stop',urgent=True)
 def connect_camera(self):
  if self.command_busy:return
  c=copy.deepcopy(self.robot.config);c['camera_url']=self.camera_url.text().strip()
  def task():
   with self.action_lock:self.robot.action('config',{'config':c});self.robot.action('camera',{})
  self.command_busy=True;self.submit('command',task);self.refresh()
 def refresh_camera(self,*args):
  if self.closing or self.tabs.currentIndex()!=1 or self.image_busy:return
  self.image_busy=True;self.submit('image',self.robot.image)
 def fit_image(self):
  if self.camera_pixmap:self.camera_image.setPixmap(self.camera_pixmap.scaled(self.camera_image.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
 def resizeEvent(self,event):
  super().resizeEvent(event)
  if hasattr(self,'camera_image'):self.fit_image()
 def load_settings(self):
  for row,s in zip(self.limit_rows,self.robot.config['servo']):
   for widget,key in zip(row,['min_deg','max_deg','initial_deg']):widget.setValue(s[key])
 def apply_settings(self):
  c=copy.deepcopy(self.robot.config)
  for row,s in zip(self.limit_rows,c['servo']):
   for widget,key in zip(row,['min_deg','max_deg','initial_deg']):s[key]=widget.value()
  self.command('config',{'config':c})
 def export_logs(self):
  path,_=QFileDialog.getSaveFileName(self,'Lưu nhật ký',str(REPO/'nhat_ky_robot.txt'),'Văn bản (*.txt)')
  if path:
   try:Path(path).write_text('\n'.join(f"{l['time']}  {l['text']}" for l in self.robot.logs),encoding='utf-8')
   except Exception as e:self.show_error(str(e))
 def show_help(self):
  dialog=QDialog(self);dialog.setWindowTitle('Hướng dẫn Arm Studio');dialog.resize(800,620);layout=QVBoxLayout(dialog);view=QTextBrowser();view.setOpenExternalLinks(False)
  view.setHtml('''<h2>Bắt đầu với Arm Studio</h2><ol><li>Ngắt nguồn servo, nạp firmware <b>local_controller/firmware/repo_uno/repo_uno.ino</b> vào UNO.</li><li>Đóng Serial Monitor và chương trình điều khiển cũ.</li><li>Chọn cổng COM, bấm <b>Kết nối</b>. Đầu ra vẫn tắt.</li><li>Chọn <b>Kẹp</b>, nhập góc khởi đầu đã kiểm tra và bấm <b>Bật khớp đã chọn</b>.</li><li>Dùng ±1/5/10° hoặc chọn đích rồi bấm <b>Đi tới vị trí</b>.</li></ol><h3>Logic gốc được giữ</h3><p>9600 baud, S&lt;số&gt;A&lt;góc&gt;, mỗi bước 1° chờ 100 ms. Mở kẹp 100°, đóng 40° theo tác giả. Đây là góc quy ước, chưa phải góc đo thực tế.</p><p>S1→PCA0: đế; S2→1: vai; S3→2: khuỷu; S4→4: gập cổ tay; S5→5: kẹp; S6→3: xoay cổ tay.</p><h3>Dừng và tắt lực giữ</h3><p><b>DỪNG hoặc Esc</b> dừng chuyển động, giữ lệnh hiện tại. <b>Tắt lực giữ</b> tắt đầu ra; phải đỡ tay. Servo nóng nhanh/gồng: ngắt nguồn servo và kiểm tra vít/bánh răng. Bước lớn hơn không tăng lực.</p><h3>Camera và AI</h3><p>Nhập http://IP-camera/capture rồi Kết nối camera. Ảnh tự cập nhật trong app, không mở web. Tab Camera &amp; AI có nhận diện bút chì/tẩy, lấy nền trống, hiệu chuẩn 4 điểm, ghi tư thế và xem trước chuỗi. Model có sẵn cần kiểm tra trên vật thật. Kẹp còn trượt: chưa xác nhận grip. Đọc HUONG_DAN_AI.md trong local_controller để làm từng bước. Tự động dùng camera để chọn hàng bảng tư thế gốc; không giả số đo HC-SR04.</p><h3>Đóng ứng dụng</h3><p>Nếu đầu ra đang bật, ứng dụng hỏi xác nhận đã đỡ tay, sau đó tắt lực giữ trước khi thoát. Không tự bật lại khi mở lần sau.</p>''')
  layout.addWidget(view);buttons=QDialogButtonBox(QDialogButtonBox.Close);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons);dialog.exec_()
 def refresh(self):
  if self.closing:return
  s=self.robot.status();self.state=s;i=self.joint.currentIndex();idle=not self.command_busy and not s['running'];connected=s['connected'];demo=s['demo'];can=lambda j:idle and (demo or connected and not s['halted'] and bool(s['armed']&(1<<j)))
  self.badge.setText('MÔ PHỎNG' if demo else 'UNO đã kết nối' if connected else 'Chưa kết nối');self.demo.blockSignals(True);self.demo.setChecked(demo);self.demo.blockSignals(False);self.demo.setEnabled(idle)
  servo=s['config']['servo'][i]
  if self.slider.minimum()!=servo['min_deg'] or self.slider.maximum()!=servo['max_deg']:
   for widget in [self.slider,self.target,self.initial]:widget.setRange(servo['min_deg'],servo['max_deg'])
  self.angle.setText(f"{s['angles'][i]}°");self.grip_angle.setText(f"{s['angles'][5]}°");self.connect_button.setEnabled(idle and not connected and not demo);self.disconnect_button.setEnabled(idle and connected);self.ports.setEnabled(idle and not connected and not demo);self.rescan.setEnabled(idle)
  for w in [self.minus,self.plus,self.goto]:w.setEnabled(can(i))
  for w in [self.grip_open,self.grip_close]:w.setEnabled(can(5))
  for w in [self.save_open,self.save_close]:w.setEnabled(can(5) and not demo)
  self.arm.setEnabled(idle and (connected or demo));self.off.setEnabled(connected or demo);self.arm.setText('Bật cả sáu khớp' if self.all_channels.isChecked() else 'Bật khớp đã chọn');self.power_status.setText('Mô phỏng — không gửi tới servo' if demo else f"Đầu ra: {'tắt' if not s['armed'] else 'mask '+str(s['armed'])} · {'đang khóa' if s['halted'] else 'cho phép di chuyển'}")
  self.grip_open.setText(f"MỞ KẸP · {s['config']['gripper_open_deg']}°");self.grip_close.setText(f"ĐÓNG KẸP · {s['config']['gripper_close_deg'][self.object_type.currentData()]}°");self.save_settings.setEnabled(idle and not s['armed']);self.camera_connect.setEnabled(idle and not demo and not s['armed']);self.statusBar().showMessage(s['phase']+(' · Mô phỏng' if demo else ' · REPO1 / 9600 baud'))
  self.camera_status.setText('Ảnh mô phỏng' if demo else f"Ảnh cách đây {s['camera_age']} giây" if s['camera_age'] is not None else s['camera_error'])
  self.refresh_auto(s,idle)
  if s['error'] and not self.banner.isVisible():self.show_error(s['error'])
  text='\n'.join(f"{l['time']}  {l['text']}" for l in s['logs'])
  if text!=self.last_log:self.last_log=text;self.logs.setPlainText(text);self.logs.verticalScrollBar().setValue(self.logs.verticalScrollBar().maximum())
  if self.tabs.currentIndex()==2:
   self.plots[0].set_data([(name,[r['angles'][k] for r in s['telemetry']]) for k,name in enumerate(NAMES)]);self.plots[1].set_data([('Chu trình',[s['counts'].get('pencil',0),s['counts'].get('eraser',0)])],['Bút chì','Tẩy'],True);self.plots[2].set_data([('Giây',[r['seconds'] for r in s['history']])]);self.plots[3].set_data([('%',[r['confidence']*100 for r in s['history']])])
 def closeEvent(self,event):
  if self.closing:event.accept();return
  if self.state and (self.state['armed'] or self.state['running']):
   if not self.confirm('Đóng ứng dụng','Đã đỡ tay? Ứng dụng sẽ dừng và tắt lực giữ trước khi thoát.'):event.ignore();return
  self.closing=True;self.timer.stop();self.camera_timer.stop();self.settings.setValue('geometry',self.saveGeometry());self.setEnabled(False);self.robot.cancel.set()
  def shutdown():
   with self.action_lock:
    try:
     if self.robot.link and self.robot.link.alive:self.robot.link.stop();self.robot.link.off()
    finally:self.robot.close()
  job=Job('shutdown',shutdown);job.signals.done.connect(self.shutdown_done);self.jobs[job.id]=job;self.pool.start(job);event.ignore()
 @pyqtSlot(str,str,object,str)
 def shutdown_done(self,job_id,kind,result,error):
  self.jobs.pop(job_id,None)
  if error:QMessageBox.warning(self,'Chưa xác nhận được đầu ra','Ngắt nguồn servo và đỡ tay.\n'+error)
  self.pool.waitForDone(5000);QApplication.instance().quit()
def application_icon():
 pix=QPixmap(64,64);pix.fill(Qt.transparent);p=QPainter(pix);p.setRenderHint(QPainter.Antialiasing);p.setPen(Qt.NoPen);p.setBrush(QColor('#087f78'));p.drawRoundedRect(1,1,62,62,14,14);p.setPen(QPen(QColor('white'),5,Qt.SolidLine,Qt.RoundCap));p.drawLine(15,48,28,28);p.drawLine(28,28,46,20);p.drawLine(46,20,51,29);p.drawLine(11,51,40,51);p.end();return QIcon(pix)
def main():
 os.chdir(ROOT)
 QApplication.setAttribute(Qt.AA_EnableHighDpiScaling,True);QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps,True)
 if sys.platform=='win32':
  import ctypes
  ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('LocalRobot.ArmStudio')
 app=QApplication(sys.argv);app.setApplicationName('Arm Studio');app.setOrganizationName('LocalRobot');app.setStyle('Fusion');app.setStyleSheet(STYLE);app.setWindowIcon(application_icon())
 probe=QLocalSocket();probe.connectToServer('LocalRobotArmStudioNative')
 if probe.waitForConnected(350):probe.write(b'show');probe.flush();probe.waitForBytesWritten(350);return 0
 QLocalServer.removeServer('LocalRobotArmStudioNative');server=QLocalServer()
 if not server.listen('LocalRobotArmStudioNative'):
  QMessageBox.warning(None,'Arm Studio','Không tạo được phiên ứng dụng. Đóng bản đang chạy rồi thử lại.');return 1
 try:
  window=MainWindow();window.setWindowIcon(application_icon());window.show()
  def activate():
   client=server.nextPendingConnection()
   if client:client.readAll();client.disconnectFromServer();client.deleteLater()
   window.showNormal();window.raise_();window.activateWindow()
  server.newConnection.connect(activate)
  return app.exec_()
 except Exception:
  error=traceback.format_exc();(REPO/'native_error.log').write_text(error,encoding='utf-8');QMessageBox.critical(None,'Không mở được Arm Studio','Xem native_error.log trong thư mục ứng dụng.\n\n'+error[-1200:]);return 1
if __name__=='__main__':sys.exit(main())
