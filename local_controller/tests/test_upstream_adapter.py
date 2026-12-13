import copy,sys,threading,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pytest
from repo_transport import RepoControl,ServoControl,LOGICAL_IDS
from app.robot import Robot,default_config,validate

class FakeSerial:
    def __init__(self,*args,**kwargs):self.sent=[];self.in_waiting=1
    def write(self,data):self.sent.append(data)
    def readline(self):return b'OK\n'
    def close(self):pass

@pytest.fixture
def original(monkeypatch):
    import controller.servo_controller as module
    monkeypatch.setattr(module.serial,'Serial',FakeSerial)
    return ServoControl(COM='FAKE',initialize=False)

def test_connect_does_not_move_by_default_in_facade(original):
    assert original.ser.sent==[]

def test_original_gripper_commands_are_unchanged(original,monkeypatch):
    monkeypatch.setattr('controller.servo_controller.time.sleep',lambda *_:None)
    original.openGripper();original.closeGripper()
    assert original.ser.sent==[b'S5A100\n',b'S5A40\n']

def test_original_pickup_and_disposal_tables(original):
    assert original.get_pickup_command('20','paper')=='S2A50S3A140S4A120S5A105'
    assert original.get_disposal_command('paper')=='S1A70S2A120S3A40'
    assert original.get_return_command()=='S1A90S2A90S3A90S4A90'

def test_physical_mapping_arm():
    link=RepoControl.__new__(RepoControl);sent=[]
    link.control=lambda name,args:sent.append((name,args))
    link.arm(32,[10,20,30,40,50,60])
    assert sent==[('ARM',[32,10,20,30,50,60,40])]
    assert LOGICAL_IDS[5]==5 and link.angles[5]==60

def test_invalid_channel_mapping_rejected():
    c=default_config();c['servo'][5]['logical_id']=6
    with pytest.raises(ValueError):validate(c)

@pytest.fixture
def robot(monkeypatch):
    r=Robot();monkeypatch.setattr(r,'persist_config',lambda:None)
    yield r
    r.close()

def test_real_motion_requires_arm(robot):
    with pytest.raises(ValueError):robot.action('target',{'joint':5,'angle':100})
    with pytest.raises(ValueError):robot.action('jog',{'joint':5,'delta':5})

def test_demo_target_is_explicit_and_cancelable(robot):
    robot.action('demo',{'enabled':True})
    assert robot.angles()==[90]*6 and not robot.running
    robot.action('target',{'joint':5,'angle':100});robot.worker.join(3)
    assert robot.angles()[5]==100 and not robot.error
    robot.action('target',{'joint':5,'angle':140});time.sleep(.1);robot.action('stop',{});robot.worker.join(2)
    assert robot.angles()[5]<140 and robot.cancel.is_set()

def test_range_and_step_rejected_before_motion(robot):
    robot.action('demo',{'enabled':True})
    for payload in [{'joint':5,'angle':181},{'joint':5,'angle':-1}]:
        with pytest.raises(ValueError):robot.action('target',payload)
    with pytest.raises(ValueError):robot.action('jog',{'joint':5,'delta':11})

def test_demo_gripper_calls_original_angle_targets(robot):
    robot.action('demo',{'enabled':True})
    robot.action('grip_move',{'key':'open'});robot.worker.join(3)
    assert robot.angles()[5]==100
    robot.action('grip_move',{'key':'pencil'});robot.worker.join(4)
    assert robot.angles()[5]==40

def test_uncalibrated_robot_cannot_start_automatic(robot):
    for name in ['run','scan','preview']:
        with pytest.raises((ValueError,RuntimeError)):robot.action(name,{})
    assert robot.history==__import__('collections').deque(maxlen=500)
