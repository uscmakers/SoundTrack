#!/usr/bin/env python3
"""Play flex sensor readings from ESP32/UNO Q serial or recorded CSV."""
import argparse
import csv
import math
import re
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time

# General MIDI program numbers are zero based. Zone zero is silent.
SOUNDS = [(0, 60), (10, 62), (24, 64), (73, 67), (80, 72)]
LABELS = ['piano', 'music box', 'nylon guitar', 'flute', 'synth lead']
SCALES = {
    'chromatic': list(range(60, 85)),  # C4 through C6, every semitone
    'major': [60 + octave + step for octave in (0, 12)
              for step in (0, 2, 4, 5, 7, 9, 11)] + [84],
}


def note_name(note):
    return f'{("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")[note % 12]}{note // 12 - 1}'


def valid_adc(value, status):
    try:
        raw = int(value)
    except (ValueError, TypeError):
        return None
    return raw if status.strip() == 'OK' and 4 < raw < 4091 else None


def parse_line(line):
    fields = line.strip().split(',')
    if len(fields) == 3:
        return valid_adc(fields[1], fields[2])
    # Also accept the existing ESP32 sketch's human-readable serial output.
    match = re.search(r'\bADC:\s*(\d+)\s*\|', line)
    if not match or 'SATURATED' in line or 'INVALID' in line:
        return None
    return valid_adc(match.group(1), 'OK')


class BendMapper:
    def __init__(self, flat, bent, note_count=5):
        if not all(math.isfinite(v) and 4 < v < 4091 for v in (flat, bent)):
            raise ValueError('Calibration endpoints must be between 5 and 4090.')
        if abs(bent - flat) < 150:
            raise ValueError('Calibration span is too small; check wiring and recalibrate.')
        self.flat, self.bent = flat, bent
        self.filtered = None
        self.zone = 0
        self.note_count = note_count
        self.margin = min(0.02, 0.15 / (note_count + 1))

    def update(self, raw):
        if raw is None:
            self.filtered = None
            self.zone = 0
            return 0
        bend = max(0.0, min(1.0, (raw - self.flat) / (self.bent - self.flat)))
        self.filtered = bend if self.filtered is None else self.filtered + 0.25 * (bend - self.filtered)
        # One silent zone plus one per note; hysteresis scales with zone width.
        while self.zone < self.note_count and self.filtered > (self.zone + 1) / (self.note_count + 1) + self.margin:
            self.zone += 1
        while self.zone > 0 and self.filtered < self.zone / (self.note_count + 1) - self.margin:
            self.zone -= 1
        return self.zone


class Synth:
    def __init__(self, args):
        self.proc = None
        self.note = None
        self.zone = 0
        self.notes_only = args.notes_only
        self.sounds = [(0, note) for note in SCALES[args.scale]] if args.scale else SOUNDS
        self.labels = ['SoundFont preset 0'] * len(self.sounds) if args.scale else LABELS
        if not args.dry_run:
            executable = shutil.which('fluidsynth')
            if not executable:
                raise ValueError('FluidSynth not found on PATH.')
            if not args.soundfont or not Path(args.soundfont).is_file():
                raise ValueError('Pass --soundfont with an existing General MIDI .sf2 file.')
            command = [executable, '-n', '-g', '0.5']
            if args.audio_driver:
                command += ['-a', args.audio_driver]
            command += [str(Path(args.soundfont).resolve())]
            # Keep stderr visible so SoundFont/audio-device errors are actionable.
            self.proc = subprocess.Popen(command, stdin=subprocess.PIPE,
                                         stdout=subprocess.DEVNULL, text=True)

    def send(self, command):
        if self.proc:
            self.proc.stdin.write(command + '\n')
            self.proc.stdin.flush()

    def play(self, zone):
        if self.proc and self.proc.poll() is not None:
            raise RuntimeError('FluidSynth exited; check its audio/SoundFont errors above.')
        if zone == self.zone:
            return
        if self.note is not None:
            self.send(f'noteoff 0 {self.note}')
            self.send('cc 0 120 0')
            self.note = None
        self.zone = zone
        if zone:
            program, self.note = self.sounds[zone - 1]
            self.send(f'prog 0 {0 if self.notes_only else program}')
            self.send(f'noteon 0 {self.note} 100')
            print(f'Bend zone {zone}: {"piano" if self.notes_only else self.labels[zone - 1]}, {note_name(self.note)} (MIDI {self.note})', flush=True)
        else:
            print('Silent (flat, invalid, or disconnected)', flush=True)

    def close(self):
        if self.proc:
            try:
                self.send('cc 0 120 0')
                self.send('quit')
                self.proc.stdin.close()
                self.proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()


def calibrate(port, pose):
    input(f'Hold the sensor {pose}, then press Enter. Keep still for 2 seconds. ')
    port.reset_input_buffer()
    values = []
    until = time.monotonic() + 2
    while time.monotonic() < until:
        raw = parse_line(port.readline().decode('ascii', errors='replace'))
        if raw is not None:
            values.append(raw)
    if len(values) < 20:
        raise ValueError('Too few valid readings. Check port, sketch, and wiring.')
    result = statistics.median(values)
    print(f'{pose}: ADC {result:g}')
    return result


def replay(path, speed):
    previous = None
    with open(path, newline='', encoding='utf-8-sig') as stream:
        for row in csv.DictReader(stream):
            timestamp = float(row['Time_ms'])
            if previous is not None:
                time.sleep(max(0, min(1, (timestamp - previous) / 1000)) / speed)
            previous = timestamp
            yield valid_adc(row['ADC'], row['Status'])


def live(port):
    while True:
        # One-second serial timeout also silences notes on lost data.
        yield parse_line(port.readline().decode('ascii', errors='replace'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--port', help='ESP32 or UNO Q serial port (close Serial Monitor first)')
    source.add_argument('--replay', type=Path, help='Replay recorded flex CSV')
    source.add_argument('--list-ports', action='store_true')
    parser.add_argument('--soundfont', type=Path)
    parser.add_argument('--audio-driver', help='For example coreaudio on macOS')
    parser.add_argument('--flat', type=float, help='Measured flat ADC value')
    parser.add_argument('--bent', type=float, help='Measured comfortably bent ADC value')
    parser.add_argument('--notes-only', action='store_true', help='Use piano for all pitches')
    parser.add_argument('--scale', choices=SCALES, help='Play a two-octave piano scale from C4 to C6')
    parser.add_argument('--dry-run', action='store_true', help='Print changes without audio')
    parser.add_argument('--speed', type=float, default=1, help='CSV playback speed multiplier')
    args = parser.parse_args()
    if not math.isfinite(args.speed) or args.speed <= 0:
        parser.error('--speed must be a positive finite number')
    if (args.flat is None) != (args.bent is None):
        parser.error('Provide both --flat and --bent, or neither for live calibration')
    if args.replay and args.flat is None:
        parser.error('Replay requires --flat and --bent (recordings do not label the poses)')
    port = synth = None
    try:
        if args.port or args.list_ports:
            import serial
            import serial.tools.list_ports
            if args.list_ports:
                for item in serial.tools.list_ports.comports():
                    print(f'{item.device}: {item.description}')
                return
            port = serial.Serial(args.port, 115200, timeout=1)
            if args.flat is None:
                args.flat = calibrate(port, 'FLAT')
                args.bent = calibrate(port, 'COMFORTABLY BENT')
                print(f'Reuse calibration: --flat {args.flat:g} --bent {args.bent:g}')
        mapper = BendMapper(args.flat, args.bent, len(SCALES[args.scale]) if args.scale else 5)
        synth = Synth(args)
        print('Ready. Bend to change sound; flatten to silence. Ctrl+C stops.')
        for raw in replay(args.replay, args.speed) if args.replay else live(port):
            synth.play(mapper.update(raw))
    except KeyboardInterrupt:
        pass
    except (ImportError, OSError, ValueError, RuntimeError, KeyError) as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1
    finally:
        if synth:
            synth.close()
        if port:
            port.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
