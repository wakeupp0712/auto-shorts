"""Channel watcher: pulls YouTube stats, and when a milestone is crossed opens a GitHub issue
(GitHub emails you) with Gemini's read of what's working and what to try next.
Needs YT_REFRESH_TOKEN with youtube.readonly + yt-analytics.readonly scopes (see auth_once.py)."""
import datetime as dt, json, os, sys
from pathlib import Path

import requests

from main import GEMINI_MODELS

STATE = Path(__file__).with_name("watch_state.json")
SUBS = [10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000]
VIEWS = [100, 500, 1000, 5000, 10000, 50000, 100000, 500000, 1000000, 5000000]
VIDEO_VIEWS = [1000, 10000, 100000, 1000000]


def crossed(old, new, steps):
    """Milestones in steps passed going from old to new."""
    return [s for s in steps if old < s <= new]


def stayed(v):
    """% of a video's views that watched past the first seconds (None until analytics has data)."""
    return round(100 * v["engagedViews"] / v["views"]) if v.get("engagedViews") is not None and v.get("views") else None


def token():
    r = requests.post("https://oauth2.googleapis.com/token", timeout=30, data={
        "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"})
    r.raise_for_status()
    return r.json()["access_token"]


def get(url, tok, **params):
    r = requests.get(url, headers={"Authorization": f"Bearer {tok}"}, params=params, timeout=60)
    if r.status_code == 403 and "insufficient" in r.text.lower():
        sys.exit("watcher: YT_REFRESH_TOKEN lacks read scopes - rerun auth_once.py and update the secret")
    r.raise_for_status()
    return r.json()


def fetch(tok):
    yt = "https://www.googleapis.com/youtube/v3/"
    ch = get(yt + "channels", tok, part="statistics,contentDetails", mine="true")["items"][0]
    ids = [i["contentDetails"]["videoId"] for i in get(yt + "playlistItems", tok, part="contentDetails", maxResults=50,
           playlistId=ch["contentDetails"]["relatedPlaylists"]["uploads"]).get("items", [])]
    vids = get(yt + "videos", tok, part="snippet,statistics,status", id=",".join(ids)).get("items", []) if ids else []
    end = dt.date.today()
    try:  # retention etc. per video; analytics lags ~2 days and is empty for brand-new channels
        a = get("https://youtubeanalytics.googleapis.com/v2/reports", tok, ids="channel==MINE", dimensions="video",
                metrics="views,engagedViews,averageViewPercentage,averageViewDuration,subscribersGained", sort="-views", maxResults=25,
                startDate=str(end - dt.timedelta(days=28)), endDate=str(end))
        analytics = {row[0]: dict(zip([h["name"] for h in a["columnHeaders"][1:]], row[1:])) for row in a.get("rows", [])}
    except requests.HTTPError as e:
        print("analytics:", e)
        analytics = {}
    s = ch["statistics"]
    return {"subs": int(s.get("subscriberCount", 0)), "views": int(s.get("viewCount", 0)), "videos": int(s.get("videoCount", 0)),
            "per_video": [{"id": v["id"], "title": v["snippet"]["title"], "published": v["snippet"]["publishedAt"][:10],
                           "privacy": v["status"]["privacyStatus"], "views": int(v["statistics"].get("viewCount", 0)),
                           "likes": int(v["statistics"].get("likeCount", 0)), "comments": int(v["statistics"].get("commentCount", 0)),
                           **analytics.get(v["id"], {})} for v in vids]}


def advice(stats, hits):
    prompt = ("You coach a faceless YouTube Shorts channel 'Byte Brief' (daily tech-news Shorts, auto-generated: "
              "stock visuals, TTS voice, karaoke captions, witty script). It just hit: " + "; ".join(hits) +
              ".\nChannel data (per_video includes averageViewPercentage = retention):\n" + json.dumps(stats) +
              "\nIn under 250 words of markdown: what is working (name specific videos/topics/titles), what is not, "
              "and 3 concrete changes to the titles, hooks, topics or posting that should grow views and subs. No fluff.")
    for model in GEMINI_MODELS:
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=120,
                              json={"contents": [{"parts": [{"text": prompt}]}]})
            if r.ok:
                return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        except requests.RequestException:
            pass
    return "_(Gemini unavailable, no analysis this time)_"


def notify(title, body):
    repo, tok = os.getenv("GITHUB_REPOSITORY"), os.getenv("GITHUB_TOKEN")
    if not (repo and tok):
        print(title, body, sep="\n\n")
        return
    owner = repo.split("/")[0]
    requests.post(f"https://api.github.com/repos/{repo}/issues", timeout=30, headers={"Authorization": f"Bearer {tok}"},
                  json={"title": title, "body": f"@{owner}\n\n{body}"}).raise_for_status()


def main():
    stats = fetch(token())
    old = json.loads(STATE.read_text()) if STATE.exists() else {"subs": 0, "views": 0, "video_views": {}}
    hits = [f"{m:,} subscribers" for m in crossed(old["subs"], stats["subs"], SUBS)]
    hits += [f"{m:,} total views" for m in crossed(old["views"], stats["views"], VIEWS)]
    for v in stats["per_video"]:
        hits += [f'{m:,} views on "{v["title"]}"' for m in crossed(old["video_views"].get(v["id"], 0), v["views"], VIDEO_VIEWS)]
    print(f'subs {stats["subs"]}, views {stats["views"]}, videos {stats["videos"]}; new milestones: {hits or "none"}')
    if hits:
        top = sorted(stats["per_video"], key=lambda v: -v["views"])[:5]
        table = "\n".join(f'| [{v["title"]}](https://youtu.be/{v["id"]}) | {v["views"]:,} | {v.get("averageViewPercentage", "-")} |' for v in top)
        notify("Milestone: " + ", ".join(hits),
               f'**{stats["subs"]:,} subs, {stats["views"]:,} views, {stats["videos"]} videos**\n\n'
               f"| Top videos | Views | Retention % |\n|---|---|---|\n{table}\n\n## What to do next\n{advice(stats, hits)}")
    # stayed% = engaged views / views, the API's closest thing to Studio's "viewed vs swiped away"
    perf = {v["title"]: {"views": v["views"], "stayed%": stayed(v), "retention%": v.get("averageViewPercentage")}
            for v in sorted(stats["per_video"], key=lambda v: -(stayed(v) or -1))}
    print(json.dumps(perf, indent=1))
    STATE.write_text(json.dumps({"subs": stats["subs"], "views": stats["views"],
                                 "video_views": {v["id"]: v["views"] for v in stats["per_video"]}, "performance": perf}))


if __name__ == "__main__":
    main()
