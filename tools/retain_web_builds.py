"""Prune hashed web exports, preserving the current and previous game's runtimes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess


GAME_HASH = r"[0-9a-f]{7,40}"
RUNTIME_HASH = r"[0-9a-f]{64}"
SUFFIX = r"(?:(?:[A-Za-z0-9_-]+\.)*(?:js|wasm)|pck)"
ASSET = re.compile(rf"(?:index\.{GAME_HASH}|engine\.{RUNTIME_HASH})\.{SUFFIX}")
RUNTIME = re.compile(rf"engine\.{RUNTIME_HASH}")


def require_asset(play, name):
    if not isinstance(name, str) or not ASSET.fullmatch(name):
        raise ValueError(f"Invalid retained asset: {name}")
    path = play / name
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Missing or unsafe retained asset: {name}")
    return path


def check_identity(path, metadata, kind):
    if not isinstance(metadata, dict) or metadata.get("kind") != kind:
        raise ValueError(f"Invalid asset metadata: {path.name}")
    if type(metadata.get("bytes")) is not int or metadata["bytes"] <= 0:
        raise ValueError(f"Invalid asset size: {path.name}")
    if not isinstance(metadata.get("sha256"), str) or not re.fullmatch(RUNTIME_HASH, metadata["sha256"]):
        raise ValueError(f"Invalid asset digest: {path.name}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if path.stat().st_size != metadata["bytes"] or digest.hexdigest() != metadata["sha256"]:
        raise ValueError(f"Retained asset identity mismatch: {path.name}")


def build_assets(play, build):
    """Validate a manifest before deleting anything, including legacy releases."""
    revision = build.get("sha")
    if not isinstance(revision, str) or not re.fullmatch(GAME_HASH, revision):
        raise ValueError("Invalid retained game revision")
    names = {kind: build.get(kind) or f"index.{revision}.{kind}" for kind in ("pck", "wasm", "js")}
    keep = set()
    for name in names.values():
        require_asset(play, name)
        keep.add(name)
    voice = build.get("voice") or f"index.{revision}.voice.js"
    if "runtime" in build:
        runtime = build["runtime"]
        files = build.get("runtimeFiles")
        metadata = build.get("assets")
        if not isinstance(runtime, str) or not RUNTIME.fullmatch(runtime):
            raise ValueError("Invalid runtime basename")
        if not isinstance(files, list) or not all(isinstance(name, str) for name in files) or len(set(files)) != len(files):
            raise ValueError("Invalid runtime companion list")
        if not isinstance(metadata, dict) or set(metadata) != set(files) | {names["pck"]}:
            raise ValueError("Runtime metadata does not match its complete companion list")
        if names["pck"] != f"index.{revision}.pck" or names["js"] != runtime + ".js" or names["wasm"] != runtime + ".wasm":
            raise ValueError("Mixed game/runtime manifest")
        if names["js"] not in files or names["wasm"] not in files:
            raise ValueError("Runtime JavaScript or WASM missing from manifest")
        descriptions = {}
        for name in files:
            if not name.startswith(runtime + ".") or name.endswith(".pck"):
                raise ValueError(f"Mixed runtime companion: {name}")
            check_identity(require_asset(play, name), metadata[name], "engine")
            descriptions[name[len(runtime) + 1:]] = metadata[name]
            keep.add(name)
        identity = json.dumps({"schema": 1, "files": descriptions}, sort_keys=True, separators=(",", ":")).encode("utf-8")
        if runtime != "engine." + hashlib.sha256(identity).hexdigest():
            raise ValueError("Runtime companion list does not reproduce the bundle identity")
        check_identity(play / names["pck"], metadata[names["pck"]], "game")
        if voice != f"index.{revision}.voice.js":
            raise ValueError("Voice script must retain its game revision")
        require_asset(play, voice)
        keep.add(voice)
    else:
        # Older manifests did not list worklets or voice. Preserve the complete
        # revision-named engine family, but never accept paths outside this folder.
        engine_prefix = names["js"][:-3] + "."
        for path in play.iterdir():
            if path.name.startswith(engine_prefix) and ASSET.fullmatch(path.name) and path.suffix in {".js", ".wasm"}:
                require_asset(play, path.name)
                keep.add(path.name)
        if (play / voice).exists():
            require_asset(play, voice)
            keep.add(voice)
    return keep


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("play", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    play = args.play.resolve(strict=True)

    def git(*arguments):
        return subprocess.check_output(["git", "-C", str(play), *arguments], text=True).strip()

    prefix = git("rev-parse", "--show-prefix")
    current = json.loads((play / "version.json").read_bytes())
    builds = [current]
    revisions = {current["sha"]}

    def signature(build):
        keys = ("sha", "pck", "wasm", "js", "voice", "runtime", "runtimeFiles", "assets")
        return json.dumps({key: build.get(key) for key in keys}, sort_keys=True)

    signatures = {signature(current)}
    # Keep the current and preceding game revision, including any older runtime
    # names for either game. A same-game launcher migration must not remove the
    # runtime URLs still referenced by already-open or cached older launchers.
    for commit in git("log", "--format=%H", "--", "version.json").splitlines():
        record = json.loads(git("show", f"{commit}:{prefix}version.json"))
        if record["sha"] not in revisions:
            if len(revisions) == 2:
                break
            revisions.add(record["sha"])
        key = signature(record)
        if key not in signatures:
            builds.append(record)
            signatures.add(key)
    keep = set()
    for build in builds:
        keep.update(build_assets(play, build))
    stale = [path for path in sorted(play.iterdir())
             if ASSET.fullmatch(path.name) and path.is_file() and path.name not in keep]
    if args.check and stale:
        raise ValueError("Stale web assets: " + ", ".join(path.name for path in stale))
    for path in stale:
        path.unlink()
    print("Retained", ", ".join(dict.fromkeys(build["sha"] for build in builds)), "and their runtimes;", len(stale), "stale files.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError) as error:
        raise SystemExit(str(error)) from error
