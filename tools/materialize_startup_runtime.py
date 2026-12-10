#!/usr/bin/env python3
"""Build immutable runtime aliases locally from verified, already-published bytes.

Usage: python3 tools/materialize_startup_runtime.py play [--check]
No downloads, publication, or deletion of existing release assets is performed.
"""
import argparse
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import tempfile


REVISION = r"[0-9a-f]{7,40}"
DIGEST = r"[0-9a-f]{64}"
SUFFIX = r"(?:[A-Za-z0-9_-]+\.)*(?:js|wasm)"


def identity(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or unsafe file: {path.name}")
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return size, digest.hexdigest()


def matches(path, metadata):
    return identity(path) == (metadata["bytes"], metadata["sha256"])


def read_json(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or unsafe file: {path.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def inline_value(html, name):
    declarations = list(re.finditer(r"\bconst\s+" + re.escape(name) + r"\s*=\s*", html))
    if len(declarations) != 1:
        raise ValueError(f"Expected one {name} declaration")
    tail = html[declarations[0].end():]
    value, end = json.JSONDecoder().raw_decode(tail)
    if not tail[end:].lstrip().startswith(";"):
        raise ValueError(f"Invalid {name} declaration")
    return value


class ScriptSources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources = []

    def handle_starttag(self, tag, attributes):
        if tag == "script":
            source = dict(attributes).get("src")
            if source is not None:
                self.sources.append(source)


def validate_manifest(play):
    startup = read_json(play / "startup.json")
    version = read_json(play / "version.json")
    if not isinstance(startup, dict) or type(startup.get("schema")) is not int or startup["schema"] != 1:
        raise ValueError("Unsupported startup manifest schema")
    revision, runtime, assets = startup.get("gameRevision"), startup.get("runtime"), startup.get("assets")
    if not isinstance(revision, str) or not re.fullmatch(REVISION, revision):
        raise ValueError("Invalid game revision")
    if not isinstance(runtime, str) or not re.fullmatch("engine\\." + DIGEST, runtime):
        raise ValueError("Invalid runtime basename")
    pack = f"index.{revision}.pck"
    if startup.get("mainPack") != pack or not isinstance(assets, dict) or pack not in assets:
        raise ValueError("Invalid game pack manifest")
    descriptions = {}
    for name, metadata in assets.items():
        if not isinstance(metadata, dict) or set(metadata) != {"bytes", "sha256", "kind"}:
            raise ValueError(f"Invalid asset metadata: {name}")
        if type(metadata["bytes"]) is not int or metadata["bytes"] <= 0:
            raise ValueError(f"Invalid asset size: {name}")
        if not isinstance(metadata["sha256"], str) or not re.fullmatch(DIGEST, metadata["sha256"]):
            raise ValueError(f"Invalid asset digest: {name}")
        if name == pack:
            if metadata["kind"] != "game":
                raise ValueError("Game pack has incorrect asset kind")
            continue
        prefix = runtime + "."
        suffix = name[len(prefix):] if name.startswith(prefix) else ""
        if metadata["kind"] != "engine" or not re.fullmatch(SUFFIX, suffix) or suffix == "voice.js":
            raise ValueError(f"Invalid runtime asset path: {name}")
        descriptions[suffix] = metadata
    if "js" not in descriptions or "wasm" not in descriptions:
        raise ValueError("Runtime manifest requires JavaScript and WASM")
    framed = json.dumps({"schema": 1, "files": descriptions}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if runtime != "engine." + hashlib.sha256(framed).hexdigest():
        raise ValueError("Runtime manifest does not reproduce its bundle identity")
    expected_names = {
        "sha": revision, "pck": pack, "runtime": runtime,
        "js": runtime + ".js", "wasm": runtime + ".wasm",
        "voice": f"index.{revision}.voice.js",
    }
    if not isinstance(version, dict) or any(version.get(key) != value for key, value in expected_names.items()):
        raise ValueError("version.json disagrees with startup.json")
    full = version.get("full")
    if not isinstance(full, str) or not re.fullmatch(r"[0-9a-f]{40}", full) or not full.startswith(revision):
        raise ValueError("Full game revision does not match the startup revision")
    files = version.get("runtimeFiles")
    if not isinstance(files, list) or not all(isinstance(name, str) for name in files) or len(set(files)) != len(files):
        raise ValueError("Invalid runtimeFiles list")
    if set(files) != {runtime + "." + suffix for suffix in descriptions} or version.get("assets") != assets:
        raise ValueError("Release manifests disagree on asset identities")
    html_path = play / "index.html"
    if html_path.is_symlink() or not html_path.is_file():
        raise ValueError("Missing or unsafe index.html")
    html = html_path.read_text(encoding="utf-8")
    if inline_value(html, "SEYBLE_BOOT") != startup or inline_value(html, "SABLE_BUILD") != revision:
        raise ValueError("Inline boot metadata disagrees with the release manifests")
    config = inline_value(html, "GODOT_CONFIG")
    if not isinstance(config, dict) or config.get("executable") != runtime or config.get("mainPack") != pack:
        raise ValueError("GODOT_CONFIG selects a different game or runtime")
    sizes = config.get("fileSizes")
    if not isinstance(sizes, dict) or any(sizes.get(name) != assets[name]["bytes"] for name in (pack, runtime + ".wasm")):
        raise ValueError("GODOT_CONFIG asset sizes disagree with the manifests")
    scripts = ScriptSources()
    scripts.feed(html)
    engine, voice = expected_names["js"], expected_names["voice"]
    if scripts.sources.count(engine) != 1 or scripts.sources.count(voice) != 1 or scripts.sources.index(voice) > scripts.sources.index(engine):
        raise ValueError("HTML must load the game voice script before its matching engine script")
    if (play / voice).is_symlink() or not (play / voice).is_file():
        raise ValueError("Missing or unsafe game voice script")
    return startup


def materialize(play, check=False):
    play = Path(play).resolve(strict=True)
    startup = validate_manifest(play)
    assets, runtime, revision = startup["assets"], startup["runtime"], startup["gameRevision"]
    planned = []
    resolved = {}
    # Plan and validate the entire release before writing any aliases.
    for name, metadata in assets.items():
        target = play / name
        if target.is_symlink():
            raise ValueError(f"Unsafe asset symlink: {name}")
        if target.exists():
            if not matches(target, metadata):
                raise ValueError(f"Immutable asset collision: {name}")
            resolved[name] = target
            continue
        if check or metadata["kind"] != "engine":
            raise ValueError(f"Missing declared asset: {name}")
        suffix = name[len(runtime) + 1:]
        pattern = re.compile(r"index\.(" + REVISION + r")\." + re.escape(suffix))
        candidates = [path for path in play.iterdir() if pattern.fullmatch(path.name)]
        candidates.sort(key=lambda path: (not path.name.startswith(f"index.{revision}."), path.name))
        source = None
        for candidate in candidates:
            if candidate.is_symlink():
                raise ValueError(f"Unsafe legacy asset symlink: {candidate.name}")
            if matches(candidate, metadata):
                source = candidate
                break
        if source is None:
            raise ValueError(f"No verified legacy source for {name}")
        resolved[name] = source
        planned.append((source, target, metadata))
    loader = resolved[runtime + ".js"].read_text(encoding="utf-8")
    for suffix in ("audio.worklet.js", "audio.position.worklet.js", "worker.js"):
        if suffix in loader and runtime + "." + suffix not in assets:
            raise ValueError(f"Manifest omits referenced runtime companion: {suffix}")
    created = []
    for source, target, metadata in planned:
        descriptor, temporary = tempfile.mkstemp(dir=play, prefix=".seyble-runtime-", suffix=".tmp")
        os.close(descriptor)
        temporary = Path(temporary)
        try:
            shutil.copyfile(source, temporary)
            if not matches(temporary, metadata):
                raise ValueError(f"Source changed during materialization: {source.name}")
            try:
                # An atomic link publishes complete bytes and refuses to overwrite
                # an immutable filename created by another process in the meantime.
                os.link(temporary, target)
                created.append(target.name)
            except FileExistsError:
                if not matches(target, metadata):
                    raise ValueError(f"Immutable asset collision: {target.name}")
        finally:
            temporary.unlink(missing_ok=True)
    for name, metadata in assets.items():
        if not matches(play / name, metadata):
            raise ValueError(f"Final asset validation failed: {name}")
    return created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("play", type=Path, help="Local directory containing index.html, startup.json, and the published assets")
    parser.add_argument("--check", action="store_true", help="Validate all release files without creating aliases")
    args = parser.parse_args()
    created = materialize(args.play, args.check)
    print(f"Verified startup release; created {len(created)} runtime aliases. Legacy files retained.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError) as error:
        raise SystemExit(str(error)) from error
