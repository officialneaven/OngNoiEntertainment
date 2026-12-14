"""Refresh titles and ordering for configured playlists without writing to YouTube."""
import json
import re
import unicodedata
from collections import defaultdict
import httpx
import catalog


def tracks(playlist, client):
    url = "https://www.googleapis.com/youtube/v3/playlistItems"
    params = {"part": "snippet", "playlistId": playlist["id"], "maxResults": 50,
              "fields": "nextPageToken,items(snippet(title,resourceId/videoId))"}
    art = {item["id"]: {k: item[k] for k in ("poster","backup") if k in item} for item in playlist["items"]}
    result = []
    token = catalog._token()
    while True:
        response = client.get(url, params=params, headers={"Authorization": "Bearer " + token})
        if response.status_code == 401:
            token = catalog._token(token)
            response = client.get(url, params=params, headers={"Authorization": "Bearer " + token})
        response.raise_for_status()
        data = response.json()
        for entry in data.get("items", []):
            snippet = entry["snippet"]
            video_id = snippet["resourceId"]["videoId"]
            if (not re.fullmatch(r"[\w-]{11}",video_id)
                    or snippet["title"] in ("Deleted video", "Private video")):
                continue
            item = {"id": video_id, "title": snippet["title"]}
            if video_id in art:
                item.update(art[video_id])
            result.append(item)
        if not data.get("nextPageToken"):
            return result
        params["pageToken"] = data["nextPageToken"]


def attach_backups(lists):
    """Pair only unambiguous, exact normalized titles with local Drive inventory."""
    path = catalog.BASE.parent / "drive_map.json"
    if not path.exists():
        return

    def normalized(title):
        return re.sub(r"[\W_]", "", unicodedata.normalize("NFD", title.casefold()))

    candidates = defaultdict(set)
    for path, item in json.loads(path.read_text(encoding="utf-8")).items():
        name = path.split("|")[-1]
        title = re.sub(r"(?:\s*- YouTube|\s*\(\d+\))?\.(mp4|mp3|avi|m4a|mkv|webm)$", "", name, flags=re.I)
        if title != name and re.fullmatch(r"[A-Za-z0-9_-]{10,128}",item.get("id","")):
            candidates[normalized(title)].add(item["id"])
    for playlist in lists:
        for video in playlist["items"]:
            key = normalized(video["title"])
            if len(key) >= 12 and len(candidates[key]) == 1:
                video.setdefault("backup",next(iter(candidates[key])))


if __name__ == "__main__":
    path = catalog.BASE / "playlists.json"
    lists = json.loads(path.read_text(encoding="utf-8"))
    with httpx.Client(timeout=30) as client:
        for playlist in lists:
            updated = tracks(playlist, client)
            if not updated:
                raise SystemExit("Empty playlist. Old data kept.")
            playlist["items"] = updated
    attach_backups(lists)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(lists,ensure_ascii=False,indent=2),encoding="utf-8")
    temp.replace(path)
    print(len(lists), "playlists,", sum(len(p["items"]) for p in lists), "videos")
