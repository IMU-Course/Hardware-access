"""
02_imu_selftest.py
------------------
Author: James Buabeng Inkoom
Board:  WeMos / LOLIN ESP32-S3 Mini Pro (I2C(0), SCL=GPIO11, SDA=GPIO12, Addr=0x6B)
Desc:   Runs the non-destructive electrostatic self-test for both the
        3-axis accelerometer and 3-axis gyroscope.
"""
from qmi8658c import QMI8658

imu = QMI8658(accel_scale=4, gyro_scale=512, accel_odr=250, gyro_odr=250, debug=False)

print("Running QMI8658C electrostatic self-test (keep board still)...")
a_ok, g_ok, a_vals, g_vals = imu.self_test()

print("Accel Self-Test: {} -> X:{:.1f} mg, Y:{:.1f} mg, Z:{:.1f} mg".format(a_ok, *a_vals))
print("Gyro  Self-Test: {} -> X:{:.1f} dps, Y:{:.1f} dps, Z:{:.1f} dps".format(g_ok, *g_vals))

# Confirm full-scale settings were restored after self-test
assert imu.accel_scale == 4 and imu.gyro_scale == 512
print("[PASS] Self-test complete and CTRL registers restored.")