"""Refresh static/youtube.json from YouTube and write one log line per run."""
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

import refresh_playlists
import youtube_public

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


def _annotate(kind: str, title: str, message: str) -> None:
    if os.getenv("GITHUB_ACTIONS") == "true":
        safe = message.replace("\r", " ").replace("\n", " ").replace("::", ": ")
        print(f"::{kind} title={title}::{safe}", file=sys.stderr)


def fetch(misses, *, client_factory=None):
    """Read every playlist again (OAuth trước, tự chuyển sang đọc công khai nếu OAuth lỗi).

    Trả về (old, new, changed, missing, dropped, mode, oauth_error, warnings).
    """
    current = json.loads(STATIC.read_text(encoding="utf-8"))
    updated = []
    changed = 0
    missing = []
    dropped = []
    warnings = []
    modes_used = set()
    oauth_error = None
    oauth_disabled_reason = None

    make_client = client_factory or (lambda: httpx.Client(timeout=30))
    with make_client() as client:
        for playlist in current:
            playlist_id = playlist.get("id", "?")
            try:
                tracks, mode, err = refresh_playlists.tracks_with_mode(
                    playlist,
                    client,
                    allow_public_fallback=True,
                    oauth_disabled_reason=oauth_disabled_reason,
                )
                modes_used.add(mode)
                if mode == "public":
                    time.sleep(0.15)
                if err and oauth_error is None:
                    oauth_error = err
                    oauth_disabled_reason = err
            except httpx.HTTPStatusError as error:
                if error.response.status_code != 404:
                    raise
                # A playlist confirmed deleted/non-existent (404).
                count = misses.get(playlist_id, 0) + 1
                if count >= DROP_AFTER:
                    misses.pop(playlist_id, None)
                    dropped.append(f"{playlist.get('name', '?')} ({playlist_id})")
                    continue
                misses[playlist_id] = count
                missing.append(f"{playlist_id} lần {count}/{DROP_AFTER}")
                updated.append(public(playlist, playlist.get("items", [])))
                continue
            except youtube_public.PrivatePlaylistError as error:
                warnings.append(f"{playlist.get('name', '?')} ({playlist_id}): {error}")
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
    mode_label = "public" if "public" in modes_used else "oauth"
    return current, updated, changed, missing, dropped, mode_label, oauth_error, warnings


def write_log(line):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    lines = LOG.read_text(encoding="utf-8").splitlines() if LOG.exists() else []
    lines.append(line)
    LOG.write_text("\n".join(lines[-KEEP_LINES:]) + "\n", encoding="utf-8")


def main():
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    misses = load_misses()
    try:
        current, updated, changed, missing, dropped, mode, oauth_error, warnings = fetch(misses)
        total = sum(len(playlist["items"]) for playlist in updated)
        if updated != current:
            temp = STATIC.with_suffix(".tmp")
            temp.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(STATIC)
            result = "đã ghi static/youtube.json"
        else:
            result = "không đổi"
        if oauth_error:
            print(
                f"CẢNH BÁO OAuth: {oauth_error}. Đã chuyển sang đọc playlist công khai trực tiếp từ YouTube.",
                file=sys.stderr,
            )
            _annotate(
                "warning",
                "Google OAuth không khả dụng",
                f"{oauth_error} — đã đọc playlist công khai trực tiếp từ YouTube. "
                "Cần cập nhật lại GOOGLE_TOKEN và ONG_LIBRARY nếu muốn dùng playlist riêng tư và Google Drive.",
            )
            mode_tag = f"công khai, OAuth lỗi: {oauth_error}"
        else:
            mode_tag = "OAuth" if mode == "oauth" else "công khai"
        line = f"{stamp} OK ({mode_tag}): {len(updated)} playlist, {total} video, {changed} playlist đổi, {result}"
        if missing:
            line += "; không đọc được (404, giữ dữ liệu cũ): " + ", ".join(missing)
        if dropped:
            line += f"; đã bỏ sau {DROP_AFTER} lần 404: " + ", ".join(dropped)
        if warnings:
            line += "; cảnh báo: " + ", ".join(warnings)
        line = " ".join(line.splitlines())
        save_misses(misses)
        print(line)
        write_log(line)
        return 0
    except Exception as error:
        detail = " ".join(str(error).splitlines())
        line = f"{stamp} LỖI: {type(error).__name__}: {detail}"
        print(line, file=sys.stderr)
        _annotate("error", "Làm mới playlist thất bại", f"{type(error).__name__}: {detail}")
        try:
            write_log(line)
        except OSError:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
