from pathlib import Path
import os
root=Path(__file__).resolve().parent
os.environ.setdefault('YOLO_CONFIG_DIR',str(root/'data/yolo'))
if __name__=='__main__':
    from ultralytics import YOLOWorld
    os.chdir(root)
    (root/'models').mkdir(exist_ok=True)
    model=YOLOWorld('yolov8s-worldv2.pt')
    model.set_classes(['pencil','eraser'])
    model.save(str(root/'models/pencil_eraser_world.pt'))
    print('Model ready: pencil, eraser. Real-object validation is still required.')
