"""Bật hoặc tắt cờ ẩn của một playlist trong playlists.json và static/youtube.json."""
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILES = [BASE / "playlists.json", BASE / "static" / "youtube.json"]


def plain(text):
    return str(text).strip().casefold()


def main(argv):
    show = "--show" in argv
    words = [word for word in argv if not word.startswith("--")]
    if not words:
        print('Dùng: python toggle_hidden.py [--show] "<tên hoặc ID playlist>"')
        print("Không có --show: ẩn playlist. Có --show: hiện lại.")
        return 2
    wanted = plain(" ".join(words))
    changed = []
    for path in FILES:
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        hits = [item for item in data
                if plain(item.get("id", "")) == wanted or plain(item.get("name", "")) == wanted]
        if not hits:
            print(path.name + ": không thấy playlist này")
            continue
        for playlist in hits:
            if show:
                playlist.pop("hidden", None)
            else:
                playlist["hidden"] = True
            changed.append((path.name, playlist["name"]))
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not changed:
        return 1
    action = "hiện lại" if show else "ẩn"
    for name, playlist in changed:
        print(f"{name}: đã {action} playlist {playlist}")
    print("Bước tiếp theo: node build-vercel.mjs, rồi commit và push để bản production cập nhật.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
