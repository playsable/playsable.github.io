import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {test} from "node:test";

const grant = /\b500 Aether (?:every month|a month|(?:with )?(?:each|per) paid month)\b/i;
const pages = ["index.html", "ashbound/index.html", "terms/index.html", "refunds/index.html", "patch-notes/index.html", "llms.txt"];

for (const file of pages) {
  test(file, async () => {
    let body;
    if (process.env.SEYBLE_CHECK_LIVE === "1") {
      const url = new URL("/" + file.replace(/index\.html$/, ""), "https://seyble.com");
      url.searchParams.set("stipend_check", Date.now());
      const response = await fetch(url);
      assert.equal(response.status, 200);
      body = await response.text();
    } else {
      body = await readFile(new URL("../" + file, import.meta.url), "utf8");
    }
    assert.match(body, grant);
    assert.doesNotMatch(body, /\b300 Aether (?:every|a|per|each) (?:paid )?month/i);
    if (file === "index.html") {
      for (const section of ['<section class="abh"', '<section[^>]+id="faq"']) {
        assert.match(body.match(new RegExp(section + '[\\s\\S]*?</section>'))?.[0] ?? "", grant);
      }
      const schemas = [...body.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)].map(match => JSON.parse(match[1]));
      const description = JSON.stringify(schemas);
      assert.match(description, grant);
    } else if (file === "ashbound/index.html") {
      for (const key of ["description", "og:description", "twitter:description"]) {
        assert.match(body.match(new RegExp('(?:name|property)="' + key + '" content="([^"]+)"'))?.[1] ?? "", grant);
      }
      assert.match(body.match(/<section class="hero">[\s\S]*?<\/section>/)?.[0] ?? "", grant);
      assert.match(body, /One time[^<]*200 Aether/);
    } else if (file === "patch-notes/index.html") {
      assert.match(body.match(/<article[^>]+id="ashbound">[\s\S]*?<\/article>/)?.[0] ?? "", grant);
    }
  });
}
