# Bend the flex sensor to play a scale

Use only the ESP32, its flex sensor, and your computer for this version.
Upload `esp32_flex_scale.ino` to the ESP32 using Arduino IDE. The sketch reads
GPIO34, matching the original project wiring, and sends readings over USB.
It does not generate audio on the ESP32 itself: the computer runs FluidSynth
and plays through its speakers. No UNO Q, Bluetooth, or SSH is involved.

Keep the existing divider: 3.3V -> 50k resistor -> GPIO34 -> flex sensor -> GND.
For a different ESP32 variant, choose its actual wired ADC-capable pin instead.

## Run on the computer

Close Arduino Serial Monitor after uploading. Open Terminal and run:

```sh
cd /Users/kaylee/Desktop/SoundTrack
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python play_flex.py --list-ports
```

Use the ESP32 port printed above, and an existing General MIDI SoundFont:

```sh
python play_flex.py --port /dev/cu.YOUR_ESP32_PORT --soundfont /absolute/path/to/your-gm.sf2 --scale chromatic
```

FluidSynth is installed on this Mac, but no SoundFont was found in the project.
Replace both placeholder paths with your actual port and `.sf2` file.

Follow the prompts to measure flat and comfortably bent positions. Hold each
still for two seconds after pressing Enter. Calibration supports either ADC
direction. The terminal prints calibration values you can reuse with
`--flat NUMBER --bent NUMBER` next time.

- Flat / the first approximately 4% of the range: silent.
- Bend progressively: C4, C#4, D4, D#4 ... up to C6 (25 notes).
- Unbend: descend through the same notes.
- `--scale major`: C, D, E, F, G, A, B across two octaves (15 notes).
- Ctrl+C: stop and release the note.

This is a stepped musical scale, not a continuous pitch glide. Smoothing and
hysteresis reduce chatter; moving rapidly may skip notes. Holding a bend holds
one MIDI note, so a piano sound will naturally decay. Flatten and bend again
to repeat it. Invalid/rail readings or a serial timeout silence the note.

## Try recorded data

The recording has 74 valid readings (ADC 531–3158), and 17 saturated readings.
The poses aren't labeled; it cannot establish flat/bent calibration. These
endpoints are only for an illustrative replay:

```sh
python play_flex.py --replay recordings/flex_data_20261019_213511.csv --flat 531 --bent 3158 --scale chromatic --dry-run
```

Replace `--dry-run` with `--soundfont /absolute/path/to/your-gm.sf2` to hear it.
The recording has about four readings per second; the new sketch sends 50,
so live playing should be more responsive. The sound mapping uses raw ADC,
not the old CSV angle estimates.

Python mapping tests and CSV replay have been checked. Arduino compilation,
actual sensor calibration, and audible playback still need hardware/SoundFont
verification.
