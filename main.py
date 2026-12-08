"""Daily tech Short: Hacker News story -> Gemini script -> edge-tts voice -> Pexels footage -> ffmpeg -> YouTube."""
import asyncio, json, os, re, subprocess, sys, tempfile
from pathlib import Path

import requests

W, H = 1080, 1920
VOICE = os.getenv("VOICE", "en-US-AndrewNeural")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
USED = Path(__file__).with_name("used_topics.json")


# ---------- 1. topic ----------
def pick_story():
    used = set(json.loads(USED.read_text())) if USED.exists() else set()
    ids = requests.get("https://hacker-news.firebaseio.com/v0/topstories.json", timeout=20).json()
    for i in ids[:40]:
        if i in used:
            continue
        s = requests.get(f"https://hacker-news.firebaseio.com/v0/item/{i}.json", timeout=20).json()
        if s and s.get("url") and s.get("score", 0) >= 100:
            return s
    sys.exit("no fresh story found")


def article_text(url):
    try:
        html = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"}).text
    except requests.RequestException:
        return ""
    html = re.sub(r"(?s)<(script|style).*?</\1>", " ", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))[:6000]


# ---------- 2. script ----------
PROMPT = """You write viral 45-second YouTube Shorts for a channel called "AI & Tech in 60 Seconds".
Story title: {title}
Story URL: {url}
Article text (may be partial or empty): {text}

Rules:
- Only state facts supported by the title/article. No made-up numbers.
- Line 1 is a hook under 12 words: a bold claim or question. Never "Hey guys".
- 100-130 words total, short punchy sentences, plain English, explain why it matters.
- End with a question that invites comments.
- 5 to 7 scenes. Each scene has the narration text and a 1-3 word generic stock-footage search keyword
  (e.g. "server room", "typing laptop", "city night"), never brand or person names.
Return JSON: {{"title": str (<70 chars, curiosity gap, no clickbait lies, include #shorts),
"description": str (2-3 sentences + source URL + 5 hashtags), "tags": [str, ...10],
"scenes": [{{"text": str, "keyword": str}}]}}"""


def write_script(story):
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
        json={
            "contents": [{"parts": [{"text": PROMPT.format(title=story["title"], url=story["url"], text=article_text(story["url"]))}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        },
        timeout=120,
    )
    r.raise_for_status()
    data = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    assert data["title"] and 3 <= len(data["scenes"]) <= 10, data  # bad output -> fail run, post nothing
    return data


# ---------- 3. voice ----------
async def _tts(text, mp3):
    import edge_tts

    words = []
    with open(mp3, "wb") as f:
        async for c in edge_tts.Communicate(text, VOICE, rate="+8%", boundary="WordBoundary").stream():
            if c["type"] == "audio":
                f.write(c["data"])
            elif c["type"] == "WordBoundary":  # offsets are in 100ns ticks
                words.append((c["offset"] / 1e7, (c["offset"] + c["duration"]) / 1e7, c["text"]))
    return words


# ---------- 4. footage ----------
def fetch_clip(keyword, out, used_ids):
    r = requests.get(
        "https://api.pexels.com/videos/search",
        headers={"Authorization": os.environ["PEXELS_API_KEY"]},
        params={"query": keyword, "orientation": "portrait", "per_page": 15},
        timeout=30,
    )
    r.raise_for_status()
    for v in r.json().get("videos", []):
        if v["id"] in used_ids:
            continue
        files = sorted((f for f in v["video_files"] if (f.get("height") or 0) >= 1280), key=lambda f: f["height"])
        if files:
            used_ids.add(v["id"])
            out.write_bytes(requests.get(files[0]["link"], timeout=120).content)
            return True
    return False


# ---------- 5. edit ----------
def scene_durations(scenes, total):
    """Split total seconds across scenes by word count."""
    counts = [max(1, len(s["text"].split())) for s in scenes]
    return [total * c / sum(counts) for c in counts]


def ass_time(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def write_ass(words, path):
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginV
Style: Default,DejaVu Sans,96,&H00FFFFFF,&H00000000,&H64000000,1,1,6,2,5,0

[Events]
Format: Layer, Start, End, Style, Text
"""
    # ponytail: one word on screen at a time; group into 2-3 word chunks if retention data says so
    lines = [f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Default,{w.upper()}" for s, e, w in words]
    path.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def make_video(script, work):
    voice = work / "voice.mp3"
    words = asyncio.run(_tts(" ".join(s["text"] for s in script["scenes"]), voice))
    total = words[-1][1] + 0.6
    write_ass(words, work / "caps.ass")

    used_ids, segs = set(), []
    for i, (scene, dur) in enumerate(zip(script["scenes"], scene_durations(script["scenes"], total))):
        raw = work / f"raw{i}.mp4"
        if not (fetch_clip(scene["keyword"], raw, used_ids) or fetch_clip("technology", raw, used_ids)):
            sys.exit(f"no footage for {scene['keyword']}")
        seg = work / f"seg{i}.mp4"
        ff("-stream_loop", "-1", "-i", str(raw), "-t", f"{dur:.3f}", "-an",
           "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30,setsar=1",
           "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(seg))
        segs.append(seg)

    (work / "list.txt").write_text("".join(f"file '{s.name}'\n" for s in segs))
    out = work / "final.mp4"
    # subtitles filter path is relative (cwd=work) to dodge Windows drive-colon escaping
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
                    "-i", "voice.mp3", "-vf", "subtitles=caps.ass", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "21", "-c:a", "aac", "-b:a", "160k", "-shortest", "final.mp4"], check=True, cwd=work)
    return out


# ---------- 6. upload ----------
def upload(path, script):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], token_uri="https://oauth2.googleapis.com/token",
                        client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"])
    yt = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {"title": script["title"][:100], "description": script["description"][:4900],
                    "tags": script["tags"][:15], "categoryId": "28"},  # 28 = Science & Technology
        "status": {"privacyStatus": os.getenv("PRIVACY", "private"), "selfDeclaredMadeForKids": False},
    }
    res = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(path), resumable=True)).execute()
    print("uploaded https://youtu.be/" + res["id"])


def main():
    story = pick_story()
    print("story:", story["title"])
    script = write_script(story)
    print(json.dumps(script, indent=2))
    with tempfile.TemporaryDirectory() as d:
        video = make_video(script, Path(d))
        if os.getenv("DRY_RUN"):
            Path("final.mp4").write_bytes(video.read_bytes())
            print("dry run: saved final.mp4, not uploading")
            return
        upload(video, script)
    used = json.loads(USED.read_text()) if USED.exists() else []
    USED.write_text(json.dumps(used + [story["id"]]))


if __name__ == "__main__":
    main()
