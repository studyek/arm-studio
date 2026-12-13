"""
Configuration file for the object detection and tracking system.
Contains paths, model parameters, and other settings.
"""
import os

LOG_LEVEL = "INFO"  # Set to "DEBUG", "INFO", "WARNING", "ERROR", or "CRITICAL"

# Camera settings
CAMERA_STREAM_URL = "http://192.168.4.1/stream"
CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480

# YOLO model settings
MODEL_PATH = r"/home/zyro/Code/Robotic-Arm/IOT-Robotic-Arm/IoT-Robotic-Arm/src/yolo/weights/best.pt"
CONFIDENCE_THRESHOLD = 0.4
TRACKING_ENABLED = True

# GUI settings
WINDOW_NAME = "Object Detection"
EXIT_KEY = "q"

# Servo control settings
SERVO_PORT = "COM7"
DETECTION_CONFIDENCE_THRESHOLD = 0.6
SERVO_MOVEMENT_COOLDOWN = 1  # seconds between movements
GRIPPER_SERVO = 5
GRIPPER_OPEN_ANGLE = 105
GRIPPER_CLOSE_ANGLE = 1
CENTER_THRESHOLD = 10  # Pixels from center to consider object centered
CENTERING_OFFSET_X = 10  # Pixels to shift desired centering target from frame center
CENTERING_STEP_DEGREES = 1  # Base-servo degrees per centering correction step
CENTERING_SETTLE_SECONDS = 1.0  # Wait time before post-centering verification
CENTERING_MAX_ADJUSTMENTS = 8  # Maximum centering correction attempts per task
CENTERING_VISION_TIMEOUT = 1.5  # Max seconds to wait for a fresh vision update

# Threading & Queue settings
FRAME_QUEUE_SIZE = 5  # Max frames buffered between camera and vision threads
CMD_QUEUE_SIZE = 5  # Max commands buffered between vision and robot threads
DETECTION_STABILITY_THRESHOLD = 5  # Consecutive frames with detection required before acting

# Serial communication
SERIAL_OK_TIMEOUT = 30  # Seconds to wait for OK response from Arduino
SERVO_INIT_RETRY_INTERVAL = 2.0  # Seconds between servo reconnection attempts
DIST_RESPONSE_TIMEOUT = 0.5  # Seconds to wait for a single DISTC response
DIST_POLL_INTERVAL = 0.05  # Seconds between serial buffer polls for DISTC
DIST_SAMPLE_COUNT = 3  # Number of distance samples to collect per validation pass
DIST_CONSECUTIVE_MATCH_COUNT = 2  # Consecutive matching readings required to accept a measurement
DIST_MAX_MEASUREMENT_ATTEMPTS = 0  # 0 means retry forever until a stable measurement is found

# Minio settings
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "localhost:9000")
MINIO_ACCESS_KEY = "minioadmin"
MINIO_SECRET_KEY = "minioadmin"
MINIO_BUCKET_NAME = "camera-frames"
MINIO_UPLOAD_INTERVAL = 2  # Seconds between frame uploads
MINIO_SECURE = False  # Set to True if using HTTPS
