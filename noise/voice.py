"""Expose an on-demand, local-only PulseAudio source for all desktop apps."""
import os
from pathlib import Path
import select
import signal
import subprocess as sp
import sys
import time

os.environ['LC_ALL'] = 'C'
ROOT = Path(__file__).resolve().parent
CLEAN = 'moonlight_rnnoise'
FIFO = Path(os.environ['XDG_RUNTIME_DIR']) / 'moonlight-rnnoise.pcm'


def pa(*args):
    return sp.check_output(['pactl', *args], timeout=4, text=True).strip()


def sources():
    return {fields[1]: fields for line in pa('list', 'short', 'sources').splitlines()
            if len(fields := line.split()) >= 4}


def module():
    for line in pa('list', 'short', 'modules').splitlines():
        fields = line.split()
        if (fields[1] == 'module-pipe-source' and 'source_name=' + CLEAN in fields
                and 'file=' + str(FIFO) in fields):
            return fields[0]
    return None


def input_name():
    return (ROOT / 'input.txt').read_text().strip()


def setup(raw):
    prior = pa('get-default-source')
    devices = sources()
    if raw not in devices or raw == CLEAN or raw.endswith('.monitor'):
        raise RuntimeError('Configured microphone unavailable')
    if not module():
        if CLEAN in devices:
            raise RuntimeError('Source name already in use')
        if FIFO.is_fifo() and not FIFO.is_symlink():
            FIFO.unlink()
        elif FIFO.exists() or FIFO.is_symlink():
            raise RuntimeError('Unexpected file at audio pipe path')
        pa('load-module', 'module-pipe-source', 'source_name=' + CLEAN, 'file=' + str(FIFO),
           'format=s16le', 'channels=1', 'channel_map=mono', 'rate=48000',
           'source_properties=device.description=Clear_Mic_RNNoise')
        if pa('get-source-mute', raw) == 'Mute: yes':
            pa('set-source-mute', CLEAN, '1')
        if prior in (raw, CLEAN):
            pa('set-default-source', CLEAN)
        elif pa('get-default-source') == CLEAN:
            pa('set-default-source', prior)
    os.chmod(FIFO, 0o600)


def remove():
    mod = module()
    if mod:
        raw = input_name()
        if pa('get-default-source') == CLEAN and raw in sources():
            if pa('get-source-mute', CLEAN) == 'Mute: yes':
                pa('set-source-mute', raw, '1')
            pa('set-default-source', raw)
        pa('unload-module', mod)


class Stream:
    def __init__(self, raw):
        self.raw = raw
        self.audio = None
        self.data = bytearray()

    def start(self):
        if not self.audio:
            self.voice = Voice()
            self.audio = sp.Popen([
                'parec', '--raw', '--format=s16le', '--channels=1', '--rate=48000',
                '--latency-msec=25', '--process-time-msec=10', '--client-name=ClearMic-RNNoise',
                '--stream-name=Voice filter input', '-d', self.raw
            ], stdin=sp.DEVNULL, stdout=sp.PIPE, bufsize=0)

    def stop(self):
        if self.audio:
            p, self.audio = self.audio, None
            p.terminate()
            try:
                p.wait(timeout=.4)
            except sp.TimeoutExpired:
                p.kill()
                p.wait()
            p.stdout.close()
            self.voice.close()
            self.data.clear()

    def process(self, fd):
        block = os.read(self.audio.stdout.fileno(), FRAME_BYTES * 5)
        if not block:
            raise RuntimeError('Audio source closed')
        self.data.extend(block)
        while len(self.data) >= FRAME_BYTES:
            out = self.voice.process(self.data[:FRAME_BYTES])
            del self.data[:FRAME_BYTES]
            try:
                os.write(fd, out)
            except BlockingIOError:
                pass  # Drop stale frames if the reader is suspended.


def main():
    raw = input_name()
    setup(raw)
    fd = os.open(FIFO, os.O_WRONLY | os.O_NONBLOCK)
    stream = Stream(raw)
    events = sp.Popen(['pactl', 'subscribe'], stdout=sp.PIPE, bufsize=0)
    due = 0
    try:
        while True:
            if time.monotonic() >= due:
                devices = sources()
                if raw not in devices or CLEAN not in devices:
                    raise RuntimeError('Microphone disconnected')
                if devices[CLEAN][-1] == 'RUNNING' and pa('get-source-mute', CLEAN) == 'Mute: no':
                    stream.start()
                else:
                    stream.stop()
                due = time.monotonic() + 3
            watch = [events.stdout]
            if stream.audio:
                watch.append(stream.audio.stdout)
            ready, _, _ = select.select(watch, [], [], max(0, due - time.monotonic()))
            if events.stdout in ready:
                data = os.read(events.stdout.fileno(), 8192)
                if not data:
                    raise RuntimeError('PulseAudio disconnected')
                if b'on source' in data or b'on module' in data:
                    due = min(due, time.monotonic() + .025)
            if stream.audio and stream.audio.stdout in ready:
                stream.process(fd)
    finally:
        stream.stop()
        events.terminate()
        events.wait(timeout=1)
        os.close(fd)


if __name__ == '__main__':
    if sys.argv[1:] == ['--remove']:
        remove()
    else:
        from denoise import FRAME_BYTES, Voice
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        main()
