// Original ESP32: GPIO39, 34, 35, 32, 33 in sensor order.
// EACH sensor: 3.3V -> 50k resistor -> GPIO junction -> flex sensor -> GND.
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLE2902.h>
#include <atomic>
#include <Wire.h>

constexpr int FLEX_PINS[] = {39, 34, 35, 32, 33};
const char *SERVICE_UUID = "732a1000-41c2-4d85-9ad5-28c06f28e391";
const char *ADC_UUID = "732a1001-41c2-4d85-9ad5-28c06f28e391";
std::atomic<bool> connected(false);
std::atomic<bool> advertiseAgain(false);
BLECharacteristic *adcCharacteristic;

// MPU6050: VCC=3V3, GND=GND, SDA=21, SCL=22.
uint8_t mpuAddr = 0x68;
bool imuReady = false;
unsigned long lastImuProbe = 0;

bool writeReg(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(mpuAddr);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

bool mpuBegin() {
  for (uint8_t addr : {0x68, 0x69}) {
    mpuAddr = addr;
    Wire.beginTransmission(addr);
    Wire.write(0x75); // WHO_AM_I; AD0 does not change this register.
    if (Wire.endTransmission(false) != 0) continue;
    if (Wire.requestFrom(addr, (uint8_t)1) != 1) continue;
    if (Wire.read() != 0x68) continue;
    if (writeReg(0x6B, 0x00) && writeReg(0x1A, 0x03) &&
        writeReg(0x1C, 0x08) && writeReg(0x1B, 0x08)) {
      delay(100);
      Serial.printf("MPU6050 found at 0x%02X\n", mpuAddr);
      return true;
    }
  }
  return false;
}

bool readAccel(int16_t a[3]) {
  Wire.beginTransmission(mpuAddr);
  Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(mpuAddr, (uint8_t)6) != 6) return false;
  for (int i = 0; i < 3; ++i) {
    uint8_t hi = Wire.read();
    uint8_t lo = Wire.read();
    a[i] = (int16_t)((uint16_t(hi) << 8) | lo);
  }
  return true;
}

class ConnectionEvents : public BLEServerCallbacks {
  void onConnect(BLEServer *) override { connected.store(true); }
  void onDisconnect(BLEServer *) override {
    connected.store(false);
    advertiseAgain.store(true);
  }
};

void setup() {
  Serial.begin(115200);
  Wire.begin(21, 22);
  Wire.setClock(400000);
  Wire.setTimeOut(20);
  imuReady = mpuBegin();
  if (!imuReady) Serial.println("MPU6050 missing; fixed volume and center pan until connected.");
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
  // 18 bytes, within default BLE MTU: five ADC uint16s, version=3,
  // IMU-valid flag, then three signed little-endian accelerometer values.
  // S5 stays in the wire format for compatibility; the receiver ignores it.
  uint8_t payload[18] = {};
  for (int i = 0; i < 5; ++i) {
    analogRead(FLEX_PINS[i]);
    delayMicroseconds(100);
    int raw = analogRead(FLEX_PINS[i]);
    payload[2 * i] = raw & 0xff;
    payload[2 * i + 1] = raw >> 8;
  }
  if (!imuReady && millis() - lastImuProbe >= 2000) {
    lastImuProbe = millis();
    imuReady = mpuBegin();
  }
  int16_t accel[3] = {};
  if (imuReady && !readAccel(accel)) {
    imuReady = false;
    Serial.println("MPU6050 read failed; retrying.");
  }
  payload[10] = 3;
  payload[11] = imuReady ? 1 : 0;
  for (int i = 0; i < 3; ++i) {
    uint16_t value = (uint16_t)accel[i];
    payload[12 + 2 * i] = value & 0xff;
    payload[13 + 2 * i] = value >> 8;
  }
  adcCharacteristic->setValue(payload, sizeof(payload));
  if (connected.load()) adcCharacteristic->notify();
  delay(20);
}
