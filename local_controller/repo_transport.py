"""Desktop transport around the repository's actual ServoControl class.
All pickup tables, openGripper/closeGripper and command strings come from upstream.
"""
import sys,time,threading
from pathlib import Path
SOURCE=Path(__file__).resolve().parents[1]/'IoT-Robotic-Arm/src'
sys.path.insert(0,str(SOURCE))
from controller.servo_controller import ServoControl

LOGICAL_IDS=[1,2,3,6,4,5] # physical UI order base,shoulder,elbow,roll,pitch,grip
class LockedSerial:
    def __init__(self,port):self.port=port;self.lock=threading.Lock()
    def write(self,data):
        with self.lock:return self.port.write(data)
    def __getattr__(self,name):return getattr(self.port,name)

class RepoControl(ServoControl):
    def __init__(self,port):
        super().__init__(COM=port,initialize=False)
        self.ser.timeout=.1;self.ser.write_timeout=.5;self.ser=LockedSerial(self.ser)
        self.condition=threading.Condition();self.transactions=threading.Lock()
        self.ready=False;self.alive=True;self.error='';self.mask=0;self.halted=True;self.moving=False
        self.angles=[90]*6;self.ok_count=0;self.expected_ok=0;self.acks={};self.cancel=None;self.messages=[]
        self.reader=threading.Thread(target=self._reader,daemon=True);self.reader.start()
        deadline=time.monotonic()+6
        while not self.ready and self.alive and time.monotonic()<deadline:self.write('HELLO');time.sleep(.25)
        if not self.ready:self.close();raise RuntimeError('UNO chưa có firmware REPO1. Nạp local_controller/firmware/repo_uno/repo_uno.ino, không dùng firmware SORTER1 cũ.')
    def write(self,command):self.ser.write((command+'\n').encode('ascii'))
    def _reader(self):
        beat=status=0
        try:
            while self.alive:
                now=time.monotonic()
                if now-beat>.3:self.write('PING');beat=now
                if now-status>.4:self.write('STATUS');status=now
                line=self.ser.readline().decode('ascii',errors='replace').strip()
                if not line:continue
                with self.condition:
                    if line=='READY REPO1':
                        if self.ready and self.mask:self.error='UNO khởi động lại';self.mask=0;self.halted=True
                        self.ready=True
                    elif line.startswith('STATE '):
                        parts=line.split()
                        if len(parts)==10:
                            self.mask=int(parts[1]);self.halted=bool(int(parts[2]));self.moving=bool(int(parts[3]))
                            logical=list(map(int,parts[4:]));self.angles=[logical[i-1] for i in LOGICAL_IDS]
                    elif line=='OK':self.ok_count+=1
                    elif line.startswith('ACK '):self.acks[line[4:]]=self.acks.get(line[4:],0)+1
                    elif line.startswith(('ERR ','FAULT ')):self.error=line;self.halted=True
                    self.messages.append(line);self.messages=self.messages[-100:];self.condition.notify_all()
        except Exception as exc:self.error=str(exc)
        finally:
            self.alive=False
            with self.condition:self.condition.notify_all()
    def wait_for_ok(self,timeout=30):
        deadline=time.monotonic()+timeout
        with self.condition:
            while self.ok_count<=self.expected_ok:
                if self.cancel and self.cancel.is_set():raise RuntimeError('Đã dừng chuyển động.')
                if not self.alive or self.error:raise RuntimeError(self.error or 'Mất UNO.')
                if time.monotonic()>deadline:raise TimeoutError('UNO không xác nhận OK. Không gửi lại tự động.')
                self.condition.wait(.1)
        return True
    def send_command(self,cmd_string):
        with self.transactions:
            self.expected_ok=self.ok_count
            if self.cancel and self.cancel.is_set():raise RuntimeError('Đã hủy chuỗi trước khi gửi lệnh.')
            if self.halted:raise RuntimeError('Cần bật đầu ra sau khi kiểm tra vị trí.')
            return super().send_command(cmd_string)
    def moveServoSingle(self,servo,angle):
        return self.send_command(f'S{servo}A{angle}')
    def control(self,name,args=()):
        baseline=self.acks.get(name,0);self.write(' '.join(map(str,[name,*args])))
        deadline=time.monotonic()+3
        with self.condition:
            while self.acks.get(name,0)<=baseline:
                if not self.alive:raise RuntimeError('Mất UNO.')
                if time.monotonic()>deadline:raise TimeoutError(f'UNO không xác nhận {name}.')
                self.condition.wait(.1)
    def arm(self,mask,physical_angles):
        self.error=''
        logical=[physical_angles[LOGICAL_IDS.index(i)] for i in range(1,7)]
        self.control('ARM',[mask,*logical]);self.angles=list(physical_angles);self.mask=mask;self.halted=False
    def stop(self):
        if self.alive:self.control('STOP')
        self.halted=True
    def off(self):
        if self.alive:self.control('OFF')
        self.mask=0;self.halted=True
    def close(self):
        if getattr(self,'alive',False):
            try:self.stop()
            except Exception:pass
        self.alive=False
        if getattr(self,'reader',None) and self.reader is not threading.current_thread():self.reader.join(1)
        self.ser.close()
