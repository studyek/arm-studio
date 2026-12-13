"""Snapshot camera, pretrained detector and planar grasp estimation."""
import ipaddress
import os
import threading
import time
import urllib.request
from urllib.parse import urlparse

import cv2
import numpy as np
from .core import ROOT


def camera_url(value):
    u=urlparse(value)
    if u.scheme!='http' or not u.hostname or u.username or u.password:
        raise ValueError('Dùng URL http://IP-noi-bo/capture của ESP32-CAM.')
    try:address=ipaddress.ip_address(u.hostname)
    except ValueError:raise ValueError('Nhập địa chỉ IP camera, ví dụ 192.168.1.100.')
    if not address.is_private or address.is_loopback or address.is_link_local:
        raise ValueError('Camera phải ở mạng LAN riêng.')
    return value


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):raise ValueError('Camera redirect bị từ chối.')


class Camera:
    def __init__(self):
        self.frame=None;self.time=0.;self.error='Chưa kết nối camera.';self.lock=threading.Lock()
        self.url='';self.running=False;self.thread=None;self.config=None

    def start(self,c):
        self.stop();self.url=camera_url(c['camera_url']);self.config=c
        self.frame=None;self.time=0;self.running=True
        self.thread=threading.Thread(target=self._loop,daemon=True);self.thread.start()

    def stop(self):
        self.running=False
        if self.thread:self.thread.join(4)
        self.frame=None;self.time=0

    def _loop(self):
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        while self.running:
            try:
                url=self.url+('&' if '?' in self.url else '?')+'t='+str(time.time_ns())
                with opener.open(url,timeout=2) as response:data=response.read(2_000_001)
                if len(data)>2_000_000:raise ValueError('Ảnh quá lớn.')
                frame=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR)
                if frame is None:raise ValueError('Camera chưa trả JPEG hợp lệ.')
                if self.config.get('intrinsics') is not None:
                    frame=cv2.undistort(frame,np.array(self.config['intrinsics']),np.array(self.config['distortion']))
                with self.lock:self.frame=frame;self.time=time.monotonic();self.error=''
            except Exception as exc:
                self.error=str(exc)
            time.sleep(.25)

    def snapshot(self):
        with self.lock:
            if self.frame is None or time.monotonic()-self.time>3:
                raise RuntimeError('Camera mất ảnh hoặc ảnh cũ. '+self.error)
            return self.frame.copy(),self.time


class Vision:
    def __init__(self):
        self.model=None
        self.background=None
        path=ROOT/'data/background.jpg'
        if path.exists():self.background=cv2.imread(str(path))
        self.lock=threading.Lock()

    def load(self):
        os.environ.setdefault('YOLO_CONFIG_DIR',str(ROOT/'data/yolo'))
        from ultralytics import YOLOWorld
        path=ROOT/'models/pencil_eraser_world.pt'
        if not path.exists():raise RuntimeError('Chưa có model. Chạy setup_model.py trước.')
        self.model=YOLOWorld(str(path))

    def detect(self,c,frame,stamp):
        with self.lock:
            if self.model is None:self.load()
            results=self.model.predict(frame,conf=c['confidence'],imgsz=c['image_size'],device=c['device'],verbose=False)[0]
            objects=[]
            for index,box in enumerate(results.boxes):
                label=results.names[int(box.cls.item())]
                if label not in ['pencil','eraser']:continue
                bbox=box.xyxy[0].cpu().numpy().tolist()
                item={'id':index,'label':label,'confidence':round(float(box.conf.item()),3),'bbox':bbox,'reason':'','frame_time':stamp}
                try:item.update(self.grasp(c,frame,bbox,label))
                except (ValueError,RuntimeError) as exc:item['reason']=str(exc)
                objects.append(item)
            # Reject crowded boxes conservatively; neighbours must leave room for fingers.
            for item in objects:
                if item.get('xy_mm') is None:continue
                for other in objects:
                    if other['id']==item['id']:continue
                    ax,ay,bx,by=item['bbox'];cx,cy,dx,dy=other['bbox']
                    if min(bx+10,dx)>max(ax-10,cx) and min(by+10,dy)>max(ay-10,cy):
                        item['reason']='Hai vật quá gần nhau trong ảnh.'
            return sorted(objects,key=lambda o:o['confidence'],reverse=True)

    def grasp(self,c,frame,bbox,label):
        if c['homography'] is None:raise ValueError('Chưa hiệu chuẩn camera.')
        height,width=frame.shape[:2]
        if c['image_resolution']!=[width,height]:raise ValueError('Độ phân giải ảnh thay đổi; hiệu chuẩn lại.')
        if self.background is None or self.background.shape!=frame.shape:
            raise ValueError('Chụp nền bàn trống trước khi xác định hướng gắp.')
        x1,y1,x2,y2=np.round(bbox).astype(int)
        if x1<3 or y1<3 or x2>width-3 or y2>height-3:raise ValueError('Vật sát mép ảnh.')
        x1=max(0,x1-3);y1=max(0,y1-3);x2=min(width,x2+3);y2=min(height,y2+3)
        diff=cv2.absdiff(frame,self.background)
        mask=np.max(diff[y1:y2,x1:x2],axis=2).astype(np.uint8)
        _,mask=cv2.threshold(mask,30,255,cv2.THRESH_BINARY)
        mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
        contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        contours=sorted([v for v in contours if cv2.contourArea(v)>25],key=cv2.contourArea,reverse=True)
        if not contours or (len(contours)>1 and cv2.contourArea(contours[1])>.25*cv2.contourArea(contours[0])):
            raise ValueError('Biên vật chưa rõ; kiểm tra nền/ánh sáng.')
        contour=contours[0].reshape(-1,2).astype(float)+[x1,y1]
        H=np.asarray(c['homography'],float)
        plane=cv2.perspectiveTransform(contour.astype(np.float32).reshape(1,-1,2),H)[0]
        # Camera installed normal to tabletop; approximate height parallax correction.
        h=c['object_height_mm'][label];origin=np.asarray(c['camera_xy_mm'])
        plane=origin+(plane-origin)*(1-h/c['camera_height_mm'])
        rect=cv2.minAreaRect(plane.astype(np.float32))
        corners=cv2.boxPoints(rect);edges=np.roll(corners,-1,axis=0)-corners
        edge=edges[np.argmax(np.linalg.norm(edges,axis=1))]
        yaw=float(np.degrees(np.arctan2(edge[1],edge[0]))%180)
        center=np.asarray(rect[0])
        lengths=sorted(rect[1])
        if lengths[0]<1 or lengths[1]<3:raise ValueError('Kích thước vật sau hiệu chuẩn không hợp lệ.')
        if label=='pencil' and lengths[1]/lengths[0]<2:raise ValueError('Hướng bút chưa rõ.')
        if cv2.pointPolygonTest(np.float32(c['workspace_mm']),tuple(map(float,center)),False)<0:
            raise ValueError('Vật ngoài vùng gắp.')
        return {'xy_mm':center.tolist(),'angle_deg':round(yaw,1),'size_mm':lengths,'pixel_center':np.mean(contour,axis=0).tolist()}
