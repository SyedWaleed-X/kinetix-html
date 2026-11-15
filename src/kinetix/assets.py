"""Turn a timeline's declared assets into what the page needs to play them.

Each video asset becomes its all-intra proxy (built once, cached) plus a small manifest
entry: where to fetch it, how to configure the decoder, and the byte offset of every frame.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kinetix import cache, media
from kinetix.proxy import Proxy, build_proxy
from kinetix.timeline import Timeline

MOUNT = "assets"  # URL prefix the proxy directory is served under


@dataclass(frozen=True, slots=True)
class VideoAsset:
    proxy: Proxy

    @property
    def key(self) -> str:
        """Content key of the proxy: changes exactly when the footage or proxy format does."""
        return Path(self.proxy.path).stem


def resolve(timeline: Timeline, *, height: int = 720) -> dict[str, VideoAsset]:
    """Build or fetch the proxy for every asset the timeline declares."""
    return {
        asset_id: VideoAsset(build_proxy(media.probe(source), height=height))
        for asset_id, source in timeline.assets.items()
    }


def keys(assets: dict[str, VideoAsset]) -> dict[str, str]:
    return {asset_id: asset.key for asset_id, asset in assets.items()}


def manifest(assets: dict[str, VideoAsset]) -> dict[str, dict[str, Any]]:
    """The `ASSETS` object embedded in edit.html."""
    entries: dict[str, dict[str, Any]] = {}
    for asset_id, asset in assets.items():
        proxy = asset.proxy
        entries[asset_id] = {
            "url": f"{MOUNT}/{Path(proxy.path).name}",
            "codec": proxy.codec,
            "width": proxy.width,
            "height": proxy.height,
            "fps": [proxy.fps_num, proxy.fps_den],
            "size": Path(proxy.path).stat().st_size,
            "offsets": json.loads(Path(proxy.index).read_text(encoding="utf-8")),
        }
    return entries


def mounts() -> dict[str, Path]:
    """What `kinetix.serve` must mount so the page can fetch the proxies."""
    return {MOUNT: cache.folder("proxy")}
