#include <Arduino_RouterBridge.h>
#include <Wire.h>
#include <hd44780.h>
#include <hd44780ioClass/hd44780_I2Cexp.h>

hd44780_I2Cexp lcd;

// --- Hardware Configuration ---
int rowPins[4] = {2, 3, 4, 5};
int colPins[4] = {A2, A3, A4, A5};
char keys[4][4] = {
  {'1','2','3','A'},
  {'4','5','6','B'},
  {'7','8','9','C'},
  {'*','0','#','D'}
};

const int RELAY_PIN = 8;     
const int UNLOCK_TIME = 5000; 

String secretBuffer = "";

void setup() {
  Bridge.begin();
  lcd.begin(16, 2);
  
  for(int i=0; i<4; i++) { 
    pinMode(colPins[i], INPUT_PULLUP); 
    pinMode(rowPins[i], OUTPUT); 
    digitalWrite(rowPins[i], HIGH); 
  }
  
  pinMode(RELAY_PIN, OUTPUT);
  digitalWrite(RELAY_PIN, HIGH); // Lock the Vault
  
  lcdPrint("Vault OS Boot", "Please Wait...");
  delay(2000);
  
  // Rule: If no Admin, force Admin enrollment immediately
  String adminExists = "";
  Bridge.call("check_admin_exists").result(adminExists);
  if (adminExists != "YES") {
    lcdPrint("No Admin Found", "Enrolling ID: 1");
    delay(2000);
    processEnrollment("1");
  }
  
  showMenu();
}

void loop() {
  char key = readKeypad();
  if (!key) return;
  
  // Track Hidden Reset Code
  secretBuffer += key;
  if (secretBuffer.length() > 3) secretBuffer = secretBuffer.substring(secretBuffer.length() - 3);
  
  if (secretBuffer == "*0#") {
    secretBuffer = "";
    lcdPrint("FACTORY RESET!", "Wiping Database");
    Bridge.call("full_reset");
    delay(2000);
    lcdPrint("Reset Complete", "Rebooting...");
    while(1); // Force hardware reset
  }

  // --- Menu Routing ---
  if (key == 'A') {
    secretBuffer = "";
    if (requireAdminAuth()) {
      String newID = getIdFromKeypad("Enroll Face", "New ID:");
      if (newID != "") processEnrollment(newID);
    }
    showMenu();
  } 
  else if (key == 'B') {
    secretBuffer = "";
    String targetID = getIdFromKeypad("Open Vault", "Your ID:");
    if (targetID != "") processVerification(targetID);
    showMenu();
  }
  else if (key == 'C') {
    secretBuffer = "";
    String count = "";
    Bridge.call("get_user_count").result(count);
    lcdPrint("Total Users:", count.c_str());
    delay(4000);
    showMenu();
  }
  else if (key == 'D') {
    secretBuffer = "";
    if (requireAdminAuth()) {
      String delID = getIdFromKeypad("Delete User", "Del ID:");
      if (delID != "") {
        Bridge.call("delete_user", delID.c_str());
        lcdPrint("User Deleted", delID.c_str());
        delay(2000);
      }
    }
    showMenu();
  }
}

// --- Core Functions ---

bool requireAdminAuth() {
  lcdPrint("Admin Required", "Verifying ID 1");
  delay(1000);
  
  Bridge.call("verify_face", "1");
  if (awaitPythonResult("GRANTED", "DENIED", 45000)) {
    lcdPrint("Admin Verified", "Access Granted");
    delay(1500);
    return true;
  }
  return false;
}

void processEnrollment(String id) {
  Bridge.call("enroll_face", id.c_str());
  awaitPythonResult("SUCCESS", "FAILED", 180000); 
  delay(2000);
}

void processVerification(String id) {
  Bridge.call("verify_face", id.c_str());
  
  if (awaitPythonResult("GRANTED", "DENIED", 45000)) {
    unlockVault();
  } else {
    delay(2000);
  }
}

void unlockVault() {
  lcdPrint("VAULT UNLOCKED", "Door Open");
  digitalWrite(RELAY_PIN, LOW); // Trigger Solenoid
  delay(UNLOCK_TIME); 
  digitalWrite(RELAY_PIN, HIGH); // Lock Solenoid
  lcdPrint("Vault Locked", "Secured");
  delay(2000);
}

// --- Helpers ---

bool awaitPythonResult(const char* successStr, const char* failStr, unsigned long timeout) {
  unsigned long start = millis();
  while (millis() - start < timeout) {
    
    // Allow cancellation via keypad
    if (readKeypad() == '*') {
      Bridge.call("cancel_operation");
      lcdPrint("Operation", "Cancelled");
      delay(1500);
      return false;
    }

    // Mirror Python status to LCD
    String l1 = "", l2 = "";
    Bridge.call("get_lcd1").result(l1);
    Bridge.call("get_lcd2").result(l2);
    if (l1.length() > 0) lcdPrint(l1.c_str(), l2.c_str());

    // Check final result
    String res = "";
    Bridge.call("get_result").result(res);
    if (res == successStr) return true;
    if (res == failStr) return false;

    delay(250);
  }
  
  Bridge.call("cancel_operation");
  lcdPrint("Timeout Error", "Aborted");
  delay(1500);
  return false;
}

String getIdFromKeypad(const char* title, const char* prefix) {
  String id = "";
  while (true) {
    lcdPrint(title, (String(prefix) + " " + id + "_").c_str());
    char k = readKeypad();
    if (k >= '0' && k <= '9' && id.length() < 4) id += k;
    else if (k == '#') { if (id.length() > 0) id.remove(id.length() - 1); }
    else if (k == 'B' && id.length() > 0) return id;  // B to Enter
    else if (k == '*') return "";                     // * to Cancel
    delay(100); 
  }
}

void showMenu() {
  lcdPrint("A:Add B:Open", "C:Count D:Del");
}

void lcdPrint(const char* l1, const char* l2) {
  lcd.clear();
  lcd.setCursor(0, 0); lcd.print(l1);
  lcd.setCursor(0, 1); lcd.print(l2);
}

char readKeypad() {
  for(int r=0; r<4; r++) { 
    digitalWrite(rowPins[r], LOW);
    for(int c=0; c<4; c++) {
      if(digitalRead(colPins[c]) == LOW) { 
        delay(50); 
        while(digitalRead(colPins[c]) == LOW); 
        digitalWrite(rowPins[r], HIGH);
        return keys[r][c]; 
      }
    } 
    digitalWrite(rowPins[r], HIGH);
  } 
  return 0;
}
