"""Живая сверка query-маршрутов десктопной Яндекс Музыки по CDP."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import urllib.request

from ym_remote.cdp.session import CdpError, CdpSession, CdpUnavailable

SNAPSHOT = r"""
(() => {
  const ids = Array.from(new Set(Array.from(document.querySelectorAll("[data-test-id]")).map((el) => el.getAttribute("data-test-id"))));
  const hrefs = Array.from(new Set(Array.from(document.querySelectorAll("a[href]")).map((a) => a.getAttribute("href") || a.href)));
  return {
    href: location.href,
    pathname: location.pathname,
    search: location.search,
    hrefs: hrefs.slice(0, 80),
    ids,
  };
})()
"""

CASES = (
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


def cdp_pages(port: int) -> list[dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{port}/json", timeout=3) as response:
        pages = json.loads(response.read().decode("utf-8"))
    return [page for page in pages if page.get("type") == "page"]


def first_id(hrefs: list[str], pattern: str) -> str | None:
    compiled = re.compile(pattern)
    for href in hrefs:
        match = compiled.search(href)
        if match:
            return match.group(1)
    return None


async def evaluate(session: CdpSession, expression: str, timeout: float = 12):
    last_error = None
    for _ in range(6):
        try:
            return await session.evaluate(expression, timeout=timeout)
        except (CdpError, CdpUnavailable) as exc:
            last_error = exc
            await asyncio.sleep(0.4)
    raise last_error or CdpUnavailable("CDP не ответил")


async def go(session: CdpSession, path: str) -> dict:
    navigate = f"""
    (async () => {{
      const path = {json.dumps(path)};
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
    await evaluate(session, navigate, timeout=15)
    raw = await evaluate(session, SNAPSHOT, timeout=8)
    if not isinstance(raw, dict):
        return {"error": raw, "asked": path}
    raw["asked"] = path
    return raw


def broken(snap: dict, pages: list[dict]) -> bool:
    href = str(snap.get("href") or "")
    urls = " ".join(str(page.get("url") or "") for page in pages)
    return "chrome-error" in href or href.endswith(".txt") or ".txt" in urls or "chrome-error" in urls


async def main() -> int:
    port = int(os.environ.get("CDP_PORT", "9222"))
    try:
        pages = cdp_pages(port)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"CDP недоступен на порту {port}: {exc}"}, ensure_ascii=False, indent=2))
        return 2

    session = CdpSession(port)
    await session.start()
    report: dict = {"ok": True, "pages": [{"url": page.get("url"), "title": page.get("title")} for page in pages], "routes": []}
    try:
        home = await go(session, "/")
        collection = await go(session, "/collection")
        collection_hrefs = list(collection.get("hrefs") or [])
        hrefs = collection_hrefs + list(home.get("hrefs") or [])
        album = first_id(hrefs, r"(?:albumId=)(\d+)")
        if album:
            album_page = await go(session, f"/album?albumId={album}")
            hrefs.extend(album_page.get("hrefs") or [])
        ids = {
            "album": album,
            "artist": first_id(collection_hrefs, r"(?:artistId=)(\d+)") or first_id(hrefs, r"(?:artistId=)(\d+)"),
            "track": first_id(hrefs, r"(?:trackId=)(\d+)"),
            "playlist": first_id(collection_hrefs, r"playlistUuid=([^&]+)") or first_id(hrefs, r"playlistUuid=([^&]+)"),
        }
        report["ids"] = ids
        report["live_href_samples"] = hrefs[:20]
        missing_ids = [name for name, value in ids.items() if not value]
        if missing_ids:
            report["ok"] = False
            report["error"] = "не найдены id: " + ", ".join(missing_ids)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 1

        for template, marker in CASES:
            path = template.format(**ids)
            snap = await go(session, path)
            pages_now = cdp_pages(port)
            item = {
                "asked": path,
                "href": snap.get("href"),
                "pathname": snap.get("pathname"),
                "search": snap.get("search"),
                "marker": marker,
                "marker_present": marker in set(snap.get("ids") or []),
                "broken": broken(snap, pages_now),
            }
            asked_path, _, asked_query = path.partition("?")
            item["path_ok"] = snap.get("pathname") == asked_path and (not asked_query or asked_query in str(snap.get("search") or ""))
            item["ok"] = bool(item["marker_present"] and item["path_ok"] and not item["broken"])
            report["routes"].append(item)
            if not item["ok"]:
                report["ok"] = False
            if item["broken"]:
                report["error"] = f"клиент сломался на {path}"
                break
        await go(session, "/")
    finally:
        await session.stop()

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        raise
