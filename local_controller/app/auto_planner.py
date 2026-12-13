"""Camera-to-table calibration and upstream lookup-table planning. No IK."""
import copy,math,re
import cv2,numpy as np
from repo_transport import LOGICAL_IDS,ServoControl
from controller.task_sequence import build_sorting_sequence
LABELS=('pencil','eraser')
FLAGS={'camera':False,'poses':False,'routes':False,'grip':False,'power':False,'vision':False}
def defaults():
 return {'confidence':.45,'image_size':640,'stable_frames':5,'max_frame_age_s':8,'target_timeout_s':30,'max_cycles':20,'class_map':{'pencil':'paper','eraser':'plastic'},'homography':None,'pixels':[],'world_cm':[],'resolution':[],'base_zero_deg':90,'base_sign':1,'distance_offset_cm':1,'lookup_tolerance_cm':.4,'minimum_spacing_cm':2.5,'settle_s':.5,'max_base_error_deg':1,'home':None,'disposal':{'pencil':None,'eraser':None},'pickup_overrides':{'pencil':{},'eraser':{}},'verified':dict(FLAGS),'wrist_enabled':False,'wrist_zero_deg':90,'wrist_sign':1,'reference_yaw_deg':90,'yaw_tolerance_deg':15,'camera_height_cm':0,'camera_xy_cm':[0,0],'object_height_cm':{'pencil':.7,'eraser':1.2}}
def merged(config):
 result=copy.deepcopy(config);base=defaults();given=result.get('automation',{})
 for key,value in given.items():
  if key in ['class_map','disposal','pickup_overrides','verified','object_height_cm'] and isinstance(value,dict):base[key].update(copy.deepcopy(value))
  else:base[key]=copy.deepcopy(value)
 result['automation']=base;return result

def validate_auto(config):
 a=config['automation']
 numeric={'confidence':(.05,.95),'stable_frames':(3,10),'max_frame_age_s':(1,20),'target_timeout_s':(5,90),'max_cycles':(1,20),'base_zero_deg':(0,180),'distance_offset_cm':(-50,50),'lookup_tolerance_cm':(.1,2),'minimum_spacing_cm':(.5,10),'settle_s':(.1,3),'wrist_zero_deg':(0,180),'reference_yaw_deg':(-180,180),'yaw_tolerance_deg':(1,30),'camera_height_cm':(0,300)}
 for key,(low,high) in numeric.items():
  v=a[key]
  if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not low<=v<=high:raise ValueError(f'Thông số tự động {key} cần trong {low}–{high}.')
 for key in ['stable_frames','max_cycles','image_size']:
  if type(a[key]) is not int:raise ValueError(f'{key} phải là số nguyên.')
 if a['image_size'] not in [320,480,640]:raise ValueError('Kích thước AI dùng 320, 480 hoặc 640.')
 if a['base_sign'] not in [-1,1] or a['wrist_sign'] not in [-1,1]:raise ValueError('Chiều quay phải là -1 hoặc 1.')
 if type(a['wrist_enabled']) is not bool:raise ValueError('wrist_enabled phải là true/false.')
 if set(a['verified'])!=set(FLAGS) or any(type(v) is not bool for v in a['verified'].values()):raise ValueError('Thiếu các xác nhận hiệu chuẩn tự động.')
 if set(a['class_map'])!=set(LABELS) or any(v not in ['paper','metal','plastic'] for v in a['class_map'].values()):raise ValueError('Ánh xạ nhãn phải dùng bảng paper/metal/plastic của repo.')
 if len(a['camera_xy_cm'])!=2 or not np.isfinite(np.asarray(a['camera_xy_cm'],float)).all():raise ValueError('Tọa độ camera không hợp lệ.')
 for label in LABELS:
  if not .1<=a['object_height_cm'][label]<=5:raise ValueError('Chiều cao vật cần trong 0.1–5 cm.')
  for key in a['pickup_overrides'][label]:
   if str(key) not in [str(i) for i in range(15,27)]:raise ValueError('Khóa tư thế cần trong 15–26 cm.')
 if a['homography'] is not None:
  h=np.asarray(a['homography'],float)
  if h.shape!=(3,3) or not np.isfinite(h).all() or abs(np.linalg.det(h))<1e-10:raise ValueError('Ánh xạ camera không hợp lệ.')
  if len(a['resolution'])!=2 or any(type(v) is not int or v<32 for v in a['resolution']):raise ValueError('Thiếu độ phân giải hiệu chuẩn.')
  polygon=np.asarray(a['world_cm'],np.float32)
  if polygon.shape!=(4,2) or not np.isfinite(polygon).all() or not cv2.isContourConvex(polygon):raise ValueError('Thiếu vùng gắp hiệu chuẩn.')
 for values in [a['home'],*a['disposal'].values(),*[p for table in a['pickup_overrides'].values() for p in table.values()]]:
  if values is not None:check_angles(config,values)
 return config

def check_angles(config,values):
 if len(values)!=6:raise ValueError('Cần sáu góc tư thế.')
 for servo,v in zip(config['servo'],values):
  if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not servo['min_deg']<=v<=servo['max_deg']:raise ValueError(f"{servo['name']}: tư thế vượt giới hạn.")

def parse_batch(command):
 parts=re.findall(r'S([1-6])A(\d{1,3})',command)
 if not parts or ''.join(f'S{i}A{v}' for i,v in parts)!=command:raise ValueError('Chuỗi lệnh tư thế không hợp lệ.')
 if len({i for i,_ in parts})!=len(parts):raise ValueError('Khớp xuất hiện hai lần trong cùng lệnh.')
 if any(not 0<=int(v)<=180 for _,v in parts):raise ValueError('Góc lệnh ngoài 0–180.')
 return [(int(i),int(v)) for i,v in parts]

def command_from_pose(values,*,exclude=()):
 return ''.join(f'S{logical}A{int(round(values[LOGICAL_IDS.index(logical)]))}' for logical in range(1,7) if logical not in exclude)

def apply_batch(config,current,command):
 result=list(current)
 for logical,angle in parse_batch(command):result[LOGICAL_IDS.index(logical)]=angle
 check_angles(config,result);return result

def calibrated(config,pixels,world,resolution):
 p=np.asarray(pixels,np.float32);w=np.asarray(world,np.float32)
 if p.shape!=(4,2) or w.shape!=(4,2) or not np.isfinite(p).all() or not np.isfinite(w).all():raise ValueError('Cần bốn cặp điểm ảnh và tọa độ bàn (cm).')
 for points in [p,w]:
  if not cv2.isContourConvex(points) or abs(cv2.contourArea(points))<4:raise ValueError('Bốn điểm phải tạo tứ giác lồi, chọn theo chu vi.')
 width,height=resolution
 if any(x<0 or y<0 or x>=width or y>=height for x,y in p):raise ValueError('Điểm pixel nằm ngoài ảnh.')
 result=merged(config);a=result['automation'];a.update(homography=cv2.getPerspectiveTransform(p,w).tolist(),pixels=p.tolist(),world_cm=w.tolist(),resolution=list(resolution));a['verified']=dict(FLAGS);validate_auto(result);return result

def project(config,pixels,label=None):
 a=config['automation'];h=a['homography']
 if h is None:raise ValueError('Chưa hiệu chuẩn bốn điểm mặt bàn.')
 points=cv2.perspectiveTransform(np.asarray(pixels,np.float32).reshape(1,-1,2),np.asarray(h,float))[0]
 if label and a['camera_height_cm']>0:
  origin=np.asarray(a['camera_xy_cm']);points=origin+(points-origin)*(1-a['object_height_cm'][label]/a['camera_height_cm'])
 return points

def wrap_half(angle):return (float(angle)+90)%180-90

def table_control(config):
 # Call the exact upstream table initializer without constructing/opening serial.
 obj=ServoControl.__new__(ServoControl);obj.load_positions();a=config['automation']
 for label,entries in a['pickup_overrides'].items():
  table=obj.get_position_data_for_object(a['class_map'][label])
  for key,pose in entries.items():table[str(key)]=command_from_pose(pose,exclude=(1,5))
 return obj

def object_geometry(config,obj):
 a=config['automation'];center=obj.get('xy_cm')
 if center is None:raise ValueError(obj.get('reason') or 'Chưa có tọa độ vật.')
 if obj.get('reason'):raise ValueError(obj['reason'])
 x,y=map(float,center)
 if not all(map(math.isfinite,[x,y])):raise ValueError('Tọa độ vật không hữu hạn.')
 if cv2.pointPolygonTest(np.asarray(a['world_cm'],np.float32),(x,y),False)<0:raise ValueError('Vật ngoài vùng gắp.')
 radius=math.hypot(x,y);bearing=math.degrees(math.atan2(x,y));base=int(round(a['base_zero_deg']+a['base_sign']*bearing))
 lookup=radius+a['distance_offset_cm'];control=table_control(config);source=a['class_map'][obj['label']]
 key=control.get_nearest_distance_key(int(round(lookup)),source,max_delta=0)
 if key is None or abs(float(key)-lookup)>a['lookup_tolerance_cm']:raise ValueError('Vật chưa gần hàng tư thế đã hiệu chuẩn; không đoán tư thế ngoài bảng.')
 yaw=obj.get('angle_deg')
 wrist=None
 if yaw is not None:
  delta=wrap_half(yaw-a['reference_yaw_deg']+bearing)
  if a['wrist_enabled']:
   candidates=[a['wrist_zero_deg']+a['wrist_sign']*(delta+180*k) for k in [-1,0,1]];servo=config['servo'][3]
   candidates=[v for v in candidates if servo['min_deg']<=v<=servo['max_deg']]
   if not candidates:raise ValueError('Hướng vật ngoài hành trình xoay cổ tay đã đặt.')
   wrist=int(round(min(candidates,key=lambda v:abs(v-a['wrist_zero_deg']))))
  elif abs(delta)>a['yaw_tolerance_deg']:raise ValueError('Hướng vật chưa phù hợp; cần hiệu chuẩn xoay kẹp hoặc đặt vật theo hướng mẫu.')
 elif obj['label']=='pencil':raise ValueError('Không xác định được hướng bút chì.')
 return {'base':base,'wrist':wrist,'distance_cm':radius,'lookup_cm':lookup,'distance_key':key,'source_class':source}

def make_plan(config,obj,current):
 a=config['automation'];g=object_geometry(config,obj);control=table_control(config);label=obj['label'];opened=int(config['gripper_open_deg']);closed=int(config['gripper_close_deg'][label])
 pickup=control.get_pickup_command(g['distance_key'],g['source_class'])
 if not pickup:raise ValueError('Không có tư thế gắp trong bảng gốc.')
 # Source pickup tables include S5A105; use the configured open value for the new objects.
 pickup=''.join(f'S{i}A{opened if i==5 else v}' for i,v in parse_batch(pickup))
 disposal=command_from_pose(a['disposal'][label],exclude=(5,)) if a['disposal'][label] else None
 rest=command_from_pose(a['home'],exclude=(5,)) if a['home'] else None
 commands=build_sorting_sequence(control,g['distance_key'],g['source_class'],opened=opened,closed=closed,pickup=pickup,disposal=disposal,rest=rest)
 center=f"S1A{g['base']}"+(f"S6A{g['wrist']}" if g['wrist'] is not None else '')
 names=['Đọc khoảng cách từ mặt bàn đã hiệu chuẩn','Mở kẹp','Đưa tới tư thế gắp','Giữ vật','Đưa tới hộp '+('bút chì' if label=='pencil' else 'tẩy'),'Mở kẹp thả vật','Về tư thế quan sát']
 stages=[{'name':'Căn đế và hướng kẹp','command':center}]
 stages.extend({'name':name,'command':None if cmd=='DIST' else cmd} for name,cmd in zip(names,commands))
 previous=list(current)
 for stage in stages:
  if stage['command']:previous=apply_batch(config,previous,stage['command'])
  stage['angles']=list(previous)
 return {'object':copy.deepcopy(obj),'geometry':g,'stages':stages,'created':__import__('time').monotonic(),'config_signature':__import__('hashlib').sha256(__import__('json').dumps(config,sort_keys=True).encode()).hexdigest()}
