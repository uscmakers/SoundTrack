import contextlib
import importlib.util
import io
from pathlib import Path
import struct
import sys
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import play_chord_stream as player
spec = importlib.util.spec_from_file_location('receiver', ROOT / 'CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/receiver.py')
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


def packet(accel=(0, 0, 8192), valid=1, flex=(1000,)*5, rotation=0):
    return struct.pack('<5HBB3hH', *flex, 4, valid, *accel, rotation)


class InstrumentTests(unittest.TestCase):
    def test_compatibility_and_s5(self):
        config = {'pins': r.PINS + [33], 'flat': [1000]*5, 'bent': [2000]*4+[1000]}
        mapper = r.Mapper(config)
        for raw in (struct.pack('<5H', *([1000]*4+[65535])), packet(flex=(1000,)*4+(65535,))):
            self.assertEqual(mapper.update(r.decode(raw)), [])
        for _ in range(30):
            notes = mapper.update(r.decode(packet(flex=(2000,)*5)))
        self.assertEqual(notes, sorted({n for chord in r.CHORDS for n in chord}))
        for _ in range(50):
            notes = mapper.update(r.decode(packet()))
        self.assertEqual(notes, [])

    def test_movement_not_orientation_and_fallback(self):
        motion = r.MotionMapper()
        now = 0
        def feed(data, count=150):
            nonlocal now
            for _ in range(count):
                now += .02
                state = motion.update(data, now=now)
            return state
        with contextlib.redirect_stderr(io.StringIO()):
            for pose in ((0,0,8192), (8192,0,0), (0,-8192,0), (0,0,-8192)):
                self.assertAlmostEqual(feed(packet(pose))['volume'], .55, places=3)
            self.assertGreater(feed(packet(rotation=1260))['volume'], .99)
            self.assertAlmostEqual(feed(packet())['volume'], .55, places=3)
            self.assertGreater(feed(packet((0,0,14000)))['volume'], .99)
            self.assertAlmostEqual(feed(packet(valid=0))['volume'], .55, places=3)
            self.assertNotIn('pan', feed(packet()))

    def test_bend_depth_does_not_change_any_chord(self):
        config = {'pins': r.PINS, 'flat': [1000]*4, 'bent': [2000]*4}
        for sensor in range(4):
            mapper = r.Mapper(config)
            for bend in (1250, 1500, 1750, 2000, 1400):
                values = [1000]*4
                values[sensor] = bend
                for _ in range(30):
                    notes = mapper.update(values)
                self.assertEqual(notes, sorted(r.CHORDS[sensor]))

    def test_validation(self):
        for raw in (b'', packet()[:17], packet()[:10] + bytes([9, 1]) + packet()[12:]):
            with self.assertRaises(ValueError):
                r.decode(raw)
        for state in ({'volume': float('nan')}, {'volume': 2}, {'volume': True}):
            with self.assertRaises(ValueError):
                player.decode_motion(state)

    def test_held_chord_controls_no_retrigger_or_echo(self):
        args = SimpleNamespace(notes_only=False, chords=True, program=0, scale=None, dry_run=True)
        synth = player.ChordSynth(args)
        commands = []
        synth.send = commands.append
        voice = [{'sensor': 0, 'name': 'Cmaj7', 'notes': list(r.CHORDS[0])}]
        with contextlib.redirect_stdout(io.StringIO()):
            synth.play_voices(voice)
            self.assertEqual(len([c for c in commands if c.startswith('noteon')]), 4)
            commands.clear()
            synth.set_motion(.3)
            synth.play_voices(voice)
            synth.tick()
            self.assertFalse(any(c.startswith('noteon') for c in commands))
            self.assertFalse(any(' 10 ' in c for c in commands))
            self.assertIn('cc 0 11 38', commands)
            synth.silence()
            self.assertEqual(synth.voices, {})
        self.assertEqual(synth.echo_events, [])


if __name__ == '__main__':
    unittest.main()
