"""
qmi8658c_const.py
-----------------
Complete register map, bit constants, and M0+ coprocessor (`CTRL9`) command opcodes
for the QST QMI8658C 6-Axis Inertial Measurement Unit (based on Datasheet Rev 0.9).

Hardware Notes (WeMos / LOLIN ESP32-S3 Mini Pro):
- Default 7-bit I2C address is 0x6B (SA0 tied high); 0x6A when SA0 is pulled low.
- Uses MicroPython's `const()` so values are inlined at compile time with zero RAM overhead.
"""
from micropython import const

# ---------------------------------------------------------------------------
# I2C Address & Silicon Identity Constants
# ---------------------------------------------------------------------------
QMI8658_ADDRESS = const(0x6B)       # Default 7-bit I2C slave address (SA0 = 1)
QMI8658_CHIP_ID = const(0x05)       # Expected value in WHO_AM_I (0x00)
WHO_AM_I = QMI8658_CHIP_ID          # Backwards-compatible alias for CHIP_ID

# ---------------------------------------------------------------------------
# General Purpose & Control Registers (0x00 - 0x0A)
# ---------------------------------------------------------------------------
QMI8658_WHO_AM_I = const(0x00)      # Read-only chip identifier (returns 0x05)
QMI8658_REVISION_ID = const(0x01)   # Read-only silicon firmware revision (e.g., 0x7B)
QMI8658_CTRL1 = const(0x02)         # Serial interface config: SPI mode, endianness (bit 5), auto-inc (bit 6), INT enables (bits 3-4)
QMI8658_CTRL2 = const(0x03)         # Accelerometer settings: self-test (bit 7), full-scale range (bits 6:4), ODR (bits 3:0)
QMI8658_CTRL3 = const(0x04)         # Gyroscope settings: self-test (bit 7), full-scale range (bits 6:4), ODR (bits 3:0)
QMI8658_CTRL4 = const(0x05)         # Reserved / Magnetometer control (unused on 6-axis QMI8658C)
QMI8658_CTRL5 = const(0x06)         # Low-pass filter (LPF) bandwidth modes for Gyro (bits 6:4) and Accel (bits 2:0)
QMI8658_CTRL6 = const(0x07)         # AttitudeEngine (AE) settings: Motion-on-Demand (bit 7), AE output ODR (bits 2:0)
QMI8658_CTRL7 = const(0x08)         # Sensor enables: syncSmpl (bit 7), sys_hs (bit 6), AE (bit 3), Gyro (bit 1), Accel (bit 0)
QMI8658_CTRL8 = const(0x09)         # Motion detection & CTRL9 handshake routing (bit 7 = 1 routes CmdDone to STATUS_INT.7)
QMI8658_CTRL9 = const(0x0A)         # Host-to-M0+ coprocessor command mailbox trigger register

# ---------------------------------------------------------------------------
# Calibration & Host Command Parameter Mailbox Registers (0x0B - 0x12)
# ---------------------------------------------------------------------------
# Arguments for CTRL9 commands (such as WoM thresholds or delta offsets) are
# written into CAL1_L..CAL4_H prior to writing the command opcode to CTRL9.
QMI8658_CAL1_L = const(0x0B)
QMI8658_CAL1_H = const(0x0C)
QMI8658_CAL2_L = const(0x0D)
QMI8658_CAL2_H = const(0x0E)
QMI8658_CAL3_L = const(0x0F)
QMI8658_CAL3_H = const(0x10)
QMI8658_CAL4_L = const(0x11)
QMI8658_CAL4_H = const(0x12)

# ---------------------------------------------------------------------------
# Hardware 1536-Byte FIFO Registers (0x13 - 0x17)
# ---------------------------------------------------------------------------
QMI8658_FIFO_WTM_TH = const(0x13)   # FIFO watermark threshold (in ODR sample units, 0..255)
QMI8658_FIFO_CTRL = const(0x14)     # FIFO mode (bits 1:0), watermark size (bits 3:2), and read-mode bit (bit 7)
QMI8658_FIFO_SMPL_CNT = const(0x15) # Lower 8 bits of unread FIFO byte count
QMI8658_FIFO_STATUS = const(0x16)   # FIFO flags (full/wtm/ovf/not_empty) + upper 2 bits [1:0] of byte count
QMI8658_FIFO_DATA = const(0x17)     # FIFO burst readout pop port

# ---------------------------------------------------------------------------
# Status Registers (0x2D - 0x2F)
# ---------------------------------------------------------------------------
QMI8658_STATUS_INT = const(0x2D)    # Interrupt & handshake status: bit 7 = CTRL9 CmdDone, bits 1:0 = syncSmpl locked data ready
QMI8658_STATUS0 = const(0x2E)       # Data-available flags: bit 3 = AE sDA, bit 1 = Gyro gDA, bit 0 = Accel aDA
QMI8658_STATUS1 = const(0x2F)       # Event flags: bit 2 = Wake-on-Motion (WoM) triggered

# ---------------------------------------------------------------------------
# Timestamp & Silicon Die Temperature Registers (0x30 - 0x34)
# ---------------------------------------------------------------------------
QMI8658_TIMESTAMP_LOW = const(0x30)   # 24-bit monotonic sample counter [7:0]
QMI8658_TIMESTAMP_MID = const(0x31)   # 24-bit monotonic sample counter [15:8]
QMI8658_TIMESTAMP_HIGH = const(0x32)  # 24-bit monotonic sample counter [23:16]
QMI8658_TEMP_L = const(0x33)          # Signed 16-bit die temperature LSB (Q8.8 format -> 1/256 °C per LSB)
QMI8658_TEMP_H = const(0x34)          # Signed 16-bit die temperature MSB

# ---------------------------------------------------------------------------
# 6-Axis Accelerometer & Gyroscope Output Registers (0x35 - 0x40)
# ---------------------------------------------------------------------------
# Contiguous 12-byte block (14 bytes if starting at TEMP_L 0x33) for single-transaction burst reads.
QMI8658_AX_L = const(0x35)          # Accelerometer X-axis low byte
QMI8658_AX_H = const(0x36)          # Accelerometer X-axis high byte
QMI8658_AY_L = const(0x37)          # Accelerometer Y-axis low byte
QMI8658_AY_H = const(0x38)          # Accelerometer Y-axis high byte
QMI8658_AZ_L = const(0x39)          # Accelerometer Z-axis low byte
QMI8658_AZ_H = const(0x3A)          # Accelerometer Z-axis high byte
QMI8658_GX_L = const(0x3B)          # Gyroscope X-axis low byte
QMI8658_GX_H = const(0x3C)          # Gyroscope X-axis high byte
QMI8658_GY_L = const(0x3D)          # Gyroscope Y-axis low byte
QMI8658_GY_H = const(0x3E)          # Gyroscope Y-axis high byte
QMI8658_GZ_L = const(0x3F)          # Gyroscope Z-axis low byte
QMI8658_GZ_H = const(0x40)          # Gyroscope Z-axis high byte (reading this unlocks syncSmpl)

# ---------------------------------------------------------------------------
# Calibration-on-Demand & AttitudeEngine DSP Registers (0x46 - 0x5C)
# ---------------------------------------------------------------------------
QMI8658_COD_STATUS = const(0x46)    # Calibration-on-Demand result status (0x00 = pass)
QMI8658_DQW_L = const(0x49)         # AttitudeEngine delta-quaternion W low byte (16384 LSB/unit)
QMI8658_DQW_H = const(0x4A)         # AttitudeEngine delta-quaternion W high byte
QMI8658_DQX_L = const(0x4B)         # AttitudeEngine delta-quaternion X low byte
QMI8658_DQX_H = const(0x4C)         # AttitudeEngine delta-quaternion X high byte
QMI8658_DQY_L = const(0x4D)         # AttitudeEngine delta-quaternion Y low byte
QMI8658_DQY_H = const(0x4E)         # AttitudeEngine delta-quaternion Y high byte
QMI8658_DQZ_L = const(0x4F)         # AttitudeEngine delta-quaternion Z low byte
QMI8658_DQZ_H = const(0x50)         # AttitudeEngine delta-quaternion Z high byte
QMI8658_DVX_L = const(0x51)         # AttitudeEngine delta-velocity X low byte (1024 LSB/(m/s)); also USID/Self-Test output
QMI8658_DVX_H = const(0x52)         # AttitudeEngine delta-velocity X high byte
QMI8658_DVY_L = const(0x53)         # AttitudeEngine delta-velocity Y low byte
QMI8658_DVY_H = const(0x54)         # AttitudeEngine delta-velocity Y high byte
QMI8658_DVZ_L = const(0x55)         # AttitudeEngine delta-velocity Z low byte
QMI8658_DVZ_H = const(0x56)         # AttitudeEngine delta-velocity Z high byte
QMI8658_AE_REG1 = const(0x57)       # AttitudeEngine status register 1
QMI8658_AE_REG2 = const(0x58)       # AttitudeEngine status register 2
QMI8658_TAP_STATUS = const(0x59)    # Tap detection status
QMI8658_STEP_CNT_LOW = const(0x5A)  # Pedometer 24-bit step counter [7:0]
QMI8658_STEP_CNT_MID = const(0x5B)  # Pedometer 24-bit step counter [15:8]
QMI8658_STEP_CNT_HIGH = const(0x5C) # Pedometer 24-bit step counter [23:16]

# ---------------------------------------------------------------------------
# Soft Reset & CTRL9 M0+ Coprocessor Command Opcodes (0x60 & CTRL9 values)
# ---------------------------------------------------------------------------
QMI8658_RESET = const(0x60)                       # Soft-reset register
QMI8658_RESET_VALUE = const(0xB0)                 # Magic byte written to 0x60 to trigger soft reset (wait 150ms after)
QMI8658_CMD_NOP = const(0x00)                     # Handshake acknowledgement command written after CmdDone asserts
QMI8658_CMD_GYRO_BIAS = const(0x01)               # Legacy gyro bias command
QMI8658_CMD_REQ_SDI = const(0x03)                 # Request AttitudeEngine sample in Motion-on-Demand mode
QMI8658_CMD_RST_FIFO = const(0x04)                # Reset and flush hardware FIFO pointers
QMI8658_CMD_REQ_FIFO = const(0x05)                # Prepare hardware FIFO for host burst read via FIFO_DATA
QMI8658_CMD_WRITE_WOM_SETTING = const(0x08)       # Apply Wake-on-Motion threshold, INT pin, and blanking window
QMI8658_CMD_ACCEL_HOST_DELTA_OFFSET = const(0x09) # Write host-computed 3-axis accel delta offsets (signed 5.11 format)
QMI8658_CMD_GYRO_HOST_DELTA_OFFSET = const(0x0A)  # Write host-computed 3-axis gyro delta offsets (signed 11.5 format)
QMI8658_CMD_COPY_USID = const(0x10)               # Copy 6-byte Unique Silicon ID into DVX_L..DVZ_H
QMI8658_CMD_SET_RPU = const(0x11)                 # Configure internal pull-ups
QMI8658_CMD_AHB_CLOCK_GATING = const(0x12)        # Control AHB clock gating (must disable when using syncSmpl over I2C)
QMI8658_CMD_ON_DEMAND_CALIBRATION = const(0xA2)   # Run autonomous on-chip M0+ gyroscope zero-rate calibration

# ---------------------------------------------------------------------------
# Backwards-Compatible Mixed-Case Aliases
# ---------------------------------------------------------------------------
QMI8658_dQW_L = QMI8658_DQW_L
QMI8658_dQX_L = QMI8658_DQX_L
QMI8658_dQY_L = QMI8658_DQY_L
QMI8658_dQZ_L = QMI8658_DQZ_L
QMI8658_dVX_L = QMI8658_DVX_L
QMI8658_dVY_L = QMI8658_DVY_L
QMI8658_dVZ_L = QMI8658_DVZ_L
