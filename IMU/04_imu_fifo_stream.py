"""
04_imu_fifo_stream.py
---------------------
Author: James Buabeng Inkoom
Board:  WeMos / LOLIN ESP32-S3 Mini Pro (I2C(0), SCL=GPIO11, SDA=GPIO12, Addr=0x6B)
Desc:   Configures the QMI8658C hardware FIFO in stream mode and drains
        buffered 6-DOF frames in a single burst read.
"""
import time
from qmi8658c import QMI8658

imu = QMI8658(accel_scale=4, gyro_scale=512, accel_odr=250, gyro_odr=250, debug=False)

# Configure 32-sample stream FIFO with a 16-sample watermark
imu.configure_fifo(mode="stream", size=32, watermark=16)
time.sleep_ms(100)

status = imu.fifo_status()
frames = imu.read_fifo()

print("FIFO Status: {} | Unpacked {} 6-DOF frames.".format(status, len(frames)))
for idx, (accel, gyro) in enumerate(frames[:5]):
    print("  Frame {}: A:({:+.3f},{:+.3f},{:+.3f})g | G:({:+.2f},{:+.2f},{:+.2f})dps".format(
        idx + 1, *accel, *gyro))

# Return FIFO to bypass mode when finished
imu.configure_fifo(mode="bypass")