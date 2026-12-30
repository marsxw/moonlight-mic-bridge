"""48 kHz mono PCM filter. One RNNoise context per recording session."""
from collections import deque
import ctypes as ct
from pathlib import Path

import numpy as np

SAMPLES = 480                       # 10 ms
FRAME_BYTES = SAMPLES * 2
LOOKAHEAD = 7                       # 70 ms of pre-roll
HOLD = 34                           # 340 ms after the last voice detection
THRESHOLD = 0.65
LIB = ct.CDLL(str(Path(__file__).resolve().with_name('librnnoise.so')))
LIB.rnnoise_create.argtypes = [ct.c_void_p]
LIB.rnnoise_create.restype = ct.c_void_p
LIB.rnnoise_destroy.argtypes = [ct.c_void_p]
LIB.rnnoise_destroy.restype = None
FLOAT_PTR = ct.POINTER(ct.c_float)
LIB.rnnoise_process_frame.argtypes = [ct.c_void_p, FLOAT_PTR, FLOAT_PTR]
LIB.rnnoise_process_frame.restype = ct.c_float
if LIB.rnnoise_get_frame_size() != SAMPLES:
    raise RuntimeError('Incompatible RNNoise frame size')


class Voice:
    def __init__(self):
        self.ctx = LIB.rnnoise_create(None)
        if not self.ctx:
            raise MemoryError('RNNoise initialization failed')
        self.buf = deque()
        self.peak = 1400.
        self.level = 2.
        self.hold = self.score = 0
        self.gain = 0.
        self.ramp = np.linspace(0, 1, SAMPLES, dtype=np.float32)

    def close(self):
        if self.ctx:
            LIB.rnnoise_destroy(self.ctx)
            self.ctx = None

    def process(self, block):
        if not self.ctx or len(block) != FRAME_BYTES:
            raise ValueError('Expected one 10 ms frame and a live context')
        mic = np.frombuffer(block, dtype='<i2').astype(np.float32)
        clean = np.empty_like(mic)
        prob = LIB.rnnoise_process_frame(
            self.ctx, clean.ctypes.data_as(FLOAT_PTR), mic.ctypes.data_as(FLOAT_PTR))
        return self.gate(clean, prob)

    def gate(self, clean, prob):
        self.buf.append(clean)
        self.peak = max(float(np.max(np.abs(clean))), self.peak * .994)
        self.score = max(0, min(4, self.score + (1 if prob > THRESHOLD else -1)))
        if self.score >= 2 and self.peak > 48:
            self.hold = HOLD
        elif self.hold > 0:
            self.hold -= 1

        voice = self.buf.popleft() if len(self.buf) > LOOKAHEAD else np.zeros_like(clean)
        target = 1. if self.hold else 0.
        step = 1. if target > self.gain else .17
        end = self.gain + (target - self.gain) * step
        if end < .001:
            end = 0.

        # Attenuate before a loud syllable. Never raise gain on low-confidence frames.
        desired = min(8., 13000. / max(1., self.peak))
        if prob < THRESHOLD and desired > self.level:
            desired = self.level
        level = self.level + (desired - self.level) * (.60 if desired < self.level else .18)
        out = voice * (self.gain + (end - self.gain) * self.ramp)
        out *= self.level + (level - self.level) * self.ramp
        self.level, self.gain = level, end
        return np.clip(out, -32767, 32767).astype('<i2').tobytes()
