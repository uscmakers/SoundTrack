// Arduino UNO Q: Arduino Zephyr Boards >= 0.55.0, with current
// Arduino_RouterBridge and its dependencies installed in Library Manager.
// Wiring: 3.3V -- 50k ohm resistor -- A0 -- flex sensor -- GND.
// The computer runs play_flex.py and FluidSynth to produce audio.
const int FLEX_PIN = A0;
const unsigned long SAMPLE_MS = 20;
unsigned long lastSample = 0;

void setup() {
  pinMode(FLEX_PIN, INPUT);
  analogReadResolution(12);
  Serial.begin(115200);
  Serial1.begin(115200);  // Optional 3.3V USB-UART adapter on D1 (TX).
  // Do not wait forever for a serial monitor to connect.
}

void loop() {
  unsigned long now = millis();
  if (now - lastSample < SAMPLE_MS) return;
  lastSample = now;
  int raw = analogRead(FLEX_PIN);
  // time_ms,adc,status; no header required by the companion program.
  Serial.print(now);
  Serial.print(',');
  Serial.print(raw);
  Serial.print(',');
  Serial.println(raw <= 4 || raw >= 4091 ? "INVALID" : "OK");
  Serial1.print(now);
  Serial1.print(',');
  Serial1.print(raw);
  Serial1.print(',');
  Serial1.println(raw <= 4 || raw >= 4091 ? "INVALID" : "OK");
}
