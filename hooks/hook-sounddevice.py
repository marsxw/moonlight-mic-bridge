"""Package only the non-ASIO Windows x64 PortAudio backend."""
from pathlib import Path
from PyInstaller.utils.hooks import get_module_file_attribute

lib = Path(get_module_file_attribute('sounddevice')).parent
dest = '_sounddevice_data/portaudio-binaries'
binaries = [(str(lib / dest / 'libportaudio64bit.dll'), dest)]
