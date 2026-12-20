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
MISSES = BASE / "playlist-misses.json"
KEEP_LINES = 300
DROP_AFTER = 3


def public(playlist, items):
    entry = {key: playlist[key] for key in ("name", "id", "cover", "hidden") if key in playlist}
    entry["items"] = items
    return entry


def load_misses():
    if not MISSES.exists():
        return {}
    try:
        return {key: int(value) for key, value in json.loads(MISSES.read_text(encoding="utf-8")).items()}
    except (ValueError, TypeError, OSError):
        return {}


def save_misses(misses):
    text = json.dumps(misses, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    MISSES.write_text(text, encoding="utf-8")


def fetch(misses):
    """Read every playlist again. Return (old, new, changed, missing, dropped)."""
    current = json.loads(STATIC.read_text(encoding="utf-8"))
    updated = []
    changed = 0
    missing = []
    dropped = []
    with httpx.Client(timeout=30) as client:
        for playlist in current:
            playlist_id = playlist.get("id", "?")
            try:
                tracks = refresh_playlists.tracks(playlist, client)
            except httpx.HTTPStatusError as error:
                if error.response.status_code != 404:
                    raise
                # A playlist deleted or made private on YouTube.
                count = misses.get(playlist_id, 0) + 1
                if count >= DROP_AFTER:
                    misses.pop(playlist_id, None)
                    dropped.append(f"{playlist.get('name', '?')} ({playlist_id})")
                    continue
                misses[playlist_id] = count
                missing.append(f"{playlist_id} lần {count}/{DROP_AFTER}")
                updated.append(public(playlist, playlist.get("items", [])))
                continue
            misses.pop(playlist_id, None)
            if not tracks:
                raise RuntimeError("Danh sách phát rỗng: " + playlist_id)
            items = [
                {key: item[key] for key in ("id", "title", "poster") if key in item}
                for item in tracks
            ]
            if items != playlist.get("items"):
                changed += 1
            updated.append(public(playlist, items))
    return current, updated, changed, missing, dropped


def write_log(line):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    lines = LOG.read_text(encoding="utf-8").splitlines() if LOG.exists() else []
    lines.append(line)
    LOG.write_text("\n".join(lines[-KEEP_LINES:]) + "\n", encoding="utf-8")


def main():
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    misses = load_misses()
    try:
        current, updated, changed, missing, dropped = fetch(misses)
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
        if dropped:
            line += f"; đã bỏ sau {DROP_AFTER} lần 404: " + ", ".join(dropped)
        save_misses(misses)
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
