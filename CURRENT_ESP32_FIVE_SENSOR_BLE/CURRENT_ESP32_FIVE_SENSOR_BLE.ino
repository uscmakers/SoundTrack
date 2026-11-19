// Original ESP32: GPIO39, 34, 35, 32, 33 in sensor order.
// EACH sensor: 3.3V -> 50k resistor -> GPIO junction -> flex sensor -> GND.
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLE2902.h>
#include <atomic>

constexpr int FLEX_PINS[] = {39, 34, 35, 32, 33};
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
  for (int pin : FLEX_PINS) {
    pinMode(pin, INPUT);
    analogSetPinAttenuation(pin, ADC_11db);
  }
  analogReadResolution(12);
  BLEDevice::init("FlexFive");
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
  // Five raw uint16 little-endian ADC values: 10 bytes, fits default BLE MTU.
  // Filtering and musical decisions happen on UNO Q, not here.
  uint8_t payload[10];
  for (int i = 0; i < 5; ++i) {
    analogRead(FLEX_PINS[i]);
    delayMicroseconds(100);
    int raw = analogRead(FLEX_PINS[i]);
    payload[2 * i] = raw & 0xff;
    payload[2 * i + 1] = raw >> 8;
  }
  adcCharacteristic->setValue(payload, sizeof(payload));
  if (connected.load()) adcCharacteristic->notify();
  delay(20);
}
