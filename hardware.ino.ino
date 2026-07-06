#include <WiFi.h>
#include <Firebase_ESP_Client.h>
#include <Wire.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <TinyGPS++.h>
#include <LiquidCrystal_I2C.h>

// --- WiFi & Firebase ---
// --- WiFi & Firebase ---
#define WIFI_SSID "Wifi"
#define WIFI_PASSWORD "password"
#define API_KEY "AIzaSyB-IAYqWbTFVHSrDb8AHCCEstz9GNsmOk4"
#define DATABASE_URL "blade-a9191-default-rtdb.firebaseio.com"

// --- Hardware Pins ---
#define MQ6_PIN 34
#define MQ7_PIN 35
#define MQ135_PIN 32
#define BUZZER_PIN 25
#define LED_RED 26
#define LED_GREEN 27
#define EMERGENCY_BUTTON_PIN 5

#define WORKER_ID "Worker_01"

// --- Objects ---
FirebaseData fbdo;
FirebaseAuth auth;
FirebaseConfig config;
Adafruit_MPU6050 mpu;
TinyGPSPlus gps;
LiquidCrystal_I2C lcd(0x27, 16, 2); // Change 0x27 to 0x3F if it doesn't work

// --- Variables ---
float ax, ay, az;
bool fallDetected = false;
unsigned long lastUpdate = 0;
const unsigned long UPDATE_INTERVAL = 5000; // 5 seconds
unsigned long lastGasSensorReadTime = 0;
const unsigned long GAS_SENSOR_READ_INTERVAL = 1000; // Read gas sensors every 1 second
bool emergencyActive = false;


// --- Thresholds (will be updated from Firebase) ---
int mq6Threshold = 3000;
int mq7Threshold = 2000;
int mq135Threshold = 2500;

void fetchThresholdsFromFirebase() {
  if (Firebase.ready()) {
    String basePath = "/settings/thresholds/";
    
    // Fetch mq6Threshold
    if (Firebase.RTDB.getInt(&fbdo, basePath + "mq6")) {
      if (fbdo.dataType() == "int") {
        mq6Threshold = fbdo.intData();
        Serial.print("Updated mq6Threshold from Firebase: ");
        Serial.println(mq6Threshold);
      }
    } else {
      Serial.print("Failed to get mq6Threshold: ");
      Serial.println(fbdo.errorReason());
    }
    Serial.print("Current mq6Threshold value: ");
    Serial.println(mq6Threshold);

    // Fetch mq7Threshold
    if (Firebase.RTDB.getInt(&fbdo, basePath + "mq7")) {
      if (fbdo.dataType() == "int") {
        mq7Threshold = fbdo.intData();
        Serial.print("Updated mq7Threshold from Firebase: ");
        Serial.println(mq7Threshold);
      }
    } else {
      Serial.print("Failed to get mq7Threshold: ");
      Serial.println(fbdo.errorReason());
    }
    Serial.print("Current mq7Threshold value: ");
    Serial.println(mq7Threshold);

    // Fetch mq135Threshold
    if (Firebase.RTDB.getInt(&fbdo, basePath + "mq135")) {
      if (fbdo.dataType() == "int") {
        mq135Threshold = fbdo.intData();
        Serial.print("Updated mq135Threshold from Firebase: ");
        Serial.println(mq135Threshold);
      }
    } else {
      Serial.print("Failed to get mq135Threshold: ");
      Serial.println(fbdo.errorReason());
    }
    Serial.print("Current mq135Threshold value: ");
    Serial.println(mq135Threshold);
  }
}

int readStabilizedMQ(int pin) {
  const int NUM_READINGS = 10;
  unsigned long sum = 0;
  for (int i = 0; i < NUM_READINGS; i++) {
    sum += analogRead(pin);
  }
  return sum / NUM_READINGS;
}

void setup() {
  delay(5000);
  Serial.begin(115200);
  Serial2.begin(9600, SERIAL_8N1, 16, 17); // GPS on pins 16(RX) and 17(TX)

  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(LED_RED, OUTPUT);
  pinMode(LED_GREEN, OUTPUT);
  pinMode(EMERGENCY_BUTTON_PIN, INPUT_PULLUP);
  // Initialize LCD
  lcd.init();
  lcd.backlight();
  lcd.setCursor(0, 0);
  lcd.print("System Starting");

  // Initialize MPU6050
  if (!mpu.begin()) {
    Serial.println("MPU6050 not found!");
    lcd.setCursor(0, 1);
    lcd.print("MPU Fail");
  }

  // WiFi Setup 
  Serial.print("Connecting to WiFi");
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  // 1. Capture the start time
  unsigned long startAttemptTime = millis();

  // 2. Loop while NOT connected AND time is under 10 seconds
  while (WiFi.status() != WL_CONNECTED && millis() - startAttemptTime < 20000) {
    delay(500);
    Serial.print(".");
  }

  // 3. Check the result so you know if you're actually online
  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\nSuccess! IP Address: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("\nWiFi failed to connect within 10s. Moving on...");
  }
  // Firebase Setup
  config.api_key = API_KEY;
  config.database_url = DATABASE_URL;
  config.signer.test_mode = true;
  Firebase.begin(&config, &auth);
  Firebase.reconnectWiFi(true);

  // Fetch initial thresholds
  fetchThresholdsFromFirebase();

  lcd.clear();
}

// Global variables to store last read sensor values
int currentMq6 = 0;
int currentMq7 = 0;
int currentMq135 = 0;

void loop() {

  if (digitalRead(EMERGENCY_BUTTON_PIN) == LOW) {
    emergencyActive = true;
  }else {
    emergencyActive = false;
  }

  // 1. Read GPS
  while (Serial2.available() > 0) {
    gps.encode(Serial2.read());
  }

  // 2. Read MPU6050 for Fall Detection
  sensors_event_t a, g, temp;
  mpu.getEvent(&a, &g, &temp);
  
  // Simple Fall Detection Logic (High acceleration change)
  float totalAccel = sqrt(sq(a.acceleration.x) + sq(a.acceleration.y) + sq(a.acceleration.z));
  if (totalAccel > 20.0 || totalAccel < 2.0) { // High impact or free fall
    fallDetected = true;
  }

  // 3. Read Gas Sensors using millis for timing
  if (millis() - lastGasSensorReadTime >= GAS_SENSOR_READ_INTERVAL) {
    lastGasSensorReadTime = millis();
    currentMq6 = readStabilizedMQ(MQ6_PIN);
    currentMq7 = readStabilizedMQ(MQ7_PIN);
    currentMq135 = readStabilizedMQ(MQ135_PIN);
      
    Serial.print("MQ6: "); Serial.print(currentMq6); Serial.print(" (Thresh: "); Serial.print(mq6Threshold); Serial.println(")");
    Serial.print("MQ7: "); Serial.print(currentMq7); Serial.print(" (Thresh: "); Serial.print(mq7Threshold); Serial.println(")");
    Serial.print("MQ135: "); Serial.print(currentMq135); Serial.print(" (Thresh: "); Serial.print(mq135Threshold); Serial.println(")");
  }
  
  if(fallDetected && emergencyActive){
    fallDetected = false;
  }
  // 4. Hazard Logic & Alerts
  bool hazard = (fallDetected || currentMq6 > mq6Threshold || currentMq7 > mq7Threshold || currentMq135 > mq135Threshold || emergencyActive);
  Serial.print("Hazard detected: "); Serial.println(hazard ? "TRUE" : "FALSE");
  handleAlerts(hazard);
  updateLCD(currentMq6, currentMq135, hazard);

  // 5. Cloud Upload
  if (millis() - lastUpdate > UPDATE_INTERVAL && Firebase.ready()) {
    lastUpdate = millis();
    uploadData(currentMq6, currentMq7, currentMq135, totalAccel);
    fetchThresholdsFromFirebase(); // Update thresholds periodically
  }
}

void handleAlerts(bool isHazard) {
  if (isHazard) {
    digitalWrite(LED_RED, HIGH);
    digitalWrite(LED_GREEN, LOW);
    tone(BUZZER_PIN, 1500);
  } else {
    digitalWrite(LED_RED, LOW);
    digitalWrite(LED_GREEN, HIGH);
    noTone(BUZZER_PIN);
  }
}

void updateLCD(int mq6, int mq135, bool hazard) {
  lcd.setCursor(0, 0);
  if (hazard) {
    lcd.print("! HAZARD ALERT !");
  } else {
    lcd.print("G6:"); lcd.print(mq6);
    lcd.print(" G135:"); lcd.print(mq135);
  }
  
  lcd.setCursor(0, 1);
  if (emergencyActive) {
      lcd.print("EMERGENCY BTN!  "); // NEW: Display emergency status
    } else if (fallDetected) {
      lcd.print("FALL DETECTED   ");
    } else if (hazard) {
      lcd.print("GAS HAZARD!     ");
    } else {
      lcd.print("Status: Safe    ");
    }
}

void uploadData(int m6, int m7, int m135, float acc) {
  FirebaseJson json;
  json.set("workerID", WORKER_ID);
  json.set("mq6", m6);
  json.set("mq7", m7);
  json.set("mq135", m135);
  json.set("fall", fallDetected);
  json.set("emergency", emergencyActive);

  if (gps.location.isValid()) {
    json.set("lat", gps.location.lat());
    json.set("lng", gps.location.lng());
  }
  
  json.set("timestamp/.sv", "timestamp");

  String path = "/workers/" + String(WORKER_ID);
  Firebase.RTDB.setJSON(&fbdo, path + "/live", &json);
  Serial.println("Data Synced to Firebase");
}