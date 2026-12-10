from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import os
import render


class InstallPackageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.staging = self.root / 'staging'
        self.out = self.root / 'output'
        self.staging.mkdir()
        self.out.mkdir()
        for name in render.PACKAGE_FILES:
            (self.staging / name).write_bytes(b'NEW')
        (self.out / 'unrelated.txt').write_bytes(b'KEEP')

    def old_package(self):
        for name in render.PACKAGE_FILES:
            (self.out / name).write_bytes(b'OLD')

    def fail_video(self, src, dst):
        if Path(dst).name == 'video.mp4':
            raise PermissionError('simulated locked target')
        return self.real_replace(src, dst)

    def test_existing_package_restored(self):
        self.old_package()
        self.real_replace = os.replace
        with patch.object(render.os, 'replace', side_effect=self.fail_video):
            with self.assertRaisesRegex(render.RenderError, 'previous files restored'):
                render.install_package(self.staging, self.out)
        self.assertTrue(all((self.out / n).read_bytes() == b'OLD' for n in render.PACKAGE_FILES))
        self.assertEqual((self.out / 'unrelated.txt').read_bytes(), b'KEEP')

    def test_first_install_failure(self):
        self.real_replace = os.replace
        with patch.object(render.os, 'replace', side_effect=self.fail_video):
            with self.assertRaises(render.RenderError):
                render.install_package(self.staging, self.out)
        self.assertFalse(any((self.out / n).exists() for n in render.PACKAGE_FILES))

    def test_manifest_last(self):
        self.old_package()
        self.real_replace = os.replace
        def observe(src, dst):
            self.assertFalse((self.out / 'render.json').exists())
            return self.real_replace(src, dst)
        with patch.object(render.os, 'replace', side_effect=observe):
            render.install_package(self.staging, self.out)
        self.assertTrue(all((self.out / n).read_bytes() == b'NEW' for n in render.PACKAGE_FILES))
        self.assertEqual((self.out / 'unrelated.txt').read_bytes(), b'KEEP')


if __name__ == '__main__':
    unittest.main()
