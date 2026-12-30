"""Control panel and single-instance Windows receiver for Moonlight Mic Bridge."""
import argparse
import array
import filecmp
import json
import msvcrt
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import winreg

from wire import HELLO, IDLE, PING, RATE, read_frame, validate

NAME = 'MoonlightMicBridge'
ROOT = Path(os.environ['LOCALAPPDATA']) / NAME
APP = ROOT / (NAME + '.exe')
CONFIG = ROOT / 'pair.json'
PAUSED = ROOT / 'paused'
STATE = ROOT / 'status.txt'
RUN = r'Software\Microsoft\Windows\CurrentVersion\Run'
SUNSHINE = Path(os.environ['ProgramFiles']) / 'Sunshine/config/sunshine.log'
ROOT.mkdir(exist_ok=True)


def write_atomic(path, data):
    tmp = path.with_suffix('.' + str(os.getpid()) + '.tmp')
    tmp.write_text(data, encoding='utf-8')
    os.replace(tmp, path)


def report(text):
    try:
        write_atomic(STATE, text)
    except OSError:
        pass


def start():
    args = [str(APP)] if APP.exists() else [sys.executable, str(Path(__file__).resolve())]
    subprocess.Popen(args + ['--background'], creationflags=subprocess.CREATE_NO_WINDOW,
                     env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1'), cwd=ROOT)


def install(path):
    pair = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    validate(pair)
    if getattr(sys, 'frozen', False):
        if not APP.exists() or not filecmp.cmp(sys.executable, APP, shallow=False):
            tmp = ROOT / 'update.tmp'
            shutil.copyfile(sys.executable, tmp)
            os.replace(tmp, APP)
        cmd = [str(APP), '--background']
    else:
        cmd = [str(Path(sys.executable).with_name('pythonw.exe')),
               str(Path(__file__).resolve()), '--background']
    write_atomic(CONFIG, json.dumps(pair))
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as key:
        winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(cmd))
    PAUSED.unlink(missing_ok=True)
    start()


def uninstall():
    PAUSED.touch()
    CONFIG.unlink(missing_ok=True)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as key:
        try:
            winreg.DeleteValue(key, NAME)
        except FileNotFoundError:
            pass


def sunshine():
    # Standalone/portable hosts can rely on the checks on the Ubuntu side.
    if not SUNSHINE.exists():
        return True
    with SUNSHINE.open('rb') as f:
        f.seek(max(0, os.fstat(f.fileno()).st_size - 1048576))
        data = f.read()
    return data.rfind(b'CLIENT CONNECTED') > data.rfind(b'CLIENT DISCONNECTED')


def audio_stream():
    import sounddevice as sd
    if 'VB-Audio' in sd.query_devices(kind='output')['name']:
        raise RuntimeError('请先把默认扬声器切回正常音箱或耳机，再重新启动接收端')
    sd.query_devices('CABLE Output WASAPI', 'input')
    return sd.RawOutputStream(device='CABLE Input WASAPI', samplerate=RATE,
                              channels=2, dtype='int16', latency=.04,
                              extra_settings=sd.WasapiSettings(auto_convert=True))


def receive(conn, stamp):
    stream = None
    last = ''
    check = 0
    try:
        while True:
            if time.monotonic() >= check:
                if (PAUSED.exists() or not CONFIG.exists() or
                        CONFIG.stat().st_mtime_ns != stamp or not sunshine()):
                    return
                check = time.monotonic() + .4
            data = read_frame(conn)
            if data == IDLE or data == PING:
                if data == IDLE and stream:
                    stream.abort()
                    stream.close()
                    stream = None
                conn.sendall(b'+')
            else:
                if stream is None:
                    stream = audio_stream()
                    stream.start()
                mono = array.array('h', data)
                stereo = array.array('h', [0]) * (2 * len(mono))
                stereo[::2] = mono
                stereo[1::2] = mono
                stream.write(stereo.tobytes())
            label = '正在转发麦克风' if stream else '已连接，等待 Moonlight 获得焦点'
            if last != label:
                report(label)
                last = label
    finally:
        if stream:
            stream.abort()
            stream.close()


def worker():
    lock = (ROOT / 'receiver.lock').open('a+b')
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return
    while CONFIG.exists() and not PAUSED.exists():
        try:
            if not sunshine():
                report('等待 Sunshine 串流连接')
                time.sleep(1)
                continue
            stamp = CONFIG.stat().st_mtime_ns
            pair = json.loads(CONFIG.read_text(encoding='utf-8'))
            ctx = validate(pair)
            # Check playback routing before authorizing capture.
            test = audio_stream()
            test.close()
            with socket.create_connection((pair['host'], pair['port']), 3) as sock:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                with ctx.wrap_socket(sock, server_hostname=pair['host']) as conn:
                    conn.sendall(HELLO + pair['token'].encode('ascii'))
                    receive(conn, stamp)
        except Exception as exc:
            report('重试中 · ' + str(exc)[:135])
            time.sleep(2)
    report('已暂停' if CONFIG.exists() else '未配对')


def panel():
    import tkinter as tk
    from tkinter import filedialog, messagebox
    root = tk.Tk()
    root.title('Moonlight Mic Bridge')
    root.configure(bg='#f3f6fa')
    root.resizable(False, False)
    font = ('Microsoft YaHei UI', 10)
    card = tk.Frame(root, bg='white', padx=24, pady=22)
    card.pack(padx=18, pady=18)
    tk.Label(card, text='Moonlight Mic Bridge', font=('Segoe UI', 17, 'bold'),
             fg='#112746', bg='white').pack(anchor='w')
    tk.Label(card, text='Ubuntu  →  Windows     /     TCP + TLS', bg='white',
             fg='#52667c', font=('Segoe UI', 10)).pack(anchor='w')
    status = tk.Label(card, width=44, height=4, anchor='w', justify='left',
                      wraplength=380, bg='white', fg='#006b60', font=font)
    status.pack(pady=5)

    def refresh():
        try:
            text = STATE.read_text(encoding='utf8') if STATE.exists() else '正在连接'
            if not CONFIG.exists():
                text = '请导入 Ubuntu 生成的配对文件'
            elif PAUSED.exists():
                text = '已暂停'
            status.config(text=text)
        except OSError:
            pass
        root.after(700, refresh)

    def pair():
        path = filedialog.askopenfilename(title='选择可信的 Ubuntu 配对文件',
                                           filetypes=[('Pairing file', '*.json')])
        if path:
            try:
                install(path)
            except Exception as exc:
                messagebox.showerror('配对失败', str(exc))

    def resume():
        if CONFIG.exists():
            PAUSED.unlink(missing_ok=True)
            start()
        else:
            pair()

    def remove():
        if messagebox.askyesno('取消配对', '停止转发、删除本机配对并关闭登录自启？'):
            uninstall()

    row = tk.Frame(card, bg='white')
    row.pack(fill='x')
    for title, action, color in [('导入配对', pair, '#1864bd'), ('暂停', PAUSED.touch, '#334965'),
                                 ('恢复', resume, '#00776b'), ('取消配对', remove, '#536275')]:
        tk.Button(row, text=title, command=action, bg=color, fg='white', relief='flat',
                  font=font, width=9, pady=6, cursor='hand2').pack(side='left', padx=3)
    tk.Label(card, text='录音设备选 CABLE Output。关闭面板后继续在后台运行。',
             font=('Microsoft YaHei UI', 9), bg='white', fg='#52667c').pack(anchor='w', pady=(20, 0))
    refresh()
    root.mainloop()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--install')
    for option in ('background', 'pause', 'resume', 'unpair'):
        mode.add_argument('--' + option, action='store_true')
    args = parser.parse_args()
    if args.background:
        worker()
    elif args.install:
        install(args.install)
    elif args.pause:
        PAUSED.touch()
    elif args.resume:
        PAUSED.unlink(missing_ok=True)
        start()
    elif args.unpair:
        uninstall()
    else:
        panel()
