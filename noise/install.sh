#!/usr/bin/env bash
# Install in the current desktop account. The bridge and its pairing are untouched.
set -euo pipefail
umask 077
export LC_ALL=C
cd "$(dirname "$0")"
root="$HOME/.local/share/moonlight-mic-bridge-noise"
units="$HOME/.config/systemd/user"
unit=moonlight-mic-noise.service
if [[ $EUID == 0 ]]; then echo 'Run as your desktop user, without sudo.' >&2; exit 1; fi

if [[ $# == 1 && $1 == --uninstall ]]; then
    if [[ -f "$units/$unit" ]]; then
        systemctl --user disable --now "$unit"
        if [[ -f "$root/voice.py" ]]; then /usr/bin/python3 "$root/voice.py" --remove; fi
        rm -f -- "$units/$unit"
        systemctl --user daemon-reload
    fi
    for file in input.txt denoise.py voice.py librnnoise.so RNNoise-COPYING; do
        rm -f -- "$root/$file"
    done
    rmdir --ignore-fail-on-non-empty "$root" 2>/dev/null || true
    exit 0
fi
if [[ $# != 0 ]]; then echo "Usage: bash noise/install.sh [--uninstall]" >&2; exit 2; fi

for tool in autoreconf git curl make gcc libtoolize pkg-config pactl parec systemctl; do
    command -v "$tool" >/dev/null || { echo "Missing: $tool" >&2; exit 1; }
done
/usr/bin/python3 -c 'import numpy'
if ! pactl info | grep -Fx 'Server Name: pulseaudio' >/dev/null; then
    echo 'This optional filter requires native PulseAudio (not PipeWire-Pulse).' >&2
    exit 1
fi
raw=$(pactl get-default-source)
if [[ "$raw" == moonlight_rnnoise && -s "$root/input.txt" ]]; then raw=$(cat "$root/input.txt"); fi
# Avoid chaining other virtual microphones and feeding a monitor back into itself.
if ! pactl list short sources | awk -v name="$raw" '$2==name && $3~/^module-alsa-/ && $2!~/\.monitor$/ {found=1} END {exit !found}'; then
    echo 'Select a physical ALSA microphone as the default input before installing.' >&2
    exit 1
fi
pactl get-source-volume "$raw" >/dev/null
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
bash build.sh "$stage"
install -m 600 voice.py denoise.py "$stage"
printf '%s\n' "$raw" > "$stage/input.txt"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$stage" /usr/bin/python3 -c \
    'import sys; sys.path.insert(0,sys.argv[1]); from denoise import Voice; v=Voice(); assert v.process(bytes(960))==bytes(960); v.close()' "$stage"
mkdir -p "$root" "$units"
if [[ -f "$units/$unit" ]]; then systemctl --user stop "$unit"; fi
install -m 600 "$stage"/{voice.py,denoise.py,input.txt,librnnoise.so,RNNoise-COPYING} "$root"
install -m 600 "$unit" "$units/$unit"
systemctl --user daemon-reload
systemctl --user enable --now "$unit"
for try in {1..40}; do
    if systemctl --user is-active --quiet "$unit" && pactl get-source-volume moonlight_rnnoise >/dev/null 2>&1; then
        echo "Clear_Mic_RNNoise ready. Current default: $(pactl get-default-source)"
        exit 0
    fi
    sleep .2
done
echo "Check journalctl --user -u $unit or run bash noise/install.sh --uninstall" >&2
exit 1
