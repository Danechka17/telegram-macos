import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build

# The manifests that look at the disk. Their answers are not in SwiftPM's cache key, so build.manifest_probes must name what they look at.
LOOK_AT_THE_DISK = {
    "CallsMediaIsolation", "CallVideoLayer", "GroupCallScreenUI", "ImageDecodeXPC", "LiveCaptions", "LoomApps", "MediaDecodeXPC", "OnDeviceSpeech",
    "QrStudioUI", "RichTextEditorViews", "TelegramXPC", "WalletUI", "WidgetRenderXPC",
}
LOOKS = re.compile(r"FileManager|contentsOfFile|contents\(atPath|Data\(contentsOf|String\(contentsOf")


class ManifestCacheTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.engine, self.scratch = self.root / "engine", self.root / "packages/TelegramHost/.build"
        self.write("engine/Package.swift", "let hasWalletEngine = false")
        self.write("packages/Loom/Package.swift", "let package")
        self.write("packages/Loom/Devkit/gpui/target/release/libloom_gpui.so", "one")
        self.write("core-xprojects/ffmpeg/build/x64/include/libavformat/avformat.h", "one")
        for name, value in {"ROOT": self.root, "LIBRARY": self.root / "packages/Loom/Devkit/gpui/target/release", "SYSTEM": "Linux"}.items():
            patcher = patch.object(build, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, name, text):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def fill(self):
        self.assertEqual(build.manifest_cache(self.scratch, self.engine), "local")
        (self.scratch / "manifest.db").write_text("what SwiftPM kept")

    def test_the_cache_stays_while_nothing_the_manifests_look_at_changes(self):
        self.fill()
        self.assertEqual(build.manifest_cache(self.scratch, self.engine), "local")
        self.assertTrue((self.scratch / "manifest.db").is_file())

    def test_a_change_to_what_the_manifests_look_at_empties_the_cache(self):
        for name in ("core-xprojects/ffmpeg/build/x64/include/libavcodec/avcodec.h", "core-xprojects/loom-media/build/libloom_media.a", "core-xprojects/speech-native/build/libtelegram_speech.a",
                     "core-xprojects/tinyasr/build/linux/libtinyasr.a", "packages/Loom/Devkit/gpui/target/release/libloom_gpui.so", "third-party/widget-sandbox/Package.swift",
                     "packages/PlatformServices/Package.swift", "engine/Package.swift"):
            with self.subTest(name):
                self.fill()
                self.write(name, "a longer answer than before")
                self.assertEqual(build.manifest_cache(self.scratch, self.engine), "local")
                self.assertFalse((self.scratch / "manifest.db").exists())

    def test_a_library_that_goes_away_empties_the_cache(self):
        self.fill()
        (self.root / "core-xprojects/ffmpeg/build/x64/include/libavformat/avformat.h").unlink()
        build.manifest_cache(self.scratch, self.engine)
        self.assertFalse((self.scratch / "manifest.db").exists())

    def test_a_cache_with_no_record_is_not_trusted(self):
        self.scratch.mkdir(parents=True)
        (self.scratch / "manifest.db").write_text("from an older build.py")
        build.manifest_cache(self.scratch, self.engine)
        self.assertFalse((self.scratch / "manifest.db").exists())

    def test_other_systems_keep_no_cache(self):
        for system in ("Darwin", "Windows"):
            with patch.object(build, "SYSTEM", system):
                self.assertEqual(build.manifest_cache(self.scratch, self.engine), "none")

    def test_every_manifest_that_looks_at_the_disk_is_known(self):
        packages = Path(build.__file__).resolve().parents[1]
        if not (packages / "Loom/Package.swift").is_file():
            self.skipTest("a partial checkout")
        found = {manifest.parent.name for manifest in packages.rglob("Package.swift") if ".build" not in manifest.parts and LOOKS.search(manifest.read_text(encoding="utf-8", errors="replace"))}
        self.assertEqual(found - LOOK_AT_THE_DISK - {"desktop"}, set(), "a manifest looks at the disk: add what it checks to build.manifest_probes, then name it here")


if __name__ == "__main__":
    unittest.main()
