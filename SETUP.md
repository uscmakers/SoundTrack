# SoundTrack setup — macOS + Arduino UNO Q

1. **Install Homebrew on the Mac. Follow the installer's printed “Next steps.”**

   ```bash
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```

2. **Install Python 3.12, FluidSynth, and ADB on the Mac.**

   ```bash
   brew install python@3.12 fluid-synth
   brew install --cask android-platform-tools
   python3.12 --version
   fluidsynth --version
   adb version
   ```

3. **Copy the complete SoundTrack repository to your Mac's Desktop. Set up its Python environment.**

   ```bash
   cd ~/Desktop/SoundTrack
   python3.12 -m venv .venv
   source .venv/bin/activate
   python3 scripts/build_steady_soundfont.py
   ```

4. **Upload `CURRENT_ESP32_FIVE_SENSOR_BLE/CURRENT_ESP32_FIVE_SENSOR_BLE.ino` to the ESP32 using Arduino IDE, unless it already has this version. Connect the UNO Q to the Mac with a USB data cable and power the ESP32.**

5. **Check that ADB lists the UNO Q as `device`, then copy the receiver files from the Mac.**

   ```bash
   adb devices
   adb shell mkdir -p /home/arduino/uno_q_chords
   adb push CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/receiver.py /home/arduino/uno_q_chords/receiver.py
   adb push CURRENT_UNO_Q_FIVE_SENSOR_CHORDS/requirements.txt /home/arduino/uno_q_chords/requirements.txt
   adb shell
   ```

6. **Run inside the UNO Q shell. Connect the UNO Q to the internet before installing packages.**

   ```bash
   sudo apt update
   sudo apt install -y python3 python3-pip python3-venv bluez
   python3 --version
   python3 -m venv /home/arduino/flex-venv
   /home/arduino/flex-venv/bin/python -m pip install -r /home/arduino/uno_q_chords/requirements.txt
   sudo systemctl start bluetooth
   bluetoothctl power on
   ```

7. **Calibrate once if the UNO Q does not already have a working `calibration.json`. Follow the prompts for S1–S4.**

   ```bash
   cd /home/arduino/uno_q_chords
   /home/arduino/flex-venv/bin/python receiver.py --calibrate
   ```

8. **Return to the Mac terminal.**

   ```bash
   exit
   ```

9. **Run these commands on the Mac whenever starting playback.**

   ```bash
   cd ~/Desktop/SoundTrack
   source .venv/bin/activate
   adb shell -T 'cd /home/arduino/uno_q_chords && exec /home/arduino/flex-venv/bin/python -u receiver.py --monitor-imu' | python3 play_chord_stream.py
   ```

10. **Press `Ctrl+C` to stop.**
