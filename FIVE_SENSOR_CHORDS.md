# Current five-sensor chord setup

The active code is clearly marked in [CURRENT_ESP32_FIVE_SENSOR_BLE](CURRENT_ESP32_FIVE_SENSOR_BLE/)
and [CURRENT_UNO_Q_FIVE_SENSOR_CHORDS](CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/). The ESP32 sends five readings by Bluetooth;
UNO Q calibrates and filters them and sends independent chord selections to the
Mac over the USB ADB connection. The Mac renders audio with the established
Dreamy Pad preset 90.

| Flex sensor | ESP32 GPIO | Chord |
| --- | --- | --- |
| 1 | 39 | C major 7 |
| 2 | 34 | A minor 7 |
| 3 | 35 | F major 7 |
| 4 | 32 | G 6 |
| 5 | 33 | D minor 7 |

Bending holds that sensor's fixed chord; releasing it silences that voice.
Several sensors play simultaneously. Bend amount does not change pitch.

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

Follow the prompts: first keep all sensors flat; then bend and hold each named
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
