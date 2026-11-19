# ESP32 single flex sensor test

This diagnostic sketch reads one flex sensor on GPIO34 and prints its ADC
reading, voltage, estimated resistance, and approximate bend angle to USB
serial. It is a standalone hardware test; it does not use Bluetooth or play
sound.

Wire one divider: `3.3V -> 50k resistor -> GPIO34 junction -> flex sensor -> GND`.
Use common ground and do not connect GPIO34 to 5V.

Open `ESP32_SINGLE_SENSOR_TEST.ino` in Arduino IDE, select the ESP32 board and
port, upload, then open Serial Monitor at 115200 baud. Bend and release the
sensor to check that the reported ADC value changes. Resistance and angle are
rough estimates based on the calibration constants in the sketch.

For the active five-sensor Bluetooth instrument, use the ESP32 sketch linked in
the project README instead.
