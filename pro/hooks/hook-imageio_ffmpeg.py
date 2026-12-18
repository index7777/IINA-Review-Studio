from pathlib import Path

from PyInstaller.utils.hooks import get_package_paths

_, package_dir = get_package_paths('imageio_ffmpeg')
binaries = [(str(path), 'imageio_ffmpeg/binaries')
            for path in (Path(package_dir) / 'binaries').glob('ffmpeg-*')
            if path.is_file()]
