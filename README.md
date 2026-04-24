# 🔐 Smart Biometric Vault (Facenet512 Edge-AI)

An enterprise-grade, edge-AI smart vault system powered by the **Arduino UNO Q**. This architecture features a completely touchless biometric authentication process leveraging advanced Machine Learning models running directly on the UNO Q's Linux microprocessor, while the real-time MCU safely isolates and controls the high-voltage physical locking mechanism.

## 🚀 Key Features

* **Zero-Spoof Face Authentication:** This system is immune to photo or video playback attacks. It enforces strict liveness detection (requiring a physical blink) and runs Laplacian texture checking to analyze image depth before granting access.
* **Dynamic Custom Security Thresholds:** During enrollment, the system forces the user to blink 5 times. It calculates how much their specific face naturally shifts during movement and generates a mathematically unique security threshold tailored specifically to them.
* **Edge-AI Processing:** No cloud connectivity is required. The heavy `Facenet512` model runs entirely locally on the UNO Q's Qualcomm Dragonwing processor, ensuring absolute privacy and zero network latency.
* **Master Admin Governance:** The system cannot be modified without the physical presence of the Master Administrator (ID: 1). Adding or deleting users requires an active, verified Admin face scan.
* **Isolated Relay Actuation:** The 12V Solenoid lock is completely isolated from the Arduino logic circuitry via a 5V relay module to prevent back-EMF damage.

## 🧠 The AI Stack

This project utilizes two state-of-the-art Python libraries to ensure maximum security:

1.  **DeepFace (Facenet512):** Used for the core facial recognition. Instead of comparing raw images, Facenet512 converts a human face into a 512-dimensional mathematical vector (embedding). The system compares the Euclidean distance between these vectors to determine a match.
2.  **MediaPipe:** Developed by Google, this framework is used for real-time facial landmark tracking. The system isolates the user's eyes and calculates the Eye Aspect Ratio (EAR) frame-by-frame to verify a genuine, physical blink.

## 🕹️ System Operation & Keypad Map

The 4x4 matrix keypad operates as a strict administrative menu, mirroring commercial access control panels:

* `A` - **Add User:** Prompts the Admin to verify their face, then prompts for a new ID to initiate the camera enrollment process.
* `B` - **Open Vault:** The standard entry mode. The user types their ID, presses `B` to submit, and looks at the camera to unlock the vault.
* `C` - **Count Users:** Displays the total number of registered users currently stored in the SQLite database.
* `D` - **Delete User:** Prompts the Admin to verify their face, then prompts for a target ID to permanently wipe from the database.
* `*0#` - **Factory Reset:** A hidden command that drops all SQLite tables and deletes all stored facial embeddings.

*(Note: On a fresh boot, if the database is empty, the system will bypass the menu and immediately force the enrollment of the Admin (ID: 1).*

## 🛠️ Hardware Requirements

* 1x Arduino UNO Q (SBC)
* 1x 12V Solenoid Door Lock
* 1x 1-Channel 5V Relay Module
* 1x USB Web Camera
* 1x 4x4 Matrix Keypad
* 1x 16x2 I2C LCD Display
* 1x 12V DC Power Supply (for the lock)

## 🔌 Circuit Configuration

* **USB Camera:** Plugged directly into the UNO Q's USB host port.
* **Keypad:** Rows connected to Digital Pins `2, 3, 4, 5`. Columns connected to Analog Pins `A2, A3, A4, A5`.
* **LCD Display:** SDA and SCL connected to the UNO Q's I2C bus.
* **Relay Module:** Signal `IN` connected to Digital Pin `8`. `VCC`/`GND` connected to Arduino 5V/GND.
* **Solenoid Lock:** Wired in series with the 12V power supply through the Relay's `Common` and `Normally Open (NO)` terminals.

## 💻 Firmware & Software Setup

This system utilizes the `Arduino_RouterBridge` to pass data seamlessly between the C++ MCU firmware and the Python Linux daemon.

1.  **Dependencies:** Access the UNO Q's Linux terminal and install the required AI libraries:
    ```bash
    pip3 install opencv-python mediapipe deepface numpy
    ```
2.  **MCU Firmware:** Upload `unoQ_vault.ino` to the MCU using the Arduino IDE.
3.  **Linux Daemon:** Move `vault_daemon.py`, `face_enrollment.py`, and `face_recognition.py` to the UNO Q's Linux environment.
4.  **Launch:** Execute `python3 vault_daemon.py` on the Linux side to start the biometric listener, initialize the SQLite database, and await commands from the keypad.
