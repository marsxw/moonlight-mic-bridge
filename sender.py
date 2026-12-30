"""Ubuntu GNOME/X11 sender. One authenticated Windows receiver per profile."""
import hmac
import json
import os
from pathlib import Path
import select
import socket
import ssl
import subprocess as sp
import sys
import time

import gi
gi.require_version('Gdk', '3.0')
gi.require_version('Wnck', '3.0')
from gi.repository import Gio, GLib, Wnck
from wire import HELLO, IDLE, MAX_FRAME, PING, RATE, recv_exact, send_frame

os.environ['LC_ALL'] = 'C'


def run(*args):
    return sp.check_output(args, stdin=sp.DEVNULL, timeout=.4, text=True).strip()


def active_stream(streams, pid):
    return any('application.process.binary = "moonlight"' in s and
               f'application.process.id = "{pid}"' in s and 'Corked: no' in s
               for s in streams.split('Sink Input #'))


class Sender:
    def __init__(self, folder):
        self.cfg = json.loads((folder / 'settings.json').read_text())
        pair = json.loads((folder / 'pair.json').read_text())
        self.answer = HELLO + pair['token'].encode('ascii')
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        self.ctx.load_cert_chain(folder / 'cert.pem', folder / 'key.pem')
        self.conn = self.mic = self.reader = None
        self.last_check = self.last_ack = 0
        self.source = None
        self.pid = None
        self.screen = Wnck.Screen.get_default()
        self.screen.force_update()
        for event in ('active-window-changed', 'active-workspace-changed'):
            self.screen.connect(event, lambda *_: self.stop())
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.bus.signal_subscribe('org.gnome.ScreenSaver', 'org.gnome.ScreenSaver',
                                  'ActiveChanged', '/org/gnome/ScreenSaver', None,
                                  Gio.DBusSignalFlags.NONE, lambda *_: self.stop())
        self.listener = socket.create_server((pair['host'], pair['port']), backlog=4)
        GLib.io_add_watch(self.listener.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self.accept)
        GLib.timeout_add(180, self.check)
        GLib.timeout_add(650, self.ping)

    def accept(self, *_):
        sock, addr = self.listener.accept()
        if self.conn or addr[0] != self.cfg['windows']:
            sock.close()
            return True
        try:
            sock.settimeout(2)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 16384)
            sock = self.ctx.wrap_socket(sock, server_side=True)
            if not hmac.compare_digest(recv_exact(sock, len(self.answer)), self.answer):
                sock.close()
                return True
            sock.settimeout(.25)
            self.conn = sock
            self.last_ack = time.monotonic()
            self.send(IDLE)
        except (OSError, EOFError):
            sock.close()
        return True

    def disconnect(self):
        if self.conn:
            self.conn.close()
            self.conn = None
        self.stop()

    def send(self, data):
        if self.conn:
            try:
                send_frame(self.conn, data)
            except OSError:
                self.disconnect()

    def ping(self):
        if self.conn:
            try:
                if self.conn.pending() or select.select([self.conn], [], [], 0)[0]:
                    ack = self.conn.recv(128)
                    if not ack or ack.strip(b'+'):
                        raise EOFError
                    self.last_ack = time.monotonic()
                if time.monotonic() - self.last_ack > 2.5:
                    raise EOFError
                self.send(PING)
            except (OSError, EOFError):
                self.disconnect()
        return True

    def stop(self):
        if self.reader is not None:
            GLib.source_remove(self.reader)
            self.reader = None
        if self.mic is not None:
            mic, self.mic = self.mic, None
            if mic.poll() is None:
                mic.terminate()
                try:
                    mic.wait(timeout=.15)
                except sp.TimeoutExpired:
                    mic.kill()
                    mic.wait()
            mic.stdout.close()
            self.send(IDLE)

    def output(self, fd, _cond):
        data = os.read(fd, MAX_FRAME)
        if not data or len(data) % 2:
            self.reader = None
            self.stop()
            return False
        self.send(data)
        return bool(self.mic)

    def eligible(self):
        w = self.screen.get_active_window()
        desk = self.screen.get_active_workspace()
        if not w or not desk or w.get_name() != self.cfg['title'] or w.is_minimized() or not w.is_active():
            return False
        if not w.get_workspace() or w.get_workspace().get_number() != desk.get_number():
            return False
        key = self.cfg['key']
        if key and sp.run(['keymapperctl', '--is-pressed', key], timeout=.3,
                          stdout=sp.DEVNULL, stdin=sp.DEVNULL).returncode:
            return False
        if int(run('xdotool', 'getwindowfocus')) != w.get_xid():
            return False
        if self.bus.call_sync('org.gnome.ScreenSaver', '/org/gnome/ScreenSaver',
                              'org.gnome.ScreenSaver', 'GetActive', None, None,
                              Gio.DBusCallFlags.NONE, 300, None).unpack() != (False,):
            return False
        now = time.monotonic()
        if not self.mic or now - self.last_check >= 1 or self.pid != w.get_pid():
            if not active_stream(run('pactl', 'list', 'sink-inputs'), w.get_pid()):
                return False
            source = run('pactl', 'get-default-source')
            if not source or source.endswith('.monitor') or (self.mic and source != self.source):
                return False
            self.last_check, self.pid, self.source = now, w.get_pid(), source
        return True

    def check(self):
        if not self.conn:
            return True
        try:
            if not self.eligible():
                self.stop()
            elif not self.mic:
                self.mic = sp.Popen(['parec', '--raw', '--format=s16le', '--channels=1',
                                     f'--rate={RATE}', '--latency-msec=30', '--process-time-msec=10',
                                     '--client-name=MoonlightMicBridge', '--stream-name=Windows microphone',
                                     '--device=' + self.source], stdin=sp.DEVNULL, stdout=sp.PIPE, bufsize=0)
                self.reader = GLib.io_add_watch(self.mic.stdout.fileno(), GLib.PRIORITY_DEFAULT,
                                                GLib.IO_IN | GLib.IO_HUP, self.output)
        except Exception as exc:
            self.stop()
            print('Capture unavailable:', type(exc).__name__, flush=True)
        return True


if __name__ == '__main__':
    if os.environ.get('XDG_SESSION_TYPE') == 'wayland':
        sys.exit('Use Ubuntu on Xorg')
    sender = Sender(Path(sys.argv[1]))
    try:
        GLib.MainLoop().run()
    finally:
        sender.disconnect()
