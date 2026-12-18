"""Refresh static/youtube.json from YouTube and write one log line per run."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

import refresh_playlists

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static" / "youtube.json"
LOG = BASE / "docs" / "youtube-refresh.log"
KEEP_LINES = 300


def public(playlist, items):
    entry = {key: playlist[key] for key in ("name", "id", "cover") if key in playlist}
    entry["items"] = items
    return entry


def fetch():
    """Read every playlist in static/youtube.json again. Return (old, new, changed, missing)."""
    current = json.loads(STATIC.read_text(encoding="utf-8"))
    updated = []
    changed = 0
    missing = []
    with httpx.Client(timeout=30) as client:
        for playlist in current:
            try:
                tracks = refresh_playlists.tracks(playlist, client)
            except httpx.HTTPStatusError as error:
                if error.response.status_code != 404:
                    raise
                # A playlist deleted or made private on YouTube: keep the old data.
                missing.append(playlist.get("id", "?"))
                updated.append(public(playlist, playlist.get("items", [])))
                continue
            if not tracks:
                raise RuntimeError("Danh sách phát rỗng: " + playlist.get("id", "?"))
            items = [
                {key: item[key] for key in ("id", "title", "poster") if key in item}
                for item in tracks
            ]
            if items != playlist.get("items"):
                changed += 1
            updated.append(public(playlist, items))
    return current, updated, changed, missing


def write_log(line):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    lines = LOG.read_text(encoding="utf-8").splitlines() if LOG.exists() else []
    lines.append(line)
    LOG.write_text("\n".join(lines[-KEEP_LINES:]) + "\n", encoding="utf-8")


def main():
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    try:
        current, updated, changed, missing = fetch()
        total = sum(len(playlist["items"]) for playlist in updated)
        if updated != current:
            temp = STATIC.with_suffix(".tmp")
            temp.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(STATIC)
            result = "đã ghi static/youtube.json"
        else:
            result = "không đổi"
        line = f"{stamp} OK: {len(updated)} playlist, {total} video, {changed} playlist đổi, {result}"
        if missing:
            line += "; không đọc được (404, giữ dữ liệu cũ): " + ", ".join(missing)
        print(line)
        write_log(line)
        return 0
    except Exception as error:
        line = f"{stamp} LỖI: {type(error).__name__}: {error}"
        print(line, file=sys.stderr)
        try:
            write_log(line)
        except OSError:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
