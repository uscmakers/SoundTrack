# Flex sensor chord instrument

## Current four-chord + IMU setup

| Board | Current code | What it does |
| --- | --- | --- |
| ESP32 | [CURRENT_ESP32_FIVE_SENSOR_BLE/CURRENT_ESP32_FIVE_SENSOR_BLE.ino](CURRENT_ESP32_FIVE_SENSOR_BLE/CURRENT_ESP32_FIVE_SENSOR_BLE.ino) | Sends flex readings and MPU6050 tilt data over Bluetooth. |
| Arduino UNO Q | [CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/receiver.py](CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/receiver.py) | Filters S1–S4 into fixed chords (S5 ignored), and maps tilt to volume and pan. |
| Mac | [play_chord_stream.py](play_chord_stream.py) | Plays equal-base-level Dreamy Pad chords with shared volume/pan and no echo repeats. |

Follow [FIVE_SENSOR_CHORDS.md](FIVE_SENSOR_CHORDS.md) for upload, calibration,
and ADB playback commands. The ESP32 code advertises as `FlexFive`; keep the
UNO Q Bluetooth receiver and Mac player running to play. Each bent sensor holds
its own chord, and several chords can sound at once.

## Single-sensor hardware test

[ESP32_SINGLE_SENSOR_TEST/ESP32_SINGLE_SENSOR_TEST.ino](ESP32_SINGLE_SENSOR_TEST/ESP32_SINGLE_SENSOR_TEST.ino)
is the separate one-sensor diagnostic sketch for GPIO34. It prints ADC,
voltage, and estimated resistance/angle over USB serial at 115200 baud. Use it
when testing one sensor; it does not send Bluetooth or play sound. Wiring and
steps are in [ESP32_SINGLE_SENSOR_TEST/README.md](ESP32_SINGLE_SENSOR_TEST/README.md).

## Shared audio engine and saved data

`play_chord_stream.py` uses the FluidSynth helpers in `play_flex.py` and the
SoundFont at `sounds/141-compleet_bank__synth.sf2`. `recordings/` contains saved
sensor readings; `save-data.ps1` records a serial stream on Windows. These files
are retained for reuse and data history.
