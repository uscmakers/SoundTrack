#!/usr/bin/env python3
"""Mac audio renderer for note states computed on UNO Q and piped over SSH."""
import argparse
import json
import math
import os
from pathlib import Path
import selectors
import sys
import time

from play_flex import Synth


class ChordSynth(Synth):
    """One sustained chord per sensor, with shared IMU expression and pan."""
    def __init__(self, args):
        super().__init__(args)
        self.voices = {}
        self.controls = None
        for channel in range(4):
            self.send(f'prog {channel} {self.program}')
        self.set_motion(0.7, 0.0)

    def set_motion(self, volume, pan):
        controls = (round(volume * 127), round((pan + 1) * 63.5))
        if controls == self.controls:
            return
        self.controls = controls
        for channel in range(4):
            self.send(f'cc {channel} 11 {controls[0]}')
            self.send(f'cc {channel} 10 {controls[1]}')

    def play_voices(self, voices):
        if self.proc and self.proc.poll() is not None:
            raise RuntimeError('FluidSynth exited; check audio errors above.')
        target = {v['sensor']: tuple(v['notes']) for v in voices}
        if target == self.voices:
            return
        # MIDI volume has an approximately squared gain response. This gives
        # approximately 1/sqrt(voice count) amplitude compensation for the mix.
        level = round(100 / max(1, len(target)) ** 0.25)
        for sensor in range(4):
            self.send(f'cc {sensor} 7 {level}')
            old, new = self.voices.get(sensor, ()), target.get(sensor, ())
            if old == new:
                continue
            for note in old:
                self.send(f'noteoff {sensor} {note}')
            self.send(f'cc {sensor} 120 0')
            for note in new:
                self.send(f'noteon {sensor} {note} 65')
        self.voices = target
        labels = [f"S{v['sensor'] + 1}: {v.get('name', '')}" for v in voices]
        print('Playing ' + ' + '.join(labels) if voices else 'Silent', flush=True)

    def silence(self):
        self.play_voices([])

    def close(self):
        try:
            if self.proc and self.proc.poll() is None:
                for channel in range(4):
                    self.send(f'cc {channel} 120 0')
        finally:
            super().close()

    def play_notes(self, notes):
        # Legacy v1 input also uses fixed velocity and no echo repeats.
        self.play_voices([{'sensor': 0, 'notes': notes, 'name': 'Legacy'}] if notes else [])


def decode_motion(state):
    volume, pan = state.get('volume', 0.7), state.get('pan', 0.0)
    for value, low, high in ((volume, 0, 1), (pan, -1, 1)):
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError('Invalid IMU audio controls')
    return volume, pan


def decode_voices(state):
    voices = state.get('voices')
    if not isinstance(voices, list) or len(voices) > 4:
        raise ValueError('Invalid voices')
    seen = set()
    for voice in voices:
        if not isinstance(voice, dict):
            raise ValueError('Invalid voice')
        sensor = voice.get('sensor')
        if type(sensor) is not int or not 0 <= sensor < 4 or sensor in seen:
            raise ValueError('Invalid/duplicate sensor')
        seen.add(sensor)
        decode_state(json.dumps({'v': 1, 'notes': voice.get('notes')}))
    return voices


def decode_state(line):
    state = json.loads(line)
    notes = state.get('notes') if isinstance(state, dict) else None
    if not isinstance(state, dict) or state.get('v') != 1 or not isinstance(notes, list) or len(notes) > 128:
        raise ValueError('Invalid UNO Q note-state packet')
    if any(type(note) is not int or not 0 <= note <= 127 for note in notes):
        raise ValueError('Invalid MIDI note')
    return notes


def render(synth, stream):
    buffer = b''
    last_packet = time.monotonic()
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        while True:
            for key, _ in selector.select(timeout=0.02):
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    return
                buffer += chunk
                if len(buffer) > 262144:
                    raise ValueError('Oversized note stream')
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    state = json.loads(line)
                    if isinstance(state, dict) and state.get('v') == 2:
                        voices = decode_voices(state)
                        synth.set_motion(*decode_motion(state))
                        synth.play_voices(voices)
                    else:
                        synth.play_notes(decode_state(line))
                    last_packet = time.monotonic()
            # Watchdog is transport safety, not sensor processing.
            if time.monotonic() - last_packet > 0.75:
                if hasattr(synth, 'silence'):
                    synth.silence()
                else:
                    synth.play_notes([])
            synth.tick()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--soundfont', type=Path, default=Path(__file__).parent / 'sounds/141-compleet_bank__synth.sf2')
    parser.add_argument('--program', type=int, choices=range(128), default=90)
    parser.add_argument('--audio-driver', default='coreaudio')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    args.notes_only, args.chords, args.scale = False, True, None
    synth = None
    try:
        if sys.stdin.isatty():
            raise ValueError('Pipe the UNO Q SSH receiver output into this program. See FIVE_SENSOR_CHORDS.md.')
        synth = ChordSynth(args)
        render(synth, sys.stdin)
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, RuntimeError) as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1
    finally:
        if synth:
            synth.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
