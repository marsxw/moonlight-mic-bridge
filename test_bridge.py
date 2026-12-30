"""Run on Ubuntu with /usr/bin/python3 -m unittest. No microphone necessary."""
import socket
import unittest
from unittest.mock import MagicMock, patch

from sender import Sender, active_stream
from wire import IDLE, PING, MAX_FRAME, read_frame, send_frame


class ProtocolTests(unittest.TestCase):
    def test_frames(self):
        a, b = socket.socketpair()
        with a, b:
            for frame in [PING, IDLE, bytes(960), bytes(MAX_FRAME)]:
                send_frame(a, frame)
                self.assertEqual(read_frame(b), frame)

    def test_incomplete(self):
        a, b = socket.socketpair()
        with a, b:
            a.sendall(b'\x00\x04\x00')
            a.shutdown(socket.SHUT_WR)
            with self.assertRaises(EOFError):
                read_frame(b)

    def test_invalid(self):
        for frame in [b'', b'X', bytes(3), bytes(MAX_FRAME + 2)]:
            a, b = socket.socketpair()
            with a, b:
                send_frame(a, frame)
                with self.assertRaises(ValueError):
                    read_frame(b)


class FocusTests(unittest.TestCase):
    def setUp(self):
        self.s = Sender.__new__(Sender)
        self.s.screen = MagicMock()
        self.s.cfg = dict(title='Office - Moonlight', key='Virtual77')
        self.s.mic = None
        self.s.bus = MagicMock()
        self.s.bus.call_sync.return_value.unpack.return_value = (False,)
        w = self.w = self.s.screen.get_active_window.return_value
        w.get_name.return_value = self.s.cfg['title']
        w.is_minimized.return_value = False
        w.is_active.return_value = True
        w.get_xid.return_value = 12
        w.get_pid.return_value = 333
        w.get_workspace.return_value.get_number.return_value = 4
        self.s.screen.get_active_workspace.return_value.get_number.return_value = 4
        self.stream = ('Sink Input #1\nCorked: no\napplication.process.binary = "moonlight"\n'
                       'application.process.id = "333"')
        self.source = 'alsa_input.mic'
        key = patch('sender.sp.run')
        self.key = key.start()
        self.key.return_value.returncode = 0
        self.addCleanup(key.stop)
        commands = patch('sender.run', side_effect=lambda *args: {
            'getwindowfocus': '12', 'sink-inputs': self.stream, 'get-default-source': self.source
        }[args[-1]])
        commands.start()
        self.addCleanup(commands.stop)

    def test_active(self):
        self.assertTrue(self.s.eligible())

    def test_other_workspace_with_key_still_down(self):
        self.s.screen.get_active_workspace.return_value.get_number.return_value = 3
        self.assertFalse(self.s.eligible())

    def test_other_window(self):
        self.w.get_name.return_value = 'Other - Moonlight'
        self.assertFalse(self.s.eligible())

    def test_lost_input_focus(self):
        self.w.get_xid.return_value = 99
        self.assertFalse(self.s.eligible())

    def test_lock(self):
        self.s.bus.call_sync.return_value.unpack.return_value = (True,)
        self.assertFalse(self.s.eligible())

    def test_key_released(self):
        self.key.return_value.returncode = 1
        self.assertFalse(self.s.eligible())

    def test_no_keymapper(self):
        self.s.cfg['key'] = None
        self.assertTrue(self.s.eligible())
        self.key.assert_not_called()

    def test_monitor(self):
        self.source = 'output.monitor'
        self.assertFalse(self.s.eligible())

    def test_other_stream(self):
        self.assertFalse(active_stream(self.stream, 33))
        self.assertFalse(active_stream(self.stream.replace('no', 'yes'), 333))


if __name__ == '__main__':
    unittest.main()
