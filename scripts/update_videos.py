import json
import os
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "videos.json"
PLAYLIST_ID = "PLA_KgzimUIuXyOcP5WtOYLwdCogSXYdgz"
API_URL = "https://www.googleapis.com/youtube/v3"
HEADERS = {"User-Agent": "Catholic-Prayers-GitHub-Action/1.0"}
RSS_URL = "https://www.youtube.com/feeds/videos.xml"
RETRY = Retry(
    total=3,
    connect=3,
    read=3,
    status=3,
    backoff_factor=1,
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=frozenset({"GET"}),
    respect_retry_after_header=True,
    raise_on_status=False,
)
SESSION = requests.Session()
SESSION.mount("https://", HTTPAdapter(max_retries=RETRY))


def api_get(resource, **params):
    response = SESSION.get(
        f"{API_URL}/{resource}",
        params={"key": os.environ["YOUTUBE_API_KEY"], **params},
        headers=HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def playlist_videos():
    response = SESSION.get(
        RSS_URL,
        params={"playlist_id": PLAYLIST_ID},
        headers=HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    root = ET.fromstring(response.content)
    namespaces = {"atom": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    videos = []
    for entry in root.findall("atom:entry", namespaces):
        video_id = entry.findtext("yt:videoId", "", namespaces)
        published_at = entry.findtext("atom:published", "", namespaces)
        if not video_id or not published_at:
            continue
        try:
            published = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        except ValueError:
            continue
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        videos.append(
            {
                "id": video_id,
                "title": entry.findtext("atom:title", "", namespaces),
                "publishedAt": published_at,
                "published": published,
            }
        )
    if not videos:
        raise RuntimeError("YouTube RSS returned no playable videos for the Full Tank playlist")
    return sorted(videos, key=lambda video: video["published"], reverse=True)


def utc_day_bounds(day):
    start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


def main():
    videos = playlist_videos()
    latest = videos[0]
    video_id = latest["id"]
    title = latest["title"]
    uploaded_at = latest["publishedAt"]
    description = ""
    comments = []

    if os.environ.get("YOUTUBE_API_KEY"):
        details = api_get("videos", part="snippet", id=video_id)
        item = next((item for item in details.get("items", []) if item.get("id") == video_id), None)
        if item is None:
            raise RuntimeError(f"YouTube API returned no details for latest playlist video {video_id}")
        snippet = item["snippet"]
        title = snippet.get("title", title)
        description = snippet.get("description", "")
        uploaded_at = snippet.get("publishedAt", uploaded_at)
        latest.update({"title": title, "description": description, "publishedAt": uploaded_at})
        published = datetime.fromisoformat(uploaded_at.replace("Z", "+00:00"))
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        start, end = utc_day_bounds(published.date())

        try:
            page_token = None
            while True:
                params = {
                    "part": "snippet",
                    "videoId": video_id,
                    "maxResults": 100,
                    "order": "time",
                }
                if page_token:
                    params["pageToken"] = page_token
                response = api_get("commentThreads", **params)
                reached_older_comments = False
                for comment_item in response.get("items", []):
                    comment = comment_item["snippet"]["topLevelComment"]["snippet"]
                    published_at = comment.get("publishedAt", "")
                    if start.isoformat() <= published_at < end.isoformat():
                        comments.append(
                            {
                                "author": comment.get("authorDisplayName", ""),
                                "text": comment.get("textDisplay", ""),
                                "publishedAt": published_at,
                            }
                        )
                    if published_at < start.isoformat():
                        reached_older_comments = True
                if reached_older_comments or not response.get("nextPageToken"):
                    break
                page_token = response["nextPageToken"]
        except requests.HTTPError as error:
            if error.response is None or error.response.status_code != 403:
                raise

    payload = {
        "uploadedDate": uploaded_at[:10],
        "video": {
            "id": video_id,
            "title": title,
            "description": description,
            "uploadedAt": uploaded_at,
        },
        "videos": [
            {
                "id": video["id"],
                "title": video["title"],
                "description": video.get("description", ""),
                "uploadedAt": video["publishedAt"],
                "source": f"https://www.youtube.com/watch?v={video['id']}",
            }
            for video in videos
        ],
        "comments": comments,
        "source": f"https://www.youtube.com/watch?v={video_id}",
        "playlist": f"https://www.youtube.com/playlist?list={PLAYLIST_ID}",
    }
    DATA.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {DATA} with the latest playlist video: {title} ({video_id})")


if __name__ == "__main__":
    main()
