"""
01_imu_identity_and_registers.py
--------------------------------
Author: James Buabeng Inkoom
Board:  WeMos / LOLIN ESP32-S3 Mini Pro (I2C(0), SCL=GPIO11, SDA=GPIO12, Addr=0x6B)
Desc:   Verifies QMI8658C I2C identity, firmware/silicon USID tuple,
        and runtime bit-field read-modify-write helpers.
"""
from qmi8658c_const import *
from qmi8658c import QMI8658

# Initialize with +/-4g accel, +/-512 dps gyro, and 250 Hz ODR
imu = QMI8658(accel_scale=4, gyro_scale=512, accel_odr=250, gyro_odr=250, debug=False)

# 1. Silicon & Firmware Identity
firmware_id, serial_no = imu.get_usid()

print("WHO_AM_I    : 0x{:02X} (Expected: 0x05)".format(imu.getDeviceID))
print("REVISION_ID : 0x{:02X}".format(imu.getRevision))
print("Firmware ID : {}".format(firmware_id.hex()))
print("Serial No   : {}".format(serial_no.hex()))
assert imu.getDeviceID == QMI8658_CHIP_ID

# 2. Bit-Field Helpers & Dynamic Scale Properties
orig_c2 = imu.ctrl2
imu.accel_scale = 8
assert imu.readBitField(QMI8658_CTRL2, 6, 3) == 0b010
assert imu.accel_scale == 8 and imu._accel_sens == 32768.0 / 8

# Restore original register configuration
imu.ctrl2 = orig_c2
assert imu.accel_scale == 4 and imu._accel_sens == 32768.0 / 4

print("[PASS] Silicon identity and bit-field RMW helpers verified.")