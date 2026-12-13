# Saved vocabulary detector

Base: `yolov8s-worldv2.pt` (Ultralytics YOLO-World v2 small).
Artifact: `pencil_eraser_world.pt`. Vocabulary: `pencil`, `eraser`.
Created by the existing `setup_model.py` using `set_classes()` then `save()`.
No task-specific fine-tuning, dataset accuracy or physical pick success is claimed.

The shipped artifact embeds the class text features. Runtime does not call
`set_classes`, download a detector or send camera images to an external AI API.
First inference can take longer than later frames. Model is loaded before
obtaining the camera frame used for detection.

YOLO detections are proposals. Foreground segmentation against an empty-table
reference estimates centers and orientations inside the boxes. Ambiguous
foreground, missing calibration, stale frames or unreachable table entries
must not be silently converted into a grasp command.

Upstream software/model terms apply; see the Ultralytics distribution's LICENSE
and https://github.com/ultralytics/ultralytics before redistributing commercially.
