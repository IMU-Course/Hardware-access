"""
03_imu_burst_read.py
--------------------
Author: James Buabeng Inkoom
Board:  WeMos / LOLIN ESP32-S3 Mini Pro (I2C(0), SCL=GPIO11, SDA=GPIO12, Addr=0x6B)
Desc:   Reads die temperature, 3-axis acceleration, and 3-axis gyroscope data
        in a single zero-allocation 14-byte I2C burst transaction.
"""
import time
from qmi8658c import QMI8658

imu = QMI8658(accel_scale=4, gyro_scale=512, accel_odr=250, gyro_odr=250, debug=False)

print("Streaming 20 atomic 14-byte sensor frames...")
for i in range(20):
    imu.wait_data_ready()
    temp_c, (ax, ay, az), (gx, gy, gz) = imu.read_all()
    ts = imu.read_timestamp()
    print("[{:02d}] TS:{:06d} | T:{:.2f}°C | A:({:+.3f},{:+.3f},{:+.3f})g | G:({:+.2f},{:+.2f},{:+.2f})dps".format(
        i + 1, ts, temp_c, ax, ay, az, gx, gy, gz))
    time.sleep_ms(50)