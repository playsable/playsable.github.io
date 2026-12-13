"""Offline checks for the published HTML, including generated player guides."""
from collections import defaultdict, deque
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
from urllib.parse import urljoin, urlsplit, unquote
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://seyble.com"
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


class Page(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.fields = defaultdict(list)
        self.links = set()
        self.ids = set()
        self.capture = None
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "title":
            self.capture = "title"
        if tag == "script" and a.get("type") == "application/ld+json":
            self.capture = "json"
        if tag == "link" and a.get("rel") == "canonical":
            self.fields["canonical"].append(a.get("href"))
        if tag == "meta":
            self.fields[a.get("name") or a.get("property")].append(a.get("content", ""))
        if tag == "a" and a.get("href"):
            self.links.add(a["href"])

    def handle_endtag(self, tag):
        if tag in ("title", "script"):
            self.capture = None

    def handle_data(self, data):
        if self.capture:
            self.fields[self.capture].append(data.strip())


def check():
    errors = set()
    urls = set()
    files = set(subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines())
    assert f"Sitemap: {SITE}/sitemap.xml" in (ROOT / "robots.txt").read_text()
    for child in ET.parse(ROOT / "sitemap.xml").findall(f"{NS}sitemap/{NS}loc"):
        assert child.text.startswith(SITE + "/")
        xml = ROOT / child.text[len(SITE)+1:]
        for loc in ET.parse(xml).findall(f"{NS}url/{NS}loc"):
            assert loc.text.startswith(SITE + "/") and loc.text.endswith("/")
            assert loc.text not in urls, loc.text
            urls.add(loc.text)
    pages = {}
    seen = defaultdict(dict)
    for path in sorted(files):
        if Path(path).name != "index.html":
            continue
        file = ROOT / path
        url = SITE + "/" + path[:-len("index.html")]
        page = Page(file.read_text(encoding="utf8"))
        fields = page.fields
        if "noindex" in " ".join(fields["robots"]).lower():
            if url in urls:
                errors.add(f"Excluded page in sitemap: {url}")
            continue
        pages[url] = page
        if fields["canonical"] != [url]:
            errors.add(f"Canonical mismatch: {url}")
        for field in ("title", "description"):
            values = fields[field]
            if len(values) != 1 or not values[0]:
                errors.add(f"Expected one {field}: {url}")
            elif values[0] in seen[field]:
                errors.add(f"Duplicate {field}: {url} and {seen[field][values[0]]}")
            else:
                seen[field][values[0]] = url
        for data in fields["json"]:
            json.loads(data)
        for image in fields["og:image"]:
            if image.startswith(SITE + "/") and urlsplit(image).path[1:] not in files:
                errors.add(f"Missing preview: {image}")
    for url in set(pages) ^ urls:
        errors.add(f"Page/sitemap mismatch: {url}")
    distance = {SITE + "/": 0}
    queue = deque(distance)
    while queue:
        url = queue.popleft()
        for href in pages[url].links:
            parts = urlsplit(urljoin(url, href))
            if parts.hostname != "seyble.com":
                continue
            target = SITE + parts.path
            if target not in pages:
                if parts.path.lstrip("/") not in files and parts.path not in ("/affiliates/", "/refund-policy/"):
                    errors.add(f"Broken link to {parts.path} from {url}")
                continue
            if parts.fragment and unquote(parts.fragment) not in pages[target].ids:
                errors.add(f"Missing anchor: {target}#{parts.fragment}")
            if target not in distance:
                distance[target] = distance[url] + 1
                queue.append(target)
    for url in urls - distance.keys():
        errors.add(f"Unreachable: {url}")
    print(f"{len(urls)} sitemap URLs, {len(distance)} reachable, max depth {max(distance.values())}, {len(errors)} errors")
    if errors:
        raise SystemExit("\n".join(sorted(errors)[:25]))


if __name__ == "__main__":
    check()
