"""Declare Review Studio Pro as a video viewer in the macOS Info.plist.

Run at build time (before code signing). Rank "Alternate": the app appears in
Finder's "Open With" list without taking over the default player.
"""
import plistlib
import sys

MOVIE_TYPES = [
    'public.movie', 'public.video', 'public.mpeg-4', 'com.apple.quicktime-movie',
    'com.apple.m4v-video', 'public.avi', 'public.mpeg', 'public.mpeg-2-video',
    'public.mpeg-2-transport-stream', 'com.microsoft.windows-media-wmv',
]
# Formats without a system-declared type are matched by extension.
EXTRA_EXTENSIONS = ['mkv', 'webm', 'mxf', 'flv', 'vob', 'ogv', 'mts', 'm2ts', 'ts', 'mpg', 'mpeg', 'wmv']


def main(path):
    with open(path, 'rb') as handle:
        info = plistlib.load(handle)
    info['CFBundleDocumentTypes'] = [
        {'CFBundleTypeName': 'Video', 'CFBundleTypeRole': 'Viewer',
         'LSHandlerRank': 'Alternate', 'LSItemContentTypes': MOVIE_TYPES},
        {'CFBundleTypeName': 'Other video', 'CFBundleTypeRole': 'Viewer',
         'LSHandlerRank': 'Alternate', 'CFBundleTypeExtensions': EXTRA_EXTENSIONS},
    ]
    with open(path, 'wb') as handle:
        plistlib.dump(info, handle)
    print('Declared document types:', len(MOVIE_TYPES), 'UTIs,', len(EXTRA_EXTENSIONS), 'extensions')


if __name__ == '__main__':
    main(sys.argv[1])
