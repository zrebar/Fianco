"""Unit tests for Linux AppImage / AppDir packaging layout and metadata."""

import os
from pathlib import Path
import sys
import tempfile
import unittest

import scripts.build_release as build_release


class TestAppImagePackaging(unittest.TestCase):
    def test_appimage_architecture_mapping(self):
        self.assertEqual(build_release.appimage_architecture("x64"), "x86_64")
        self.assertEqual(build_release.appimage_architecture("arm64"), "aarch64")
        self.assertEqual(build_release.appimage_architecture("x86"), "i686")

    @unittest.skipIf(sys.platform == "win32", "AppImage packaging is Linux-only")
    def test_stage_appdir_layout_and_metadata(self):
        with tempfile.TemporaryDirectory(prefix="fianco-test-appdir-") as temp_dir:
            temp = Path(temp_dir)
            fake_bundle = temp / "bundle"
            fake_bundle.mkdir()
            fake_bin = fake_bundle / "Fianco"
            fake_bin.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
            fake_bin.chmod(0o755)

            appdir = build_release.stage_appdir(temp / "Fianco.AppDir", source_bundle=fake_bundle)

            self.assertTrue((appdir / "AppRun").is_file())
            self.assertTrue((appdir / "usr" / "bin" / "fianco").is_file())
            self.assertTrue((appdir / "usr" / "lib" / "fianco" / "Fianco").is_file())

            if sys.platform != "win32":
                self.assertTrue(os.access(appdir / "AppRun", os.X_OK))
                self.assertTrue(os.access(appdir / "usr" / "bin" / "fianco", os.X_OK))

            desktop_name = f"{build_release.APP_ID}.desktop"
            metainfo_name = f"{build_release.APP_ID}.metainfo.xml"
            icon_png_name = f"{build_release.APP_ID}.png"
            icon_svg_name = f"{build_release.APP_ID}.svg"

            root_desktop = appdir / desktop_name
            usr_desktop = appdir / "usr" / "share" / "applications" / desktop_name
            self.assertTrue(root_desktop.is_file())
            self.assertTrue(usr_desktop.is_file())
            self.assertEqual(root_desktop.read_bytes(), usr_desktop.read_bytes())

            self.assertTrue((appdir / "usr" / "share" / "metainfo" / metainfo_name).is_file())
            self.assertTrue((appdir / icon_png_name).is_file())
            self.assertTrue(
                (appdir / "usr" / "share" / "icons" / "hicolor" / "512x512" / "apps" / icon_png_name).is_file()
            )
            self.assertTrue(
                (appdir / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps" / icon_svg_name).is_file()
            )
            self.assertTrue((appdir / ".DirIcon").is_symlink())
            self.assertEqual(os.readlink(appdir / ".DirIcon"), icon_png_name)

            # Run desktop-file-validate / appstreamcli when installed on the host.
            build_release.validate_appdir(appdir)


if __name__ == "__main__":
    unittest.main()
