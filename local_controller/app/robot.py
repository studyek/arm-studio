"""Web facade for upstream angle commands, without alternate IK/pickup logic."""
import copy,json,threading,time
from collections import deque
import cv2,numpy as np
from pathlib import Path
from repo_transport import RepoControl,LOGICAL_IDS
from .vision import Camera
from .automation import Automation
from .auto_planner import merged,validate_auto
ROOT=Path(__file__).resolve().parents[1]
CFG=ROOT/'data/repo_config.json'
NAMES=['Đế','Vai','Khuỷu','Xoay cổ tay','Gập cổ tay','Kẹp']
def default_config():
    return {'camera_url':'http://192.168.1.100/capture','intrinsics':None,'distortion':None,'movement_delay_ms':100,'servo':[{'name':name,'channel':i,'logical_id':LOGICAL_IDS[i],'min_deg':0,'max_deg':180,'initial_deg':90} for i,name in enumerate(NAMES)],'gripper_open_deg':100,'gripper_close_deg':{'pencil':40,'eraser':40},'gripper_taught':{'open':True,'pencil':True,'eraser':True},'poses':{},'verified':{'servo_limits':False,'geometry':False,'camera':False,'power':False,'routes':False,'vision':False},'upstream_classes':['paper','metal','plastic']}
def validate(c):
    from .vision import camera_url
    camera_url(c['camera_url'])
    if len(c['servo'])!=6:raise ValueError('Cần sáu servo.')
    for i,s in enumerate(c['servo']):
        if s['channel']!=i or s['logical_id']!=LOGICAL_IDS[i]:raise ValueError('Sơ đồ kênh firmware cố định: S1→0, S2→1, S3→2, S4→4, S5→5, S6→3.')
        if not 0<=s['min_deg']<s['max_deg']<=180 or not s['min_deg']<=s['initial_deg']<=s['max_deg']:raise ValueError('Giới hạn góc không hợp lệ.')
    if c['movement_delay_ms']!=100:raise ValueError('Giữ MOVEMENT_SPEED=100 ms theo firmware gốc.')
    for v in [c['gripper_open_deg'],*c['gripper_close_deg'].values()]:
        if not c['servo'][5]['min_deg']<=v<=c['servo'][5]['max_deg']:raise ValueError('Mốc kẹp ngoài giới hạn.')
    return validate_auto(merged(c))
class Robot(Automation):
    def __init__(self):
        self.config=validate(json.loads(CFG.read_text(encoding='utf-8-sig'))) if CFG.exists() else default_config()
        self.link=None;self.camera=Camera();self.demo=False;self.demo_angles=[90]*6;self.running=False;self.paused=threading.Event();self.cancel=threading.Event();self.alive=True
        self.phase='Chưa kết nối';self.error='';self.logs=deque(maxlen=100);self.history=deque(maxlen=500);self.telemetry=deque(maxlen=300);self.objects=[];self.plan=[];self.counts={'pencil':0,'eraser':0};self.last_ui=time.monotonic();self.lock=threading.RLock();self.worker=None
        self.init_automation();self.demo_config=None
        self.monitor=threading.Thread(target=self._monitor,daemon=True);self.monitor.start()
    def log(self,text):self.logs.append({'time':time.strftime('%H:%M:%S'),'text':text})
    def angles(self):return list(self.demo_angles if self.demo else self.link.angles if self.link else [90]*6)
    def _monitor(self):
        while self.alive:
            if self.running and time.monotonic()-self.last_ui>3:self.stop('Giao diện mất kết nối.')
            self.telemetry.append({'t':time.time(),'angles':self.angles()});time.sleep(.3)
    def status(self):
        self.last_ui=time.monotonic()
        return {'connected':bool(self.link and self.link.alive),'armed':self.link.mask if self.link else 0,'halted':self.link.halted if self.link else True,'running':self.running,'paused':self.paused.is_set(),'demo':self.demo,'phase':self.phase,'error':self.error,'angles':self.angles(),'config':copy.deepcopy(self.config),'camera_age':round(time.monotonic()-self.camera.time,1) if self.camera.time else None,'camera_error':self.camera.error,'objects':copy.deepcopy(self.objects),'plan':copy.deepcopy(self.plan),'counts':dict(self.counts),'history':list(self.history),'telemetry':list(self.telemetry),'logs':list(self.logs),'logic':'upstream ServoControl: S<n>A<angle>, 100..600 ticks, 1 degree / 100ms','automatic_available':True,'auto_mode':self.auto_mode}
    def persist_config(self):
        if self.demo:raise ValueError('Không lưu cấu hình thử nghiệm mô phỏng vào robot thật.')
        validate(self.config);CFG.parent.mkdir(exist_ok=True);temp=CFG.with_suffix('.tmp');temp.write_text(json.dumps(self.config,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(CFG)
    def check_angles(self,values):
        if len(values)!=6:raise ValueError('Cần sáu góc.')
        for s,a in zip(self.config['servo'],values):
            if not isinstance(a,(int,float)) or not np.isfinite(a) or not s['min_deg']<=a<=s['max_deg']:raise ValueError(f"{s['name']}: góc vượt giới hạn.")
    def ensure_move(self,i):
        if not self.demo and (not self.link or not self.link.alive or self.link.halted or not self.link.mask&(1<<i)):raise ValueError('Kênh chưa bật hoặc chuyển động đang khóa.')
    def launch(self,fn):
        if self.running:raise ValueError('Đang chạy lệnh trước.')
        self.running=True;self.error='';self.cancel.clear();self.phase='Đang chuyển động';self.last_ui=time.monotonic()
        def run():
            try:fn()
            except Exception as e:self.error=str(e);self.log(self.error);self.stop(self.error)
            finally:self.running=False;self.phase='Đã dừng' if self.error else 'Sẵn sàng'
        self.worker=threading.Thread(target=run,daemon=True);self.worker.start()
    def move(self,i,angle,key=None):
        self.ensure_move(i);target=self.angles();target[i]=angle;self.check_angles(target)
        def execute():
            if self.demo:
                current=self.demo_angles[i]
                for a in range(current,angle,1 if angle>current else -1):
                    if self.cancel.wait(.025):raise RuntimeError('Đã dừng mô phỏng.')
                    self.demo_angles[i]=a
                self.demo_angles[i]=angle
            else:
                self.link.cancel=self.cancel
                if key=='open' and angle==100:self.link.openGripper()
                elif key in ['pencil','eraser'] and angle==40:self.link.closeGripper()
                else:self.link.moveServoSingle(LOGICAL_IDS[i],angle)
            self.log(f'S{LOGICAL_IDS[i]}A{angle} — hoàn tất lệnh')
        self.launch(execute)
    def stop(self,reason='Đã nhấn dừng'):
        self.cancel.set();self.error=reason;self.phase='Đã dừng';self.log(reason)
        if self.link and self.link.alive:
            try:self.link.stop()
            except Exception as e:self.log(str(e))
    def action(self,name,p):
        if name=='stop':self.stop();return {}
        if name in ['scan','run','preview','calibrate','background','pose','pause','resume','auto_config','demo_scene','review']:
            return self.auto_action(name,p)
        if self.running:raise ValueError('Đang chạy, hãy dừng trước khi thay đổi.')
        if name=='demo':
            if self.link:self.link.off();self.link.close();self.link=None
            enabled=bool(p['enabled'])
            if enabled and not self.demo:self.demo_config=copy.deepcopy(self.config)
            if not enabled and self.demo and self.demo_config:self.config=self.demo_config;self.demo_config=None
            self.camera.stop();self.demo=enabled;self.objects=[];self.plan=[];self.last_plan=None;self.error='';self.phase='Mô phỏng' if self.demo else 'Chưa kết nối';return {}
        if name=='connect':
            if self.demo:raise ValueError('Tắt mô phỏng trước.')
            if self.link:self.link.close()
            self.link=RepoControl(p['port']);self.phase='UNO kết nối, đầu ra đang tắt';self.error='';self.log('Kết nối REPO1 · 9600 baud · logic repository');return {}
        if name=='disconnect':
            if not p.get('confirmed'):raise ValueError('Đỡ tay trước khi ngắt.')
            if self.link:self.link.off();self.link.close();self.link=None
            return {}
        if name=='arm':
            if not p.get('confirmed'):raise ValueError('Xác nhận vị trí và góc ban đầu trước.')
            values=[int(v) for v in p['angles']];self.check_angles(values);mask=int(p['mask'])
            if not 1<=mask<=63:raise ValueError('Mặt nạ kênh không hợp lệ.')
            if self.demo:self.demo_angles=values
            else:
                if not self.link:raise ValueError('Chưa kết nối UNO.')
                self.link.arm(mask,values)
            self.error='';return {}
        if name=='off':
            if not p.get('confirmed'):raise ValueError('Đỡ tay trước khi tắt lực giữ.')
            if self.link:self.link.off()
            return {}
        if name in ['jog','target','grip_move']:
            key=None
            if name=='grip_move':
                key=p['key']
                if key not in ['open','pencil','eraser']:raise ValueError('Mốc không hợp lệ.')
                i=5;angle=self.config['gripper_open_deg'] if key=='open' else self.config['gripper_close_deg'][key]
            else:
                i=int(p['joint'])
                if not 0<=i<6:raise ValueError('Khớp không hợp lệ.')
                if name=='jog':
                    delta=int(p['delta'])
                    if abs(delta)>10:raise ValueError('Bước tối đa 10 độ.')
                    angle=self.angles()[i]+delta
                else:angle=int(p['angle'])
            self.move(i,angle,key);return {}
        if name=='grip_save':
            if self.demo:raise ValueError('Không lưu góc mô phỏng.')
            self.ensure_move(5);key=p['key'];value=self.angles()[5]
            if key=='open':self.config['gripper_open_deg']=value
            elif key in ['pencil','eraser']:self.config['gripper_close_deg'][key]=value
            else:raise ValueError('Mốc không hợp lệ.')
            self.persist_config();return {}
        if name=='config':
            if self.link and self.link.mask:raise ValueError('Đỡ tay, tắt đầu ra trước khi sửa cấu hình.')
            self.config=validate(copy.deepcopy(p['config']));self.persist_config();return {}
        if name=='camera':
            if self.demo:raise ValueError('Tắt mô phỏng trước.')
            self.camera.start(self.config);return {}
        raise ValueError('Lệnh không hỗ trợ trong chế độ logic repository.')
    def image(self):
        if self.demo:
            f=np.full((480,640,3),30,np.uint8);cv2.putText(f,'SIMULATION - NO CAMERA',(35,230),cv2.FONT_HERSHEY_SIMPLEX,.7,(200,200,200),2)
        else:
            try:f,_=self.camera.snapshot()
            except Exception:
                f=np.full((480,640,3),25,np.uint8);cv2.putText(f,'Camera offline',(170,240),cv2.FONT_HERSHEY_SIMPLEX,.8,(150,150,150),2)
        for obj in list(self.objects):
            if not self.demo and (not self.camera.time or time.monotonic()-obj['stamp']>self.config['automation']['max_frame_age_s']):continue
            x1,y1,x2,y2=map(int,obj['bbox']);cv2.rectangle(f,(x1,y1),(x2,y2),(80,200,130),2);cv2.putText(f,f"{obj['label']} {obj['confidence']:.0%}",(x1,max(20,y1-8)),cv2.FONT_HERSHEY_SIMPLEX,.5,(80,200,130),1)
        return cv2.imencode('.jpg',f)[1].tobytes()
    def close(self):
        self.cancel.set();self.alive=False
        if self.link:self.link.close()
        self.camera.stop()
