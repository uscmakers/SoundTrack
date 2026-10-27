// Original ESP32 with GPIO34 ADC input; select your actual board in Arduino IDE.
// 3.3V -> 50k resistor -> GPIO34 -> flex sensor -> GND.
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLE2902.h>
#include <atomic>

constexpr int FLEX_PIN = 34;
const char *SERVICE_UUID = "732a1000-41c2-4d85-9ad5-28c06f28e391";
const char *ADC_UUID = "732a1001-41c2-4d85-9ad5-28c06f28e391";
std::atomic<bool> connected(false);
std::atomic<bool> advertiseAgain(false);
BLECharacteristic *adcCharacteristic;

class ConnectionEvents : public BLEServerCallbacks {
  void onConnect(BLEServer *) override { connected.store(true); }
  void onDisconnect(BLEServer *) override {
    connected.store(false);
    advertiseAgain.store(true);
  }
};

void setup() {
  Serial.begin(115200);
  pinMode(FLEX_PIN, INPUT);
  analogReadResolution(12);
  BLEDevice::init("FlexSensor");
  BLEServer *server = BLEDevice::createServer();
  server->setCallbacks(new ConnectionEvents());
  BLEService *service = server->createService(SERVICE_UUID);
  adcCharacteristic = service->createCharacteristic(
      ADC_UUID, BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_NOTIFY);
  adcCharacteristic->addDescriptor(new BLE2902());
  service->start();
  BLEAdvertising *advertising = BLEDevice::getAdvertising();
  advertising->addServiceUUID(SERVICE_UUID);
  advertising->setScanResponse(true);
  BLEDevice::startAdvertising();
}

void loop() {
  if (advertiseAgain.exchange(false)) {
    delay(300);
    BLEDevice::startAdvertising();
  }
  int raw = analogRead(FLEX_PIN);
  // One complete ASCII ADC reading per notification (at most four bytes).
  char payload[8];
  snprintf(payload, sizeof(payload), "%d", raw);
  adcCharacteristic->setValue((uint8_t *)payload, strlen(payload));
  if (connected.load()) adcCharacteristic->notify();
  Serial.print(millis());
  Serial.print(',');
  Serial.print(raw);
  Serial.print(',');
  Serial.println(raw <= 4 || raw >= 4091 ? "INVALID" : "OK");
  delay(20);
}
