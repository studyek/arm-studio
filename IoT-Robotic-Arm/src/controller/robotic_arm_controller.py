"""
Multi-threaded robotic arm controller.

Threads:
  1. camera_thread  – Captures RTSP frames → frame_queue
  2. vision_thread  – Detects objects → cmd_queue  (when stable & IDLE)
  3. robot_thread   – Sends commands over serial → waits for OK

Shared state (robot_state, target_locked, detection_counter) is protected
by a threading.Lock.
"""

import threading
import time
from queue import Empty, Full, Queue
from io import BytesIO

import cv2
import joblib
import pandas as pd
import os
from minio import Minio

from config.config import (
    CAMERA_HEIGHT,
    CAMERA_STREAM_URL,
    CAMERA_WIDTH,
    CENTERING_MAX_ADJUSTMENTS,
    CENTERING_OFFSET_X,
    CENTERING_SETTLE_SECONDS,
    CENTERING_STEP_DEGREES,
    CENTERING_VISION_TIMEOUT,
    CENTER_THRESHOLD,
    CMD_QUEUE_SIZE,
    DETECTION_CONFIDENCE_THRESHOLD,
    DETECTION_STABILITY_THRESHOLD,
    DIST_CONSECUTIVE_MATCH_COUNT,
    DIST_MAX_MEASUREMENT_ATTEMPTS,
    DIST_POLL_INTERVAL,
    DIST_RESPONSE_TIMEOUT,
    DIST_SAMPLE_COUNT,
    FRAME_QUEUE_SIZE,
    SERVO_INIT_RETRY_INTERVAL,
    SERVO_PORT,
    WINDOW_NAME,
    MINIO_ENDPOINT,
    MINIO_ACCESS_KEY,
    MINIO_SECRET_KEY,
    MINIO_BUCKET_NAME,
    MINIO_UPLOAD_INTERVAL,
    MINIO_SECURE,
)
from controller.servo_controller import ServoControl
from detector.object_detector import ObjectDetector
from utils.logger import get_logger

import json
from datetime import datetime
from kafka import KafkaProducer

logger = get_logger(__name__)


# ── Kafka helper ──────────────────────────────────────────────────────────


class SafeProducer:
    def __init__(self, bootstrap_servers="localhost:9092"):
        self.producer = None
        try:
            self.producer = KafkaProducer(
                bootstrap_servers=bootstrap_servers,
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                request_timeout_ms=1000,
                api_version_auto_timeout_ms=1000,
            )
            logger.info("Kafka Producer initialized successfully")
        except Exception as e:
            logger.warning(
                f"Failed to initialize Kafka Producer: {e}. Running in standalone mode."
            )

    def send(self, topic, data):
        if self.producer:
            try:
                if "timestamp" not in data:
                    data["timestamp"] = datetime.utcnow().isoformat()
                self.producer.send(topic, data)
            except Exception as e:
                logger.warning(f"Failed to send Kafka message: {e}")


# ── Main controller class ────────────────────────────────────────────────


class RoboticArmController:
    """
    Orchestrates three threads: camera capture, vision processing,
    and robot serial control via thread-safe queues.
    """

    def __init__(self):
        logger.info("Initializing Robotic Arm Controller...")

        # ── Queues ──
        self.frame_queue: Queue = Queue(maxsize=FRAME_QUEUE_SIZE)
        self.cmd_queue: Queue = Queue(maxsize=CMD_QUEUE_SIZE)
        logger.debug(
            f"Queues created - frame_queue(maxsize={FRAME_QUEUE_SIZE}), "
            f"cmd_queue(maxsize={CMD_QUEUE_SIZE})"
        )

        # ── Shared state (guarded by _state_lock) ──
        self._state_lock = threading.Lock()
        self._robot_state = "IDLE"  # "IDLE" | "MOVING"
        self._target_locked = False
        self._detection_counter = 0

        # ── Latest annotated frame for display (guarded by _frame_lock) ──
        self._frame_lock = threading.Lock()
        self._display_frame = None

        # ── Latest detections for robot-side centering verification ──
        self._vision_lock = threading.Lock()
        self._latest_detections = []
        self._latest_vision_update = 0.0

        # ── FPS tracking for camera overlay ──
        self._fps = 0.0

        # ── Shutdown event ──
        self._shutdown = threading.Event()
        self._last_servo_init_attempt = 0.0

        # ── Object detector ──
        logger.debug("Initializing Object Detector...")
        self.object_detector = ObjectDetector(conf=DETECTION_CONFIDENCE_THRESHOLD)
        logger.debug("Object Detector initialized successfully.")

        # ── Servo control ──
        self.servo_control = None
        self._initialize_servo_control(force=True)

        # ── Kafka producer ──
        self.producer = SafeProducer()
        self.robot_id = "robot_1"

        # ── Minio Client ──
        try:
            self.minio_client = Minio(
                MINIO_ENDPOINT,
                access_key=MINIO_ACCESS_KEY,
                secret_key=MINIO_SECRET_KEY,
                secure=MINIO_SECURE,
            )
            # Check if bucket exists, create if not
            if not self.minio_client.bucket_exists(MINIO_BUCKET_NAME):
                self.minio_client.make_bucket(MINIO_BUCKET_NAME)
            logger.info(f"Minio client initialized. Bucket: {MINIO_BUCKET_NAME}")
        except Exception as e:
            logger.error(f"Failed to initialize Minio client: {e}")
            self.minio_client = None

        # ── Frame dimensions ──
        self.frame_width = CAMERA_WIDTH
        self.frame_height = CAMERA_HEIGHT
        self.center_threshold = CENTER_THRESHOLD
        self.centering_offset_x = CENTERING_OFFSET_X
        self.centering_step_degrees = CENTERING_STEP_DEGREES
        self.centering_settle_seconds = CENTERING_SETTLE_SECONDS
        self.centering_max_adjustments = CENTERING_MAX_ADJUSTMENTS
        self.centering_vision_timeout = CENTERING_VISION_TIMEOUT

        # ── ML Model for One-Shot Centering ──
        model_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 
            "..", "models", "position_to_angle_model.pkl"
        )
        try:
            self.centering_model = joblib.load(model_path)
            logger.info(f"Loaded centering ML model from: {model_path}")
        except Exception as e:
            logger.warning(f"Failed to load centering ML model from {model_path}: {e}")
            self.centering_model = None

    # ── State helpers (thread-safe) ───────────────────────────────────────

    @property
    def robot_state(self):
        with self._state_lock:
            return self._robot_state

    @robot_state.setter
    def robot_state(self, value):
        with self._state_lock:
            old = self._robot_state
            self._robot_state = value
        if old != value:
            logger.info(f"robot_state: {old} -> {value}")

    @property
    def target_locked(self):
        with self._state_lock:
            return self._target_locked

    @target_locked.setter
    def target_locked(self, value):
        with self._state_lock:
            self._target_locked = value
        logger.debug(f"target_locked = {value}")

    @property
    def detection_counter(self):
        with self._state_lock:
            return self._detection_counter

    @detection_counter.setter
    def detection_counter(self, value):
        with self._state_lock:
            self._detection_counter = value

    def _publish_latest_detections(self, detections):
        with self._vision_lock:
            self._latest_detections = list(detections) if detections else []
            self._latest_vision_update = time.monotonic()

    def _get_latest_target_bbox(self, object_class=None, min_timestamp=0.0):
        with self._vision_lock:
            detections = list(self._latest_detections)
            updated_at = self._latest_vision_update

        if updated_at < min_timestamp or not detections:
            return None, updated_at

        if object_class is not None:
            detections = [
                detection
                for detection in detections
                if detection.class_name == object_class
            ]
            if not detections:
                return None, updated_at

        detections.sort(
            key=lambda detection: detection.confidence or 0.0,
            reverse=True,
        )
        return detections[0], updated_at

    def _wait_for_target_bbox(self, object_class, min_timestamp=0.0, timeout=None):
        timeout = (
            self.centering_vision_timeout if timeout is None else timeout
        )
        start = time.monotonic()

        while not self._shutdown.is_set():
            target_bbox, observed_at = self._get_latest_target_bbox(
                object_class=object_class,
                min_timestamp=min_timestamp,
            )
            if target_bbox is not None:
                return target_bbox, observed_at

            if (time.monotonic() - start) >= timeout:
                break
            time.sleep(0.05)

        return None, None

    def _compute_centering_error(self, target_bbox):
        center_x, _ = target_bbox.center
        desired_center_x = (self.frame_width / 2) + self.centering_offset_x
        return center_x - desired_center_x

    def _center_target_before_pickup(self, object_class):
        if not self.servo_control:
            logger.warning(
                "Servo control not initialized – cannot verify centering"
            )
            return False

        last_required_timestamp = 0.0

        # ── One-Shot ML Centering Attempt ──
        if self.centering_model is not None:
            target_bbox, observed_at = self._wait_for_target_bbox(
                object_class,
                min_timestamp=last_required_timestamp,
            )
            if target_bbox is not None:
                center_x, _ = target_bbox.center
                # Calculate pos_diff without any offset for the model
                pos_diff = center_x - (self.frame_width / 2)
                
                try:
                    # Predict required angle difference
                    df_input = pd.DataFrame({'pos_diff': [pos_diff]})
                    angle_diff = self.centering_model.predict(df_input)[0]
                    logger.info(f"Predicted angle from centering model : {angle_diff}")
                    current_base = self.servo_control.basePosition
                    
                    new_base = max(0, min(180, int(round(current_base + angle_diff))))
                    
                    logger.info(
                        f"One-Shot ML Centering for '{object_class}': pos_diff={pos_diff:.1f}px, "
                        f"predicted angle_diff={angle_diff:.1f}°, moving base from {current_base} to {new_base}"
                    )
                    
                    if new_base != current_base:
                        if self.servo_control.send_command(f"S1A{new_base}"):
                            self.servo_control.basePosition = new_base
                            time.sleep(self.centering_settle_seconds)
                            
                            # Verify if one-shot worked (using normal error calculation with offset)
                            target_bbox_after, observed_at_after = self._wait_for_target_bbox(
                                object_class,
                                min_timestamp=time.monotonic(),
                            )
                            if target_bbox_after is not None:
                                final_error = self._compute_centering_error(target_bbox_after)
                                if abs(final_error) <= self.center_threshold:
                                    logger.info(f"One-shot ML centering successful! Error: {final_error:.1f}px")
                                    return True
                                else:
                                    logger.warning(f"One-shot ML centering not within tolerance (Error: {final_error:.1f}px > {self.center_threshold}px). Falling back to iterative algorithm.")
                                    last_required_timestamp = observed_at_after
                            else:
                                 logger.warning("Lost target after one-shot move. Falling back to iterative algorithm.")
                        else:
                            logger.warning(f"One-shot move command failed. Falling back to iterative algorithm.")
                    else:
                        logger.info(f"One-shot predicted no movement. Continuing to verification.")
                        
                except Exception as e:
                    logger.error(f"Error during one-shot ML prediction/movement: {e}. Falling back to iterative algorithm.")
            else:
                 logger.warning(f"No target found for one-shot centering. Falling back to iterative algorithm.")

        # ── Fallback Iterative Algorithm ──
        for attempt in range(1, self.centering_max_adjustments + 1):
            target_bbox, observed_at = self._wait_for_target_bbox(
                object_class,
                min_timestamp=last_required_timestamp,
            )
            if target_bbox is None:
                logger.warning(
                    f"Centering failed for '{object_class}' – no fresh detection"
                )
                return False

            centering_error = self._compute_centering_error(target_bbox)
            logger.debug(
                f"Centering check for '{object_class}': "
                f"error={centering_error:.1f}px, "
                f"threshold={self.center_threshold}px, "
                f"offset={self.centering_offset_x}px"
            )

            if abs(centering_error) <= self.center_threshold:
                logger.info(
                    f"Centering complete for '{object_class}' "
                    f"(error={centering_error:.1f}px, "
                    f"offset={self.centering_offset_x}px)"
                )
                recheck_start = time.monotonic()
                time.sleep(self.centering_settle_seconds)

                target_bbox, observed_at = self._wait_for_target_bbox(
                    object_class,
                    min_timestamp=recheck_start,
                )
                if target_bbox is None:
                    logger.warning(
                        f"Centering recheck failed for '{object_class}' – "
                        "target not visible after settle delay"
                    )
                    return False

                centering_error = self._compute_centering_error(target_bbox)
                if abs(centering_error) <= self.center_threshold:
                    logger.info(
                        f"Centering verified for '{object_class}' after "
                        f"{self.centering_settle_seconds:.1f}s; proceeding"
                    )
                    return True

                logger.info(
                    f"Centering drift detected for '{object_class}' after "
                    f"recheck (error={centering_error:.1f}px) - re-adjusting"
                )
                last_required_timestamp = observed_at or recheck_start
                continue

            current_base = self.servo_control.basePosition
            if centering_error > 0:
                new_base = max(
                    0,
                    current_base - self.centering_step_degrees,
                )
            else:
                new_base = min(
                    180,
                    current_base + self.centering_step_degrees,
                )

            if new_base == current_base:
                logger.warning(
                    f"Centering failed for '{object_class}' – "
                    f"base servo already at limit ({current_base})"
                )
                return False

            logger.info(
                f"Centering adjust {attempt}/{self.centering_max_adjustments} "
                f"for '{object_class}': error={centering_error:.1f}px, "
                f"moving base from {current_base} to {new_base}"
            )
            if not self.servo_control.send_command(f"S1A{new_base}"):
                logger.warning(
                    f"Centering move failed for '{object_class}' at base {new_base}"
                )
                return False

            self.servo_control.basePosition = new_base
            last_required_timestamp = time.monotonic()

        logger.warning(
            f"Centering failed for '{object_class}' – exceeded "
            f"{self.centering_max_adjustments} adjustment attempts"
        )
        return False

    # ── Thread 1: Camera capture ──────────────────────────────────────────

    def _upload_frame_to_minio(self, frame):
        """Helper to upload frame to Minio in a separate thread."""
        if not self.minio_client:
            return

        try:
            # Encode frame to jpg
            _, buffer = cv2.imencode(".jpg", frame)
            data = BytesIO(buffer)
            
            # Generate object name with timestamp
            object_name = f"frame_{int(time.time() * 1000)}.jpg"
            
            self.minio_client.put_object(
                MINIO_BUCKET_NAME,
                object_name,
                data,
                len(buffer),
                content_type="image/jpeg",
            )
            logger.debug(f"Uploaded frame to Minio: {object_name}") # Commented out to reduce noise
        except Exception as e:
            logger.error(f"Failed to upload frame to Minio: {e}")

    def camera_thread(self):
        """
        Continuously capture frames from the RTSP stream and push
        them into frame_queue.  Drops oldest frame when queue is full.
        """
        logger.info(f"Camera thread started – connecting to {CAMERA_STREAM_URL}")
        cap = cv2.VideoCapture(CAMERA_STREAM_URL)

        if not cap.isOpened():
            logger.error("Failed to open camera stream, retrying in 3 s...")
            time.sleep(3)
            cap = cv2.VideoCapture(CAMERA_STREAM_URL)
            if not cap.isOpened():
                logger.error("Camera stream unavailable – camera thread exiting.")
                return

        logger.info("Camera stream opened successfully.")
        prev_time = time.monotonic()
        last_upload_time = 0
        frame_count = 0
        consecutive_errors = 0

        while not self._shutdown.is_set():
            ret, frame = cap.read()
            if not ret:
                consecutive_errors += 1
                logger.warning(
                    f"Camera read failed (attempt {consecutive_errors})"
                )
                if consecutive_errors >= 10:
                    logger.warning("Too many camera errors, attempting reconnect...")
                    cap.release()
                    time.sleep(2)
                    cap = cv2.VideoCapture(CAMERA_STREAM_URL)
                    consecutive_errors = 0
                time.sleep(0.1)
                continue

            consecutive_errors = 0
            frame_count += 1

            # Minio Upload (every MINIO_UPLOAD_INTERVAL seconds)
            current_time = time.time()
            if current_time - last_upload_time >= MINIO_UPLOAD_INTERVAL:
                threading.Thread(
                    target=self._upload_frame_to_minio,
                    args=(frame.copy(),), # Pass a copy to avoid race conditions if frame is modified
                    daemon=True
                ).start()
                last_upload_time = current_time

            # FPS calculation (every 1 second)
            now = time.monotonic()
            elapsed = now - prev_time
            if elapsed >= 1.0:
                self._fps = frame_count / elapsed
                frame_count = 0
                prev_time = now

            # Push frame, drop oldest if full
            if self.frame_queue.full():
                try:
                    self.frame_queue.get_nowait()
                except Empty:
                    pass
            try:
                self.frame_queue.put_nowait(frame)
            except Full:
                pass

        cap.release()
        logger.info("Camera thread stopped.")

    # ── Thread 2: Vision processing ───────────────────────────────────────

    def vision_thread(self):
        """
        Read frames from frame_queue, run object detection, and enqueue
        robot commands when a detection is stable and the robot is IDLE.
        """
        logger.info("Vision thread started.")

        while not self._shutdown.is_set():
            try:
                frame = self.frame_queue.get(timeout=0.5)
            except Empty:
                continue

            annotated_frame, detections = self.object_detector.detect(frame)
            if annotated_frame is None:
                annotated_frame = frame

            self._publish_latest_detections(detections)

            # ── Detection stability logic ──
            if detections:
                detections.sort(key=lambda x: x.confidence, reverse=True)
                target_bbox = detections[0]

                self.detection_counter = self.detection_counter + 1
                logger.debug(
                    f"Detection: {target_bbox.class_name} "
                    f"(conf={target_bbox.confidence:.2f}) – "
                    f"stability {self.detection_counter}/{DETECTION_STABILITY_THRESHOLD}"
                )

                # Check if we should issue a command
                if (
                    self.detection_counter >= DETECTION_STABILITY_THRESHOLD
                    and self.robot_state == "IDLE"
                    and not self.target_locked
                ):
                    object_class = target_bbox.class_name

                    # Build the pickup/disposal command sequence
                    task_commands = self._build_task_commands(
                        target_bbox, object_class
                    )

                    if task_commands:
                        logger.info(
                            f"Target locked on '{object_class}' – "
                            f"enqueueing {len(task_commands)} commands"
                        )
                        self.target_locked = True
                        self.robot_state = "MOVING"
                        self.detection_counter = 0

                        # Send Kafka event
                        self.producer.send(
                            "robot_events",
                            {
                                "robot_id": self.robot_id,
                                "event_type": "pickup_start",
                                "object_class": object_class,
                                "details": "Starting pickup sequence",
                            },
                        )

                        # Enqueue the whole task as a list of commands
                        try:
                            self.cmd_queue.put_nowait(
                                {
                                    "commands": task_commands,
                                    "object_class": object_class,
                                }
                            )
                        except Full:
                            logger.warning(
                                "cmd_queue full – dropping task, "
                                "robot will return to IDLE"
                            )
                            self.robot_state = "IDLE"
                            self.target_locked = False
            else:
                # No detection – reset stability counter
                if self.detection_counter > 0:
                    logger.debug("Detection lost – resetting stability counter")
                self.detection_counter = 0

            # ── Overlay HUD on the frame ──
            state = self.robot_state
            cv2.putText(
                annotated_frame,
                f"State: {state}",
                (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 0) if state == "IDLE" else (0, 0, 255),
                2,
            )
            cv2.putText(
                annotated_frame,
                f"FPS: {self._fps:.1f}",
                (10, 60),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (255, 255, 0),
                2,
            )
            if self.target_locked:
                cv2.putText(
                    annotated_frame,
                    "TARGET LOCKED",
                    (10, 90),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 0, 255),
                    2,
                )

            # Store latest frame for display by the main thread
            with self._frame_lock:
                self._display_frame = annotated_frame

        logger.info("Vision thread stopped.")

    def _build_task_commands(self, target_bbox, object_class):
        """
        Build a list of serial command strings that constitute a full
        pickup → disposal → return sequence.

        Returns a list of command strings or None if not possible.
        """
        self._ensure_servo_control()
        if not self.servo_control:
            logger.warning(
                "Servo control not initialized; cannot build commands"
            )
            return None

        from controller.task_sequence import build_sorting_sequence
        commands = build_sorting_sequence(self.servo_control, "20", object_class)
        if commands is None:
            logger.warning("No pickup command for '%s'", object_class)
        return commands

    def _initialize_servo_control(self, force=False):
        """Initialize the serial servo controller with retry throttling."""
        now = time.monotonic()
        if (
            not force
            and (now - self._last_servo_init_attempt) < SERVO_INIT_RETRY_INTERVAL
        ):
            return self.servo_control

        self._last_servo_init_attempt = now
        logger.debug(f"Initializing Servo Control at port {SERVO_PORT} ...")

        try:
            self.servo_control = ServoControl(COM=SERVO_PORT)
            logger.info("Servo Control initialized successfully.")
        except Exception as e:
            self.servo_control = None
            logger.error(f"Failed to initialize Servo Control: {e}")
            if "PermissionError" in str(e) or "Access is denied" in str(e):
                logger.error(
                    f"PORT {SERVO_PORT} is likely in use by another process. "
                    "Please close any other applications using this port."
                )

        return self.servo_control

    def _ensure_servo_control(self):
        """Reconnect lazily if servo initialization failed earlier."""
        if self.servo_control:
            return self.servo_control
        return self._initialize_servo_control()

    # ── Thread 3: Robot serial control ────────────────────────────────────

    def robot_thread(self):
        """
        Pop tasks from cmd_queue, send each command over serial,
        wait for OK, then advance to the next command.
        Only thread allowed to touch the serial port.
        """
        logger.info("Robot thread started.")

        while not self._shutdown.is_set():
            try:
                task = self.cmd_queue.get(timeout=1.0)
            except Empty:
                continue

            commands = task["commands"]
            object_class = task["object_class"]
            logger.info(
                f"Robot executing task: {len(commands)} commands "
                f"for '{object_class}'"
            )

            success = self._center_target_before_pickup(object_class)
            if not success:
                logger.warning(
                    f"Aborting task for '{object_class}' because centering failed"
                )

            for i, cmd in enumerate(commands):
                if self._shutdown.is_set() or not success:
                    break

                # Special handling for DIST command
                if cmd == "DIST":
                    logger.debug("Requesting distance measurement...")
                    if self.servo_control:
                        distance = self._get_stable_distance_measurement()

                        # If we got a valid distance, swap the next pickup
                        # position command with the correct one
                        if distance is not None and self.servo_control:
                            dist_str = str(int(distance) + 1)
                            pickup_command = (
                                self.servo_control.get_pickup_command(
                                    dist_str,
                                    object_class,
                                )
                            )
                            if pickup_command and i + 2 < len(commands):
                                # i+1 = open gripper, i+2 = pickup position
                                commands[i + 2] = pickup_command
                                logger.debug(
                                    f"Updated pickup position to "
                                    f"distance {dist_str}cm for '{object_class}'"
                                )
                            else:
                                nearest = self._find_nearest_position(
                                    distance + 1,
                                    object_class,
                                )
                                if nearest and i + 2 < len(commands):
                                    nearest_command = (
                                        self.servo_control.get_pickup_command(
                                            nearest,
                                            object_class,
                                        )
                                    )
                                    if nearest_command:
                                        commands[i + 2] = nearest_command
                                        logger.debug(
                                            f"Updated pickup position to "
                                            f"nearest {nearest}cm for '{object_class}'"
                                        )
                    continue  # DIST is not a servo command

                # Normal servo command — send and wait for OK
                logger.debug(f"Command [{i+1}/{len(commands)}]: {cmd}")
                if self.servo_control:
                    ok = self.servo_control.send_command(cmd)
                    if not ok:
                        logger.warning(
                            f"Command failed (no OK): {cmd} – aborting task"
                        )
                        success = False
                        break
                else:
                    logger.warning(
                        "No servo control – simulating command execution"
                    )
                    time.sleep(0.5)

            # ── Task complete ──
            if success:
                logger.info(
                    f"Task completed successfully for '{object_class}'"
                )
                self.producer.send(
                    "robot_events",
                    {
                        "robot_id": self.robot_id,
                        "event_type": "pickup_success",
                        "object_class": object_class,
                        "details": "Pickup and disposal completed",
                    },
                )
            else:
                logger.warning(f"Task failed for '{object_class}'")
                self.producer.send(
                    "robot_events",
                    {
                        "robot_id": self.robot_id,
                        "event_type": "pickup_fail",
                        "object_class": object_class,
                        "details": "Pickup sequence failed",
                    },
                )

            # Release lock and go IDLE
            self.robot_state = "IDLE"
            self.target_locked = False
            logger.info("Robot returned to IDLE – ready for next task")

        logger.info("Robot thread stopped.")

    def _read_distance_measurement(self):
        """Read a single DISTC response from the Arduino."""
        if not self.servo_control:
            return None

        self.servo_control.ser.write("DIST\n".encode("utf-8"))
        dist_start = time.monotonic()

        while (time.monotonic() - dist_start) < DIST_RESPONSE_TIMEOUT:
            if self.servo_control.ser.in_waiting > 0:
                line = (
                    self.servo_control.ser.readline().decode("utf-8").strip()
                )
                logger.debug(f"Serial RX: {line}")
                if not line.startswith("DISTC"):
                    continue

                try:
                    distance = int(line[5:])
                except ValueError:
                    logger.warning(f"Bad distance response: {line}")
                    return None

                logger.info(f"Distance measured: {distance}cm")
                if distance == 0:
                    logger.critical(
                        "Distance from Arduino is 0! Sensor may be obstructed or disconnected."
                    )
                return distance

            time.sleep(DIST_POLL_INTERVAL)

        logger.warning("Timed out waiting for DISTC response")
        return None

    def _get_stable_distance_measurement(self):
        """Retry DIST reads until the configured stability condition is met."""
        sample_count = max(1, DIST_SAMPLE_COUNT)
        required_consecutive = min(
            sample_count, max(2, DIST_CONSECUTIVE_MATCH_COUNT)
        )
        attempt = 0

        while not self._shutdown.is_set():
            attempt += 1
            measurements = []

            for _ in range(sample_count):
                distance = self._read_distance_measurement()
                if distance is None:
                    measurements = []
                    break

                measurements.append(distance)
                self.producer.send(
                    "robot_telemetry",
                    {
                        "robot_id": self.robot_id,
                        "distance": distance,
                    },
                )

            if not measurements:
                logger.debug(
                    f"Distance measurement pass {attempt} failed; retrying"
                )
            elif len(set(measurements)) == 1:
                logger.debug(
                    f"Using stable distance {measurements[-1]}cm from readings {measurements}"
                )
                return measurements[-1]
            else:
                streak = 1
                for index in range(1, len(measurements)):
                    if measurements[index] == measurements[index - 1]:
                        streak += 1
                        if streak >= required_consecutive:
                            logger.debug(
                                f"Using distance {measurements[index]}cm from consecutive readings {measurements}"
                            )
                            return measurements[index]
                    else:
                        streak = 1

                logger.debug(
                    f"Distance readings {measurements} were not stable enough; retrying"
                )

            if (
                DIST_MAX_MEASUREMENT_ATTEMPTS > 0
                and attempt >= DIST_MAX_MEASUREMENT_ATTEMPTS
            ):
                logger.warning(
                    "Distance measurement did not stabilize after %s attempts",
                    attempt,
                )
                return None

    def _find_nearest_position(self, distance, object_class=None):
        """Find the nearest available position for a given distance."""
        try:
            if not self.servo_control:
                return None

            return self.servo_control.get_nearest_distance_key(
                distance,
                object_class=object_class,
            )
        except Exception as e:
            logger.error(f"Error finding nearest position: {e}")
            return None

    # ── Main entry point ──────────────────────────────────────────────────

    def run(self):
        """
        Start all threads and run the OpenCV display loop on the main thread.
        Press 'q' to quit.
        """
        logger.info("Starting robotic arm controller (multi-threaded)...")

        # Start daemon threads
        threads = [
            threading.Thread(
                target=self.camera_thread, name="CameraThread", daemon=True
            ),
            threading.Thread(
                target=self.vision_thread, name="VisionThread", daemon=True
            ),
            threading.Thread(
                target=self.robot_thread, name="RobotThread", daemon=True
            ),
        ]

        for t in threads:
            logger.info(f"Starting {t.name}...")
            t.start()

        logger.info("All threads started. Press 'q' to quit.")

        try:
            while not self._shutdown.is_set():
                # Display the latest annotated frame from the vision thread
                with self._frame_lock:
                    frame = self._display_frame

                if frame is not None:
                    cv2.imshow(WINDOW_NAME, frame)

                key = cv2.waitKey(1) & 0xFF
                if key == ord("q"):
                    logger.info("Quit key pressed – shutting down...")
                    break

        except KeyboardInterrupt:
            logger.info("KeyboardInterrupt – shutting down...")
        finally:
            self._shutdown.set()
            logger.info("Waiting for threads to finish...")

            # Give threads a moment to exit their loops
            for t in threads:
                t.join(timeout=3.0)

            cv2.destroyAllWindows()

            if self.servo_control:
                try:
                    self.servo_control.close()
                except Exception as e:
                    logger.error(f"Error closing servo control: {e}")

            logger.info("Robotic arm controller stopped.")
