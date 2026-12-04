#!/usr/bin/env python3
"""Gently test the configured FOOT camera pan servo on a Raspberry Pi."""

import argparse
import json
import platform
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "server" / "camera_gimbal.json"


def is_raspberry_pi():
    if platform.system() != "Linux":
        return False
    try:
        model = Path("/proc/device-tree/model").read_text(
            encoding="utf-8", errors="ignore"
        ).replace("\x00", "")
    except OSError:
        return False
    return "raspberry pi" in model.lower()


def move_smoothly(servo, target, step, delay):
    current = servo.angle
    if current is None:
        current = 0.0
    direction = 1 if target >= current else -1
    angle = current
    while abs(target - angle) > step:
        angle += direction * step
        servo.angle = angle
        time.sleep(delay)
    servo.angle = target
    time.sleep(delay)


def main():
    parser = argparse.ArgumentParser(
        description="Slowly sweep the FOOT camera pan servo around center."
    )
    parser.add_argument(
        "--angle",
        type=float,
        default=10.0,
        help="Maximum test angle to either side of center (default: 10 degrees).",
    )
    parser.add_argument(
        "--step",
        type=float,
        default=2.0,
        help="Movement increment in degrees (default: 2).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.08,
        help="Pause between increments in seconds (default: 0.08).",
    )
    args = parser.parse_args()

    if not is_raspberry_pi():
        print("Pan test requires Raspberry Pi OS and Raspberry Pi GPIO.", file=sys.stderr)
        return 1

    if args.angle <= 0 or args.step <= 0 or args.delay < 0:
        parser.error("--angle and --step must be positive; --delay cannot be negative")

    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as config_file:
            config = json.load(config_file)
    except (OSError, json.JSONDecodeError) as error:
        print(f"Could not read {CONFIG_PATH}: {error}", file=sys.stderr)
        return 1

    pin = int(config.get("pan_pin", 18))
    min_angle = float(config.get("min_angle", -45))
    max_angle = float(config.get("max_angle", 45))
    direction = 1 if int(config.get("pan_direction", 1)) >= 0 else -1
    angle = min(args.angle, max_angle, abs(min_angle))
    if angle < args.angle:
        print(f"Test angle limited to {angle:g} degrees by configured travel range.")

    print(f"Pan servo: BCM {pin}; test positions: {-angle:g}, 0, +{angle:g}, 0 degrees")
    print("Confirm the camera can move freely before continuing.")
    try:
        input("Press Enter to start, or Ctrl+C to cancel... ")
    except KeyboardInterrupt:
        print("\nPan test cancelled.")
        return 130

    try:
        from gpiozero import AngularServo
    except ImportError:
        print(
            "gpiozero is missing. Install the optional GPIO dependency with: "
            "python -m pip install -r server/requirements-gpio.txt",
            file=sys.stderr,
        )
        return 1

    servo = None
    try:
        servo = AngularServo(
            pin,
            min_angle=min_angle,
            max_angle=max_angle,
            min_pulse_width=float(config.get("min_pulse_width", 0.0005)),
            max_pulse_width=float(config.get("max_pulse_width", 0.0025)),
            initial_angle=None,
        )
        for position in (-angle, 0.0, angle, 0.0):
            output_angle = position * direction
            print(f"Moving pan to {position:+g} degrees")
            move_smoothly(servo, output_angle, args.step, args.delay)
            time.sleep(0.4)
    except KeyboardInterrupt:
        print("\nPan test stopped.")
        return 130
    except Exception as error:
        print(f"Pan test failed: {error}", file=sys.stderr)
        return 1
    finally:
        if servo is not None:
            servo.close()

    print("Pan test complete; servo signal released.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
