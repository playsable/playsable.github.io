"""The text-only startup patch can materialize its runtime without a download."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from materialize_startup_runtime import materialize


class MaterializeRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="seyble-materialize-test-")
        self.addCleanup(self.temporary.cleanup)
        self.play = Path(self.temporary.name) / "play"
        self.play.mkdir()
        self.revision = "a" * 12
        self.parts = {
            "js": b'const modules = ["godot.audio.worklet.js", "godot.audio.position.worklet.js"];',
            "wasm": b"\x00asm\x01\x00\x00\x00",
            "audio.worklet.js": b"registerProcessor('godot-processor', class {});",
            "audio.position.worklet.js": b"registerProcessor('godot-position', class {});",
        }
        for suffix, data in self.parts.items():
            (self.play / f"index.{self.revision}.{suffix}").write_bytes(data)
        self.pack = f"index.{self.revision}.pck"
        (self.play / self.pack).write_bytes(b"GDPC published game")
        (self.play / f"index.{self.revision}.voice.js").write_text("window.SableVoice = {};\n")
        self.startup, self.version, self.config = self.manifests(self.parts)
        self.write_metadata()

    def metadata(self, data, kind):
        return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "kind": kind}

    def manifests(self, parts):
        descriptions = {name: self.metadata(data, "engine") for name, data in parts.items()}
        framed = json.dumps({"schema": 1, "files": descriptions}, sort_keys=True, separators=(",", ":")).encode()
        runtime = "engine." + hashlib.sha256(framed).hexdigest()
        assets = {runtime + "." + suffix: value for suffix, value in descriptions.items()}
        assets[self.pack] = self.metadata((self.play / self.pack).read_bytes(), "game")
        startup = {"schema": 1, "gameRevision": self.revision, "mainPack": self.pack, "runtime": runtime, "assets": assets}
        version = {
            "sha": self.revision, "full": self.revision + "0" * 28, "built": "2026-12-10T00:00:00Z",
            "pck": self.pack, "runtime": runtime, "js": runtime + ".js", "wasm": runtime + ".wasm",
            "voice": f"index.{self.revision}.voice.js", "assets": assets,
            "runtimeFiles": sorted(runtime + "." + suffix for suffix in descriptions),
        }
        config = {"executable": runtime, "mainPack": self.pack,
                  "fileSizes": {self.pack: assets[self.pack]["bytes"], runtime + ".wasm": assets[runtime + ".wasm"]["bytes"]}}
        return startup, version, config

    def write_metadata(self):
        (self.play / "startup.json").write_text(json.dumps(self.startup))
        (self.play / "version.json").write_text(json.dumps(self.version))
        html = "<html><head><script>\n"
        for name, value in (("GODOT_CONFIG", self.config), ("SEYBLE_BOOT", self.startup), ("SABLE_BUILD", self.revision)):
            html += f"const {name} = {json.dumps(value)};\n"
        html += f'</script><script src="{self.version["voice"]}"></script></head><body>'
        html += f'<script src="{self.version["js"]}"></script></body></html>'
        (self.play / "index.html").write_text(html)

    def aliases(self):
        return sorted(path.name for path in self.play.glob("engine.*"))

    def test_materializes_verified_runtime_and_keeps_every_legacy_file(self):
        before = {path.name: path.read_bytes() for path in self.play.iterdir()}
        created = materialize(self.play)
        self.assertEqual(set(created), set(self.version["runtimeFiles"]))
        for suffix, data in self.parts.items():
            self.assertEqual((self.play / (self.startup["runtime"] + "." + suffix)).read_bytes(), data)
        for name, data in before.items():
            self.assertEqual((self.play / name).read_bytes(), data)
        self.assertEqual(materialize(self.play), [])
        self.assertEqual(materialize(self.play, check=True), [])
        self.assertFalse(list(self.play.glob(".seyble-runtime-*")))

    def test_cli_check_never_creates_missing_aliases(self):
        result = subprocess.run([sys.executable, str(ROOT / "tools" / "materialize_startup_runtime.py"), str(self.play), "--check"], text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing declared asset", result.stderr)
        self.assertEqual(self.aliases(), [])
        materialize(self.play)
        result = subprocess.run([sys.executable, str(ROOT / "tools" / "materialize_startup_runtime.py"), str(self.play), "--check"], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_finds_matching_bytes_in_another_revision_not_same_sized_impostor(self):
        wasm = self.play / f"index.{self.revision}.wasm"
        wasm.write_bytes(b"x" * len(self.parts["wasm"]))
        previous = self.play / ("index." + "b" * 12 + ".wasm")
        previous.write_bytes(self.parts["wasm"])
        materialize(self.play)
        self.assertEqual((self.play / self.version["wasm"]).read_bytes(), self.parts["wasm"])
        self.assertEqual(wasm.read_bytes(), b"x" * len(self.parts["wasm"]))
        self.assertTrue(previous.exists())

    def test_missing_source_fails_before_creating_any_alias(self):
        (self.play / f"index.{self.revision}.audio.position.worklet.js").unlink()
        with self.assertRaisesRegex(ValueError, "No verified legacy source"):
            materialize(self.play)
        self.assertEqual(self.aliases(), [])

    def test_missing_or_corrupt_game_pack_fails_before_alias_creation(self):
        (self.play / self.pack).write_bytes(b"x" * len(b"GDPC published game"))
        with self.assertRaisesRegex(ValueError, "Immutable asset collision"):
            materialize(self.play)
        self.assertEqual(self.aliases(), [])
        (self.play / self.pack).unlink()
        with self.assertRaisesRegex(ValueError, "Missing declared asset"):
            materialize(self.play)
        self.assertEqual(self.aliases(), [])

    def test_existing_immutable_collision_is_never_overwritten(self):
        target = self.play / self.version["wasm"]
        target.write_bytes(b"wrong immutable bytes")
        with self.assertRaisesRegex(ValueError, "Immutable asset collision"):
            materialize(self.play)
        self.assertEqual(target.read_bytes(), b"wrong immutable bytes")
        self.assertEqual(self.aliases(), [target.name])

    def test_runtime_and_legacy_symlinks_are_rejected(self):
        legacy = self.play / f"index.{self.revision}.wasm"
        target = self.play / self.version["wasm"]
        target.symlink_to(legacy)
        with self.assertRaisesRegex(ValueError, "symlink"):
            materialize(self.play)
        target.unlink()
        outside = self.play.parent / "outside.wasm"
        outside.write_bytes(legacy.read_bytes())
        legacy.unlink()
        legacy.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "legacy asset symlink"):
            materialize(self.play)
        self.assertEqual(self.aliases(), [])

    def test_manifest_paths_cannot_escape_play_directory(self):
        asset = self.startup["assets"].pop(self.startup["runtime"] + ".wasm")
        self.startup["assets"]["../outside.wasm"] = asset
        self.write_metadata()
        with self.assertRaisesRegex(ValueError, "Invalid runtime asset path"):
            materialize(self.play)
        self.assertEqual(self.aliases(), [])

    def test_bundle_digest_detects_altered_metadata(self):
        self.startup["assets"][self.startup["runtime"] + ".js"]["sha256"] = "f" * 64
        self.write_metadata()
        with self.assertRaisesRegex(ValueError, "bundle identity"):
            materialize(self.play)

    def test_declared_bundle_cannot_omit_worklet_referenced_by_loader(self):
        incomplete = dict(self.parts)
        del incomplete["audio.position.worklet.js"]
        self.startup, self.version, self.config = self.manifests(incomplete)
        self.write_metadata()
        with self.assertRaisesRegex(ValueError, "omits referenced runtime companion"):
            materialize(self.play)
        self.assertEqual(self.aliases(), [])

    def test_version_and_inline_config_must_match_startup_manifest(self):
        original = copy.deepcopy(self.version)
        self.version["sha"] = "b" * 12
        self.write_metadata()
        with self.assertRaisesRegex(ValueError, "version.json disagrees"):
            materialize(self.play)
        self.version = original
        self.config["mainPack"] = "index." + "b" * 12 + ".pck"
        self.write_metadata()
        with self.assertRaisesRegex(ValueError, "GODOT_CONFIG selects"):
            materialize(self.play)
        self.assertEqual(self.aliases(), [])

    def test_stale_watchdog_and_duplicate_boot_declarations_fail(self):
        path = self.play / "index.html"
        html = path.read_text()
        path.write_text(html.replace(f'const SABLE_BUILD = "{self.revision}";', 'const SABLE_BUILD = "bbbbbbbbbbbb";'))
        with self.assertRaisesRegex(ValueError, "Inline boot metadata"):
            materialize(self.play)
        path.write_text(html + "\nconst SEYBLE_BOOT = {};\n")
        with self.assertRaisesRegex(ValueError, "Expected one SEYBLE_BOOT"):
            materialize(self.play)


if __name__ == "__main__":
    unittest.main()
