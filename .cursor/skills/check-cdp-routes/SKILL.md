---
name: check-cdp-routes
description: Checks and updates Yandex Music desktop routes used by YM-Remote CDP scripts. Use when the user asks to verify, актуализировать, or сверить CDP routes, ymInAppGo paths, album/artist/playlist/track URLs, or after a Yandex Music desktop update.
---

# Check CDP routes

Проект управляет десктопной Яндекс Музыкой по CDP. Навигация живёт в `src/ym_remote/cdp/scripts.py` (`ymInAppGo`, `ymDesktopPath`). Живой клиент открывает query-адреса. Path-style `/album/{id}` и `/artist/{id}` ломают окно: CDP показывает `music-application://desktop/album/{id}.txt` и `chrome-error://chromewebdata/`.

## Когда запускать

- Пользователь просит проверить или актуализировать route в CDP
- После обновления Яндекс Музыки
- После правок `scripts.py`, artist/album/playlist/track/wave сценариев

## Порядок

1. Собери контракт из кода.
   - Все `ymInAppGo(...)` и функции `*Path()` в `src/ym_remote/cdp/scripts.py`
   - Разбор href в `scripts.py`, `bar.py`, `search.py`
   - Тесты `tests/cdp/test_live_routes.py`, `tests/cdp/test_artist_album_scripts.py`, `tests/cdp/test_transaction_queue.py`
2. Статическая сверка:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -q tests/cdp/test_live_routes.py tests/cdp/test_artist_album_scripts.py tests/cdp/test_transaction_queue.py
   ```
3. Подними CDP, если `http://127.0.0.1:9222/json` недоступен:
   ```powershell
   .\cdp\launch-ym-debug.bat
   ```
   Это перезапускает Яндекс Музыку с `--remote-debugging-port=9222`.
4. Живая сверка query-маршрутов. Не открывай path-style адреса вручную. Не запускай probe параллельно с live pytest: оба ходят в одно окно CDP.
   ```powershell
   $env:PYTHONPATH = "src"
   .\.venv\Scripts\python.exe .cursor/skills/check-cdp-routes/scripts/probe_routes.py
   ```
   Скрипт печатает JSON: live hrefs, каждый query-route, итоговый URL и маркеры страницы. В конце возвращает клиент на `/`.
5. Если probe или pytest нашли расхождение — обнови маршруты в `scripts.py`, затем тесты и абзац про маршруты в `application.md`. Path-style можно читать из href, но нельзя передавать в `ymInAppGo` без переписывания через `ymDesktopPath`.
6. Повтори шаги 2 и 4. Полный `pytest -q` обязателен, если менялся код.

## Рабочие адреса десктопа

| Назначение | Адрес | Маркер |
|---|---|---|
| Домой / Моя волна | `/` | `MAIN_PAGE` |
| Поиск | `/search` | `SEARCH_PAGE` |
| Коллекция | `/collection` | `COLLECTION_PAGE`, `COLLECTION_PLAYLIST_WITH_LIKES` |
| Плейлист | `/playlists?playlistUuid=` | `PLAYLIST_PAGE` |
| Альбом | `/album?albumId=` | `ALBUM_PAGE` |
| Трек | `/album/track?albumId=&trackId=` | `TRACK_PAGE` |
| Артист | `/artist?artistId=` | `ARTIST_PAGE` |
| Треки артиста | `/artist/tracks?artistId=` | `ARTIST_TRACKS_PAGE` |
| Знакомое | `/artist/familiar?artistId=` | `ARTIST_FAMILIAR_PAGE` |
| Знакомое, коллекция | `...&tab=collection` | `ARTIST_FAMILIAR_PAGE`; блок `FAMILIAR_YOU_SCROLLABLE_CONTENT_COLLECTION` есть не у каждого артиста |
| Знакомое, волна | `...&tab=vibe` | `ARTIST_FAMILIAR_PAGE`; блок `FAMILIAR_YOU_SCROLLABLE_CONTENT_VIBE` есть не у каждого артиста |

Поиск в сценарии открывается кликом по `NAVBAR_NAVIGATION_ITEM_SEARCH`; href пункта — `/search`.

## Если клиент сломался

Признак: `/json` отдаёт URL с `.txt` или evaluate видит `chrome-error://`. Перезапусти музыку через `.\cdp\launch-ym-debug.bat` и не повторяй path-style переход.

## Отчёт

Кратко перечисли: какие query-route живы, какие адреса в коде расходятся с клиентом, что изменено. Не предлагай path-style как запасной переход для десктопа.
