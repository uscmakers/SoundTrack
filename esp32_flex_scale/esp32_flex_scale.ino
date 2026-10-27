// Flex sensor -> ESP32 USB serial -> play_flex.py -> computer speakers.
// Select your actual ESP32 board in Arduino IDE before uploading.
// This GPIO34 pin matches the original ESP32 sketch in this project.
// Wiring: 3.3V -> 50k resistor -> GPIO34 -> flex sensor -> GND.
// On C3/S3/etc., change FLEX_PIN to your wired ADC-capable pin.
const int FLEX_PIN = 34;

void setup() {
  Serial.begin(115200);
  pinMode(FLEX_PIN, INPUT);
  analogReadResolution(12);
}

void loop() {
  int raw = analogRead(FLEX_PIN);
  Serial.print(millis());
  Serial.print(',');
  Serial.print(raw);
  Serial.print(',');
  Serial.println(raw <= 4 || raw >= 4091 ? "INVALID" : "OK");
  delay(20);  // 50 readings/second for responsive note changes.
}
