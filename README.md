# Flex sensor music

## Current simplified setup: ESP32 USB -> computer scale

Upload `esp32_flex_scale/esp32_flex_scale.ino` to the ESP32, then run
`play_flex.py --port YOUR_PORT --soundfont YOUR_SOUNDFONT --scale chromatic`
on your computer. Bend to ascend from C4 through C6; flatten to silence.
Use `--scale major` for a C major scale. No UNO Q or BLE is needed.
See [the step-by-step scale instructions](esp32_flex_scale/README.md).

## Earlier BLE setup: ESP32 -> UNO Q -> computer

The ESP32 reads the flex sensor. The UNO Q receives BLE notifications on its
Linux side and forwards ADC readings through its Arduino Serial/Monitor stream.
`play_flex.py` runs on your computer and controls FluidSynth. Sound comes from
your computer speakers. No audio hardware or FluidSynth installation is needed
on the UNO Q.

## 1. Upload the ESP32 sender

Open `esp32_flex_ble/esp32_flex_ble.ino` in Arduino IDE, select your ESP32 model,
and upload. Install the **esp32 by Espressif Systems** board package if needed;
the BLE library comes with that package.

This uses GPIO34 from your original sketch, for an original ESP32 board.
If your board is an ESP32-C3/S3 or another variant, set `FLEX_PIN` to the actual
ADC-capable pin connected to your sensor; GPIO34 is not portable across models.
Keep the existing 3.3V voltage divider:

```
3.3V -- 50k ohm resistor --+-- flex sensor -- GND
                          |
                       GPIO34
```

The sender advertises as **FlexSensor** and sends a complete ASCII ADC value
(e.g. `2100`) every 20 ms while connected. Its configuration matches the receiver:

- Service: `732a1000-41c2-4d85-9ad5-28c06f28e391`
- Notify characteristic: `732a1001-41c2-4d85-9ad5-28c06f28e391`

It restarts advertising after a disconnect. Close other BLE clients connected
to the sensor before starting the UNO Q receiver.

## 2. Upload the UNO Q forwarding sketch

Open `uno_q_ble_relay/uno_q_ble_relay.ino` and upload to **Arduino UNO Q**.
Use Arduino Zephyr Boards **0.55.0 or newer**, current Arduino_RouterBridge,
and its library dependencies. Follow Arduino's
[core migration guide](https://support.arduino.cc/hc/en-us/articles/27251870677916-Migrating-to-Zephyr-core-0-55-0-on-UNO-Q)
if the board needs a firmware/core update.

This sketch receives `flex_receive` RPC calls from Linux and prints
`time_ms,adc,OK` to Serial. It prints INVALID if readings stop for one second.
The sensor stays attached to the ESP32. **Do not use the older
`flex_sound_uno_q/` direct-sensor sketch for this setup.**

## 3. Run the BLE receiver on UNO Q Linux

Copy the `uno_q_ble_relay` directory onto the UNO Q. Open a terminal on the
UNO Q's Linux side (for example through SSH), then run inside that directory:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python receiver.py
```

Bluetooth must be enabled and the board's Arduino Router service running.
Run under the board's user account with access to BlueZ and the router socket.
This is a standalone Linux program; it does not need an App Lab container.
Keep it running while playing. The defaults match the supplied ESP32 sketch.
Errors are printed; connection failures trigger a retry every three seconds.

If the ESP32 is not found, scan, or inspect a specific device:

```sh
python receiver.py --scan
python receiver.py --name FlexSensor --inspect
```

If several devices use that name, select yours with `--address` using the scan
result. For an existing custom sender, override `--characteristic` and
`--encoding`: `text` is a decimal ADC value, `csv` is `time,adc,status`, `legacy`
is the old ESP32 readable output, and `uint16-le` is a two-byte unsigned
little-endian ADC value. Each BLE notification must contain one complete
reading; arbitrary fragmented text streams are not supported.

## 4. Run FluidSynth playback on your computer

From this project's folder on the computer:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python play_flex.py --list-ports
```

On Windows, activate with `.venv\Scripts\activate` and use a port like `COM8`.
FluidSynth was found at `/opt/homebrew/bin/fluidsynth` on this Mac. It needs a
**General MIDI .sf2 SoundFont**, which was not found in this project. Supply your
SoundFont path and the actual UNO Q serial port:

```sh
python play_flex.py --port /dev/cu.YOUR_PORT --soundfont /absolute/path/to/your-gm.sf2 --audio-driver coreaudio
```

Close Arduino Serial Monitor before opening the port in Python. Omit
`--audio-driver coreaudio` on other operating systems.

**Serial transport check:** UNO Q routes Serial through its Linux Monitor
system. Seeing output in Arduino IDE does not by itself guarantee a normal
pyserial-readable USB port. This program assumes the computer serial connection
you described exposes the sketch's stream. Verify it with:

```sh
python play_flex.py --port /dev/cu.YOUR_PORT --dry-run
```

If there is no such port, or calibration receives no readings, the board's
Monitor-to-computer transport still needs configuring; changing the BLE UUID
will not fix that. This USB transport has not been tested on your board.

## 5. Calibrate and play

The computer prompts you to hold the sensor **flat**, press Enter, and hold for
two seconds. Then hold it **comfortably bent**, press Enter, and hold for two
seconds. These live measurements support either ADC direction. The program
prints `--flat` and `--bent` values you can reuse in future runs.

Flattening silences sound. Increasing bend selects piano, music box, nylon
guitar, flute, then synth lead. Smoothing and hysteresis reduce boundary chatter.
Holding a zone holds a MIDI note; instruments such as piano naturally decay.
Move zones, or flatten and bend again, to retrigger. Add `--notes-only` for
piano pitches throughout. Change `SOUNDS` in `play_flex.py` for other presets.
Ctrl+C stops playback. Missing or invalid data silences sound.

## Recorded CSV and validation

Try the sound mapping without hardware:

```sh
python play_flex.py --replay recordings/flex_data_20261019_213511.csv --flat 600 --bent 3000 --dry-run --speed 10
```

Replace `--dry-run` with `--soundfont /absolute/path/to/your-gm.sf2` to hear it.
600/3000 are demonstration values, not calibration. The CSV has 91 rows:
74 OK (ADC 531–3158) and 17 SATURATED_HIGH. It does not label flat/bent poses.
Raw ADC is used instead of the old angle estimates.

Python decoding/mapping checks and recorded CSV replay have passed. Neither
Arduino sketch has been compiled/flashed here (no Arduino toolchain installed),
and BLE, USB forwarding and audio have not yet been tested on your hardware.
The original ESP32 sketch and recordings are preserved.

Implementation references:
[Espressif BLE notifications](https://github.com/espressif/arduino-esp32/tree/master/libraries/BLE/examples/Notify),
[Arduino Python Router Bridge](https://github.com/arduino/arduino-router-bridge-py),
[Arduino sketch Router Bridge](https://github.com/arduino-libraries/Arduino_RouterBridge),
and [Bleak](https://bleak.readthedocs.io/en/latest/).
