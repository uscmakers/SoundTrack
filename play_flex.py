#!/usr/bin/env python3
"""Play flex sensor readings from ESP32/UNO Q serial or recorded CSV."""
import argparse
import csv
import heapq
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
CHORDS = [
    ('Cmaj7', (36, 48, 55, 59, 64)),
    ('Am7',   (33, 48, 55, 57, 64)),
    ('Fmaj7', (41, 48, 53, 57, 64)),
    ('G6',    (43, 50, 55, 59, 64)),
]


def note_name(note):
    return f'{("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")[note % 12]}{note // 12 - 1}'


def valid_adc(value, status, flat_endpoint=None):
    try:
        raw = int(value)
    except (ValueError, TypeError):
        return None
    # A rail can intentionally be the measured resting pose. Only opt in when
    # the user explicitly selects that endpoint; other invalid data stays invalid.
    if flat_endpoint == 4095 and 4091 <= raw <= 4095 and status.strip() in ('OK', 'INVALID', 'SATURATED_HIGH'):
        return 4095
    return raw if status.strip() == 'OK' and 4 < raw < 4091 else None


def parse_line(line, flat_endpoint=None):
    fields = line.strip().split(',')
    if len(fields) == 3:
        return valid_adc(fields[1], fields[2], flat_endpoint)
    # Also accept the existing ESP32 sketch's human-readable serial output.
    match = re.search(r'\bADC:\s*(\d+)\s*\|', line)
    if not match:
        return None
    status = 'SATURATED_HIGH' if 'SATURATED_HIGH' in line else 'INVALID' if 'INVALID' in line or 'SATURATED' in line else 'OK'
    return valid_adc(match.group(1), status, flat_endpoint)


class BendMapper:
    def __init__(self, flat, bent, note_count=5, dropout_grace=0, flat_gate=False):
        if not (math.isfinite(flat) and (4 < flat < 4091 or flat == 4095)
                and math.isfinite(bent) and 4 < bent < 4091):
            raise ValueError('Endpoints must be between 5 and 4090; flat may also be explicitly set to 4095.')
        if abs(bent - flat) < 150:
            raise ValueError(f'Calibration changed by only {abs(bent - flat):g} ADC counts '
                             '(minimum 150). Check GPIO34, divider wiring, and sensor contacts.')
        self.flat, self.bent = flat, bent
        self.filtered = None
        self.zone = 0
        self.note_count = note_count
        self.margin = min(0.02, 0.15 / (note_count + 1))
        self.dropout_grace = dropout_grace
        self.last_valid = None
        self.flat_gate = flat_gate
        self.flat_since = None
        self.silence_reason = 'waiting for sensor'

    def update(self, raw):
        now = time.monotonic()
        if raw is None:
            self.flat_since = None
            if self.last_valid is not None and now - self.last_valid < self.dropout_grace:
                return self.zone
            self.filtered = None
            self.zone = 0
            self.silence_reason = 'signal lost or invalid for too long'
            return 0
        self.last_valid = now
        bend = max(0.0, min(1.0, (raw - self.flat) / (self.bent - self.flat)))
        self.filtered = bend if self.filtered is None else self.filtered + 0.25 * (bend - self.filtered)
        if self.flat_gate:
            # Independent rest gate: no silent chord zone spanning 20% of travel.
            # Stop only after 200 ms within 1% of the configured flat endpoint.
            if bend <= 0.01:
                if self.flat_since is None:
                    self.flat_since = now
                if now - self.flat_since >= 0.2:
                    self.zone = 0
                    self.filtered = 0
                    self.silence_reason = 'sensor flat'
                return self.zone
            self.flat_since = None
            if self.zone == 0:
                if bend < 0.02:
                    return 0
                self.zone = 1
            while self.zone < self.note_count and self.filtered > self.zone / self.note_count + self.margin:
                self.zone += 1
            while self.zone > 1 and self.filtered < (self.zone - 1) / self.note_count - self.margin:
                self.zone -= 1
            return self.zone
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
        self.chords = args.chords
        self.program = args.program
        self.scale_mode = args.scale is not None
        self.active_notes = set()
        self.echo_events = []
        self.echo_sequence = 0
        self.sounds = [(0, note) for note in SCALES[args.scale]] if args.scale else SOUNDS
        self.labels = [f'SoundFont preset {self.program}'] * len(self.sounds) if args.scale else LABELS
        if not args.dry_run:
            executable = shutil.which('fluidsynth')
            if not executable:
                raise ValueError('FluidSynth not found on PATH.')
            if not args.soundfont or not Path(args.soundfont).is_file():
                raise ValueError('Pass --soundfont with an existing General MIDI .sf2 file.')
            gain = getattr(args, 'gain', 0.12 if self.chords else 0.5)
            command = [executable, '-n', '-g', str(gain)]
            if getattr(args, 'steady', False):
                command += ['-R', '0', '-C', '0']
            elif self.chords:
                command += ['-R', '1', '-C', '1',
                            '-o', 'synth.reverb.room-size=0.8',
                            '-o', 'synth.reverb.damp=0.35',
                            '-o', 'synth.reverb.level=0.55',
                            '-o', 'synth.chorus.level=0.4']
            if args.audio_driver:
                command += ['-a', args.audio_driver]
            command += [str(Path(args.soundfont).resolve())]
            # Keep stderr visible so SoundFont/audio-device errors are actionable.
            self.proc = subprocess.Popen(command, stdin=subprocess.PIPE,
                                         stdout=subprocess.DEVNULL, text=True)
        if self.chords:
            for channel in range(4):
                self.send(f'prog {channel} {self.program}')
                self.send(f'cc {channel} 91 110')
                self.send(f'cc {channel} 93 50')

    def schedule(self, deadline, command):
        self.echo_sequence += 1
        heapq.heappush(self.echo_events, (deadline, self.echo_sequence, command))

    def tick(self):
        now = time.monotonic()
        while self.echo_events and self.echo_events[0][0] <= now:
            _, _, command = heapq.heappop(self.echo_events)
            self.send(command)

    def clear_echo(self):
        self.echo_events.clear()
        for channel in range(1, 4):
            self.send(f'cc {channel} 120 0')

    def send(self, command):
        if self.proc:
            self.proc.stdin.write(command + '\n')
            self.proc.stdin.flush()

    def play(self, zone, silence_reason='flat, invalid, or disconnected'):
        if self.proc and self.proc.poll() is not None:
            raise RuntimeError('FluidSynth exited; check its audio/SoundFont errors above.')
        if zone == self.zone:
            self.tick()
            return
        if self.chords:
            self.clear_echo()
            self.zone = zone
            target = set(CHORDS[zone - 1][1]) if zone else set()
            # Keep shared tones held while changed tones release naturally.
            for note in sorted(self.active_notes - target):
                self.send(f'noteoff 0 {note}')
            self.send(f'prog 0 {self.program}')
            for note in sorted(target - self.active_notes):
                self.send(f'noteon 0 {note} 65')
            self.active_notes = target
            if zone:
                now = time.monotonic()
                # Three quieter repeats on separate channels; base chord stays held.
                for channel, velocity in ((1, 38), (2, 25), (3, 16)):
                    start = now + 0.35 * channel
                    for note in sorted(target):
                        self.schedule(start, f'noteon {channel} {note} {velocity}')
                        self.schedule(start + 0.28, f'noteoff {channel} {note}')
            if not zone:
                self.send('cc 0 120 0')
            print(f'Chord: {CHORDS[zone - 1][0]}' if zone else
                  f'Silent ({silence_reason})', flush=True)
            return
        if self.note is not None:
            self.send(f'noteoff 0 {self.note}')
            self.send('cc 0 120 0')
            self.note = None
        self.zone = zone
        if zone:
            program, self.note = self.sounds[zone - 1]
            self.send(f'prog 0 {self.program if self.scale_mode or self.notes_only else program}')
            self.send(f'noteon 0 {self.note} 100')
            print(f'Bend zone {zone}: {"piano" if self.notes_only else self.labels[zone - 1]}, {note_name(self.note)} (MIDI {self.note})', flush=True)
        else:
            print('Silent (flat, invalid, or disconnected)', flush=True)

    def close(self):
        if self.proc:
            try:
                self.clear_echo()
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
    rejected = 0
    last_line = ''
    until = time.monotonic() + 2
    while time.monotonic() < until:
        last_line = port.readline().decode('ascii', errors='replace').strip()
        raw = parse_line(last_line)
        if raw is not None:
            values.append(raw)
        else:
            rejected += 1
    if len(values) < 20:
        raise ValueError(f'Only {len(values)} valid readings; {rejected} invalid/empty reads. '
                         f'Last line: {last_line[:160]!r}. Run --monitor to inspect the signal.')
    result = statistics.median(values)
    print(f'{pose}: ADC {result:g}; range {min(values)}–{max(values)}; '
          f'{len(values)} valid, {rejected} invalid/empty reads')
    return result


def monitor(port):
    """Show sensor health once per second, without calibration or audio."""
    print('Sensor monitor. Hold flat, then bend slowly. Ctrl+C stops.', flush=True)
    while True:
        values = []
        invalid = empty = 0
        last_line = ''
        until = time.monotonic() + 1
        while time.monotonic() < until:
            line = port.readline().decode('ascii', errors='replace').strip()
            if not line:
                empty += 1
                continue
            last_line = line
            raw = parse_line(line)
            if raw is None:
                invalid += 1
            else:
                values.append(raw)
        summary = (f'ADC median={statistics.median(values):g}, min={min(values)}, max={max(values)}'
                   if values else 'No valid ADC readings')
        print(f'{summary}; valid={len(values)}, invalid={invalid}, empty={empty}; '
              f'last={last_line[:160]!r}', flush=True)


def replay(path, speed, flat_endpoint=None):
    previous = None
    with open(path, newline='', encoding='utf-8-sig') as stream:
        for row in csv.DictReader(stream):
            timestamp = float(row['Time_ms'])
            if previous is not None:
                time.sleep(max(0, min(1, (timestamp - previous) / 1000)) / speed)
            previous = timestamp
            yield valid_adc(row['ADC'], row['Status'], flat_endpoint)


def live(port, flat_endpoint=None):
    while True:
        # Short reads let echo scheduling and the signal-loss timeout advance.
        yield parse_line(port.readline().decode('ascii', errors='replace'), flat_endpoint)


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
    musical_mode = parser.add_mutually_exclusive_group()
    musical_mode.add_argument('--scale', choices=SCALES, help='Play a two-octave scale from C4 to C6')
    musical_mode.add_argument('--chords', action='store_true', help='Low synth chords: Cmaj7, Am7, Fmaj7, G6')
    parser.add_argument('--program', type=int, choices=range(128), default=0,
                        metavar='0-127', help='SoundFont preset for scale/chord modes (default: 0)')
    parser.add_argument('--dry-run', action='store_true', help='Print changes without audio')
    parser.add_argument('--monitor', action='store_true', help='Show live ADC diagnostics without calibration/audio')
    parser.add_argument('--speed', type=float, default=1, help='CSV playback speed multiplier')
    args = parser.parse_args()
    if args.monitor and not args.port:
        parser.error('--monitor requires --port')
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
            port = serial.Serial(args.port, 115200, timeout=0.1)
            if args.monitor:
                monitor(port)
                return 0
            if args.flat is None:
                args.flat = calibrate(port, 'FLAT')
                args.bent = calibrate(port, 'COMFORTABLY BENT')
        note_count = len(CHORDS) if args.chords else len(SCALES[args.scale]) if args.scale else 5
        mapper = BendMapper(args.flat, args.bent, note_count,
                            dropout_grace=0.6 if args.chords else 0, flat_gate=args.chords)
        if args.port:
            print(f'Validated calibration: --flat {args.flat:g} --bent {args.bent:g}')
        synth = Synth(args)
        print('Ready. Bend to change sound; flatten to silence. Ctrl+C stops.')
        if args.flat == 4095:
            print('Flat is configured at ADC 4095: saturated-high readings now mean rest.')
        for raw in replay(args.replay, args.speed, args.flat) if args.replay else live(port, args.flat):
            synth.play(mapper.update(raw), mapper.silence_reason)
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
