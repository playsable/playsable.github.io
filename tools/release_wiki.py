#!/usr/bin/env python3
"""Generate a release-pinned player wiki; install only after validation."""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

SITE = Path(__file__).resolve().parent.parent
PAGE_URL = re.compile(r"/wiki/[a-z0-9-]+/[a-z0-9-]+/")
RESTRICTED = re.compile(r"\b(?:dev(?:eloper)?|admin|staff|internal|test)[ -]only\b|\bunreleased\b|\bprivate test\b", re.I)
SECRET = re.compile(r"\b(?:sk_live_|rk_live_|whsec_|sb_secret_)[A-Za-z0-9_-]{8,}")


class Page(HTMLParser):
    def __init__(self, content):
        super().__init__(convert_charrefs=True)
        self.links, self.ids, self.meta, self.text = [], set(), {}, []
        self.feed(content)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for key in ("href", "src", "poster"):
            if a.get(key):
                self.links.append(a[key])
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("name"):
            self.ids.add(a["name"])
        if tag == "meta" and a.get("name"):
            self.meta[a["name"]] = a.get("content")

    def handle_data(self, data):
        self.text.append(data)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def manifest_revision(manifest, expected=None):
    data = json.loads(Path(manifest).read_text(encoding="utf-8"))
    full, short = data.get("full", ""), data.get("sha", "")
    if not re.fullmatch(r"[a-f0-9]{40}", full) or not re.fullmatch(r"[a-f0-9]{7,40}", short) or not full.startswith(short):
        raise ValueError("Invalid or incomplete game revision in release manifest")
    if expected is not None and full != expected:
        raise ValueError("Manifest does not match exported game revision")
    return full


def version_for(game):
    text = (game / "project.godot").read_text(encoding="utf-8")
    match = re.search(r'^config/version="([0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?)"$', text, re.M)
    if not match:
        raise ValueError("Missing game version in project.godot")
    return match.group(1)


def target(site, wiki, page_url, link):
    url = urlsplit(urljoin("https://seyble.com" + page_url, link))
    if url.scheme in ("mailto", "tel"):
        return None, None
    if url.scheme not in ("http", "https"):
        raise ValueError("Unsupported link scheme: " + link)
    if url.netloc not in ("seyble.com", "www.seyble.com"):
        return None, None  # External services and inbound Miraheze links are not changed.
    path = unquote(url.path)
    root, relative = (wiki, path[len("/wiki/"):]) if path.startswith("/wiki/") else (site, path.lstrip("/"))
    if path == "/wiki":
        root, relative = wiki, ""
    dest = (root / relative).resolve()
    if not dest.is_relative_to(root.resolve()):
        raise ValueError("Link escapes site: " + link)
    if dest.is_dir():
        dest = dest / "index.html"
    if not dest.is_file():
        raise ValueError("Missing local target: " + link)
    return dest, unquote(url.fragment)


def validate(site, wiki, version, revision, expected_urls=None):
    pages = {"/wiki/" + str(p.relative_to(wiki)).replace("index.html", ""): p
             for p in wiki.rglob("index.html")}
    parsed = {}
    errors = []
    def parse(path):
        if path not in parsed:
            parsed[path] = Page(path.read_text(encoding="utf-8"))
        return parsed[path]

    for url, p in pages.items():
        page = parse(p)
        if page.meta.get("seyble-game-version") != version or page.meta.get("seyble-game-revision") != revision:
            errors.append(url + ": wrong release metadata")
        visible = " ".join(page.text)
        if ("Game version v" + version) not in visible:
            errors.append(url + ": missing visible version")
        if RESTRICTED.search(visible) or SECRET.search(p.read_text(encoding="utf-8")):
            errors.append(url + ": restricted content marker")
        for link in page.links:
            try:
                dest, anchor = target(site, wiki, url, link)
                if dest and anchor and dest.suffix == ".html" and anchor not in parse(dest).ids:
                    errors.append(url + ": missing anchor " + link)
            except ValueError as exc:
                errors.append(url + ": " + str(exc))

    index = json.loads((wiki / "search-index.json").read_text(encoding="utf-8"))
    urls = set()
    if not isinstance(index, list) or not index:
        raise ValueError("Empty or invalid wiki search index")
    for entry in index:
        if not isinstance(entry, dict) or any(not isinstance(entry.get(k), str) for k in ("t", "u", "c", "k", "s", "i")):
            errors.append("Malformed search entry")
            continue
        url = entry["u"]
        if not PAGE_URL.fullmatch(url) or url not in pages or url in urls or not entry["t"].strip() or not entry["c"].strip():
            errors.append("Invalid or duplicate search result: " + url)
        urls.add(url)
        if RESTRICTED.search(entry["t"] + " " + entry["s"]) or SECRET.search(json.dumps(entry)):
            errors.append("Restricted search result: " + url)
        if entry["i"]:
            try:
                if not entry["i"].startswith("/wiki/assets/icons/"):
                    raise ValueError("Unexpected indexed icon URL")
                target(site, wiki, url, entry["i"])
            except ValueError as exc:
                errors.append(url + ": " + str(exc))
    actual = {url for url in pages if PAGE_URL.fullmatch(url)}
    if actual != urls:
        errors.append("Entry pages and search URLs differ")
    if expected_urls is not None and urls != set(expected_urls):
        errors.append("Search URLs differ from generated public entries")
    if errors:
        raise ValueError("\n".join(errors[:40]) + "\n%d validation error(s)" % len(errors))
    return len(index)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True, type=Path)
    parser.add_argument("--manifest", type=Path, default=SITE / "play/version.json")
    parser.add_argument("--expected-revision")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args(argv)
    import build_wiki
    game = args.game.resolve()
    revision = manifest_revision(args.manifest, args.expected_revision)
    if git(game, "rev-parse", revision + "^{commit}") != revision:
        raise ValueError("Cannot resolve pinned game commit")
    with tempfile.TemporaryDirectory(prefix=".wiki-release-", dir=SITE) as temp:
        tmp = Path(temp)
        source, staged = tmp / "source", tmp / "wiki"
        git(game, "worktree", "add", "--detach", str(source), revision)
        try:
            if git(source, "rev-parse", "HEAD") != revision:
                raise ValueError("Detached source revision mismatch")
            version = version_for(source)
            shutil.copytree(SITE / "wiki" / "assets", staged / "assets", ignore=shutil.ignore_patterns("icons"))
            build_wiki.generate(source, staged, version, revision)
            urls = [entry["url"] for entry in build_wiki.ENTRIES]
            if len(urls) != len(set(urls)):
                raise ValueError("Duplicate generated entry URLs")
            count = validate(SITE, staged, version, revision, urls)
            (staged / "version.json").write_text(json.dumps({"version": version, "full": revision}, sort_keys=True) + "\n", encoding="utf-8")
            if not args.check_only:
                # Same filesystem; restore the previous wiki if the second rename fails.
                previous = tmp / "previous"
                (SITE / "wiki").rename(previous)
                try:
                    staged.rename(SITE / "wiki")
                except BaseException:
                    previous.rename(SITE / "wiki")
                    raise
            print("Wiki validated: %d entries, v%s (%s)%s" % (count, version, revision, " [check only]" if args.check_only else ""))
        finally:
            git(game, "worktree", "remove", "--force", str(source))


if __name__ == "__main__":
    main()
