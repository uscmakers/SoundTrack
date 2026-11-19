#!/usr/bin/env python3
"""Mac audio renderer for note states computed on UNO Q and piped over SSH."""
import argparse
import json
import os
from pathlib import Path
import selectors
import sys
import time

from play_flex import Synth


class ChordSynth(Synth):
    # Separate base and echo channels for each sensor; skip percussion channel 9.
    ECHO_CHANNELS = [5, 6, 7, 8, 10]

    def __init__(self, args):
        super().__init__(args)
        self.voices = {}
        self.voice_echoes = {i: [] for i in range(5)}
        for channel in list(range(5)) + self.ECHO_CHANNELS:
            self.send(f'prog {channel} {self.program}')
            self.send(f'cc {channel} 91 110')
            self.send(f'cc {channel} 93 50')

    def tick(self):
        super().tick()
        now = time.monotonic()
        for sensor, events in self.voice_echoes.items():
            while events and events[0][0] <= now:
                _, command = events.pop(0)
                self.send(command)

    def play_voices(self, voices):
        if self.proc and self.proc.poll() is not None:
            raise RuntimeError('FluidSynth exited; check audio errors above.')
        target = {v['sensor']: tuple(v['notes']) for v in voices}
        if target == self.voices:
            return
        now = time.monotonic()
        for sensor in range(5):
            old, new = self.voices.get(sensor, ()), target.get(sensor, ())
            if old == new:
                continue
            echo = self.ECHO_CHANNELS[sensor]
            self.voice_echoes[sensor].clear()
            for note in old:
                self.send(f'noteoff {sensor} {note}')
            self.send(f'cc {sensor} 120 0')
            self.send(f'cc {echo} 120 0')
            for note in new:
                self.send(f'noteon {sensor} {note} 65')
            for repeat, velocity in ((1, 38), (2, 25), (3, 16)):
                start = now + 0.35 * repeat
                for note in new:
                    self.voice_echoes[sensor].append((start, f'noteon {echo} {note} {velocity}'))
                    self.voice_echoes[sensor].append((start + 0.28, f'noteoff {echo} {note}'))
            self.voice_echoes[sensor].sort(key=lambda event: event[0])
        self.voices = target
        labels = [f"S{v['sensor'] + 1}: {v.get('name', '')}" for v in voices]
        print('Playing ' + ' + '.join(labels) if voices else 'Silent', flush=True)

    def silence(self):
        self.play_voices([])
        self.play_notes([])

    def close(self):
        try:
            if self.proc and self.proc.poll() is None:
                for channel in list(range(5)) + self.ECHO_CHANNELS:
                    self.send(f'cc {channel} 120 0')
        finally:
            super().close()

    def play_notes(self, notes):
        if self.proc and self.proc.poll() is not None:
            raise RuntimeError('FluidSynth exited; check audio errors above.')
        target = set(notes)
        if target == self.active_notes:
            self.tick()
            return
        self.clear_echo()
        for note in sorted(self.active_notes - target):
            self.send(f'noteoff 0 {note}')
        added = target - self.active_notes
        for note in sorted(added):
            self.send(f'noteon 0 {note} 65')
        self.active_notes = target
        now = time.monotonic()
        for channel, velocity in ((1, 38), (2, 25), (3, 16)):
            for note in sorted(added):
                start = now + 0.35 * channel
                self.schedule(start, f'noteon {channel} {note} {velocity}')
                self.schedule(start + 0.28, f'noteoff {channel} {note}')
        if not target:
            self.send('cc 0 120 0')
        print(f'Playing MIDI notes: {sorted(target)}' if target else 'Silent', flush=True)


def decode_voices(state):
    voices = state.get('voices')
    if not isinstance(voices, list) or len(voices) > 5:
        raise ValueError('Invalid voices')
    seen = set()
    for voice in voices:
        if not isinstance(voice, dict):
            raise ValueError('Invalid voice')
        sensor = voice.get('sensor')
        if type(sensor) is not int or not 0 <= sensor < 5 or sensor in seen:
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
                        synth.play_voices(decode_voices(state))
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
