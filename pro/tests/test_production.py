import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import av
import imageio_ffmpeg

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from production_tools import merge_videos, scaled_size


class ProductionTests(unittest.TestCase):
    def test_merge_respects_reordered_clips_and_resolution(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            executable = imageio_ffmpeg.get_ffmpeg_exe()
            for color, size in [('red', '160x100'), ('green', '90x120'), ('blue', '160x100')]:
                subprocess.run(
                    [executable, '-v', 'error', '-f', 'lavfi', '-i',
                     f'color={color}:s={size}:r=25:d=0.4',
                     '-c:v', 'libx264', str(root / f'{color}.mp4')],
                    check=True, capture_output=True,
                )
            output = root / 'merged.mp4'
            merge_videos([root / f'{color}.mp4' for color in ('red', 'blue', 'green')], output, 60)
            with av.open(str(output)) as movie:
                self.assertEqual((movie.streams.video[0].width, movie.streams.video[0].height), (96, 60))
                self.assertEqual(len(movie.streams.audio), 1)
                frames = list(movie.decode(video=0))
                self.assertEqual(len(frames), 36)
                for index, channel in [(5, 0), (17, 2), (29, 1)]:
                    pixel = frames[index].to_ndarray(format='rgb24')[30, 48]
                    self.assertEqual(int(pixel.argmax()), channel)
                    self.assertGreater(pixel[channel], 80)
        self.assertEqual(scaled_size(1920, 1080, 80), (1536, 864))
