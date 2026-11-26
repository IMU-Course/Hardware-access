# Hardware-access

Contains programs exercising the peripherals on the WeMos ESP32-S3 Mini Pro board.

The ESP32-S3 Mini Pro board has the following peripherals installed on its CPU board:
- a WS2812 type RGB LED (`GPIO7` power, `GPIO8` data)
- an IR LED (`GPIO9`)
- 3 switches (`GPIO0`, `GPIO47`, `GPIO48`)
- a 128×128 pixel screen controlled by an ST7789 display controller (`SPI`)
- a QMI8658C 6 DoF IMU (`I2C(0)`, `SCL=GPIO11`, `SDA=GPIO12`, `Addr=0x6B`)

This repository contains programs demonstrating the use of these devices with the help of simple MicroPython programs. For full setup instructions, pinout tables, and step-by-step guides, see the **[Course Wiki](https://github.com/IMU-Course/Hardware-access/wiki)**.

---

## Repository Structure

| Path | Description |
| :--- | :--- |
| **`Drivers/qmi8658/`** | Custom MicroPython driver (`qmi8658c.py`) and register constants (`qmi8658c_const.py`) for the onboard QMI8658C 6-axis IMU. |
| **`IMU/`** | Progressive verification scripts for QMI8658C silicon/USID identity, electrostatic self-test, 14-byte atomic bursts, hardware FIFO streaming, and live 3D orientation fusion. |
| **`ST7789_Display/`** | SPI TFT display exercises (`128×128` ST7789) covering text, fonts, JPG/PNG rendering, slideshows, and a real-time NASA background clock. |
| **`Switches/`** | Push-button exercises covering polling, pull-up logic, software debouncing, and LED control. |
| **`led/`** | Onboard WS2812 RGB LED and Infrared LED exercises covering color cycling, brightness fading, and patterns. |

---

## Documentation (GitHub Wiki)

* **Setup & Toolchain:** [Development Environment](https://github.com/IMU-Course/Hardware-access/wiki/Development-Environment) · [Installing WSL & Ubuntu](https://github.com/IMU-Course/Hardware-access/wiki/Installing-WSL-and-Ubuntu) · [Linux Prerequisites](https://github.com/IMU-Course/Hardware-access/wiki/Installing-Linux-Prerequisites-and-Build-Tools) · [ESP-IDF v5.5.5](https://github.com/IMU-Course/Hardware-access/wiki/Installing-and-Configuring-ESP-IDF-v5.5.5) · [MicroPython Build](https://github.com/IMU-Course/Hardware-access/wiki/MicroPython-Setup-and-Compilation)
* **Hardware Guides:** [S3 MINI PRO Board Overview](https://github.com/IMU-Course/Hardware-access/wiki/S3-MINI-PRO-Board-Overview) · [Onboard Devices Overview](https://github.com/IMU-Course/Hardware-access/wiki/Onboard-Devices-Overview) · [RGB LED](https://github.com/IMU-Course/Hardware-access/wiki/RGB-LED) · [Push Buttons & Switches](https://github.com/IMU-Course/Hardware-access/wiki/Push-Buttons-and-Switches) · [ST7789 Display](https://github.com/IMU-Course/Hardware-access/wiki/ST7789-Display) · [QMI8658C IMU](https://github.com/IMU-Course/Hardware-access/wiki/QMI8658C-IMU)
