# resources.md — external media sources for `kinetix fetch` (Phase C3)

What the stock/SFX adapters (`kinetix.fetch`, C3) call, how, and under which rules.
Checked against each provider's official docs on 2026-11-20 (Openverse against its live
OpenAPI schema and real replies; Wikimedia Commons and the Internet Archive live on 2026-11-22); what could not be checked live is marked **(unchecked)**.

## Rules every adapter follows
- **Keys from the environment only**: `KINETIX_PEXELS_KEY`, `KINETIX_PIXABAY_KEY`,
  `KINETIX_FREESOUND_TOKEN`, `KINETIX_OPENVERSE_TOKEN` (optional). Never written to the
  repo, the cache, CREDITS.txt or a response. A missing key is a `KinetixError` whose fix
  names the env var and the provider's key page.
- **Download, never hotlink**: files land in the edit's `assets/<provider>/<id>.<ext>`,
  content-cached under `.kinetix-cache/fetch/` by (provider, id, rendition).
- **Cache API responses** (search results) for 24 h by query: Pixabay requires it, the
  others reward it; it also keeps agents from burning quota on repeated searches.
- **Licence first**: every result carries `licence`, `author`, `source_url`; the adapter
  refuses results whose licence is not in the allowed set for the request (default: free
  for commercial use, no attribution required where the provider offers that filter).
- **CREDITS.txt** in the edit folder is appended on every download (title, author,
  provider, licence, source URL), even when attribution is not required.
- **Bounded responses**: a search returns at most 12 results with a thumbnail URL, size,
  duration and licence; the agent downloads by id.
- **Zero keys works**: video (Wikimedia Commons, then `provider=archive`), photos and sounds
  (Openverse, Commons) need no key at all; a key only upgrades to Pexels/Pixabay/Freesound.
- **Identify ourselves**: every request sends `KinetixHTML/0.1 (open-source local video editor;
  <kinetix.PROJECT_URL>) python-urllib`. Wikimedia's robot policy asks for a contact URL:
  measured, 7 of 12 back-to-back upload.wikimedia.org downloads were 429 without one, 12 of
  12 were 200 with it.
- **Respect rate limits**: read the provider's rate-limit headers, back off on 429 with
  the reason in the error, never retry blindly.

## Providers
| Provider | Media | Auth | Notes |
|---|---|---|---|
| Pexels | photos, video | header `Authorization: <key>` (no Bearer) | `GET https://api.pexels.com/v1/search` and `/v1/videos/search` (`/videos/` is deprecated), `per_page` <= 80, no duration filter on search (we filter). 200 req/h, 20k/month; `X-Ratelimit-Limit/Remaining/Reset` on 2xx only. Pexels License: free incl. commercial, modification OK, attribution not required but the API guidelines ask to credit the photographer and link Pexels: CREDITS.txt does. Videos: `video_files[]` (mp4 renditions + HLS); we take the largest mp4 with a short side <= 1080. Photos: `src.large2x`. |
| Pixabay | photos, video | `key` query param only | `GET https://pixabay.com/api/` and `/api/videos/`, `per_page` 3-200. Results MUST be cached 24 h; real human requests, no mass downloads; download, never hotlink (`webformatURL` links expire in 24 h). 100 req / 60 s per key (`X-RateLimit-*`, 429 "API rate limit exceeded"). Videos: `videos.{large,medium,small,tiny}` (large often empty); we take medium, else small. Licence: free incl. commercial, no attribution required. The key is in the URL, so URLs are never cached, logged or put in errors. |
| Freesound APIv2 | sound effects | header `Authorization: Token <key>` (or `token=`); OAuth2 only for originals | `GET https://freesound.org/apiv2/search/` (the docs' current name; page_size <= 150) with `filter=license:"Creative Commons 0" duration:[0 TO s]` and `fields=id,name,username,license,duration,previews,url` (with `fields`, defaults are not added). Previews (`preview-hq-mp3`, ~128 kbps) need no OAuth2. 60 req/min, 2000/day; 429 with `detail`. The licence value in replies **(unchecked)**: the adapter accepts the name or a `publicdomain/zero` URL and refuses anything else. |
| Openverse | images, audio (CC / public domain) | anonymous; `Authorization: Bearer <token>` from `/v1/auth_tokens/register/` + `/token/` raises limits | `GET https://api.openverse.org/v1/images/` and `/v1/audio/`, `q` <= 200 chars, `license=cc0,pdm` (what we ask), `license_type`, `category`, `length`, `page_size` (20 anonymous). Measured anonymous limits (reply headers): 20/min burst, 200/day (`x-ratelimit-available-anon_*`). Audio `duration` is in MILLISECONDS. Results aggregate Freesound (CC0 previews on cdn.freesound.org), Flickr (images ~1024 px), etc.: `source` names the origin, credited as "Freesound via Openverse". Latency 0.5-9 s per search, and it answered 500/504 now and then (reported as "having trouble", nothing cached). |

| Wikimedia Commons | video, images, audio (CC0 / public domain) | none (User-Agent with contact URL) | Search: `GET https://api.wikimedia.org/core/v1/commons/search/page?q=<words> filetype:video\|bitmap\|audio haswbstatement:P275=Q6938433\|P6216=Q19652&limit=20` (structured data: licence CC0 or copyright status public domain). Then ONE batched `action=query&prop=videoinfo&viprop=url\|size\|mime\|mediatype\|extmetadata\|derivatives&viurlwidth=1920&titles=...` on `en.wikipedia.org` (Commons is the shared repository; same fields). Why not commons.wikimedia.org: it is reset at TLS on some networks (measured on the dev machine; api.wikimedia.org and wikipedia answered). Licence re-checked per file from `extmetadata.License` (`cc0`, `pd*`) / `LicenseShortName`; anything else refused. Videos: the largest WebM transcode (`derivatives`, VP9) with a short side <= 1080, else the original; audio: the mp3 transcode; images: the 1920 px rendition when the original is wider. `utm_*` queries stripped. `Artist` is HTML (stripped for the credit). Latency 0.8-1.5 s per search (two calls); downloads throttle bursts (429: wait a minute). Search results lean scientific (satellite loops, NASA/NOAA) and pronunciations for single words: Openverse stays first for audio. |
| Internet Archive | video (public-domain movies) | none | `GET https://archive.org/advancedsearch.php?q=(title:(w) OR subject:(w)) AND mediatype:movies AND licenseurl:(*publicdomain*) AND format:(MPEG4 OR h.264)&fl[]=identifier,title,creator,licenseurl,runtime&rows=30&output=json`. Full-text queries matched city-council meetings for "city traffic"; title/subject matched street footage. `licenseurl`: `publicdomain/zero` = CC0, `publicdomain/mark` and the retired `licenses/publicdomain` = PDM. `runtime` is free text (`10:22`, `:26`, missing: unknown = 0, dropped by a `seconds` filter). The file needs the item's list: `GET https://archive.org/metadata/<id>` at download only (licence checked again), largest `.mp4` with a short side <= 1080 (else the smallest), from `https://archive.org/download/<id>/<name>`. Search 1.2-5 s; items are often whole films: trim in the edit. |
| Google Gemini API (ADR-112) | lyrics hearing (our vocal stem in, words + times out) | header `x-goog-api-key` from `GEMINI_API_KEY` (env only) | `POST https://generativelanguage.googleapis.com/v1beta/interactions`, `store: false`; transcribe models take `generation_config.transcription_config.mode = {type: verbatim, timestamp_granularities: [word]}` and answer `word_info` annotations (`start_offset` "1.25s"); chat models take `response_format {type: text, mime_type: application/json, schema}`. Inline requests <= 20 MB. Errors: `{"error":{"code":"too_many_requests"\|"service_unavailable"}}` + `Retry-After`. Free tier (2026-11-30, measured): gemini-4 neon/argon/carbon and Pro have 0 quota; hydrogen and the Flash family answered 503 all day; 3.5-transcribe and 3.5-flash-lite answered. Docs: word timestamps "may degrade overall transcription accuracy" and cannot be combined with `custom_vocabulary`. `gemini-api-cli` (google-gemini/gemini-api-cli v0.5.0, sha256-checked) lives in gitignored `tools/`. |

## Built-in, offline, licence-free (preferred when they fit)
- **`sfx` (Phase C2)**: procedural numpy synthesis: risers, sub drops, whooshes, impacts,
  glitches, BPM-synced. Zero network, zero licence.
- **Type library** (`vendor.toml [fonts]`, OFL) and **`/lib`** (GSAP standard licence, MIT).
- **YuNet** face model (MIT), pinned in `vendor.toml`.

## Interactive roto notes (Phase C1)
- SAM2's video predictor caches the image feature of a conditioning frame and keeps
  features of recently visited frames for quick interactions; `add_new_points(frame_idx,
  obj_id, points, labels)` corrects an existing mask without running the memory encoder
  (that runs at propagation). New objects must be added before tracking starts
  (`reset_state` otherwise). Plan: encode a clicked frame once (cached), run only the
  prompt decoder per click for the preview, propagate + MatAnyone2 bake on "bake".
  Latency numbers are not published: measure on our clips before promising a budget.

## Sources consulted (2026-11-18)
- Pexels API docs: https://www.pexels.com/api/documentation/
- Pixabay API docs: https://pixabay.com/api/docs/
- Freesound APIv2 overview: https://www.freesound.org/docs/api/overview.html ;
  CC0 filter example: https://opensource.creativecommons.org/blog/entries/freesound-intro/
- Openverse throttling: https://wordpress.github.io/openverse-api/reference/api/authentication_and_throttling.html
- SAM2 video predictor source (feature caching, add_new_points):
  https://huggingface.co/spaces/fffiloni/SAM2-Image-Predictor/blob/b4568b976cf7161a85528fa25168dc9409e7b917/sam2/sam2_video_predictor.py
