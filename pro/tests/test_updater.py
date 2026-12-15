import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from updater import is_newer, parse_version, pick_asset, release_from_manifest


class UpdaterTests(unittest.TestCase):
    def test_version_compare(self):
        self.assertEqual(parse_version('v1.2.10'), (1, 2, 10))
        self.assertTrue(is_newer('v1.2.10', '1.2.9'))
        self.assertTrue(is_newer('v1.3.0', '1.2.9'))
        self.assertFalse(is_newer('v1.2.7', '1.2.7'))
        self.assertFalse(is_newer('v1.2.6', '1.2.7'))
        self.assertFalse(is_newer('', '1.2.7'))

    def test_pick_platform_asset(self):
        release = {'assets': [
            {'name': 'ReviewStudioPro-mac-arm64.zip', 'browser_download_url': 'm'},
            {'name': 'ReviewStudioPro-windows-x64.zip', 'browser_download_url': 'w'},
        ]}
        self.assertEqual(pick_asset(release, 'windows-x64')['browser_download_url'], 'w')
        self.assertEqual(pick_asset(release, 'mac-arm64')['browser_download_url'], 'm')
        self.assertIsNone(pick_asset({'assets': []}, 'windows-x64'))

    def test_manifest_to_release(self):
        release = release_from_manifest({'version': '1.2.8', 'notes': '修正',
                                         'assets': {'ReviewStudioPro-windows-x64.zip': 123}})
        self.assertEqual(release['tag_name'], 'v1.2.8')
        asset = pick_asset(release, 'windows-x64')
        self.assertEqual(asset['size'], 123)
        self.assertTrue(asset['browser_download_url'].endswith('/releases/download/v1.2.8/ReviewStudioPro-windows-x64.zip'))


if __name__ == '__main__':
    unittest.main()
