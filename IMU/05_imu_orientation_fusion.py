"""
05_imu_orientation_fusion.py
----------------------------
Author: James Buabeng Inkoom
Board:  WeMos / LOLIN ESP32-S3 Mini Pro (I2C(0), SCL=GPIO11, SDA=GPIO12, Addr=0x6B)
Desc:   Calibrates resting gyroscope bias and streams live 3D orientation
        (Roll, Pitch, Yaw) plus die temperature using a complementary filter.
"""
import time
from qmi8658c import QMI8658

imu = QMI8658(accel_scale=4, gyro_scale=512, accel_odr=250, gyro_odr=250, debug=False)

print("Keep board stationary for gyro bias calibration...")
bias = imu.calibrate_gyro(samples=100)
print("Calibrated Gyro Bias (dps): ({:+.3f}, {:+.3f}, {:+.3f})\n".format(*bias))

print("Streaming live 3D orientation (tilt and rotate the board)...")
while True:
    imu.wait_data_ready()
    roll, pitch, yaw = imu.get_orientation(tau=0.5, yaw_deadband_dps=0.5)
    temp_c = imu.read_temp()
    print("T: {:.2f}°C | Roll: {:+6.1f}° | Pitch: {:+6.1f}° | Yaw: {:+6.1f}°".format(
        temp_c, roll, pitch, yaw))
    time.sleep_ms(50)