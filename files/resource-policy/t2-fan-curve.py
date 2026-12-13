#!/usr/bin/python3
"""Earlier cooling via macsmc sysfs; systemd owns lifetime and emergency cleanup."""
from collections import deque
import logging
import os
from pathlib import Path
import signal
import socket
import sys
import time

HWMON = Path('/sys/class/hwmon')
CONTROL = Path('/sys/module/macsmc_hwmon/parameters/fan_control')
RUNTIME = Path('/run/t2-fan-curve')
CURVE = ((70, .40), (75, .55), (80, .75), (85, 1.0))
RELEASE_TEMPERATURE = 65
STEP_HYSTERESIS = 2
# The curve follows the mean of the last WINDOW one-second readings. A single core jumps 30 C
# for a second under a short burst (57 -> 96 -> 57 at 10 % load with turbo on); followed raw, each
# such reading sent the fans to maximum. Sustained load still reaches full fans within WINDOW s.
WINDOW = 8
# The firmware's request at takeover is a floor that fades by this much per second, so cooling
# never drops abruptly, but a floor taken at maximum does not hold the fans there for minutes.
FLOOR_DECAY = 100
# At boot the unit can start before macsmc_hwmon has registered its hwmon device (the module
# parameter, the unit's condition, exists first); wait for it instead of failing the start.
DEVICE_WAIT = 10


def fan_target(temperature, minimum, maximum):
    fraction = 0.0
    for threshold, speed in CURVE:
        if temperature < threshold:
            break
        fraction = speed
    return max(minimum, min(maximum, round(maximum * fraction)))


def _name(device):
    try:
        return (device / 'name').read_text().strip()
    except OSError:  # a device that is still being registered
        return ''


def write(path, value):
    path.write_text(f'{value}\n')


class Controller:
    def __init__(self, hwmon=HWMON, parameter=CONTROL, runtime=RUNTIME, wait=0):
        self.hwmon, self.parameter = hwmon, parameter
        self.marker = runtime / 'original-control'
        self.manual = False
        self.level = 0
        self.floors = {}
        self.sensors = []
        self.recent = deque(maxlen=WINDOW)
        deadline = time.monotonic() + wait
        while True:
            matches = [p for p in hwmon.glob('hwmon*') if _name(p) == 'macsmc_hwmon']
            fans = sorted(matches[0].glob('fan*_target')) if len(matches) == 1 else []
            if fans or len(matches) > 1 or time.monotonic() >= deadline:
                break
            time.sleep(0.5)
        if len(matches) != 1:
            raise RuntimeError('Expected exactly one macsmc_hwmon device')
        self.smc, self.fans = matches[0], fans
        if not self.fans:
            raise RuntimeError('No macsmc fan targets found')

    def start(self):
        # Refuse to compete with an existing manual fan controller.
        if self.marker.exists():
            self.restore()  # Retry our interrupted cleanup before taking control again.
        if self.parameter.read_text().strip() != 'N':
            raise RuntimeError('Manual fan control already enabled by another controller')
        self.discover()
        self.temperature()  # Validate monitoring before changing control ownership.
        self.bounds = {}
        for target in self.fans:
            stem = target.name.removesuffix('_target')
            minimum = int((self.smc / f'{stem}_min').read_text())
            maximum = int((self.smc / f'{stem}_max').read_text())
            if not 0 < minimum < maximum:
                raise RuntimeError(f'Invalid fan bounds: {stem}')
            self.bounds[target] = minimum, maximum
        self.marker.write_text('N\n')
        write(self.parameter, 'Y')

    def discover(self):
        cpu_sensors, gpu_sensors = [], []
        for device in self.hwmon.glob('hwmon*'):
            name = _name(device)
            if name == 'coretemp':
                cpu_sensors.extend(sorted(device.glob('temp*_input')))
            elif name == 'amdgpu':
                for label in device.glob('temp*_label'):
                    if label.read_text().strip() in ('edge', 'junction'):
                        gpu_sensors.append(label.with_name(label.name.replace('_label', '_input')))
        if not cpu_sensors:
            raise RuntimeError('No Intel CPU temperature sensors found')
        self.sensors = gpu_sensors + cpu_sensors

    def temperature(self):
        try:
            values = [int(p.read_text()) / 1000 for p in self.sensors]
        except OSError:
            # hwmon devices are renumbered or re-registered (suspend, GPU switch): look again once.
            self.discover()
            values = [int(p.read_text()) / 1000 for p in self.sensors]
        if not values or any(not 0 < value <= 130 for value in values):
            raise RuntimeError('Missing or invalid CPU/GPU temperature')
        return max(values)

    def step(self):
        self.recent.append(self.temperature())
        temperature = sum(self.recent) / len(self.recent)
        if not self.manual and temperature < CURVE[0][0]:
            return temperature
        if self.manual and temperature <= RELEASE_TEMPERATURE:
            for target in self.fans:
                write(target, 0)  # Driver's documented return to SMC automatic mode.
            self.manual = False
            self.floors.clear()
            return temperature
        if not self.manual:
            # Do not undercut the firmware request when taking control.
            self.floors = {p: int(p.read_text()) for p in self.fans}
            self.manual = True
            self.level = 0
        else:
            self.floors = {p: floor - FLOOR_DECAY for p, floor in self.floors.items()}
        while self.level + 1 < len(CURVE) and temperature >= CURVE[self.level + 1][0]:
            self.level += 1
        while self.level > 0 and temperature <= CURVE[self.level][0] - STEP_HYSTERESIS:
            self.level -= 1
        for target in self.fans:
            minimum, maximum = self.bounds[target]
            rpm = max(fan_target(CURVE[self.level][0], minimum, maximum), self.floors[target])
            write(target, min(maximum, rpm))
        return temperature

    def restore(self):
        if not self.marker.exists():
            return  # We never acquired control; leave another controller alone.
        if self.marker.read_text().strip() != 'N':
            raise RuntimeError('Invalid original-control state; refusing to disable control')
        errors = []
        if self.parameter.read_text().strip() == 'Y':
            for target in self.fans:
                try:
                    write(target, 0)
                except OSError as error:
                    errors.append(str(error))
            if errors:
                raise RuntimeError('Could not restore every fan to automatic: ' + '; '.join(errors))
            # Only disable writes after all fans are confirmed handed back.
            write(self.parameter, 'N')
        self.marker.unlink()


def notify(message):
    address = os.environ.get('NOTIFY_SOCKET')
    if address:
        if address.startswith('@'):
            address = '\0' + address[1:]
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect(address)
            sock.sendall(message.encode())


def main():
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    if sys.argv[1:] == ['restore']:
        Controller().restore()
        return
    if sys.argv[1:]:
        raise RuntimeError('usage: t2-fan-curve [restore]')
    controller = Controller(wait=DEVICE_WAIT)
    stopping = False

    def stop(_signal, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        controller.start()
        controller.step()
        notify('READY=1')
        logging.info('Earlier cooling active: full fans at 85 C; CPU power policy unchanged')
        while not stopping:
            temperature = controller.step()
            notify(f'WATCHDOG=1\nSTATUS=CPU/GPU maximum {temperature:.1f} C')
            time.sleep(1)
    finally:
        controller.restore()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        logging.exception('Fan policy failed; systemd cleanup will retry SMC handover')
        sys.exit(1)
