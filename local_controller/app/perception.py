"""Local, saved-vocabulary detector. Never downloads a model during operation."""
import os,time,threading,math
from pathlib import Path
import cv2,numpy as np
from .auto_planner import project,LABELS
ROOT=Path(__file__).resolve().parents[1]

class Perception:
 def __init__(self):
  self.model=None;self.lock=threading.Lock();self.background=None
 def load(self):
  if self.model is not None:return
  os.environ.setdefault('YOLO_CONFIG_DIR',str(ROOT/'data/yolo'))
  from ultralytics import YOLOWorld
  path=ROOT/'models/pencil_eraser_world.pt'
  if not path.exists():raise ValueError('Thiếu model nhận diện trong thư mục models.')
  self.model=YOLOWorld(str(path))
  if set(self.model.names.values())!=set(LABELS):raise ValueError('Model chưa có đúng hai nhãn pencil / eraser.')
 def detect(self,config,frame,stamp):
  a=config['automation'];h,w=frame.shape[:2]
  if a['homography'] is not None and a['resolution']!=[w,h]:raise ValueError('Độ phân giải camera khác lúc hiệu chuẩn. Hiệu chuẩn lại.')
  with self.lock:
   self.load();result=self.model.predict(frame,conf=a['confidence'],imgsz=a['image_size'],device='cpu',verbose=False)[0]
  objects=[]
  for box in result.boxes:
   label=result.names[int(box.cls.item())]
   if label not in LABELS:continue
   x1,y1,x2,y2=box.xyxy[0].cpu().numpy().tolist();center=[(x1+x2)/2,(y1+y2)/2]
   obj={'label':label,'confidence':float(box.conf.item()),'bbox':[x1,y1,x2,y2],'center_px':center,'stamp':stamp,'angle_deg':None,'xy_cm':None,'reason':''}
   try:
    if self.background is None:raise ValueError('Chụp nền bàn trống để tìm tâm và hướng vật.')
    if self.background.shape!=frame.shape:raise ValueError('Ảnh nền khác kích thước camera.')
    mask=cv2.threshold(cv2.cvtColor(cv2.absdiff(frame,self.background),cv2.COLOR_BGR2GRAY),30,255,cv2.THRESH_BINARY)[1]
    mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    roi=np.zeros_like(mask);roi[max(0,int(y1)):min(h,int(y2)+1),max(0,int(x1)):min(w,int(x2)+1)]=255;mask=cv2.bitwise_and(mask,roi)
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    contours=[c for c in contours if cv2.contourArea(c)>35]
    if not contours:raise ValueError('Không tách được vật khỏi nền; kiểm tra ánh sáng.')
    contours.sort(key=cv2.contourArea,reverse=True)
    if len(contours)>1 and cv2.contourArea(contours[1])>.25*cv2.contourArea(contours[0]):raise ValueError('Nhiều mảng trong một khung nhận diện; bỏ qua.')
    contour=contours[0];mom=cv2.moments(contour);center=[mom['m10']/mom['m00'],mom['m01']/mom['m00']];obj['center_px']=center
    obj['xy_cm']=project(config,[center],label)[0].astype(float).tolist()
    world=project(config,contour.reshape(-1,2),label);rect=cv2.minAreaRect(world.astype(np.float32));corners=cv2.boxPoints(rect);edges=np.roll(corners,-1,axis=0)-corners;edge=edges[np.argmax(np.linalg.norm(edges,axis=1))]
    sizes=rect[1]
    if min(sizes)>0 and max(sizes)/min(sizes)>1.35:obj['angle_deg']=math.degrees(math.atan2(float(edge[1]),float(edge[0])))%180
    elif label=='pencil':raise ValueError('Hướng bút chì chưa rõ.')
   except (ValueError,RuntimeError) as exc:obj['reason']=str(exc)
   objects.append(obj)
  return sorted(objects,key=lambda o:o['confidence'],reverse=True)

def match_stable(previous,current,tolerance_cm=.7):
 """Require the same label, center and heading on distinct camera frames."""
 if not previous or not current:return False
 if previous['label']!=current['label'] or previous['stamp']==current['stamp']:return False
 if previous.get('xy_cm') is None or current.get('xy_cm') is None:return False
 if math.dist(previous['xy_cm'],current['xy_cm'])>tolerance_cm:return False
 x,y=previous.get('angle_deg'),current.get('angle_deg')
 return (x is None and y is None) or (x is not None and y is not None and abs((x-y+90)%180-90)<10)
