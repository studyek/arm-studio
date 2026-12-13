# S1A56 S3A100 S5A116 S7A90 S9A46 - BOTTOM LEFT
# S1A19 S3A57 S5A55 S7A90 S9A39 - TOP LEFT
# S1A25 S3A71 S5A67 S7A90 S9A29 - TOP MIDDLE
# S1A23 S3A51 S5A71 S7A90 S9A46 - TOP RIGHT

import time

import serial

from config.config import SERIAL_OK_TIMEOUT
from utils.logger import get_logger

logger = get_logger(__name__)


class ServoControl:
    def __init__(self, COM: str = "COM5", initialize: bool = True):
        self.load_positions()
        self.ser = serial.Serial(port=COM, baudrate=9600, timeout=1)
        logger.info(f"Connected to Arduino on {COM}")
        if initialize:
            self.ser.write("S1A90S3A90S5A90S7A90S9A90\n".encode("utf-8"))
            logger.info("Servos set to initial positions (90 degrees)")

    def load_positions(self):
        self.basePosition = 90

        self.paperPositionData = {
            "15" : "S2A60S3A150S4A110S5A105",
            "16" : "S2A60S3A150S4A110S5A105",
            "17" : "S2A60S3A150S4A110S5A105",
            "18" : "S2A55S3A147S4A120S5A105",
            "19" : "S2A55S3A147S4A120S5A105",
            "20" : "S2A50S3A140S4A120S5A105",
            "21" : "S2A50S3A140S4A120S5A105",
            "22" : "S2A50S3A140S4A120S5A105",
            "23" : "S2A30S3A100S4A107S5A105",
            "24" : "S2A30S3A100S4A107S5A105",
            "25" : "S2A30S3A100S4A107S5A105",
            "26" : "S2A30S3A100S4A107S5A105",
        }
        self.metalPositionData = {
            "15" : "S2A47S3A150S4A150S5A105",
            "16" : "S2A47S3A150S4A150S5A105",
            "17" : "S2A47S3A150S4A150S5A105",
            "18" : "S2A50S3A160S4A145S5A105",
            "19" : "S2A50S3A138S4A115S5A105",
            "20" : "S2A42S3A128S4A115S5A105",
            "21" : "S2A42S3A128S4A115S5A105",
            "22" : "S2A42S3A128S4A120S5A105",
            "23" : "S2A26S3A100S4A107S5A105",
            "24" : "S2A26S3A100S4A107S5A105",
            "25" : "S2A26S3A100S4A107S5A105",
            "26" : "S2A26S3A100S4A107S5A105",
        }

        self.plasticPositionData = {
            "15" : "S2A60S3A165S4A130S5A105",
            "16" : "S2A60S3A165S4A130S5A105",
            "17" : "S2A60S3A165S4A130S5A105",
            "18" : "S2A60S3A165S4A130S5A105",
            "19" : "S2A55S3A140S4A130S5A105",
            "20" : "S2A55S3A140S4A130S5A105",
            "21" : "S2A45S3A130S4A130S5A105",
            "22" : "S2A40S3A125S4A130S5A105",
            "23" : "S2A40S3A125S4A130S5A105",
            "24" : "S2A34S3A110S4A120S5A105",
            "25" : "S2A34S3A110S4A120S5A105",
            "26" : "S2A34S3A110S4A120S5A105",
        }

        self.positionData = {
            "15": "S2A58S3A150S4A102S5A105",
            "16": "S2A58S3A150S4A102S5A105",
            "17": "S2A52S3A145S4A102S5A105",
            "18": "S2A50S3A138S4A102S5A105",
            "19": "S2A50S3A138S4A102S5A105",
            "20": "S2A42S3A128S4A107S5A105",
            "21": "S2A40S3A124S4A107S5A105",
            "22": "S2A38S3A122S4A107S5A105",
            "23": "S2A26S3A103S4A107S5A105",
            "24": "S2A25S3A100S4A102S5A105",
            "25": "S2A10S3A88S4A102S5A105",
            "26": "S2A10S3A88S4A102S5A105",
            "rest": "S1A90S2A90S3A90S4A90",
            "neutral": "S1A90S2A90S3A90S4A90",
            "paperDisposal": "S1A70S2A120S3A40",
            "plasticDisposal": "S1A50S2A120S3A40",
            "metalDisposal": "S1A100S2A120S3A40",
        }
        self.objectPositionData = {
            "paper": self.paperPositionData,
            "metal": self.metalPositionData,
            "plastic": self.plasticPositionData,
        }

    # ── Non-blocking API used by the robot thread ─────────────────────────

    def send_command(self, cmd_string: str) -> bool:
        """
        Send a servo command string to the Arduino and wait for 'OK'.
        This is the ONLY method the robot thread should use.

        Args:
            cmd_string: e.g. "S2A58S3A150S4A115S5A105"

        Returns:
            True if OK was received, False on timeout.
        """
        full_command = cmd_string.strip() + "\n"
        logger.info(f"Command Sent to Arduino: {cmd_string.strip()}")
        self.ser.write(full_command.encode("utf-8"))
        return self.wait_for_ok(timeout=SERIAL_OK_TIMEOUT)

    def wait_for_ok(self, timeout: float = 30.0) -> bool:
        """
        Read serial lines until 'OK' is received or timeout expires.

        Returns:
            True if OK received, False on timeout.
        """
        start = time.monotonic()
        while (time.monotonic() - start) < timeout:
            if self.ser.in_waiting > 0:
                line = self.ser.readline().decode("utf-8").strip()
                logger.debug(f"Serial RX: {line}")
                if "OK" in line:
                    logger.debug("OK acknowledgement received from Arduino")
                    return True
            else:
                time.sleep(0.05)  # Small sleep to avoid busy-waiting
        logger.warning(f"Timed out waiting for OK after {timeout}s")
        return False

    # ── Legacy blocking API (kept for backward compat) ────────────────────

    def read_serial(self):
        """
        Continuously reads data from the serial monitor and prints it to the console.
        Stops and returns False if the keyword "OK" appears in the incoming data.

        :return: False when "OK" is detected else True
        """
        try:
            while True:
                if self.ser.in_waiting > 0:
                    line = self.ser.readline().decode("utf-8").strip()
                    logger.debug(line)

                    if "OK" in line:
                        return False
                    else:
                        return True
        except KeyboardInterrupt:
            logger.error("\nSerial reading stopped manually.")
            return
        except Exception as e:
            logger.error(f"Error: {e}")
            return

    def moveServoSingle(self, servo: int, angle: int):
        """FOR SENDING COMMANDS TO ONE SERVO"""
        full_command = f"S{servo}A{angle}\n"
        self.ser.write(full_command.encode("utf-8"))
        time.sleep(0.1)
        while self.read_serial():
            time.sleep(0.1)  # Wait for the servo to finish moving
        logger.info(f"Servo {servo} moved to {angle} degrees")

    def moveServoBatch(self, servo_angle_list: str):
        """FOR SENDING COMMANDS TO MULTIPLE SERVOS"""
        servo_angle_list += "\n"
        self.ser.write(servo_angle_list.encode("utf-8"))
        time.sleep(0.1)
        while self.read_serial():
            time.sleep(0.1)  # Wait for the servo to finish moving
        logger.info("Servo moved successfully")

    def closeGripper(self):
        self.moveServoSingle(5, 40)

    def openGripper(self):
        self.moveServoSingle(5, 100)

    def normalize_object_class(self, object_class: str | None) -> str | None:
        if object_class is None:
            return None

        normalized = object_class.strip().lower()
        if normalized in self.objectPositionData:
            logger.info(f"Object config for {normalized} is loaded")
            return normalized
        return None

    def get_position_data_for_object(self, object_class: str | None = None):
        normalized = self.normalize_object_class(object_class)
        if normalized:
            return self.objectPositionData[normalized]
        return self.positionData

    def get_pickup_command(
        self,
        distance_key: str | int,
        object_class: str | None = None,
        fallback_to_generic: bool = True,
    ) -> str | None:
        distance_key = str(distance_key)
        object_positions = self.get_position_data_for_object(object_class)
        if distance_key in object_positions:
            return object_positions[distance_key]

        if fallback_to_generic and distance_key in self.positionData:
            return self.positionData[distance_key]

        return None

    def get_nearest_distance_key(
        self,
        distance: str | int | float,
        object_class: str | None = None,
        max_delta: int = 30,
    ) -> str | None:
        try:
            distance = int(distance)
        except (TypeError, ValueError):
            return None

        object_positions = self.get_position_data_for_object(object_class)
        candidate_keys = set(object_positions.keys())
        candidate_keys.update(self.positionData.keys())

        numeric_positions = {}
        for key in candidate_keys:
            try:
                numeric_positions[key] = int(key)
            except ValueError:
                continue

        if not numeric_positions:
            return None

        closest_key = min(
            numeric_positions,
            key=lambda key: abs(numeric_positions[key] - distance),
        )
        if abs(numeric_positions[closest_key] - distance) <= max_delta:
            return closest_key
        return None

    def get_disposal_command(self, object_class: str | None = None) -> str:
        disposal_map = {
            "paper": "paperDisposal",
            "metal": "metalDisposal",
            "plastic": "plasticDisposal",
        }
        normalized = self.normalize_object_class(object_class)
        disposal_key = disposal_map.get(normalized, "paperDisposal")
        return self.positionData[disposal_key]

    def get_return_command(self) -> str | None:
        if "rest" in self.positionData:
            return self.positionData["rest"]
        if "neutral" in self.positionData:
            return self.positionData["neutral"]
        return None

    def setCircle(self, circle: str, object_class: str | None = None):
        pickup_command = self.get_pickup_command(circle, object_class)
        if pickup_command is None:
            raise KeyError(
                f"No pickup position configured for distance '{circle}'"
            )
        self.moveServoBatch(pickup_command)

    def setNeutralPosition(self):
        """Set servos to neutral position"""
        self.moveServoBatch(self.positionData["neutral"])

    def disposeDegradableWaste(self):
        """Move to position for degradable waste disposal"""
        self.moveServoBatch(self.get_disposal_command("paper"))

    def disposeNonDegradableWaste(self):
        """Move to position for non-degradable waste disposal"""
        self.moveServoBatch(self.get_disposal_command("plastic"))

    def setRestPostion(self):
        """Set servos to rest position"""
        rest_command = self.get_return_command()
        if rest_command is None:
            raise KeyError("No rest or neutral position configured")
        self.moveServoBatch(rest_command)

    def baseServoLeft(self):
        self.basePosition += 1
        self.moveServoSingle(1, self.basePosition)

    def baseServoRight(self):
        self.basePosition -= 1
        self.moveServoSingle(1, self.basePosition)

    def close(self):
        self.ser.close()
