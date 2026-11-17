# resources.md — external media sources for `kinetix fetch` (Phase C3)

What the stock/SFX adapters may call, how, and under which rules. Facts marked
**(verify)** came from secondary sources during planning (2026-11-18) and must be checked
against the live official docs when the adapter is built; never hardcode from memory.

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
- **Respect rate limits**: read the provider's rate-limit headers, back off on 429 with
  the reason in the error, never retry blindly.

## Providers
| Provider | Media | Auth | Notes |
|---|---|---|---|
| Pexels | photos, video | API key header (`Authorization`) | Free tier 200 req/h, 20k/month; X-Ratelimit headers on success. Video endpoints are moving from `/videos/` to `/v1/videos/` **(verify which)**. Pexels License: free incl. commercial, attribution appreciated **(verify on licence page)**. |
| Pixabay | photos, video, (music on site) | `key` query param | Responses must be cached 24 h; made for real human requests, not bulk automation; images must be downloaded, not hotlinked. Rate limit via headers (older docs: 100/min) **(verify)**. Videos endpoint returns several resolutions. |
| Freesound APIv2 | sound effects | `token` query param (API credential from freesound.org/apiv2/apply); OAuth2 only for original-file downloads | `/apiv2/search/text/` with `filter=license:"Creative Commons 0"` (CC0 default) and duration ranges; results carry `previews` (`preview-hq-mp3`), usable without OAuth2 **(verify)**. Original files need OAuth2: use HQ previews for edits unless the user authorises. |
| Openverse | images, audio (CC / public domain) | anonymous, or OAuth2 client-credentials token (self-registered, higher limits) | `/v1/images/` and `/v1/audio/` with `license` (cc0, by, ...) and `license_type` (commercial, modification); anonymous use is throttled and result counts capped **(verify numbers)**. Every result needs attribution unless CC0/PDM. |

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
