"""Configure one user service and generate a private receiver pairing file."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess as sp
import sys
import tempfile

from wire import validate

BASE = Path.home() / '.local/share/moonlight-mic-bridge'
UNITS = Path.home() / '.config/systemd/user'


def systemctl(*args):
    sp.run(['systemctl', '--user', *args], check=True)


def detect_title():
    if not os.getenv('DISPLAY'):
        sys.exit('请在 Ubuntu 图形桌面的终端运行，或指定 --title。')
    lines = sp.check_output(['wmctrl', '-lx'], text=True).splitlines()
    titles = set()
    for line in lines:
        fields = line.split(None, 4)
        if len(fields) == 5 and 'moonlight' in fields[2].lower() and fields[4].endswith(' - Moonlight'):
            titles.add(fields[4])
    if len(titles) != 1:
        sys.exit('请打开一个 Moonlight 串流窗口，或用 --title 指定完整窗口标题。')
    return titles.pop()


def install(args, folder, unit):
    if os.geteuid() == 0:
        sys.exit('使用当前桌面用户运行，不要用 sudo。')
    if os.getenv('XDG_SESSION_TYPE') == 'wayland':
        sys.exit('请选择 Ubuntu on Xorg 会话。')
    for cmd in ['openssl', 'wmctrl', 'xdotool', 'pactl', 'parec'] + (['keymapperctl'] if args.key else []):
        if not shutil.which(cmd):
            sys.exit('Missing: ' + cmd)
    import gi
    gi.require_version('Wnck', '3.0')
    if not args.windows:
        sys.exit('请用 --windows 指定 Windows 的局域网 IPv4。')
    if args.key and not re.fullmatch(r'Virtual(?:[0-9]|[1-9]\d|1\d\d|2[0-4]\d|25[0-5])', args.key):
        sys.exit('Use Virtual0 to Virtual255')
    if folder.exists() and not args.replace:
        sys.exit('此配置已存在。重新配对请添加 --replace，或使用另一个 --profile 和 --port。')
    title = args.title or detect_title()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
        route.connect((str(args.windows), args.port))
        host = route.getsockname()[0]
    if ipaddress.ip_address(host).is_loopback or args.windows.is_multicast or args.windows.is_unspecified:
        sys.exit('请提供可直连的 Windows 局域网 IPv4。')
    BASE.mkdir(parents=True, exist_ok=True)
    UNITS.mkdir(parents=True, exist_ok=True)
    for path in BASE.glob('*/pair.json'):
        if path.parent != folder and json.loads(path.read_text())['port'] == args.port:
            sys.exit('端口已用于其他配置，请用 --port 选择不同端口。')
    with tempfile.TemporaryDirectory(dir=BASE) as tmp:
        stage = Path(tmp)
        sp.run(['openssl', 'req', '-new', '-x509', '-nodes', '-newkey', 'rsa:3072',
                '-days', '825', '-subj', '/CN=Moonlight Mic Bridge',
                '-addext', 'subjectAltName=IP:' + host, '-addext', 'extendedKeyUsage=serverAuth',
                '-keyout', str(stage/'key.pem'), '-out', str(stage/'cert.pem')],
               check=True, stderr=sp.PIPE)
        pair = dict(version=1, host=host, port=args.port, certificate=(stage/'cert.pem').read_text(),
                    token=secrets.token_hex(32))
        validate(pair)
        (stage/'pair.json').write_text(json.dumps(pair))
        (stage/'settings.json').write_text(json.dumps(dict(windows=str(args.windows), title=title, key=args.key)))
        for name in ['sender.py', 'wire.py']:
            shutil.copyfile(Path(__file__).with_name(name), stage/name)
        folder.mkdir(exist_ok=True, mode=0o700)
        if unit.exists():
            systemctl('stop', unit.name)
        for file in stage.iterdir():
            os.replace(file, folder / file.name)
    path = '%h/.local/share/moonlight-mic-bridge/' + args.profile
    unit.write_text(f"""[Unit]
Description=Moonlight Mic Bridge ({args.profile})
PartOf=graphical-session.target
After=graphical-session-pre.target
StartLimitIntervalSec=0

[Service]
ExecStart=/usr/bin/python3 "{path}/sender.py" "{path}"
Environment=PYTHONDONTWRITEBYTECODE=1
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
UMask=0077

[Install]
WantedBy=graphical-session.target
""")
    systemctl('daemon-reload')
    systemctl('enable', '--now', unit.name)
    print(f'窗口  {title}\n监听  {host}:{args.port}  仅允许 {args.windows}')
    print('配对文件（保密）  ' + str(folder/'pair.json'))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('--windows', type=ipaddress.IPv4Address)
    parser.add_argument('--port', type=int, default=48621)
    parser.add_argument('--profile', default='default')
    parser.add_argument('--title')
    parser.add_argument('--key')
    parser.add_argument('--replace', action='store_true')
    parser.add_argument('--uninstall', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch('[a-zA-Z0-9_-]{1,40}', args.profile) or not 1024 <= args.port <= 65535:
        parser.error('Invalid profile or port')
    folder = BASE / args.profile
    unit = UNITS / f'moonlight-mic-{args.profile}.service'
    if args.uninstall:
        if unit.exists():
            systemctl('disable', '--now', unit.name)
            unit.unlink()
            systemctl('daemon-reload')
        for name in ['pair.json', 'settings.json', 'cert.pem', 'key.pem', 'wire.py', 'sender.py']:
            (folder / name).unlink(missing_ok=True)
        if folder.exists() and not any(folder.iterdir()):
            folder.rmdir()
    else:
        install(args, folder, unit)


if __name__ == '__main__':
    main()
