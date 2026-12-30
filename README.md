# Moonlight Mic Bridge

Ubuntu 通过 Moonlight 远程使用 Windows 时，把 Ubuntu 麦克风送进 Windows 的录音设备。只有指定的串流窗口处于当前工作区、获得输入焦点且系统未锁屏时，才启动采集。切到另一个桌面或同桌面的其他窗口时，Ubuntu 会退出 `parec`，回到串流窗口后自动恢复。

[下载两端安装包](https://github.com/marsxw/moonlight-mic-bridge/releases/latest) · [下载配套源码](https://github.com/marsxw/moonlight-mic-bridge/archive/refs/tags/v1.1.0.zip) · [麦克风降噪](#麦克风降噪) · [迁移到第二台电脑](#迁移到第二台电脑)

```text
Ubuntu · GNOME/Xorg                                  Windows x64
Moonlight       <─────── 画面和系统声音 ────────────── Sunshine
麦克风 → parec  ──────── TLS / TCP ────────────────→ CABLE Input
                                                         ↓
                                              CABLE Output → 会议或语音输入
```

**不依赖 SSH。** Windows 主动连接 Ubuntu 的 TCP 端口，音频沿这条连接从 Ubuntu 传向 Windows。Windows 无需开放入站端口。两台机器需要能在局域网或可信虚拟局域网中直接通信。请勿把端口映射到公网。

## 适用环境

- 发送端为 Ubuntu 的 GNOME **Xorg/X11** 桌面，使用 PulseAudio 或兼容的 PipeWire-Pulse。使用 GNOME 锁屏接口。Wayland、KDE、macOS 和手机端尚不支持。
- 接收端为 Windows 11 x64，配合 [VB-CABLE](https://vb-audio.com/Cable/) 和 Sunshine。打包版已经带有 Python 运行时，驱动需另行安装。
- 已在 Ubuntu 22.04、Moonlight Qt 6.2.0、Windows 11 上实测。[houmain/keymapper](https://github.com/houmain/keymapper) 为可选增强。
- 音频为 48 kHz、16 位单声道 PCM，约 0.77 Mbps 加协议开销。接收端复制为双声道写入虚拟声卡。音频不落盘，无需云端中转。原生 PulseAudio 可选装本地 RNNoise 降噪和语音检测。

## 安装和配对

### 1. 在 Windows 准备声音设备

1. 打开 [VB-CABLE 官网](https://vb-audio.com/Cable/)，下载并解压 Windows 驱动。以管理员身份运行 `VBCABLE_Setup_x64.exe`，点击 **Install Driver**。请按驱动说明重启，远程操作时提前安排好重新连接的方式。
2. 在「设置 → 系统 → 声音」将**输出**设回原来的扬声器、耳机或 S/PDIF。不要把 `CABLE Input` 设为系统默认播放设备，否则系统声音可能回传。
3. 将**输入**或会议软件里的麦克风设为 **CABLE Output (VB-Audio Virtual Cable)**。确保 Windows 隐私设置允许相应应用使用麦克风。
4. 在 Windows 运行 `ipconfig`，找到 Ubuntu 可以直连的 Windows IPv4。以下用 `192.168.1.50` 举例，请替换为实际地址。推荐在路由器为两台电脑保留固定地址。

### 2. 在 Ubuntu 安装发送端

在 Ubuntu 图形桌面的终端执行 `echo "$XDG_SESSION_TYPE"`，应显示 `x11`。如果显示 `wayland`，请保存工作，注销后在登录界面的齿轮菜单选择 **Ubuntu on Xorg**。

```bash
sudo apt update
sudo apt install -y git openssl python3 python3-gi gir1.2-wnck-3.0 pulseaudio-utils xdotool wmctrl
git clone https://github.com/marsxw/moonlight-mic-bridge.git
cd moonlight-mic-bridge
```

也可以直接解压源码 ZIP 并进入目录，无需安装 Git。先用 Moonlight 连接 Windows，保持串流，切到 Ubuntu 终端运行以下命令。安装脚本使用当前桌面用户运行，无需 sudo。

```bash
/usr/bin/python3 setup_ubuntu.py --windows 192.168.1.50
```

脚本根据路由自动选择 Ubuntu 的监听 IPv4，识别唯一的串流窗口标题，生成独立证书和随机配对凭据，安装并启动用户级 systemd 服务。若有多个串流窗口，运行 `wmctrl -lx | grep -i moonlight`，然后用 `--title 'Office - Moonlight'` 指定完整标题。标题要与实际窗口完全一致。

默认端口为 `48621/tcp`。如果 Ubuntu 启用了 UFW 且连接受阻，只对指定 Windows 地址放行对应端口，例如：

```bash
sudo ufw allow from 192.168.1.50 to any port 48621 proto tcp
```

### 3. 配对 Windows 接收端

安装时会输出一个私有配对文件的位置，默认路径如下。

```text
~/.local/share/moonlight-mic-bridge/default/pair.json
```

1. 用 U 盘或可信的文件传输方式把 **pair.json** 带到对应 Windows 电脑。不要发送 `key.pem`，不要把配对文件贴进 Issue 或提交到 Git。
2. 在 [Releases](https://github.com/marsxw/moonlight-mic-bridge/releases/latest) 下载 Windows x64 ZIP，解压后双击 `MoonlightMicBridge.exe`，点击「导入配对」并选择文件。程序未做 Authenticode 签名，可核对 Release 提供的 SHA-256 或从源码构建。
3. 接收端把程序和配置复制到 `%LOCALAPPDATA%\MoonlightMicBridge` 并写入当前用户的登录启动项。导入成功后移除 U 盘或传输目录里的临时副本。只导入自己生成的文件。
4. 把窗口切回 Moonlight。在 Windows 声音设置查看 `CABLE Output` 的输入音量，讲话时应有变化。切走后录音设备仍在，输入会变为静音。

### 日常使用

双击 `MoonlightMicBridge.exe` 打开状态面板。关闭面板不停止后台转发。「暂停」会断开连接并保留暂停状态，重新登录后也保持暂停。「恢复」会重新连接。只有指定窗口获得焦点且检测到对应进程的播放流时才采集。

系统启动后需分别登录 Ubuntu 图形桌面和 Windows 用户账户。切走、锁屏或断网时不需要手动关闭程序。断网后依靠心跳超时停止采集，通常约 3 秒。焦点变化由桌面事件和 180 毫秒轮询共同检测，设备缓冲可能带来短暂延迟。

## 麦克风降噪

**v1.1.0 可选功能**。已经在用 v1.0.0 的用户只需更新 Ubuntu 端项目文件并运行下面的安装命令。无需改动 Windows、重建配对、调整防火墙或重新安装发送服务。每台 Ubuntu 只安装一次，所有主机共用。

适用于 Ubuntu 的**原生 PulseAudio** 和物理 ALSA 麦克风。先在「设置 → 声音」选中要使用的内置或 USB 麦克风。若 `LC_ALL=C pactl info` 显示 PipeWire，请跳过此组件。基础转发仍可使用。不要在其他降噪虚拟麦克风上重复叠加。

解压新版安装包并进入包含 `noise` 的目录，在 Ubuntu 桌面终端运行：

```bash
sudo apt update
sudo apt install -y git curl ca-certificates build-essential autoconf automake libtool pkg-config python3-numpy pulseaudio-utils
bash noise/install.sh
```

安装脚本以当前用户身份下载并编译 [Xiph RNNoise v0.2](https://github.com/xiph/rnnoise/tree/v0.2)，核对源码提交与模型 SHA-256，不覆盖系统库。首次安装需要联网，运行时仅在本机处理。安装完成后，`pactl get-default-source` 应显示 `moonlight_rnnoise`。在 Ubuntu 应用中选择 **Clear_Mic_RNNoise** 或系统默认输入，Windows 继续使用 **CABLE Output**。如果应用固定使用旧设备，手动切换一次。

**原理和取舍**：每 10 毫秒处理一帧，使用 0.65 的语音概率阈值和约 70 毫秒的预缓冲。语音结束后保留约 340 毫秒再淡出。增益会随信号调整，安装脚本不会改动硬件增益。不同麦克风灵敏度不同，若原始声音已经破音，先降低物理麦克风输入音量。此功能不做扬声器回声消除，轻声说话可能被抑制，持续的纯音也可能短暂触发语音检测。

**采集范围**：此虚拟输入会成为 Ubuntu 默认麦克风。只有应用请求该输入时才启动物理麦克风采集。切走 Moonlight 后 Windows 转发照常停止，Ubuntu 本地应用和打开的声音设置仍可能使用麦克风。切换物理麦克风时，选中新输入后重新运行安装命令。

```bash
systemctl --user status moonlight-mic-noise.service
journalctl --user -u moonlight-mic-noise.service -n 30 --no-pager
# 卸载降噪，保留串流配对和基础转发
bash noise/install.sh --uninstall
```

卸载时应连接原来的声卡。降噪服务和配对服务彼此独立，若需完全移除项目，请分别卸载。

## 可选的 Keymapper 联动

使用 Keymapper 的用户可额外要求 `Virtual77` 为按下状态。保留原先所有工作区快捷键，在 `~/.config/keymapper.conf` 末尾添加以下内容。将标题换成实际值，并确认虚拟键未被占用。

```ini
[title = /^Office - Moonlight$/]
    ContextActive >> Virtual77 ^ !Virtual77
[default]
```

用 `keymapper --check -c ~/.config/keymapper.conf` 检查，启用了 `keymapper -u` 时会自动重载。首次安装可改用以下命令。

```bash
/usr/bin/python3 setup_ubuntu.py --windows 192.168.1.50 --title 'Office - Moonlight' --key Virtual77
```

如果已经安装，添加 `--replace` 会生成新凭据，须重新导入。Keymapper 在空工作区可能保留上一个窗口状态，发送端会单独核对工作区和实际焦点。未传 `--key` 时，完全不依赖 Keymapper。

## 迁移到第二台电脑

**保留第一台 Windows，同时增加第二台。** 第二台安装 VB-CABLE，然后在 Ubuntu 使用不同的配置名、端口和窗口标题。每台主机只拿自己的配对文件。

```bash
/usr/bin/python3 setup_ubuntu.py --profile laptop --port 48622 \
  --windows 192.168.1.60 --title 'Laptop - Moonlight'
```

第二台 Windows 导入 `~/.local/share/moonlight-mic-bridge/laptop/pair.json`。如使用 Keymapper，给新窗口分配不同的虚拟键并传入 `--key`。不同主机应使用不同的 Moonlight 名称。一个 Windows 用户当前只保存一份配对。

**更换 Ubuntu、Windows IP、主机名或轮换密钥。** 在 Ubuntu 重新运行原安装命令，保留需要的 `--profile`、`--port`、`--key`、`--title`，更新地址并添加 `--replace`，再到 Windows 导入新文件。证书有效期为 825 天。不要复用其他主机的配对文件。

## 排查和卸载

| 现象 | 检查方法 |
| --- | --- |
| 一直重试 | 检查 Ubuntu 服务、两端 IP、防火墙、配对文件和系统时间。在 Windows 运行 `Test-NetConnection 192.168.1.10 -Port 48621`，把地址换成安装时输出的 Ubuntu IP。 |
| 等待 Sunshine 连接 | 检查串流是否已开始。如存在标准路径 `C:\Program Files\Sunshine\config\sunshine.log`，接收端会在末尾 1 MiB 内查找最近的连接或断开事件。缺少该日志时只使用 Ubuntu 侧的条件。 |
| 等待 Moonlight 焦点 | 检查标题、工作区、GNOME 锁定状态、可选虚拟键和 Moonlight 的音频播放流。仅打开客户端主界面或禁用串流音频不会触发采集。 |
| 显示转发但没有声音 | 检查 `pactl get-default-source`、Ubuntu 输入音量、静音状态和 Windows 应用选择的录音设备。拒绝用 `.monitor` 作为默认麦克风。 |
| 声卡查找失败 | 确认已安装 VB-CABLE，默认播放设备已选回正常扬声器。暂停后等待几秒，再恢复以刷新设备列表。 |
| 安装新版 EXE | 先暂停并关闭旧面板，等待几秒，再用新程序导入配对文件。升级 Ubuntu 端用 `--replace` 重新生成配对。 |

```bash
systemctl --user status moonlight-mic-default.service
journalctl --user -u moonlight-mic-default.service -n 30 --no-pager
# 移除默认配置及该配置的密钥
/usr/bin/python3 setup_ubuntu.py --uninstall
# 仅移除 laptop 配置
/usr/bin/python3 setup_ubuntu.py --profile laptop --uninstall
```

Windows 点击「取消配对」会移除配对文件和登录启动项。关闭面板后可删除 `%LOCALAPPDATA%\MoonlightMicBridge` 文件夹。若手动添加了 Keymapper 规则或防火墙规则，请单独移除。虚拟声卡由 VB-CABLE 安装程序独立管理。

## 开发与测试

- Ubuntu 端使用系统 Python 3.10+，在项目根目录执行 `/usr/bin/python3 -m unittest -v`。测试使用模拟窗口和本地套接字，不访问麦克风。
- 安装可选降噪组件后，在项目根目录运行 `PYTHONPATH="$HOME/.local/share/moonlight-mic-bridge-noise" /usr/bin/python3 -m unittest noise.test_voice` 测试语音门控和静音处理。
- Windows x64 安装 Python 3.14（包含 Tk 和 py 启动器）后运行 `build.cmd`，生成 `dist\MoonlightMicBridge.exe`。从源码运行可在虚拟环境中安装 `sounddevice` 后执行 `python windows.py`。
- 接收端命令行选项包括 `--install 路径`、`--pause`、`--resume`、`--unpair` 和 `--background`。
- `wire.py` 定义 TLS 上的帧格式。接收端仅信任配对文件中的证书并核对主机 IP，发送端限制来源 IPv4 并检查配对凭据。请保护两端用户账户与配对文件，勿向公网开放服务。
