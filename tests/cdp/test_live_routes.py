"""Маршруты десктопной Яндекс Музыки сверяются со скриптами CDP.

Без порта 9222 живые переходы пропускаются. Контракт query-адресов
проверяется всегда.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ym_remote.cdp.scripts import (
    HELPERS,
    album_play_script,
    album_row_script,
    album_wave_script,
    artist_play_script,
    artist_row_script,
    artist_wave_script,
    personal_wave_script,
    playlist_script,
    playlist_wave_script,
    track_page_script,
    track_wave_script,
)
from ym_remote.cdp.session import CdpSession, CdpUnavailable

_SCRIPTS = Path(__file__).resolve().parents[2] / "src" / "ym_remote" / "cdp" / "scripts.py"

QUERY_ROUTES = (
    "/album/track?",
    "/playlists?playlistUuid=",
    "/artist?artistId=",
    "/artist/tracks?artistId=",
    "/artist/familiar?artistId=",
    "&tab=collection",
    "&tab=vibe",
    "/album?albumId=",
    "/collection",
)

LIVE_CASES = (
    ("/", "MAIN_PAGE"),
    ("/search", "SEARCH_PAGE"),
    ("/collection", "COLLECTION_PAGE"),
    ("/playlists?playlistUuid={playlist}", "PLAYLIST_PAGE"),
    ("/album?albumId={album}", "ALBUM_PAGE"),
    ("/artist?artistId={artist}", "ARTIST_PAGE"),
    ("/artist/tracks?artistId={artist}", "ARTIST_TRACKS_PAGE"),
    ("/artist/familiar?artistId={artist}", "ARTIST_FAMILIAR_PAGE"),
    ("/artist/familiar?artistId={artist}&tab=collection", "ARTIST_FAMILIAR_PAGE"),
    ("/artist/familiar?artistId={artist}&tab=vibe", "ARTIST_FAMILIAR_PAGE"),
    ("/album/track?albumId={album}&trackId={track}", "TRACK_PAGE"),
    ("/album/track?trackId={track}", "TRACK_PAGE"),
)


def test_cdp_scripts_navigate_with_desktop_query_routes():
    source = _SCRIPTS.read_text(encoding="utf-8")
    missing = [item for item in QUERY_ROUTES if item not in source]
    assert missing == []
    assert "function ymDesktopPath" in HELPERS
    assert "path = ymDesktopPath(path)" in HELPERS
    generated = "\n".join(
        (
            track_page_script(5, 9, "play"),
            playlist_script("pl-uuid", 5, 9, 0, "play"),
            artist_play_script(36800),
            album_play_script(9001),
            artist_row_script(36800, "tracks", 5, 9, 0, "play"),
            album_row_script(9001, 5, 0, "play"),
            personal_wave_script(),
            track_wave_script(5, 9),
            artist_wave_script(36800),
            album_wave_script(9001),
            playlist_wave_script("pl-uuid", 3, 1),
        )
    )
    assert '"/artist/" +' not in generated
    assert '"/album/" +' not in generated
    assert "/artist/\" +" not in generated
    assert "/album/\" +" not in generated


@pytest.fixture
async def music_page():
    port = int(os.environ.get("CDP_PORT", "9222"))
    session = CdpSession(port)
    try:
        await session.evaluate("1", timeout=2)
    except CdpUnavailable:
        await session.stop()
        pytest.skip(f"Яндекс Музыка с CDP на порту {port} не запущена")
    try:
        yield session
    finally:
        await session.stop()


async def _go(session: CdpSession, path: str) -> dict:
    navigate = f"""
    (async () => {{
      const path = {path!r};
      const router = window.next && window.next.router;
      if (router && typeof router.push === "function") {{
        try {{ await router.push(path); }} catch (error) {{}}
      }}
      for (let tick = 0; tick < 30; tick++) {{
        if ((location.pathname + location.search) === path) break;
        await new Promise((resolve) => setTimeout(resolve, 50));
      }}
      await new Promise((resolve) => setTimeout(resolve, 800));
      return location.pathname + location.search;
    }})()
    """
    await session.evaluate(navigate, timeout=12)
    raw = await session.evaluate(
        """
        (() => ({
          href: location.href,
          pathname: location.pathname,
          search: location.search,
          ids: Array.from(document.querySelectorAll("[data-test-id]")).map((el) => el.getAttribute("data-test-id")),
          hrefs: Array.from(document.querySelectorAll("a[href]")).map((a) => a.getAttribute("href") || a.href),
        }))()
        """,
        timeout=8,
    )
    assert isinstance(raw, dict)
    return raw


def _first(hrefs: list[str], pattern: str) -> str | None:
    import re

    compiled = re.compile(pattern)
    for href in hrefs:
        match = compiled.search(href)
        if match:
            return match.group(1)
    return None


async def test_live_desktop_query_routes_open_expected_pages(music_page: CdpSession):
    home = await _go(music_page, "/")
    collection = await _go(music_page, "/collection")
    hrefs = list(collection.get("hrefs") or []) + list(home.get("hrefs") or [])
    album = _first(hrefs, r"(?:albumId=)(\d+)") or "11089445"
    album_page = await _go(music_page, f"/album?albumId={album}")
    hrefs.extend(album_page.get("hrefs") or [])
    artist = _first(list(collection.get("hrefs") or []), r"(?:artistId=)(\d+)") or _first(hrefs, r"(?:artistId=)(\d+)")
    track = _first(hrefs, r"(?:trackId=)(\d+)")
    playlist = _first(list(collection.get("hrefs") or []), r"playlistUuid=([^&]+)") or _first(hrefs, r"playlistUuid=([^&]+)")
    if not artist or not track or not playlist:
        pytest.fail("на живых страницах не нашлись album/artist/track/playlist для проверки маршрутов")

    ids = {"album": album, "artist": artist, "track": track, "playlist": playlist}
    try:
        for template, marker in LIVE_CASES:
            path = template.format(**ids)
            snap = await _go(music_page, path)
            href = str(snap.get("href") or "")
            assert "chrome-error" not in href, path
            assert not href.endswith(".txt"), path
            present = set(snap.get("ids") or [])
            assert marker in present, f"{path}: нет {marker}, открыто {href}"
            asked_path, _, asked_query = path.partition("?")
            assert snap.get("pathname") == asked_path
            if asked_query:
                assert asked_query in str(snap.get("search") or "")
    finally:
        await _go(music_page, "/")
