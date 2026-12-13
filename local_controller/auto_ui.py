"""Native AI controls and calibration dialogs; no browser or control HTTP server."""
import copy,json
import cv2
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage,QPixmap,QPainter,QPen,QColor
from PyQt5.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,QPlainTextEdit,QDialog,QDialogButtonBox,QDoubleSpinBox,QSpinBox,QCheckBox,QGridLayout,QScrollArea,QFormLayout,QTableWidget,QTableWidgetItem,QHeaderView)

NAMES={'pencil':'Bút chì','eraser':'Tẩy'}
class PointImage(QLabel):
 def __init__(self,frame):
  super().__init__();self.points=[];self.frame=frame;rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB);h,w=rgb.shape[:2];self.original=QPixmap.fromImage(QImage(rgb.data,w,h,rgb.strides[0],QImage.Format_RGB888).copy());self.setFixedSize(640,480);self.setAlignment(Qt.AlignCenter);self.draw()
 def draw(self):
  pix=self.original.copy();p=QPainter(pix);p.setPen(QPen(QColor('#ff4236'),3))
  for i,(x,y) in enumerate(self.points):p.drawEllipse(int(x)-5,int(y)-5,10,10);p.drawText(int(x)+8,int(y),str(i+1))
  p.end();self.setPixmap(pix.scaled(self.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
 def mousePressEvent(self,event):
  p=self.pixmap();ox=(self.width()-p.width())/2;oy=(self.height()-p.height())/2
  x=(event.x()-ox)*self.original.width()/p.width();y=(event.y()-oy)*self.original.height()/p.height()
  if 0<=x<self.original.width() and 0<=y<self.original.height() and len(self.points)<4:self.points.append([x,y]);self.draw()

class AutoUI:
 def build_auto_panel(self):
  group,layout=self.card('Nhận diện & gắp thả tự động');self.auto_summary=QLabel('Chưa hiệu chuẩn. Model có sẵn chưa được kiểm chứng trên vật của bạn.');self.auto_summary.setWordWrap(True);layout.addWidget(self.auto_summary)
  row=QHBoxLayout();self.auto_buttons=[]
  def add(text,fn):
   b=QPushButton(text);b.clicked.connect(fn);row.addWidget(b);self.auto_buttons.append(b);return b
  add('Lấy nền trống',lambda:self.command('background'));add('Nhận diện',lambda:self.command('scan'));add('Hiệu chuẩn bàn',self.calibration_dialog);add('Thiết lập tự động',self.automation_dialog);layout.addLayout(row)
  self.objects_table=QTableWidget(0,5);self.objects_table.setHorizontalHeaderLabels(['Vật','Tin cậy','X, Y · cm','Hướng · °','Tình trạng']);self.objects_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);self.objects_table.setSelectionBehavior(QTableWidget.SelectRows);self.objects_table.setEditTriggers(QTableWidget.NoEditTriggers);self.objects_table.setMinimumHeight(120);layout.addWidget(self.objects_table)
  row=QHBoxLayout();self.preview_button=QPushButton('Xem chuỗi đã chọn');self.preview_button.clicked.connect(lambda:self.command('preview',{'index':max(0,self.objects_table.currentRow())}));row.addWidget(self.preview_button);self.auto_run=QPushButton('Gắp 1 vật');self.auto_run.clicked.connect(lambda:self.run_auto(False));row.addWidget(self.auto_run);self.auto_many=QPushButton('Tự chọn nhiều vật');self.auto_many.clicked.connect(lambda:self.run_auto(True));row.addWidget(self.auto_many);self.auto_pause=QPushButton('Tạm dừng');self.auto_pause.clicked.connect(lambda:self.command('resume' if self.robot.paused.is_set() else 'pause',urgent=True));row.addWidget(self.auto_pause);self.example=QPushButton('Nạp ví dụ mô phỏng');self.example.clicked.connect(lambda:self.command('demo_scene'));row.addWidget(self.example);layout.addLayout(row)
  self.plan_text=QPlainTextEdit();self.plan_text.setReadOnly(True);self.plan_text.setMaximumHeight(140);self.plan_text.setPlaceholderText('Xem trước chuỗi lệnh. Không làm tay chuyển động.');layout.addWidget(self.plan_text)
  row=QHBoxLayout();self.pose_label=QComboBox();self.pose_label.addItem('Bút chì','pencil');self.pose_label.addItem('Tẩy','eraser');row.addWidget(self.pose_label);self.pose_key=QSpinBox();self.pose_key.setRange(15,26);self.pose_key.setValue(20);self.pose_key.setSuffix(' cm (khóa bảng)');row.addWidget(self.pose_key)
  self.pose_buttons=[]
  for text,kind in [('Ghi tư thế quan sát','home'),('Ghi tư thế tại hộp','disposal'),('Ghi tư thế tiếp cận vật','pickup')]:
   b=QPushButton(text);b.clicked.connect(lambda _,k=kind:self.command('pose',{'kind':k,'label':self.pose_label.currentData(),'key':self.pose_key.value()}));row.addWidget(b);self.pose_buttons.append(b)
  layout.addLayout(row);info=QLabel('Ghi tư thế chỉ lưu góc lệnh hiện tại. Khóa cm là hàng bảng khoảng cách của repo; không phải chiều cao kẹp. Thử đường đi từng khớp trước khi xác nhận.');info.setWordWrap(True);layout.addWidget(info)
  row=QHBoxLayout();self.trial_choice=QComboBox();row.addWidget(self.trial_choice,1)
  for text,result in [('Đúng hộp','success'),('Gắp trượt','miss'),('Sai hộp','wrong_bin')]:
   b=QPushButton(text);b.clicked.connect(lambda _,v=result:self.command('review',{'id':self.trial_choice.currentData(),'result':v}));row.addWidget(b)
  layout.addLayout(row);self.trial_summary=QLabel('Chưa có thử nghiệm thật.');layout.addWidget(self.trial_summary);return group
 def run_auto(self,many):
  if self.robot.demo or self.confirm('Chạy gắp tự động','Vùng chuyển động đã trống và vật nằm yên? Chạy chuỗi tư thế đã kiểm tra, không có cảm biến lực để biết vật bị tuột. DỪNG/Esc sẽ ngắt chuỗi.'):
   self.command('run',{'continuous':many})
 def refresh_auto(self,s,idle):
  a=s['config']['automation'];missing=[k for k,v in a['verified'].items() if not v];self.auto_summary.setText(s['phase']+' · '+('MÔ PHỎNG — không gửi servo' if s['demo'] else 'Chưa xác nhận: '+', '.join(missing) if missing else 'Đã đánh dấu các bước kiểm tra; chưa đảm bảo thành công vật lý.'))
  for b in self.auto_buttons+[self.preview_button,self.auto_run,self.auto_many]:b.setEnabled(idle)
  for b in self.pose_buttons:b.setEnabled(idle and s['connected'] and not s['halted'] and s['armed']==63 and not s['demo'])
  self.example.setVisible(s['demo']);self.example.setEnabled(idle);self.auto_pause.setEnabled(s['running'] and s.get('auto_mode',False));self.auto_pause.setText('Tiếp tục' if s['paused'] else 'Tạm dừng giữa bước')
  signature=json.dumps(s['objects'],sort_keys=True)
  if signature!=getattr(self,'objects_signature',''):
   index=self.objects_table.currentRow();self.objects_signature=signature;self.objects_table.setRowCount(len(s['objects']))
   from app.auto_planner import make_plan
   for i,o in enumerate(s['objects']):
    reason=o.get('reason','')
    if not reason:
     try:make_plan(s['config'],o,s['angles']);reason='Có tư thế trong bảng'
     except Exception as e:reason=str(e)
    xy=o.get('xy_cm');values=[NAMES[o['label']],f"{o['confidence']:.0%}",', '.join(f'{v:.1f}' for v in xy) if xy else '—',f"{o['angle_deg']:.1f}" if o.get('angle_deg') is not None else '—',reason]
    for j,v in enumerate(values):self.objects_table.setItem(i,j,QTableWidgetItem(v))
   if index>=0:self.objects_table.selectRow(min(index,len(s['objects'])-1))
  text='\n'.join(f"{i+1}. {v['name']}  |  {v['command'] or 'camera → hàng bảng khoảng cách'}" for i,v in enumerate(s['plan']))
  if self.plan_text.toPlainText()!=text:self.plan_text.setPlainText(text)
  rows=[r for r in s['history'] if not r.get('demo')];key=json.dumps(rows,sort_keys=True)
  if key!=getattr(self,'trial_signature',''):
   selected=self.trial_choice.currentData();self.trial_signature=key;self.trial_choice.clear()
   for r in reversed(rows):self.trial_choice.addItem(f"{r['time']} · {NAMES[r['label']]} · {r['result']}",r['id'])
   index=self.trial_choice.findData(selected)
   if index>=0:self.trial_choice.setCurrentIndex(index)
  reviewed=[r for r in rows if r['result'] in ['success','miss','wrong_bin']];success=sum(r['result']=='success' for r in reviewed)
  self.trial_summary.setText(f'Thật: {len(rows)} lượt, đã đánh giá {len(reviewed)}, đúng hộp {success}. Mục tiêu kiểm thử: ≥18/20 (10 bút, 10 tẩy). Mô phỏng không tính.')
 def calibration_dialog(self):
  try:frame,_=self.robot.camera.snapshot()
  except Exception as e:self.show_error(str(e));return
  d=QDialog(self);d.setWindowTitle('Hiệu chuẩn 4 điểm');layout=QVBoxLayout(d);note=QLabel('Tắt đầu ra. Chọn 4 dấu trên ảnh theo chu vi, nhập tọa độ thật bằng cm. Gốc (0,0) là tâm trục đế; +Y hướng tay ở góc đế chuẩn, +X sang phải. Camera giữ cố định.');note.setWordWrap(True);layout.addWidget(note);image=PointImage(frame);layout.addWidget(image);grid=QGridLayout();rows=[]
  a=self.robot.config['automation'];world=a['world_cm'] or [[-10,14],[10,14],[10,26],[-10,26]]
  for i,(x,y) in enumerate(world):
   grid.addWidget(QLabel(f'Điểm {i+1}'),i,0);cells=[]
   for j,value in enumerate([x,y]):
    spin=QDoubleSpinBox();spin.setRange(-100,100);spin.setDecimals(2);spin.setValue(value);spin.setPrefix(('X: ','Y: ')[j]);grid.addWidget(spin,i,j+1);cells.append(spin)
   rows.append(cells)
  layout.addLayout(grid);reset=QPushButton('Chọn lại 4 điểm');reset.clicked.connect(lambda:(image.points.clear(),image.draw()));layout.addWidget(reset);buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel);buttons.accepted.connect(d.accept);buttons.rejected.connect(d.reject);layout.addWidget(buttons)
  if d.exec_()==QDialog.Accepted:self.command('calibrate',{'pixels':image.points,'world_cm':[[v.value() for v in row] for row in rows],'resolution':[frame.shape[1],frame.shape[0]]})
 def automation_dialog(self):
  d=QDialog(self);d.resize(780,720);d.setWindowTitle('Thiết lập gắp tự động');outer=QVBoxLayout(d);scroll=QScrollArea();scroll.setWidgetResizable(True);body=QWidget();form=QFormLayout(body);a=copy.deepcopy(self.robot.config['automation']);widgets={}
  description=QLabel('Giữ bảng tư thế và thứ tự gắp của repo. Dùng camera cố định để chọn hàng khoảng cách. HC-SR04 chưa cần để thử AI; không giả lập số đo từ cảm biến. Góc là lệnh, không phải phản hồi vị trí.');description.setWordWrap(True);form.addRow(description)
  fields=[('confidence','Ngưỡng nhận diện',.05,.95,.05),('image_size','Kích thước AI (320/480/640)',320,640,160),('stable_frames','Số ảnh mới ổn định',3,10,1),('max_cycles','Giới hạn lượt tự động',1,20,1),('base_zero_deg','Góc đế hướng +Y',0,180,1),('base_sign','Chiều đế (-1 hoặc +1)',-1,1,2),('distance_offset_cm','Bù khoảng cách bảng (cm)',-50,50,.1),('lookup_tolerance_cm','Dung sai hàng bảng (cm)',.1,2,.1),('minimum_spacing_cm','Khoảng cách tối thiểu giữa tâm vật (cm)',.5,10,.5),('camera_height_cm','Độ cao camera so với bàn (0: bỏ bù)',0,300,.5),('wrist_zero_deg','Góc xoay kẹp chuẩn',0,180,1),('wrist_sign','Chiều xoay kẹp (-1 hoặc +1)',-1,1,2),('reference_yaw_deg','Hướng vật tại tư thế mẫu (độ từ +X)',-180,180,1)]
  ints=['image_size','stable_frames','max_cycles']
  for key,name,lo,hi,step in fields:
   w=QSpinBox() if key in ints else QDoubleSpinBox();w.setRange(lo,hi);w.setSingleStep(step);w.setValue(a[key]);widgets[key]=w;form.addRow(name,w)
  wrist=QCheckBox('Đã hiệu chuẩn xoay cổ tay theo hướng vật');wrist.setChecked(a['wrist_enabled']);form.addRow(wrist)
  xy=[]
  for i,axis in enumerate(['X','Y']):
   w=QDoubleSpinBox();w.setRange(-100,100);w.setValue(a['camera_xy_cm'][i]);xy.append(w);form.addRow(f'Chân chiếu camera {axis} (cm)',w)
  checks={};texts={'camera':'Bốn điểm và tọa độ cm đã kiểm tra đúng','poses':'Đã kiểm tra tư thế gắp tại các hàng sử dụng','routes':'Đường đi, hướng kẹp và hai hộp đã thử không va chạm','grip':'Kẹp giữ chắc cả bút và tẩy, không trượt / nóng','power':'Nguồn ổn định khi các khớp mang tải','vision':'Đã kiểm tra nhãn, tâm và hướng trên các vật thật'}
  for key,text in texts.items():w=QCheckBox(text);w.setChecked(a['verified'][key]);checks[key]=w;form.addRow(w)
  scroll.setWidget(body);outer.addWidget(scroll);buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel);buttons.accepted.connect(d.accept);buttons.rejected.connect(d.reject);outer.addWidget(buttons)
  if d.exec_()==QDialog.Accepted:
   a.update({key:w.value() for key,w in widgets.items()});a['wrist_enabled']=wrist.isChecked();a['camera_xy_cm']=[w.value() for w in xy];a['verified']={k:w.isChecked() for k,w in checks.items()};self.command('auto_config',{'automation':a})
