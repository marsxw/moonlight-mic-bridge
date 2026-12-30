"""Point PYTHONPATH at a build directory containing denoise.py and librnnoise.so."""
import unittest

import numpy as np

from denoise import FRAME_BYTES, SAMPLES, Voice


class NoiseTests(unittest.TestCase):
    def setUp(self):
        self.voice = Voice()
        self.addCleanup(self.voice.close)

    def test_silence(self):
        for _ in range(20):
            self.assertEqual(self.voice.process(bytes(FRAME_BYTES)), bytes(FRAME_BYTES))

    def test_invalid_frame(self):
        with self.assertRaises(ValueError):
            self.voice.process(b'\0\0')

    def test_gate_and_tail(self):
        block = np.full(SAMPLES, 2000., dtype=np.float32)
        frames = [self.voice.gate(block, 1.) for _ in range(10)]
        self.assertFalse(any(b''.join(frames[:7])))
        self.assertTrue(any(frames[7]))
        self.assertTrue(any(self.voice.gate(block, 0.)))
        for _ in range(100):
            end = self.voice.gate(block, 0.)
        self.assertEqual(end, bytes(FRAME_BYTES))

    def test_one_spike_does_not_open_gate(self):
        block = np.full(SAMPLES, 1000., dtype=np.float32)
        for probability in [0., 1.] + [0.] * 15:
            self.assertEqual(self.voice.gate(block, probability), bytes(FRAME_BYTES))


if __name__ == '__main__':
    unittest.main()
