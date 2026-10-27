// UNO Q: forward Linux BLE readings to the computer's Serial Monitor stream.
// Requires Arduino_RouterBridge and Arduino Zephyr Boards >= 0.55.0.
#include <Arduino_RouterBridge.h>

int latestADC = -1;
unsigned long lastReceived = 0;
unsigned long lastSent = 0;

bool receiveFlex(int adc) {
  latestADC = (adc > 4 && adc < 4091) ? adc : -1;
  lastReceived = millis();
  return true;
}

void setup() {
  Bridge.begin();
  Serial.begin(115200);
  Bridge.provide_safe("flex_receive", receiveFlex);
}

void loop() {
  unsigned long now = millis();
  if (now - lastSent < 20) return;
  lastSent = now;
  // Silence on BLE disconnect, stalled Python, or invalid sensor readings.
  int adc = (now - lastReceived < 1000) ? latestADC : -1;
  Serial.print(now);
  Serial.print(',');
  Serial.print(adc);
  Serial.print(',');
  Serial.println(adc >= 0 ? "OK" : "INVALID");
}
