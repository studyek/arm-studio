import copy,sys,time,threading
from pathlib import Path
import pytest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.robot import Robot,default_config,validate
from app.auto_planner import calibrated,make_plan,table_control,project,apply_batch,validate_auto
from app.perception import match_stable
from controller.task_sequence import build_sorting_sequence

@pytest.fixture
def config():
 return calibrated(validate(default_config()),[[0,0],[639,0],[639,479],[0,479]],[[-10,14],[10,14],[10,26],[-10,26]],[640,480])
def obj(**kwargs):
 d={'label':'pencil','confidence':.9,'xy_cm':[0,19],'angle_deg':90,'stamp':time.monotonic(),'bbox':[10,20,30,100],'reason':''};d.update(kwargs);return d
def test_source_sequence_exact(config):
 c=table_control(config)
 assert build_sorting_sequence(c,'20','paper')==['DIST','S5A100','S2A50S3A140S4A120S5A105','S5A40','S1A70S2A120S3A40','S5A100','S1A90S2A90S3A90S4A90']
def test_plan_uses_actual_source_tables(config):
 p=make_plan(config,obj(),[90]*6)
 assert p['geometry']['distance_key']=='20'
 assert p['stages'][3]['command']=='S2A50S3A140S4A120S5A100'
 assert p['stages'][5]['command']=='S1A70S2A120S3A40'
def test_calibration_round_trip(config):
 assert project(config,[[0,0],[639,479]]).tolist()==pytest.approx(np.array([[-10,14],[10,26]]))
@pytest.mark.parametrize('item',[obj(xy_cm=[0,40]),obj(xy_cm=[0,19.49]),obj(angle_deg=0),obj(angle_deg=None),obj(reason='ambiguous foreground')])
def test_unreachable_or_unresolved_objects_rejected(config,item):
 with pytest.raises(ValueError):make_plan(config,item,[90]*6)
def test_unsafe_angle_stops_plan_before_motion(config):
 config['servo'][1]['max_deg']=100
 with pytest.raises(ValueError):make_plan(config,obj(),[90]*6)
def test_taught_pose_keeps_base_and_gripper_from_sequence(config):
 config['automation']['pickup_overrides']['pencil']['20']=[13,55,110,92,106,12]
 p=make_plan(config,obj(),[90]*6)
 assert p['stages'][3]['command']=='S2A55S3A110S4A106S6A92'
 assert p['stages'][4]['command']=='S5A40'
def test_physical_order_mapping(config):
 assert apply_batch(config,[90]*6,'S4A30S5A40S6A50')==[90,90,90,50,30,40]
def test_stability_requires_distinct_frames_and_orientation():
 p=obj();assert not match_stable(p,p)
 assert match_stable(p,obj(stamp=p['stamp']+1))
 assert not match_stable(p,obj(stamp=p['stamp']+1,xy_cm=[2,19]))
 assert not match_stable(p,obj(stamp=p['stamp']+1,angle_deg=120))
@pytest.fixture
def robot(monkeypatch,tmp_path):
 r=Robot();r.trial_path=tmp_path/'trials.jsonl';r.history.clear();r.recount();monkeypatch.setattr(r,'persist_config',lambda:None)
 yield r
 r.cancel.set();r.close()
def test_weak_grip_blocks_real_run(robot,config):
 robot.config=config
 with pytest.raises(ValueError,match='grip'):robot.action('run',{})
 assert not robot.running and not robot.history
def test_demo_runs_full_sequence_without_serial_and_not_success(robot):
 robot.action('demo',{'enabled':True});robot.action('demo_scene',{});robot.config['automation']['settle_s']=.1
 robot.action('run',{})
 while robot.running:robot.status();robot.worker.join(.1)
 assert robot.error==''
 assert robot.history[-1]['result']=='demo' and robot.counts=={'pencil':0,'eraser':0}
 assert robot.demo_angles==[90,90,90,90,90,100]
def test_demo_changes_do_not_replace_real_calibration(robot):
 original=copy.deepcopy(robot.config);robot.action('demo',{'enabled':True});robot.action('demo_scene',{});robot.action('demo',{'enabled':False})
 assert robot.config==original
def test_stop_cancels_remaining_stages_and_records_interruption(robot):
 robot.action('demo',{'enabled':True});robot.action('demo_scene',{});robot.action('run',{});time.sleep(.05);robot.action('stop',{});robot.worker.join(2)
 assert not robot.running and robot.history[-1]['result']=='interrupted'
 assert robot.angles()[5]==90
def test_completed_commands_not_counted_until_review(robot):
 row={'id':'test','time':'now','label':'pencil','confidence':.9,'demo':False,'result':'pending','seconds':1}
 robot.append_trial(row);assert robot.counts['pencil']==0
 robot.action('review',{'id':'test','result':'success'});assert robot.counts['pencil']==1
def test_camera_loss_cannot_execute_first_stage(robot,config,monkeypatch):
 class Link:
  alive=True;halted=False;mask=63;angles=[90]*6;error='';sent=[]
  def send_command(self,c):self.sent.append(c)
  def close(self):self.alive=False
 robot.config=config;robot.link=Link();plan=make_plan(config,obj(),robot.angles())
 with pytest.raises(RuntimeError,match='Camera'):robot.execute_plan(plan)
 assert robot.link.sent==[] and robot.history[-1]['result']=='interrupted'
def test_invalid_table_key_rejected(config):
 config['automation']['pickup_overrides']['pencil']['99']=[90]*6
 with pytest.raises(ValueError):validate_auto(config)

def test_two_objects_use_separate_bins_and_remain_unreviewed(robot,config,monkeypatch):
 from app.auto_planner import FLAGS
 config['automation'].update(home=[90]*6,max_cycles=2,settle_s=.1)
 config['automation']['verified']={k:True for k in FLAGS}
 config['automation']['disposal']={'pencil':[70,120,40,90,90,100],'eraser':[50,120,40,90,90,100]}
 robot.config=config;sent=[]
 class Link:
  alive=True;halted=False;mask=63;angles=[90]*6;error=''
  def send_command(self,c):sent.append(c);self.angles=apply_batch(config,self.angles,c)
  def close(self):self.alive=False
 class Camera:
  time=0;error=''
  def snapshot(self):return np.zeros((480,640,3),np.uint8),time.monotonic()
  def stop(self):pass
 robot.link=Link();robot.camera=Camera()
 scenes=iter([[obj()],[obj(label='eraser',xy_cm=[0,20])]])
 monkeypatch.setattr(robot,'scan_objects',lambda stable=False:next(scenes))
 robot.action('run',{'continuous':True})
 while robot.running:robot.status();robot.worker.join(.1)
 assert robot.error=='' and len(robot.history)==2
 assert 'S1A70S2A120S3A40S4A90S6A90' in sent
 assert 'S1A50S2A120S3A40S4A90S6A90' in sent
 assert all(r['result']=='pending' for r in robot.history)
 assert sum(robot.counts.values())==0

def test_cancel_before_transport_write():
 from repo_transport import RepoControl
 link=RepoControl.__new__(RepoControl);link.transactions=threading.Lock();link.ok_count=0;link.halted=False;link.cancel=threading.Event();link.cancel.set()
 with pytest.raises(RuntimeError,match='hủy'):link.send_command('S5A40')
