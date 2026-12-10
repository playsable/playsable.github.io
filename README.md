# Seyble

Promotional site for **Seyble**, a free-to-play 2D top-down pixel-art dark-fantasy MMO by Seyble Studios (`@playseyble`), made in Godot.

Live at [https://seyble.com/](https://seyble.com/). The game plays at [/play/](https://seyble.com/play/).

The game is in **open beta**. It is free to play, with no pay-to-win: nobody can buy an advantage. Anything sold is cosmetic only.

## Run locally

This is a static site. Open it through a local server so the module script and images load.

```bash
python3 -m http.server 47231
```

Then visit [http://127.0.0.1:47231](http://127.0.0.1:47231).

The homepage is `index.html`. The homepage, patch notes and legal pages share `css/site.css`. There is no build step. Host the site at the domain root so root-absolute paths (`/css/site.css`, `/#latest`, `/favicon.ico`) resolve.

## Publish a game build

For web releases, copy the export and its updated `play/version.json` into place, then run `python tools/retain_web_builds.py play` before staging `play/` with `git add -A`. This keeps the current and preceding game packs and the engine files each uses in the same release commit.

Before committing a new build, run `python3 tools/build_wiki.py --game /path/to/seyble --manifest play/version.json` (Python 3.9+ and Pillow required). The generator uses the full revision in the manifest, not the game checkout's working tree; version and SHA are visible on every page. Add `--check-only` to validate without replacing `wiki/`. Run `python3 -m unittest discover -s tools -p test_release_wiki.py` for regression checks. Stage `wiki/` with `play/` in the same release commit. Existing `/wiki/` paths and inbound Miraheze links are preserved. External URL availability and editorial visibility still require review.

## Layout

- `index.html` — the homepage
- `js/site.js` — screenshot viewer, trailer player, background loop, launcher OS hint, latest patch notes and world status
- `assets/scenes/` — gameplay captures, thumbnails and world artwork
- `assets/title_logo_pixel09.png` — Seyble wordmark
- `favicon.ico`, `favicon-32.png`, `apple-touch-icon.png` — site icons from the wordmark S
- `assets/fonts/` — Alegreya (SIL Open Font License)
- `assets/skill_sky_full.mp4` — player-controlled film in the schools of magic section
- `assets/ob/` — open-beta homepage art: background loop (`hero-loop.mp4`, cut from the launch trailer), 720p trailer, posters, feature crops, region art, wordmark and share card. Gameplay crops come from native 1920x1080 captures and are exported at integer art-pixel scales; keep `image-rendering: pixelated` on them.
- `assets/trailer/` — launch trailer (`seyble-trailer.mp4` plays on the homepage, `seyble-trailer-full.mp4` is the full-quality download)
- `assets/fonts/Alegreya-Variable.woff2` — compressed Alegreya, preloaded on every page (the TTF stays as a fallback)
