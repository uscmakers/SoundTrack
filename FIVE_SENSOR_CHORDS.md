# Four steady flex chords with MPU6050 movement volume

The active code is clearly marked in [CURRENT_ESP32_FIVE_SENSOR_BLE](CURRENT_ESP32_FIVE_SENSOR_BLE/)
and [CURRENT_UNO_Q_FIVE_SENSOR_CHORDS](CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/). The ESP32 sends five readings by Bluetooth;
UNO Q uses S1–S4, ignores S5, and sends fixed chords plus IMU controls to the
Mac over the USB ADB connection. The Mac renders a plain sustained sine tone using `sounds/steady_sine.sf2`,
preset 0. Chorus, reverb and echo repeats are disabled.

| Flex sensor | ESP32 GPIO | Chord |
| --- | --- | --- |
| 1 | 39 | C major 7 |
| 2 | 34 | A minor 7 |
| 3 | 35 | F major 7 |
| 4 | 32 | G 6 |
| 5 | 33 | Disabled / ignored |

Bending holds that sensor's fixed chord; releasing it silences that voice.
Several sensors play simultaneously. Bend amount changes only on/off, never
pitch or velocity. All four chords use four notes at velocity 65, with no echo
repeats. Each voice has the same fixed channel level; activating another sensor
never changes the level or notes of an already-held chord. Multiple chords will
naturally sum to a louder mix.

## MPU6050 controls

Connect the MPU6050 to the ESP32: VCC to 3V3, GND to GND, SDA to GPIO21,
SCL to GPIO22. Both addresses 0x68 and 0x69 are supported.

Bend and hold a flex sensor for one continuous chord. Move the IMU to increase
volume; stop moving and volume returns smoothly to the 55% expression baseline.
Holding any static tilt has no effect. There is no stereo position control.
The movement signal combines acceleration magnitude away from 1 g with gyro
rotation speed, using noise deadbands of 0.06 g and 6 degrees/second. It responds
to acceleration and turning, not absolute position or constant linear velocity.
Motion affects only volume, never chord notes or timbre. Keep the IMU still while
testing flex-only behavior, since movement of a shared mounting also counts.

The volume attack time constant is 60 ms and return time constant is 250 ms.
Missing IMU readings return to baseline, with an explicit terminal warning.
The ESP32 retries missing hardware every two seconds.

The current BLE packet is 20 bytes: five little-endian ADC uint16s, version byte 4,
a validity byte, three signed little-endian acceleration int16s, and rotation
magnitude as uint16 in tenths of degrees/second. Older 18-byte firmware supports
acceleration-only movement with an upgrade warning. Original 10-byte firmware
plays at fixed volume with a missing-IMU-data warning. S5 is always ignored.
Existing calibration remains valid; new calibration asks for S1–S4 only.

To update an existing installation, upload the updated ESP32 sketch, stop Mac
playback, then run on the Mac:

```sh
cd /Users/kaylee/Desktop/SoundTrack
adb push CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/receiver.py /home/arduino/uno_q_chords/receiver.py
adb shell -T 'cd /home/arduino/uno_q_chords && exec /home/arduino/flex-venv/bin/python -u receiver.py --monitor-imu' | python3 play_chord_stream.py
```

Expect `IMU connected: movement controls volume.` and once-per-second
`IMU movement=... volume=...` readings. Movement should be near 0 while still
and rise during motion. `IMU unavailable` means the ESP32 cannot read the sensor;
`No IMU data` means the old ESP32 sketch is still running. Remove `--monitor-imu`
when finished troubleshooting. The messages go to stderr, not into the audio stream.

This uses your existing `flex-venv`. The fresh-install instructions below use a
project-local `.venv` instead; use the environment where you installed `bleak`.

## ESP32

In Arduino IDE, open `CURRENT_ESP32_FIVE_SENSOR_BLE/CURRENT_ESP32_FIVE_SENSOR_BLE.ino`,
select the original ESP32 board and port, then upload. Keep the board powered.
It advertises as `FlexFive`. Each sensor should have its own 3.3V divider using
the existing wiring: `3.3V -> 50k resistor -> GPIO junction -> flex sensor -> GND`.
Use shared ground and never connect an ADC input to 5V.

## Copy and prepare the UNO Q using USB

Connect the UNO Q to the Mac by USB. On the Mac terminal:

```sh
cd /Users/kaylee/Desktop/SoundTrack
adb devices
adb shell mkdir -p /home/arduino/uno_q_chords
adb push CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/receiver.py /home/arduino/uno_q_chords/receiver.py
adb push CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/requirements.txt /home/arduino/uno_q_chords/requirements.txt
adb shell
```

At the `arduino@prital` prompt, run:

```sh
cd /home/arduino/uno_q_chords
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
bluetoothctl power on
.venv/bin/python receiver.py --calibrate
```

Follow the prompts: first keep S1–S4 flat; then bend and hold each named
sensor separately. Calibration is saved as `calibration.json` on the UNO Q.
You only need to calibrate again if sensor wiring or positions change. If Python
virtual environment support is missing, run `sudo apt update` and
`sudo apt install python3-venv` on the board, then retry setup.

## Play from the Mac

After calibration completes, run `exit` to return to the Mac terminal. Then:

```sh
cd /Users/kaylee/Desktop/SoundTrack
adb shell -T 'cd /home/arduino/uno_q_chords && exec .venv/bin/python -u receiver.py' | python3 play_chord_stream.py
```

Sound plays through the Mac. If the receiver is already running and cannot find
the ESP32, stop it with Ctrl+C and clear its Bluetooth connection before
restarting:

```sh
adb shell bluetoothctl disconnect 44:1D:64:F8:44:76
```

Press Ctrl+C in the Mac playback terminal to stop. The UNO Q must remain
connected to the Mac over USB, and the ESP32 must be powered.

## Updating the receiver without losing calibration

After changes to `CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/receiver.py`, stop playback with Ctrl+C and copy
just the file from the Mac:

```sh
cd /Users/kaylee/Desktop/SoundTrack
adb push CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/receiver.py /home/arduino/uno_q_chords/receiver.py
```

Then run the playback command again. This keeps the UNO Q's saved calibration.
