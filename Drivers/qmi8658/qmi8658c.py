"""
qmi8658c.py
-----------
Production MicroPython driver for the QST QMI8658C 6-Axis IMU, verified on the
WeMos / LOLIN ESP32-S3 Mini Pro (I2C(0), SCL=GPIO11, SDA=GPIO12, Addr=0x6B).

Key Design Highlights:
1. Safe Runtime Reconfiguration: Automatically pauses active sensors in CTRL7
   when modifying CTRL2, CTRL3, or CTRL5 so scale, ODR, and LPF updates are
   never ignored by the internal M0+ state machine.
2. Post-Self-Test DSP Recovery: Automatically issues a soft reset (`0xB0`) and
   restores all active registers after electrostatic self-test (`self_test()`),
   clearing latched M0+ deflection bias on `0x7B` silicon.
3. Zero-Allocation Burst Reads: Pre-allocates fixed `bytearray` scratch buffers
   (_buf1.._buf14) in `__init__` to avoid heap fragmentation in fast loops.
4. Cached Sensitivity Multipliers: Caches `_accel_sens` and `_gyro_sens` in RAM
   whenever scale properties change, eliminating extra I2C reads per sample.
5. Strict Rev 0.9 CTRL9 Protocol: Pauses active sensors when required, routes
   handshake completion to `STATUS_INT.bit7`, and acknowledges with `CMD_NOP`.
6. Time-Invariant Sensor Fusion: Built-in 6-axis Complementary Filter using a
   physical time constant `tau` (`alpha = tau / (tau + dt)`) so Roll/Pitch/Yaw
   tracking remains smooth regardless of variable MicroPython loop timing.
"""
import math
import struct
import time
from machine import I2C, Pin
from qmi8658c_const import *


class QMI8658:
    # Mapping between physical full-scale acceleration (±g) and CTRL2[6:4] bit codes
    _ACCEL_SCALES = {2: 0, 4: 1, 8: 2, 16: 3}
    _ACCEL_SCALES_REV = {0: 2, 1: 4, 2: 8, 3: 16}

    # Mapping between physical full-scale angular velocity (±deg/s) and CTRL3[6:4] bit codes
    _GYRO_SCALES = {
        16: 0, 32: 1, 64: 2, 128: 3,
        256: 4, 512: 5, 1024: 6, 2048: 7
    }
    _GYRO_SCALES_REV = {v: k for k, v in _GYRO_SCALES.items()}

    # Mapping between Output Data Rate (Hz) and CTRL2[3:0] / CTRL3[3:0] bit codes
    # Note: 128, 21, 11, and 3 Hz are low-power Accelerometer-only modes.
    _ODRS = {
        8000: 0, 4000: 1, 2000: 2, 1000: 3,
        500: 4, 250: 5, 125: 6, 62.5: 7, 31.25: 8,
        128: 11, 21: 13, 11: 14, 3: 15
    }
    _ODRS_REV = {v: k for k, v in _ODRS.items()}

    # Mapping between AttitudeEngine output rate (Hz) and CTRL6[2:0] bit codes
    _AE_ODRS = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5, 64: 6}

    def __init__(self, i2c=None, addr=QMI8658_ADDRESS,
                 scl=11, sda=12, freq=400000,
                 accel_scale=2, gyro_scale=2048,
                 accel_odr=500, gyro_odr=500,
                 sync_sample=False, reset=True, debug=False):
        """
        Initializes the QMI8658C IMU over I2C.

        Args:
            i2c: Optional pre-configured `machine.I2C` instance. If None, initializes
                 `I2C(0, scl=Pin(11), sda=Pin(12), freq=400000)` for LOLIN S3 Mini Pro.
            addr: 7-bit I2C address (0x6B default, 0x6A if SA0 is pulled low).
            accel_scale: Full-scale range in g (2, 4, 8, or 16).
            gyro_scale: Full-scale range in dps (16, 32, 64, 128, 256, 512, 1024, or 2048).
            accel_odr: Accelerometer sampling rate in Hz.
            gyro_odr: Gyroscope sampling rate in Hz (must be >= 31.25 Hz).
            sync_sample: If True, enables hardware shadow-register locking (`syncSmpl`).
                         Keep False unless always reading all the way through GZ_H (0x40).
            reset: If True, performs a soft reset (0xB0) on startup for clean state.
            debug: If True, prints register I/O traces to REPL.
        """
        self.i2c = i2c if i2c is not None else I2C(
            0, scl=Pin(scl), sda=Pin(sda), freq=freq)
        self.i2c_address = addr
        self.debugging = bool(debug)

        # Pre-allocated scratch buffers so high-speed reads generate zero garbage
        self._buf1 = bytearray(1)
        self._buf2 = bytearray(2)
        self._buf6 = bytearray(6)
        self._buf12 = bytearray(12)
        self._buf14 = bytearray(14)

        # Cached LSB-per-physical-unit sensitivity divisors (updated by scale setters)
        self._accel_sens = 32768.0 / accel_scale
        self._gyro_sens = 32768.0 / gyro_scale

        # Internal state for the built-in 6-axis Complementary Filter
        self._gyro_bias = (0.0, 0.0, 0.0)
        self._roll = 0.0
        self._pitch = 0.0
        self._yaw = 0.0
        self._orient_initialized = False
        self._last_orient_us = time.ticks_us()
        self._fifo_format = None
        self._sync_sample = False

        # 1. Verify chip presence via WHO_AM_I (0x00) before issuing any writes
        self.deviceID = self.readByte(QMI8658_WHO_AM_I)
        if self.deviceID != QMI8658_CHIP_ID:
            raise OSError('QMI8658C ID mismatch at 0x%02X: 0x%02X' %
                          (addr, self.deviceID))
        self.revision = self.readByte(QMI8658_REVISION_ID)

        # 2. Optional soft reset to clear stale FIFO, AE, or WoM state
        if reset:
            self.reset()
            if self.readByte(QMI8658_WHO_AM_I) != QMI8658_CHIP_ID:
                raise OSError('QMI8658C disappeared after reset')

        # 3. Configure serial interface: Little-Endian (bit 5 = 0) & Address Auto-Increment (bit 6 = 1)
        self.writeBit(QMI8658_CTRL1, 5, False)
        self.writeBit(QMI8658_CTRL1, 6, True)

        # 4. Route CTRL9 coprocessor completion flag to STATUS_INT.bit7 (CTRL8.bit7 = 1)
        self.writeBit(QMI8658_CTRL8, 7, True)

        # 5. Pause sensors while writing full-scale ranges, ODRs, and LPF bandwidths
        self.writeByte(QMI8658_CTRL7, 0)
        self.accel_scale = accel_scale
        self.gyro_scale = gyro_scale
        self.accel_odr = accel_odr
        self.gyro_odr = gyro_odr
        self.set_low_pass_filter()

        # 6. Enable Accel + Gyro and optionally engage syncSmpl shadow locking
        self.enable_sensors(accel=True, gyro=True, ae=False)
        if sync_sample:
            self.set_sync_sample(True)

        if self.debugging:
            print('QMI8658C ID=0x%02X revision=0x%02X' %
                  (self.deviceID, self.revision))

    # =========================================================================
    # 1. Low-Level Byte, Bit & Bit-Field Primitives
    # =========================================================================

    def readBytes(self, register, count):
        """Reads `count` sequential bytes starting at `register`."""
        if count < 1:
            raise ValueError('count must be positive')
        try:
            data = self.i2c.readfrom_mem(self.i2c_address, register, count)
        except OSError as exc:
            raise OSError('I2C read 0x%02X failed: %s' % (register, exc))
        if self.debugging:
            print('Read %dB @ 0x%02X: %s' % (count, register, data.hex()))
        return data

    def readByte(self, register):
        """Reads a single 8-bit register value (0..255)."""
        return self.readBytes(register, 1)[0]

    def writeBytes(self, register, values):
        """Writes a `bytes` or `bytearray` sequence starting at `register`."""
        try:
            self.i2c.writeto_mem(self.i2c_address, register, values)
        except OSError as exc:
            raise OSError('I2C write 0x%02X failed: %s' % (register, exc))
        if self.debugging:
            print('Write %dB @ 0x%02X: %s' % (len(values), register, bytes(values).hex()))

    def writeByte(self, register, value):
        """Writes a single 8-bit integer value to `register`."""
        self._buf1[0] = value & 0xFF
        self.writeBytes(register, self._buf1)

    def readBit(self, register, bit):
        """Returns True if `bit` (0..7) in `register` is 1, else False."""
        if not 0 <= bit <= 7:
            raise ValueError('bit must be 0..7')
        return bool(self.readByte(register) & (1 << bit))

    def writeBit(self, register, bit, enabled):
        """Performs a Read-Modify-Write to set or clear `bit` (0..7) in `register`."""
        if not 0 <= bit <= 7:
            raise ValueError('bit must be 0..7')
        val = self.readByte(register)
        val = (val | (1 << bit)) if enabled else (val & ~(1 << bit))
        self.writeByte(register, val)

    def readBitField(self, register, msb, width):
        """
        Extracts an unsigned integer from a contiguous bit-field.
        `msb` is the leftmost bit index (0..7) and `width` is the number of bits (1..8).
        """
        if not (1 <= width <= 8 and 0 <= msb <= 7 and msb + 1 >= width):
            raise ValueError('invalid bit field')
        shift = msb - width + 1
        return (self.readByte(register) >> shift) & ((1 << width) - 1)

    def writeBitField(self, register, msb, width, value):
        """
        Performs a Read-Modify-Write to update a contiguous bit-field without
        disturbing neighboring bits in `register`.
        """
        if not (1 <= width <= 8 and 0 <= msb <= 7 and msb + 1 >= width):
            raise ValueError('invalid bit field')
        mask = (1 << width) - 1
        if not 0 <= value <= mask:
            raise ValueError('value outside bit field')
        shift = msb - width + 1
        old = self.readByte(register)
        self.writeByte(register, (old & ~(mask << shift)) | (value << shift))

    def _write_ctrl_paused(self, register, value):
        """
        Safely writes CTRL2/CTRL3/CTRL5 by pausing active sensors in CTRL7 first.
        Prevents the QMI8658C M0+ state machine from ignoring mid-stream updates.
        """
        saved = self.readByte(QMI8658_CTRL7)
        if saved != 0:
            self.writeByte(QMI8658_CTRL7, 0)
        try:
            self.writeByte(register, value)
        finally:
            if saved != 0:
                self.writeByte(QMI8658_CTRL7, saved)

    def _write_bitfield_paused(self, register, msb, width, value):
        """Safely updates a bit-field in CTRL2/CTRL3 while sensors are paused."""
        saved = self.readByte(QMI8658_CTRL7)
        if saved != 0:
            self.writeByte(QMI8658_CTRL7, 0)
        try:
            self.writeBitField(register, msb, width, value)
        finally:
            if saved != 0:
                self.writeByte(QMI8658_CTRL7, saved)

    # =========================================================================
    # 2. Properties & Dynamic Sensor Configuration
    # =========================================================================

    @property
    def debug(self):
        return self.debugging

    @debug.setter
    def debug(self, value):
        self.debugging = bool(value)

    @property
    def getDeviceID(self):
        """Reads WHO_AM_I register (0x00); should always return 0x05."""
        return self.readByte(QMI8658_WHO_AM_I)

    @property
    def getRevision(self):
        """Reads REVISION_ID register (0x01) identifying internal M0+ firmware."""
        return self.readByte(QMI8658_REVISION_ID)

    # Raw control register properties (ctrl2 & ctrl3 automatically refresh cached sensitivities)
    @property
    def ctrl1(self):
        return self.readByte(QMI8658_CTRL1)

    @ctrl1.setter
    def ctrl1(self, value):
        self.writeByte(QMI8658_CTRL1, value)

    @property
    def ctrl2(self):
        return self.readByte(QMI8658_CTRL2)

    @ctrl2.setter
    def ctrl2(self, value):
        self._write_ctrl_paused(QMI8658_CTRL2, value)
        self._accel_sens = 32768.0 / self.accel_scale

    @property
    def ctrl3(self):
        return self.readByte(QMI8658_CTRL3)

    @ctrl3.setter
    def ctrl3(self, value):
        self._write_ctrl_paused(QMI8658_CTRL3, value)
        self._gyro_sens = 32768.0 / self.gyro_scale

    @property
    def ctrl5(self):
        return self.readByte(QMI8658_CTRL5)

    @ctrl5.setter
    def ctrl5(self, value):
        self._write_ctrl_paused(QMI8658_CTRL5, value)

    @property
    def ctrl6(self):
        return self.readByte(QMI8658_CTRL6)

    @ctrl6.setter
    def ctrl6(self, value):
        self.writeByte(QMI8658_CTRL6, value)

    @property
    def ctrl7(self):
        return self.readByte(QMI8658_CTRL7)

    @ctrl7.setter
    def ctrl7(self, value):
        self.writeByte(QMI8658_CTRL7, value)

    @property
    def ctrl8(self):
        return self.readByte(QMI8658_CTRL8)

    @ctrl8.setter
    def ctrl8(self, value):
        self.writeByte(QMI8658_CTRL8, value)

    @property
    def accel_scale(self):
        """Current accelerometer full-scale range in g (2, 4, 8, or 16)."""
        code = self.readBitField(QMI8658_CTRL2, 6, 3)
        if code not in self._ACCEL_SCALES_REV:
            raise ValueError('Unknown accelerometer range code %d' % code)
        return self._ACCEL_SCALES_REV[code]

    @accel_scale.setter
    def accel_scale(self, scale):
        if scale not in self._ACCEL_SCALES:
            raise ValueError('accel_scale must be 2, 4, 8 or 16 g')
        self._write_bitfield_paused(QMI8658_CTRL2, 6, 3, self._ACCEL_SCALES[scale])
        self._accel_sens = 32768.0 / scale  # Cache divisor in RAM

    @property
    def gyro_scale(self):
        """Current gyroscope full-scale range in deg/s (16..2048)."""
        code = self.readBitField(QMI8658_CTRL3, 6, 3)
        if code not in self._GYRO_SCALES_REV:
            raise ValueError('Unknown gyro range code %d' % code)
        return self._GYRO_SCALES_REV[code]

    @gyro_scale.setter
    def gyro_scale(self, scale):
        if scale not in self._GYRO_SCALES:
            raise ValueError('Invalid gyro range (16..2048 dps, powers of two)')
        self._write_bitfield_paused(QMI8658_CTRL3, 6, 3, self._GYRO_SCALES[scale])
        self._gyro_sens = 32768.0 / scale  # Cache divisor in RAM

    @property
    def accel_odr(self):
        """Current accelerometer Output Data Rate in Hz."""
        code = self.readBitField(QMI8658_CTRL2, 3, 4)
        return self._ODRS_REV.get(code)

    @accel_odr.setter
    def accel_odr(self, hz):
        if hz not in self._ODRS:
            raise ValueError('Unsupported accelerometer ODR')
        self._write_bitfield_paused(QMI8658_CTRL2, 3, 4, self._ODRS[hz])

    @property
    def gyro_odr(self):
        """Current gyroscope Output Data Rate in Hz."""
        code = self.readBitField(QMI8658_CTRL3, 3, 4)
        return self._ODRS_REV.get(code)

    @gyro_odr.setter
    def gyro_odr(self, hz):
        if hz not in self._ODRS or hz in (128, 21, 11, 3):
            raise ValueError('Unsupported gyroscope ODR')
        self._write_bitfield_paused(QMI8658_CTRL3, 3, 4, self._ODRS[hz])

    def set_low_pass_filter(self, accel_en=True, accel_mode=0,
                            gyro_en=True, gyro_mode=0):
        """
        Configures internal digital Low-Pass Filters in CTRL5 (0x06).
        Cutoff frequencies as a percentage of ODR:
          Mode 0: 2.66% | Mode 1: 3.63% | Mode 2: 5.39% | Mode 3: 13.37%
        """
        if accel_mode not in range(4) or gyro_mode not in range(4):
            raise ValueError('LPF mode must be 0..3')
        value = (gyro_mode << 5) | (int(bool(gyro_en)) << 4)
        value |= (accel_mode << 1) | int(bool(accel_en))
        self._write_ctrl_paused(QMI8658_CTRL5, value)

    def configure_interrupts(self, int1_en=True, int2_en=False):
        """Enables or disables hardware interrupt output drivers INT1 and INT2 in CTRL1."""
        self.writeBit(QMI8658_CTRL1, 3, int1_en)
        self.writeBit(QMI8658_CTRL1, 4, int2_en)

    def enable_sensors(self, accel=True, gyro=True, ae=False, sys_hs=False):
        """
        Configures active sensor blocks in CTRL7 (0x08) while preserving syncSmpl (bit 7):
          - accel (bit 0): Accelerometer enable
          - gyro  (bit 1): Gyroscope enable
          - ae    (bit 3): AttitudeEngine DSP enable
          - sys_hs(bit 6): High-speed internal clock mode
        """
        value = self.readByte(QMI8658_CTRL7)
        value = (value & ~0x4B) | int(bool(accel))
        value |= int(bool(gyro)) << 1
        value |= int(bool(ae)) << 3
        value |= int(bool(sys_hs)) << 6
        self.writeByte(QMI8658_CTRL7, value)

    # =========================================================================
    # 3. CTRL9 M0+ Command Protocol & Hardware Calibration
    # =========================================================================

    def reset(self):
        """Issues soft reset (0xB0 -> 0x60) and waits t0 (150ms) for internal boot."""
        self.writeByte(QMI8658_RESET, QMI8658_RESET_VALUE)
        time.sleep_ms(150)
        self._sync_sample = False
        self._fifo_format = None
        self._orient_initialized = False

    def _exec_ctrl9(self, command, parameters=None, timeout_ms=500,
                    pause_sensors=True):
        """
        Executes a command on the QMI8658C's internal M0+ coprocessor via CTRL9:
          1. Optionally pauses active sensors in CTRL7 to prevent bus contention.
          2. Writes up to 8 parameter bytes into CAL1_L..CAL4_H (0x0B..0x12).
          3. Writes command opcode to CTRL9 (0x0A).
          4. Polls STATUS_INT.bit7 (CmdDone) until asserted.
          5. Acknowledges handshake by writing CMD_NOP (0x00) to CTRL9.
        """
        if parameters is not None and len(parameters) > 8:
            raise ValueError('CTRL9 mailbox maximum is 8 bytes')
        saved = self.readByte(QMI8658_CTRL7)
        if pause_sensors and saved != 0:
            self.writeByte(QMI8658_CTRL7, 0)
            time.sleep_ms(2)
        try:
            self.writeBit(QMI8658_CTRL8, 7, True)
            if parameters is not None:
                self.writeBytes(QMI8658_CAL1_L, parameters)
            self.writeByte(QMI8658_CTRL9, command)
            start = time.ticks_ms()
            while True:
                if self.readByte(QMI8658_STATUS_INT) & 0x80:
                    break
                if time.ticks_diff(time.ticks_ms(), start) >= timeout_ms:
                    raise OSError('CTRL9 command 0x%02X timeout' % command)
                time.sleep_ms(1)
            # Required Rev 0.9 handshake acknowledgement
            self.writeByte(QMI8658_CTRL9, QMI8658_CMD_NOP)
        finally:
            if pause_sensors and saved != 0:
                self.writeByte(QMI8658_CTRL7, saved)

    def set_sync_sample(self, enable=True):
        """
        Enables or disables hardware shadow-register locking (CTRL7.bit7 = syncSmpl).
        When enabled over I2C, internal AHB clock gating must be disabled first.
        Warning: While enabled, output registers remain locked until GZ_H (0x40) is read.
        """
        if enable:
            self._exec_ctrl9(QMI8658_CMD_AHB_CLOCK_GATING, b'\x01')
        self.writeBit(QMI8658_CTRL7, 7, enable)
        self._sync_sample = bool(enable)
        if not enable:
            self._exec_ctrl9(QMI8658_CMD_AHB_CLOCK_GATING, b'\x00')

    def set_accel_offset(self, ox_g=0.0, oy_g=0.0, oz_g=0.0):
        """Programs hardware 3-axis accelerometer delta offsets in g (signed 5.11 fixed-point)."""
        vals = (ox_g, oy_g, oz_g)
        if any(abs(v) > 15.999 for v in vals):
            raise ValueError('Accelerometer offset out of range (-16..+15.999 g)')
        payload = struct.pack('<hhh', *(int(v * 2048) for v in vals))
        self._exec_ctrl9(QMI8658_CMD_ACCEL_HOST_DELTA_OFFSET, payload)

    def set_gyro_offset(self, ox_dps=0.0, oy_dps=0.0, oz_dps=0.0):
        """Programs hardware 3-axis gyroscope delta offsets in deg/s (signed 11.5 fixed-point)."""
        vals = (ox_dps, oy_dps, oz_dps)
        if any(abs(v) > 1023.9 for v in vals):
            raise ValueError('Gyroscope offset out of range (-1024..+1023.9 dps)')
        payload = struct.pack('<hhh', *(int(v * 32) for v in vals))
        self._exec_ctrl9(QMI8658_CMD_GYRO_HOST_DELTA_OFFSET, payload)

    def calibrate_gyro_hardware(self):
        """
        Triggers on-chip M0+ Calibration-on-Demand (COD) for gyroscope zero-rate bias.
        Keep board completely stationary during execution. Returns COD_STATUS (0x00 = pass).
        """
        self._exec_ctrl9(QMI8658_CMD_ON_DEMAND_CALIBRATION,
                         timeout_ms=2000, pause_sensors=False)
        return self.readByte(QMI8658_COD_STATUS)

    def get_usid(self):
        """Copies and returns the 6-byte Unique Silicon ID from DVX_L..DVZ_H."""
        self._exec_ctrl9(QMI8658_CMD_COPY_USID)
        return (self.readBytes(QMI8658_DQW_L,3),self.readBytes(QMI8658_DVX_L, 6))

    # =========================================================================
    # 4. Zero-Allocation Sensor Data Reads
    # =========================================================================

    def data_ready(self):
        """
        Checks if fresh sensor data is ready:
          - When syncSmpl=True: checks STATUS_INT bits [1:0].
          - When syncSmpl=False: checks STATUS0 bits [3,1,0] (sDA, gDA, aDA).
        """
        if self._sync_sample:
            return bool(self.readByte(QMI8658_STATUS_INT) & 0x03)
        return bool(self.readByte(QMI8658_STATUS0) & 0x0B)

    def wait_data_ready(self, timeout_ms=1000):
        """Blocks until `data_ready()` returns True or raises OSError on timeout."""
        start = time.ticks_ms()
        while not self.data_ready():
            if time.ticks_diff(time.ticks_ms(), start) >= timeout_ms:
                raise OSError('QMI8658C data-ready timeout')
            time.sleep_ms(1)

    def _read_into(self, register, buffer):
        """Reads directly into a pre-allocated buffer (zero heap allocation)."""
        self.i2c.readfrom_mem_into(self.i2c_address, register, buffer)

    def read_accel(self):
        """Reads 3-axis linear acceleration (ax, ay, az) in g."""
        self._read_into(QMI8658_AX_L, self._buf6)
        ax, ay, az = struct.unpack('<hhh', self._buf6)
        s = self._accel_sens
        return (ax / s, ay / s, az / s)

    def read_gyro(self):
        """Reads 3-axis angular velocity (gx, gy, gz) in deg/s."""
        self._read_into(QMI8658_GX_L, self._buf6)
        gx, gy, gz = struct.unpack('<hhh', self._buf6)
        s = self._gyro_sens
        return (gx / s, gy / s, gz / s)

    def read_accel_gyro(self):
        """
        Atomic 12-byte burst read of Accel (g) and Gyro (deg/s) from 0x35..0x40.
        Reading GZ_H (0x40) automatically releases any syncSmpl shadow lock.
        """
        self._read_into(QMI8658_AX_L, self._buf12)
        ax, ay, az, gx, gy, gz = struct.unpack('<hhhhhh', self._buf12)
        sa = self._accel_sens
        sg = self._gyro_sens
        return ((ax / sa, ay / sa, az / sa),
                (gx / sg, gy / sg, gz / sg))

    def read_temp(self):
        """Reads internal silicon die temperature in degrees Celsius (Q8.8 -> 1/256 °C/LSB)."""
        self._read_into(QMI8658_TEMP_L, self._buf2)
        return struct.unpack('<h', self._buf2)[0] / 256.0

    def read_all(self):
        """
        Atomic 14-byte burst read from TEMP_L (0x33) through GZ_H (0x40).
        Returns (temp_c, (ax, ay, az), (gx, gy, gz)) in a single I2C transaction.
        """
        self._read_into(QMI8658_TEMP_L, self._buf14)
        raw_t, ax, ay, az, gx, gy, gz = struct.unpack('<hhhhhhh', self._buf14)
        sa = self._accel_sens
        sg = self._gyro_sens
        return (raw_t / 256.0,
                (ax / sa, ay / sa, az / sa),
                (gx / sg, gy / sg, gz / sg))

    def read_timestamp(self):
        """Reads the 24-bit monotonic internal sample counter (0x30..0x32)."""
        b = self.readBytes(QMI8658_TIMESTAMP_LOW, 3)
        return b[0] | (b[1] << 8) | (b[2] << 16)

    # =========================================================================
    # 5. Time-Invariant Complementary Filter Orientation Tracker
    # =========================================================================

    def calibrate_gyro(self, samples=100, timeout_ms=1000):
        """
        Measures stationary gyroscope zero-rate bias and initializes Roll & Pitch
        directly from the resting gravity vector (preventing startup filter ramp-up).
        """
        if not isinstance(samples, int) or samples < 1:
            raise ValueError('samples must be a positive integer')
        acc = [0.0] * 6
        for _ in range(samples):
            self.wait_data_ready(timeout_ms)
            a, g = self.read_accel_gyro()
            for j in range(3):
                acc[j] += a[j]
                acc[j + 3] += g[j]
            time.sleep_ms(2)
        self._gyro_bias = tuple(acc[j + 3] / samples for j in range(3))
        ax, ay, az = acc[:3]
        self._roll = math.degrees(math.atan2(ay, az))
        self._pitch = math.degrees(math.atan2(-ax, math.sqrt(ay * ay + az * az)))
        self._yaw = 0.0
        self._orient_initialized = True
        self._last_orient_us = time.ticks_us()
        return self._gyro_bias

    def get_orientation(self, tau=0.5, yaw_deadband_dps=0.5):
        """
        Computes fused 3D attitude (roll_deg, pitch_deg, yaw_deg) via a Complementary Filter.
        Uses time constant `tau` (`alpha = tau / (tau + dt)`) so filtering behavior stays
        consistent across varying loop intervals.
        Note: Because QMI8658C is a 6-axis IMU (no magnetometer), Roll and Pitch are
        gravity-stabilized while Yaw is relative gyro integration with a noise deadband.
        """
        if tau <= 0:
            raise ValueError('tau must be positive')
        now = time.ticks_us()
        dt = time.ticks_diff(now, self._last_orient_us) / 1000000.0
        self._last_orient_us = now

        a, g = self.read_accel_gyro()
        gx = g[0] - self._gyro_bias[0]
        gy = g[1] - self._gyro_bias[1]
        gz = g[2] - self._gyro_bias[2]

        # Tilt angles derived purely from gravity vector
        roll_a = math.degrees(math.atan2(a[1], a[2]))
        pitch_a = math.degrees(math.atan2(-a[0], math.sqrt(a[1] ** 2 + a[2] ** 2)))

        if not self._orient_initialized or dt <= 0 or dt > 0.5:
            self._roll, self._pitch = roll_a, pitch_a
            self._orient_initialized = True
        else:
            alpha = tau / (tau + dt)
            self._roll = alpha * (self._roll + gx * dt) + (1.0 - alpha) * roll_a
            self._pitch = alpha * (self._pitch + gy * dt) + (1.0 - alpha) * pitch_a
            if abs(gz) >= yaw_deadband_dps:
                self._yaw += gz * dt

        return (self._roll, self._pitch, self._yaw)

    # =========================================================================
    # 6. Hardware 1536-Byte FIFO Subsystem
    # =========================================================================

    def configure_fifo(self, mode='stream', size=64, watermark=32):
        """
        Configures the 1536-byte hardware sample FIFO:
          - mode: 'bypass' (disabled), 'fifo' (stop when full), 'stream' (ring buffer),
                  or 'stream_to_fifo'
          - size: watermark frame depth (16, 32, 64, or 128 samples)
          - watermark: interrupt threshold in ODR samples (0..255)
        """
        modes = {'bypass': 0, 'fifo': 1, 'stream': 2, 'stream_to_fifo': 3}
        sizes = {16: 0, 32: 1, 64: 2, 128: 3}
        if mode not in modes or size not in sizes:
            raise ValueError('Invalid FIFO mode/size')
        if not 0 <= watermark <= 255:
            raise ValueError('watermark must be 0..255')

        old = self.readByte(QMI8658_CTRL7)
        if self._sync_sample:
            self.set_sync_sample(False)
        self.writeByte(QMI8658_CTRL7, 0)
        try:
            self._exec_ctrl9(QMI8658_CMD_RST_FIFO, pause_sensors=False)
            self.writeByte(QMI8658_FIFO_WTM_TH, watermark)
            self.writeByte(QMI8658_FIFO_CTRL, (sizes[size] << 2) | modes[mode])
        finally:
            self.writeByte(QMI8658_CTRL7, old & ~0x80)
        self._fifo_format = (bool(old & 1), bool(old & 2))

    def fifo_status(self):
        """Returns a dictionary with current FIFO byte count and status flags."""
        s = self.readByte(QMI8658_FIFO_STATUS)
        low = self.readByte(QMI8658_FIFO_SMPL_CNT)
        return {
            'bytes': ((s & 3) << 8) | low,
            'full': bool(s & 0x80),
            'watermark': bool(s & 0x40),
            'overflow': bool(s & 0x20),
            'not_empty': bool(s & 0x10)
        }

    def read_fifo_raw(self):
        """Requests and drains all queued bytes from FIFO_DATA (0x17)."""
        status = self.fifo_status()
        count = status['bytes']
        if count == 0:
            return b''
        if status['overflow']:
            raise OSError('FIFO overflow; reset FIFO before reading')
        self._exec_ctrl9(QMI8658_CMD_REQ_FIFO, pause_sensors=False)
        try:
            return self.readBytes(QMI8658_FIFO_DATA, count)
        finally:
            # Clear FIFO read-mode bit (FIFO_CTRL.bit7) when burst completes
            self.writeBit(QMI8658_FIFO_CTRL, 7, False)

    def read_fifo(self):
        """Drains FIFO and unpacks frames into [((ax, ay, az), (gx, gy, gz)), ...]."""
        raw = self.read_fifo_raw()
        if not raw:
            return []
        c7 = self.readByte(QMI8658_CTRL7)
        a_on, g_on = bool(c7 & 1), bool(c7 & 2)
        sa, sg = self._accel_sens, self._gyro_sens
        samples = []
        if a_on and g_on:
            for i in range(0, len(raw) - 11, 12):
                ax, ay, az, gx, gy, gz = struct.unpack_from('<hhhhhh', raw, i)
                samples.append(((ax / sa, ay / sa, az / sa), (gx / sg, gy / sg, gz / sg)))
        elif a_on:
            for i in range(0, len(raw) - 5, 6):
                ax, ay, az = struct.unpack_from('<hhh', raw, i)
                samples.append(((ax / sa, ay / sa, az / sa), None))
        elif g_on:
            for i in range(0, len(raw) - 5, 6):
                gx, gy, gz = struct.unpack_from('<hhh', raw, i)
                samples.append((None, (gx / sg, gy / sg, gz / sg)))
        return samples

    # =========================================================================
    # 7. AttitudeEngine, Wake-on-Motion & Non-Destructive Self-Test
    # =========================================================================

    def enable_attitude_engine(self, ae_odr=32, motion_on_demand=False):
        """
        Configures the on-chip AttitudeEngine vector DSP (requires 1000 Hz Accel/Gyro ODR).
        Hardware Finding: Consumer silicon revision 0x7B (on WeMos S3 Mini Pro) asserts
        STATUS0.sDA at 1000 Hz ODR, but its internal ROM stub outputs static identity
        (1.0, 0.0, 0.0, 0.0). Use `get_orientation()` for host sensor fusion on 0x7B.
        """
        if ae_odr not in self._AE_ODRS:
            raise ValueError('AE ODR must be 1, 2, 4, 8, 16, 32 or 64 Hz')
        old = self.readByte(QMI8658_CTRL7)
        if self._sync_sample:
            self.set_sync_sample(False)
        self.writeByte(QMI8658_CTRL7, 0)
        try:
            self.accel_odr = 1000
            self.gyro_odr = 1000
            self.writeByte(QMI8658_CTRL6,
                           (0x80 if motion_on_demand else 0) | self._AE_ODRS[ae_odr])
        except Exception:
            self.writeByte(QMI8658_CTRL7, old & ~0x80)
            raise
        self.enable_sensors(accel=True, gyro=True, ae=True)

    def read_attitude_engine(self):
        """Reads 14 bytes (dQ quaternion, dV velocity) from 0x49..0x56."""
        if not (self.readByte(QMI8658_CTRL7) & 0x08):
            raise OSError('AttitudeEngine is not enabled')
        if self.readByte(QMI8658_CTRL6) & 0x80:
            self._exec_ctrl9(QMI8658_CMD_REQ_SDI, pause_sensors=False)
        self._read_into(QMI8658_DQW_L, self._buf14)
        v = struct.unpack('<hhhhhhh', self._buf14)
        return tuple(x / 16384.0 for x in v[:4]), tuple(x / 1024.0 for x in v[4:])

    def enable_wake_on_motion(self, threshold_mg=250, int_pin=1,
                              initial_high=False, blanking_samples=25):
        """
        Arms low-power Wake-on-Motion (WoM) at 21 Hz (~42 uA).
        Hardware Finding: On 0x7B silicon, WoM compares raw axis magnitude against
        CAL1_L (0..255 mg), so 1g (1000 mg) of static Earth gravity exceeds the 255 mg
        ceiling unless filtered via software delta detection (`|a[n] - a[n-1]|`).
        """
        if not 0 <= threshold_mg <= 255:
            raise ValueError('threshold_mg must be 0..255')
        if int_pin not in (1, 2) or not 0 <= blanking_samples <= 63:
            raise ValueError('Invalid interrupt pin or blanking count')
        old = self.readByte(QMI8658_CTRL7)
        if self._sync_sample:
            self.set_sync_sample(False)
        self.writeByte(QMI8658_CTRL7, 0)
        try:
            self.accel_odr = 21
            pin_code = (int(bool(initial_high)) << 1) | int(int_pin == 2)
            params = bytes((int(threshold_mg), (pin_code << 6) | blanking_samples))
            self._exec_ctrl9(QMI8658_CMD_WRITE_WOM_SETTING, params,
                             pause_sensors=False)
            self.enable_sensors(accel=True, gyro=False, ae=False)
        except Exception:
            self.writeByte(QMI8658_CTRL7, old & ~0x80)
            raise

    def self_test(self):
        """
        Runs electrostatic proof-mass deflection self-test on Accel (>200 mg) and
        Gyro (>300 dps), then issues a soft reset and restores all control registers
        so the M0+ DSP never stays latched in self-test oscillation.
        """
        saved_c1 = self.readByte(QMI8658_CTRL1)
        saved_c2 = self.readByte(QMI8658_CTRL2)
        saved_c3 = self.readByte(QMI8658_CTRL3)
        saved_c5 = self.readByte(QMI8658_CTRL5)
        saved_c7 = self.readByte(QMI8658_CTRL7)
        saved_c8 = self.readByte(QMI8658_CTRL8)

        self.writeByte(QMI8658_CTRL7, 0)
        time.sleep_ms(2)
        try:
            # 1. Accelerometer self-test: assert aST=1 (bit 7) at 1 kHz ODR (0x83)
            self.writeByte(QMI8658_CTRL2, 0x83)
            time.sleep_ms(50)
            self.writeByte(QMI8658_CTRL2, 0x03)
            time.sleep_ms(10)
            ax, ay, az = [abs(v) / 2048.0 * 1000.0
                          for v in struct.unpack('<hhh', self.readBytes(QMI8658_DVX_L, 6))]
            accel_ok = (ax > 200.0) and (ay > 200.0) and (az > 200.0)

            # 2. Gyroscope self-test: assert gST=1 (bit 7) at 1 kHz ODR (0x83)
            self.writeByte(QMI8658_CTRL3, 0x83)
            time.sleep_ms(100)
            self.writeByte(QMI8658_CTRL3, 0x03)
            time.sleep_ms(10)
            gx, gy, gz = [abs(v) / 16.0
                          for v in struct.unpack('<hhh', self.readBytes(QMI8658_DVX_L, 6))]
            gyro_ok = (gx > 300.0) and (gy > 300.0) and (gz > 300.0)
        finally:
            # Soft-reset M0+ DSP to clear electrostatic deflection state, then restore config
            self.reset()
            self.writeByte(QMI8658_CTRL1, saved_c1)
            self.writeByte(QMI8658_CTRL8, saved_c8)
            self.writeByte(QMI8658_CTRL2, saved_c2)
            self.writeByte(QMI8658_CTRL3, saved_c3)
            self.writeByte(QMI8658_CTRL5, saved_c5)
            self._accel_sens = 32768.0 / self.accel_scale
            self._gyro_sens = 32768.0 / self.gyro_scale
            self.writeByte(QMI8658_CTRL7, saved_c7)
            time.sleep_ms(20)  # Allow first clean post-reset conversion to settle

        return accel_ok, gyro_ok, (ax, ay, az), (gx, gy, gz)
