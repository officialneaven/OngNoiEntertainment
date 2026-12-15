"""Lấy cờ thế từ thư viện cotuong.top và ghi vào static/puzzles.json.

Cách dùng: python fetch_puzzles.py
"""

import json
import re
import sys
import time
import urllib.request
from pathlib import Path

BASE = "https://cotuong.top"
OUT = Path("static/puzzles.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def get(url: str) -> str:
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", "replace")


def library_dates() -> list[str]:
    dates: list[str] = []
    page = 1
    while True:
        html = get(f"{BASE}/thu-vien" + ("" if page == 1 else f"?page={page}"))
        found = re.findall(r'href="(?:https://cotuong\.top)?/van-co/(\d{4}-\d{2}-\d{2})"', html)
        if not found:
            break
        for date in found:
            if date not in dates:
                dates.append(date)
        page += 1
        if page > 40:
            break
    return dates


def puzzle(date: str) -> dict | None:
    html = get(f"{BASE}/van-co/{date}")
    fen_match = re.search(r'Fen\s*=\s*"([^"]+)"', html)
    moves_match = re.search(r"movesData\s*=\s*(\[[\s\S]*?\])\s*(?:\|\|\s*\[\])?\s*;", html)
    if not fen_match or not moves_match:
        return None
    fen = fen_match.group(1).replace("\\/", "/")
    if not re.match(r"^[rnbakcpRNBAKCP1-9/]+ [rwb] - - 0 1$", fen):
        return None
    try:
        data = json.loads(moves_match.group(1))
    except json.JSONDecodeError:
        return None
    moves = []
    for item in data:
        start = str(item.get("from", ""))
        end = str(item.get("to", ""))
        if not re.match(r"^[a-i]\d{1,2}$", start) or not re.match(r"^[a-i]\d{1,2}$", end):
            moves = []
            break
        moves.append([start, end])
    if not moves:
        return None
    return {"fen": fen, "moves": moves}


def main() -> int:
    games: dict[str, dict] = {}
    if OUT.exists():
        try:
            games = json.loads(OUT.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            games = {}

    dates = library_dates()
    print(f"Thư viện: {len(dates)} ngày")
    added = 0
    for date in dates:
        if date in games:
            continue
        try:
            data = puzzle(date)
        except OSError as error:
            print(f"  {date}: lỗi {error}")
            continue
        if not data:
            print(f"  {date}: không đọc được thế cờ")
            continue
        games[date] = data
        added += 1
        print(f"  {date}: {len(data['moves'])} nước")
        time.sleep(0.3)

    ordered = {date: games[date] for date in sorted(games, reverse=True)}
    OUT.write_text(json.dumps(ordered, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Đã thêm {added}. Tổng {len(ordered)} thế cờ trong {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
