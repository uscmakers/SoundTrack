#!/usr/bin/env python3
"""UNO Q Linux: five BLE ADC inputs -> four chord voices (S5 ignored)."""
import argparse
import asyncio
from collections import deque
import json
import math
from pathlib import Path
import statistics
import struct
import sys
import time

PINS = [39, 34, 35, 32]
CHORDS = [(48, 52, 55, 59), (57, 60, 64, 67),
          (53, 57, 60, 64), (55, 59, 62, 64)]
NAMES = ['Cmaj7', 'Am7', 'Fmaj7', 'G6']
UUID = '732a1001-41c2-4d85-9ad5-28c06f28e391'


def decode(data):
    if len(data) not in (10, 18):
        raise ValueError('Expected 10 or 18 bytes. Upload CURRENT_ESP32_FIVE_SENSOR_BLE to ESP32.')
    # Keep the existing ESP32 packet format, but ignore S5 entirely.
    values = struct.unpack('<5H', data[:10])[:len(PINS)]
    if any(v > 4095 for v in values):
        raise ValueError('ADC outside 0..4095')
    if len(data) == 18 and (data[10] != 3 or data[11] not in (0, 1)):
        raise ValueError('Invalid IMU packet version/flags')
    return values


class MotionMapper:
    """Gravity tilt: pitch controls expression, roll controls stereo position."""
    def __init__(self):
        self.volume, self.pan = 0.7, 0.0

    def update(self, data):
        volume, pan = 0.7, 0.0
        if len(data) == 18 and data[11] == 1:
            x, y, z = (v / 8192.0 for v in struct.unpack('<3h', data[12:18]))
            magnitude = math.sqrt(x*x + y*y + z*z)
            # Reject strong acceleration/free fall; retain the last stable tilt.
            if not 0.75 <= magnitude <= 1.25:
                return {'volume': self.volume, 'pan': self.pan}
            pitch = math.degrees(math.atan2(-x, math.hypot(y, z)))
            roll = math.degrees(math.atan2(y, z))
            volume = max(0.0, min(1.0, 0.7 + pitch / 45.0 * 0.7))
            pan = max(-1.0, min(1.0, roll / 45.0))
        self.volume += 0.15 * (volume - self.volume)
        self.pan += 0.15 * (pan - self.pan)
        return {'volume': round(self.volume, 4), 'pan': round(self.pan, 4)}


def validate(config):
    # Reuse the first four sensors from an existing five-sensor calibration.
    if config.get('pins') == PINS + [33]:
        config = dict(config)
        for key in ('flat', 'bent'):
            values = config.get(key, [])
            if not isinstance(values, list) or len(values) != 5:
                raise ValueError('Legacy calibration requires five endpoints per pose.')
            config[key] = values[:len(PINS)]
        config['pins'] = list(PINS)
    if config.get('pins') != PINS:
        raise ValueError('Calibration pin order does not match. Recalibrate.')
    for key in ('flat', 'bent'):
        values = config.get(key, [])
        if len(values) != len(PINS) or any(type(v) not in (int, float) or not math.isfinite(v)
                                   or not 0 <= v <= 4095 for v in values):
            raise ValueError('Calibration requires four finite ADC endpoints per pose.')
    if any(abs(b - f) < 150 for f, b in zip(config['flat'], config['bent'])):
        raise ValueError('Every sensor needs at least 150 ADC counts of measured travel.')
    if any(not 4 < b < 4091 for b in config['bent']):
        raise ValueError('Bent readings are saturated. Check wiring or bend less and recalibrate.')
    return config


class Mapper:
    def __init__(self, config):
        self.config = validate(config)
        self.history = [deque(maxlen=5) for _ in PINS]
        self.filtered = [0.] * len(PINS)
        self.active = [False] * len(PINS)

    def update(self, values):
        for i, raw in enumerate(values[:len(PINS)]):
            flat, bent = self.config['flat'][i], self.config['bent'][i]
            # Accept a rail only when measured as the resting pose.
            valid = (4 < raw < 4091 or (raw >= 4091 and flat >= 4091)
                     or (raw <= 4 and flat <= 4))
            if not valid:
                self.history[i].clear()
                self.filtered[i] = 0
                self.active[i] = False
                continue
            self.history[i].append(raw)
            bend = max(0., min(1., (statistics.median(self.history[i]) - flat) / (bent - flat)))
            self.filtered[i] += 0.25 * (bend - self.filtered[i])
            if self.filtered[i] >= 0.15:
                self.active[i] = True
            elif self.filtered[i] <= 0.07:
                self.active[i] = False
        return sorted({note for i, active in enumerate(self.active) if active for note in CHORDS[i]})


def emit(notes, active=(), motion=None):
    voices = [{'sensor': i, 'name': NAMES[i], 'notes': list(CHORDS[i])}
              for i in range(len(PINS)) if NAMES[i] in active]
    print(json.dumps({'v': 2, 'voices': voices,
                      **(motion or {'volume': 0.7, 'pan': 0.0})}), flush=True)


async def capture(queue, prompt):
    await asyncio.to_thread(input, prompt + ' Press Enter, then hold still for 2 seconds: ')
    while not queue.empty():
        queue.get_nowait()
    rows = []
    until = time.monotonic() + 2
    while time.monotonic() < until:
        rows.append(decode(await asyncio.wait_for(queue.get(), timeout=1)))
    if len(rows) < 30:
        raise ValueError('Too few samples; check the Bluetooth connection.')
    return [statistics.median(row[i] for row in rows) for i in range(len(PINS))]


async def run(args):
    from bleak import BleakClient, BleakScanner
    config = None if args.calibrate else validate(json.loads(args.config.read_text()))
    while True:
        try:
            print('Looking for FlexFive...', file=sys.stderr, flush=True)
            device = (await BleakScanner.find_device_by_address(args.address, timeout=10)
                      if args.address else await BleakScanner.find_device_by_name('FlexFive', timeout=10))
            if device is None:
                raise RuntimeError('ESP32 not found. Check power and the uploaded sketch.')
            async with BleakClient(device) as client:
                queue = asyncio.Queue(maxsize=1)

                def on_data(_, data):
                    if queue.full():
                        queue.get_nowait()
                    queue.put_nowait(bytes(data))

                await client.start_notify(UUID, on_data)
                if args.calibrate:
                    flat = await capture(queue, 'Keep sensors S1–S4 FLAT.')
                    bent = []
                    for i, pin in enumerate(PINS):
                        row = await capture(queue, f'Bend sensor {i + 1} (GPIO{pin}) comfortably.')
                        bent.append(row[i])
                        print(f'S{i + 1}: flat={flat[i]}, bent={bent[-1]}')
                    config = validate({'pins': PINS, 'flat': flat, 'bent': bent})
                    temp = args.config.with_suffix('.tmp')
                    temp.write_text(json.dumps(config, indent=2) + '\n')
                    temp.replace(args.config)
                    print(f'Saved {args.config}. Calibration complete.')
                    return
                mapper = Mapper(config)
                motion = MotionMapper()
                print('Connected. Bend to play; relax to release.', file=sys.stderr, flush=True)
                while client.is_connected:
                    try:
                        packet = await asyncio.wait_for(queue.get(), timeout=0.5)
                        values = decode(packet)
                    except asyncio.TimeoutError:
                        mapper = Mapper(config)
                        emit([])
                        continue
                    notes = mapper.update(values)
                    emit(notes, [NAMES[i] for i, active in enumerate(mapper.active) if active],
                         motion.update(packet))
        except (ValueError, struct.error):
            raise
        except Exception as error:
            if args.calibrate or isinstance(error, BrokenPipeError):
                raise
            print(f'{error}; retrying in 3 seconds.', file=sys.stderr, flush=True)
        if not args.calibrate:
            emit([])
        await asyncio.sleep(3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--calibrate', action='store_true')
    parser.add_argument('--config', type=Path, default=Path(__file__).with_name('calibration.json'))
    parser.add_argument('--address', help='Optional ESP32 BLE address if multiple FlexFive devices exist')
    args = parser.parse_args()
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        return 0
    except Exception as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1
    finally:
        if not args.calibrate:
            try:
                emit([])
            except BrokenPipeError:
                pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
