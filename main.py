"""Daily tech Short: Hacker News story -> Gemini script -> edge-tts voice -> Pollinations images -> ffmpeg -> YouTube."""
import asyncio, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

import requests

W, H = 1080, 1920
VOICE = os.getenv("VOICE", "en-US-AndrewNeural")
GEMINI_MODELS = [m for m in (os.getenv("GEMINI_MODEL"), "gemini-flash-latest", "gemini-3-flash-preview") if m]
VIDEO_SCENES = int(os.getenv("VIDEO_SCENES", "2"))  # first N scenes as AI video (free HF GPU quota ~2 clips/day), rest AI images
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
- 130-160 words total, short punchy sentences, plain English, explain why it matters.
- End with a question that invites comments.
- 8 to 10 scenes, each ONE short sentence (fast cuts keep viewers watching).
- Each scene has an "image": a 15-25 word prompt for an AI image/video generator that LITERALLY shows what
  that sentence is about, so a viewer instantly recognises the topic. Name the concrete objects: e.g.
  "a cute penguin mascot guarding a glowing server rack", "green Linux terminal code scrolling on a laptop
  in a dark room", "a hooded hacker pulling glowing network cables out of a server". Never abstract
  patterns, gears, or vague "data streams". Photorealistic, dramatic lighting, close-up, vertical framing.
  Scene 1's visual must be the most striking, scroll-stopping shot. No on-screen text, no real people.
Return JSON: {{"title": str (<70 chars, curiosity gap, no clickbait lies, include #shorts),
"description": str (2-3 sentences + source URL + 5 hashtags), "tags": [str, ...10],
"scenes": [{{"text": str, "image": str}}]}}"""


def write_script(story):
    body = {
        "contents": [{"parts": [{"text": PROMPT.format(title=story["title"], url=story["url"], text=article_text(story["url"]))}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    for attempt in range(6):  # models get retired / overloaded (404/429/503): rotate through the list
        model = GEMINI_MODELS[attempt % len(GEMINI_MODELS)]
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                          headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=body, timeout=120)
        if r.ok:
            break
        print(f"{model}: {r.status_code}, retrying")
        time.sleep(10)
    r.raise_for_status()
    data = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    assert data["title"] and 3 <= len(data["scenes"]) <= 10, data  # bad output -> fail run, post nothing
    return data


# ---------- 3. voice ----------
async def _tts(text, mp3):
    import edge_tts

    words = []
    with open(mp3, "wb") as f:
        async for c in edge_tts.Communicate(text, VOICE, rate=os.getenv("TTS_RATE", "+35%"), boundary="WordBoundary").stream():
            if c["type"] == "audio":
                f.write(c["data"])
            elif c["type"] == "WordBoundary":  # offsets are in 100ns ticks
                words.append((c["offset"] / 1e7, (c["offset"] + c["duration"]) / 1e7, c["text"]))
    return words


# ---------- 4. visuals (Pollinations: free AI images, no key) ----------
def fetch_image(prompt, out, seed):
    url = "https://image.pollinations.ai/prompt/" + requests.utils.quote(f"{prompt}, cinematic, vertical, no text")
    # ponytail: free tier = 1 image / 45s per IP, so 7 scenes take ~5 min; add a Pollinations key if that hurts
    for _ in range(5):
        try:
            r = requests.get(url, params={"width": 1080, "height": 1920, "nologo": "true", "seed": seed}, timeout=120)
            if r.ok and r.headers.get("content-type", "").startswith("image"):
                out.write_bytes(r.content)
                return
        except requests.RequestException:
            pass
        time.sleep(46)
    sys.exit(f"no image for {prompt}")


def fetch_clip(prompt, out, dur):
    """Free text-to-video: LTX-Video on Hugging Face ZeroGPU (~20s per clip; daily GPU quota, more with HF_TOKEN)."""
    from gradio_client import Client

    c = Client("Lightricks/ltx-video-distilled", token=os.getenv("HF_TOKEN") or None, verbose=False)
    v, _ = c.predict(prompt=f"{prompt}, slow cinematic camera movement", height_ui=832, width_ui=480,
                     mode="text-to-video", duration_ui=min(8, round(dur + 0.3, 1)), randomize_seed=True,
                     api_name="/text_to_video")
    out.write_bytes(Path(v["video"]).read_bytes())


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
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV
Style: Default,DejaVu Sans,78,&H00FFFFFF,&H00000000,&H96000000,1,1,7,3,2,90,90,560

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for chunk in caption_chunks(words):
        for i, (s, e, _) in enumerate(chunk):
            end = chunk[i + 1][0] if i + 1 < len(chunk) else e  # no gaps between highlights
            text = " ".join(HILITE % w.upper() if j == i else w.upper() for j, (_, _, w) in enumerate(chunk))
            lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(end)},Default,,0,0,0,,{text}")
    path.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


# spoken word: yellow, slightly bigger; the rest of the phrase stays white
HILITE = r"{\c&H00E5FF&\fscx112\fscy112}%s{\r}"


def caption_chunks(words, max_words=5):
    """Group word timings into short on-screen phrases; break on max_words or a pause > 0.35s."""
    chunks, cur = [], []
    for w in words:
        if cur and (len(cur) == max_words or w[0] - cur[-1][1] > 0.35):
            chunks.append(cur)
            cur = []
        cur.append(w)
    return chunks + [cur] if cur else chunks


def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def make_video(script, work):
    voice = work / "voice.mp3"
    words = asyncio.run(_tts(" ".join(s["text"] for s in script["scenes"]), voice))
    total = words[-1][1] + 0.6
    write_ass(words, work / "caps.ass")

    segs = []
    for i, (scene, dur) in enumerate(zip(script["scenes"], scene_durations(script["scenes"], total))):
        seg = work / f"seg{i}.mp4"
        if i < VIDEO_SCENES:
            clip = work / f"clip{i}.mp4"
            try:
                fetch_clip(scene["image"], clip, dur)
                ff("-stream_loop", "-1", "-i", str(clip), "-t", f"{dur:.3f}", "-an",
                   "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30,setsar=1",
                   "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(seg))
                segs.append(seg)
                continue
            except Exception as e:  # free GPU quota used up / space down -> this scene falls back to an image
                print(f"video scene {i} failed ({e}); using image")
        img = work / f"img{i}.jpg"
        fetch_image(scene["image"], img, seed=abs(hash(scene["image"])) % 10**6)
        frames = max(1, round(dur * 30))
        # slow zoom-in; starting at 1.12x also crops off the corner watermark
        z = f"1.12+0.13*on/{frames}" if i % 2 == 0 else f"1.25-0.13*on/{frames}"  # alternate push-in / pull-out
        zoom = f"zoompan=z='{z}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={W}x{H}:fps=30"
        ff("-framerate", "30", "-loop", "1", "-i", str(img), "-frames:v", str(frames),
           "-vf", f"scale={2*W}:{2*H}:force_original_aspect_ratio=increase,crop={2*W}:{2*H},{zoom},setsar=1",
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
