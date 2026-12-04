"""Two-axis FOOT camera gimbal controlled by Raspberry Pi GPIO servos."""

import math
import os
import platform
import time
from pathlib import Path


def _is_raspberry_pi():
    if platform.system() != "Linux":
        return False
    try:
        model = Path("/proc/device-tree/model").read_text(
            encoding="utf-8", errors="ignore"
        ).replace("\x00", "")
    except OSError:
        return False
    return "raspberry pi" in model.lower()


def _env_bool(name, default):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class CameraGimbal:
    """Pan/tilt the FOOT camera to keep a violating Leanbot in frame center."""

    def __init__(self, config, reserved_pins=()):
        self.config = config
        default_enabled = _is_raspberry_pi() and config.get("enabled", True)
        self.enabled = _env_bool("VERITAS_CAMERA_GIMBAL", default_enabled)
        self.target_leanbot_id = None
        self.target_foot_id = None
        self.target_last_seen = 0.0
        self.last_command_at = 0.0
        self.pan = None
        self.tilt = None
        self.pan_angle = 0.0
        self.tilt_angle = 0.0

        if not self.enabled:
            print("[GIMBAL] Servo control disabled")
            return
        if platform.system() != "Linux":
            raise RuntimeError("The camera gimbal is supported on Raspberry Pi OS/Linux only")

        self.pan_pin = int(config.get("pan_pin", 18))
        self.tilt_pin = int(config.get("tilt_pin", 23))
        if self.pan_pin == self.tilt_pin:
            raise ValueError("Pan and tilt servos must use different GPIO pins")
        conflicts = {self.pan_pin, self.tilt_pin}.intersection(set(reserved_pins))
        if conflicts:
            raise ValueError(f"Camera servo GPIO pins conflict with traffic GPIO pins: {sorted(conflicts)}")

        self.min_angle = float(config.get("min_angle", -45))
        self.max_angle = float(config.get("max_angle", 45))
        if self.min_angle >= 0 or self.max_angle <= 0 or self.min_angle >= self.max_angle:
            raise ValueError("Gimbal angle limits must include zero and have min < max")

        try:
            from gpiozero import AngularServo
        except ImportError as error:
            raise RuntimeError(
                "Camera servos require gpiozero. Install server/requirements-gpio.txt."
            ) from error

        servo_options = {
            "min_angle": self.min_angle,
            "max_angle": self.max_angle,
            "min_pulse_width": float(config.get("min_pulse_width", 0.0005)),
            "max_pulse_width": float(config.get("max_pulse_width", 0.0025)),
            "initial_angle": 0,
        }
        try:
            self.pan = AngularServo(self.pan_pin, **servo_options)
            self.tilt = AngularServo(self.tilt_pin, **servo_options)
        except Exception:
            self.close()
            raise

        self.pan_direction = 1 if int(config.get("pan_direction", 1)) >= 0 else -1
        self.tilt_direction = 1 if int(config.get("tilt_direction", 1)) >= 0 else -1
        self.deadband = max(0.0, min(0.25, float(config.get("deadband", 0.05))))
        self.gain = max(0.0, float(config.get("gain_degrees", 18.0)))
        self.max_step = max(0.1, float(config.get("max_step_degrees", 3.0)))
        self.command_interval = max(0.02, float(config.get("command_interval_seconds", 0.05)))
        self.lost_timeout = max(0.2, float(config.get("lost_target_timeout_seconds", 1.5)))

        print(
            f"[GIMBAL] Enabled for FOOT camera: pan BCM {self.pan_pin}, "
            f"tilt BCM {self.tilt_pin}, travel {self.min_angle:g}..{self.max_angle:g} degrees",
            flush=True,
        )

    def select_target(self, leanbot_id, foot_id):
        if not self.enabled:
            return
        if self.target_leanbot_id != str(leanbot_id) or self.target_foot_id != str(foot_id):
            self.target_leanbot_id = str(leanbot_id)
            self.target_foot_id = str(foot_id)
            print(
                f"[GIMBAL] Tracking violating Leanbot {self.target_leanbot_id} "
                f"with FOOT track {self.target_foot_id}",
                flush=True,
            )
        self.target_last_seen = time.monotonic()

    def release_target(self):
        self.target_leanbot_id = None
        self.target_foot_id = None
        self.target_last_seen = 0.0

    def center_on(self, bbox, frame_size):
        """Nudge pan/tilt toward bbox center; return True once inside deadband."""
        if not self.enabled or self.pan is None or not bbox or not frame_size:
            return False
        width, height = frame_size
        if width <= 0 or height <= 0:
            return False

        x1, y1, x2, y2 = map(float, bbox)
        center_x = (x1 + x2) / 2.0
        center_y = (y1 + y2) / 2.0
        error_x = max(-1.0, min(1.0, (center_x - width / 2.0) / (width / 2.0)))
        error_y = max(-1.0, min(1.0, (center_y - height / 2.0) / (height / 2.0)))
        centered = abs(error_x) <= self.deadband and abs(error_y) <= self.deadband

        now = time.monotonic()
        if centered or now - self.last_command_at < self.command_interval:
            return centered

        def step_for(error):
            raw_step = error * self.gain
            return math.copysign(min(abs(raw_step), self.max_step), raw_step)

        pan_delta = self.pan_direction * step_for(error_x)
        tilt_delta = self.tilt_direction * step_for(error_y)
        self.pan_angle = max(self.min_angle, min(self.max_angle, self.pan_angle + pan_delta))
        self.tilt_angle = max(self.min_angle, min(self.max_angle, self.tilt_angle + tilt_delta))
        self.pan.angle = self.pan_angle
        self.tilt.angle = self.tilt_angle
        self.last_command_at = now

        print(
            f"[GIMBAL] Center correction x={error_x:+.2f}, y={error_y:+.2f}; "
            f"pan={self.pan_angle:+.1f}, tilt={self.tilt_angle:+.1f} degrees",
            flush=True,
        )
        return centered

    def target_is_lost(self):
        return (
            self.target_leanbot_id is not None
            and time.monotonic() - self.target_last_seen > self.lost_timeout
        )

    def close(self):
        for servo in (self.pan, self.tilt):
            if servo is not None:
                try:
                    servo.close()
                except Exception:
                    pass
        self.pan = None
        self.tilt = None
