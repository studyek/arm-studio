"""Explicit-start automation layered on the upstream sequence and transport."""
import copy,json,time,math
from pathlib import Path
import cv2
from .auto_planner import merged,validate_auto,calibrated,make_plan,FLAGS,apply_batch
from .perception import Perception,match_stable

class Automation:
 def init_automation(self):
  self.config=validate_auto(merged(self.config));self.perception=Perception();self.last_plan=None;self.auto_mode=False
  self.trial_path=Path(__file__).resolve().parents[1]/'data/trials.jsonl'
  if self.trial_path.exists():
   records={}
   for line in self.trial_path.read_text(encoding='utf-8').splitlines():
    try:
     row=json.loads(line);records[row['id']]=row
    except (ValueError,TypeError,KeyError):pass
   self.history.extend(list(records.values())[-500:])
  self.recount()
 def recount(self):
  self.counts={k:sum(1 for r in self.history if r.get('label')==k and r.get('result')=='success' and not r.get('demo')) for k in ['pencil','eraser']}
 def auto_check(self):
  if self.demo:return
  missing=[k for k,v in self.config['automation']['verified'].items() if not v]
  if missing:raise ValueError('Chưa xác nhận hiệu chuẩn: '+', '.join(missing)+'. Kẹp trượt: chưa đánh dấu grip.')
  if not self.config['automation']['home'] or any(v is None for v in self.config['automation']['disposal'].values()):raise ValueError('Cần ghi tư thế quan sát và hai hộp.')
  for i in range(6):self.ensure_move(i)
  home=self.config['automation']['home']
  if any(abs(v-home[i])>2 for i,v in enumerate(self.angles()) if i!=5):raise ValueError('Đưa tay về tư thế quan sát đã ghi trước khi chạy.')
  self.camera.snapshot()
 def choose(self,objects):
  for obj in objects:
   if obj.get('reason'):continue
   try:
    if any(other is not obj and other.get('xy_cm') and math.dist(obj['xy_cm'],other['xy_cm'])<self.config['automation']['minimum_spacing_cm'] for other in objects):continue
    make_plan(self.config,obj,self.angles());return obj
   except ValueError:pass
  return None
 def scan_objects(self,stable=False):
  if self.demo:
   # Deterministic synthetic scene, never treated as a camera observation.
   return [{'label':'pencil','confidence':.99,'bbox':[220,160,260,290],'center_px':[240,225],'xy_cm':[0,19],'angle_deg':90,'stamp':time.monotonic(),'reason':''}]
  self.phase='Đang nạp model AI';self.perception.load() # Load BEFORE requesting the frame.
  deadline=time.monotonic()+self.config['automation']['target_timeout_s'];last=None;count=0;stamp_old=0
  while True:
   if self.cancel.is_set():raise RuntimeError('Đã dừng nhận diện.')
   frame,stamp=self.camera.snapshot()
   if stamp==stamp_old:
    if self.cancel.wait(.1):raise RuntimeError('Đã dừng nhận diện.')
    if time.monotonic()>deadline:raise ValueError('Camera không có ảnh mới.')
    continue
   stamp_old=stamp;self.phase='Đang nhận diện bút chì và tẩy';objects=self.perception.detect(self.config,frame,stamp)
   if time.monotonic()-stamp>self.config['automation']['max_frame_age_s']:raise ValueError('AI xử lý quá lâu, ảnh đã cũ. Giảm kích thước AI hoặc cải thiện máy tính.')
   self.objects=objects
   if not stable:return objects
   current=self.choose(objects);count=count+1 if match_stable(last,current) else 1 if current else 0;last=current
   self.phase=f'Kiểm tra vật ổn định: {count}/{self.config["automation"]["stable_frames"]}'
   if count>=self.config['automation']['stable_frames']:return [current]
   if time.monotonic()>deadline:raise ValueError('Chưa có vật phù hợp, ổn định trong vùng gắp. Xem lý do tại danh sách AI.')
 def append_trial(self,row):
  self.history.append(row);self.recount();self.trial_path.parent.mkdir(exist_ok=True)
  with self.trial_path.open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
 def execute_plan(self,plan):
  started=time.monotonic();obj=plan['object'];row={'id':str(time.time_ns()),'time':time.strftime('%Y-%m-%d %H:%M:%S'),'label':obj['label'],'confidence':obj['confidence'],'demo':self.demo,'result':'pending','seconds':0,'error':''}
  try:
   for index,stage in enumerate(plan['stages']):
    pause_started=time.monotonic()
    while self.paused.is_set():
     self.phase='Tạm dừng giữa các bước'
     if self.cancel.wait(.1):raise RuntimeError('Đã dừng.')
    if not self.demo and time.monotonic()-pause_started>3:raise ValueError('Tạm dừng lâu: dừng lượt và nhận diện lại trước khi chạy tiếp.')
    if self.cancel.is_set():raise RuntimeError('Đã dừng.')
    if not self.demo:
     for i in range(6):self.ensure_move(i)
     if self.link.error:raise RuntimeError(self.link.error)
     # Camera loss must not silently allow the remaining sequence.
     self.camera.snapshot()
    if index==0 and time.monotonic()-obj['stamp']>self.config['automation']['max_frame_age_s']:raise ValueError('Tọa độ vật đã cũ; nhận diện lại.')
    self.phase=stage['name'];command=stage['command']
    if command:
     expected=apply_batch(self.config,self.angles(),command)
     self.log(stage['name']+' · '+command)
     if self.demo:
      if self.cancel.wait(.15):raise RuntimeError('Đã dừng mô phỏng.')
      self.demo_angles=expected
     else:
      self.link.cancel=self.cancel;self.link.send_command(command)
    if self.cancel.wait(self.config['automation']['settle_s']):raise RuntimeError('Đã dừng.')
   row['result']='demo' if self.demo else 'pending'
   self.log('Hoàn tất chuỗi lệnh. Cần kiểm tra vật thực sự nằm đúng hộp.')
  except Exception as exc:
   row['result']='interrupted';row['error']=str(exc);raise
  finally:
   row['seconds']=round(time.monotonic()-started,2);self.append_trial(row)
 def auto_action(self,name,p):
  if name=='pause':self.paused.set();return {}
  if name=='resume':self.paused.clear();return {}
  if name=='review':
   if self.running:raise ValueError('Đợi chuỗi dừng trước khi đánh giá.')
   if p['result'] not in ['success','miss','wrong_bin']:raise ValueError('Kết quả không hợp lệ.')
   row=next((r for r in reversed(self.history) if r['id']==p['id']),None)
   if not row or row.get('demo') or row['result']=='interrupted':raise ValueError('Chỉ đánh giá lượt thật đã hoàn tất.')
   row['result']=p['result'];self.recount()
   with self.trial_path.open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
   return {}
  if self.running:raise ValueError('Đang chạy, dừng trước khi thay đổi.')
  if name=='auto_config':
   if self.link and self.link.mask:raise ValueError('Tắt đầu ra trước khi sửa hiệu chuẩn.')
   c=merged(self.config);c['automation'].update(copy.deepcopy(p['automation']));validate_auto(c)
   if c['automation']['verified']['camera'] and c['automation']['homography'] is None:raise ValueError('Hiệu chuẩn bốn điểm trước khi xác nhận camera.')
   self.config=c;self.persist_config();self.last_plan=None;self.objects=[];return {}
  if name=='calibrate':
   if self.link and self.link.mask:raise ValueError('Tắt đầu ra trước khi hiệu chuẩn.')
   self.config=calibrated(self.config,p['pixels'],p['world_cm'],p['resolution']);self.persist_config();self.last_plan=None;return {}
  if name=='background':
   if self.demo:raise ValueError('Ảnh nền phải chụp bằng camera thật.')
   frame,_=self.camera.snapshot();self.perception.background=frame;self.log('Đã lấy nền trống. Lấy lại khi camera/ánh sáng thay đổi.');return {}
  if name=='pose':
   if self.demo:raise ValueError('Không ghi tư thế từ mô phỏng.')
   for i in range(6):self.ensure_move(i)
   if self.link.moving:raise ValueError('Đợi tay dừng trước khi ghi.')
   a=self.config['automation'];kind=p['kind'];values=self.angles()
   if kind=='home':a['home']=values
   elif kind=='disposal':a['disposal'][p['label']]=values
   elif kind=='pickup':
    key=str(int(p['key']))
    if not 15<=int(key)<=26:raise ValueError('Khóa bảng gốc là 15–26 cm.')
    a['pickup_overrides'][p['label']][key]=values
   else:raise ValueError('Tư thế không hợp lệ.')
   a['verified']['poses']=False;a['verified']['routes']=False;self.persist_config();return {}
  if name=='scan':
   if not self.demo:self.camera.snapshot()
   self.launch(lambda:setattr(self,'objects',self.scan_objects()));return {}
  if name=='preview':
   if not self.objects:raise ValueError('Nhận diện vật trước khi xem chuỗi.')
   index=int(p.get('index',0));obj=self.objects[index]
   self.last_plan=make_plan(self.config,obj,self.angles());self.plan=self.last_plan['stages'];return self.last_plan
  if name=='run':
   self.auto_check();self.paused.clear()
   if self.demo and self.config['automation']['homography'] is None:raise ValueError('Dùng nút “Nạp ví dụ mô phỏng” trước.')
   limit=self.config['automation']['max_cycles'] if p.get('continuous') else 1
   def run():
    previous=None
    for cycle in range(limit):
     objects=self.scan_objects(stable=True);self.objects=objects;obj=self.choose(objects)
     if obj is None:raise ValueError('Không có vật gắp được trong bảng đã hiệu chuẩn.')
     if previous and obj['label']==previous['label'] and math.dist(obj['xy_cm'],previous['xy_cm'])<1:raise ValueError('Vật vẫn ở vị trí trước; dừng để kiểm tra kẹp trượt.')
     plan=make_plan(self.config,obj,self.angles());self.plan=plan['stages'];self.execute_plan(plan);previous=obj
     if self.demo:break
   self.auto_mode=True
   def wrapped():
    try:run()
    finally:self.auto_mode=False
   self.launch(wrapped);return {}
  if name=='demo_scene':
   if not self.demo:raise ValueError('Chỉ nạp ví dụ trong mô phỏng.')
   self.config=calibrated(self.config,[[100,100],[540,100],[540,400],[100,400]],[[-10,14],[10,14],[10,26],[-10,26]],[640,480]);self.objects=self.scan_objects();return {}
  return None
