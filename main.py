"""Daily tech Short: Hacker News story -> Gemini script -> Gemini voice (edge-tts backup) -> stock footage/photos -> ffmpeg -> YouTube."""
import asyncio, difflib, functools, html as htmllib, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

import requests

import motion

W, H = 1080, 1920
VOICE = os.getenv("VOICE", "en-US-AndrewNeural")
GEMINI_MODELS = [m for m in (os.getenv("GEMINI_MODEL"), "gemini-flash-latest", "gemini-3-flash-preview", "gemini-flash-lite-latest") if m]
USED = Path(__file__).with_name("used_topics.json")


# ---------- 1. topic ----------
def pick_story():
    used = set(json.loads(USED.read_text())) if USED.exists() else set()
    ids = requests.get("https://hacker-news.firebaseio.com/v0/topstories.json", timeout=20).json()
    cands = []
    for i in ids[:40]:
        if i in used:
            continue
        s = requests.get(f"https://hacker-news.firebaseio.com/v0/item/{i}.json", timeout=20).json()
        if s and s.get("url") and s.get("score", 0) >= 100:
            cands.append(s)
            if len(cands) == 12:
                break
    if not cands:
        sys.exit("no fresh story found")
    # a blocked page means a script from the headline alone and no article shots: prefer stories we can read
    cands = [s for s in cands if len(article_text(s["url"])) > 1000] or cands
    return cands[viral_pick([s["title"] for s in cands])]


def viral_pick(titles):
    """HN ranks by developer interest; Shorts reach needs mass appeal. Ask Gemini, fall back to the top story."""
    listing = "\n".join(f"{i}. {t}" for i, t in enumerate(titles))
    return gemini_choice(
        "Which ONE of these tech stories are the most people typing into YouTube search today? Nearly all of this "
        "channel's views come from search, on names people already know: its hits were about Anna's Archive being down, "
        "GTA, Google Gemini, Meta's Muse AI and HDMI DRM; stories with no famous name got zero views. Pick a story about "
        "a specific, widely known app, website, game, gadget or company where something just happened that its users "
        "would look up: it is down, banned, hacked, leaking data, getting pricier, forcing a change, or being removed. "
        "Reject medical and science research, think pieces, history, niche hobby projects, unknown startups and tools "
        "only developers use.\n"
        f"{listing}", len(titles))


def gemini_choice(question, n):
    """Ask Gemini to pick one of n numbered options; 0 if it is down or answers nonsense."""
    r = gemini({"contents": [{"parts": [{"text": question + '\nReply JSON {"best": index}'}]}],
                "generationConfig": {"responseMimeType": "application/json"}}, tries=4)
    try:
        best = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])["best"]
        return best if isinstance(best, int) and 0 <= best < n else 0
    except Exception:  # the first option is still a fine pick
        return 0


@functools.lru_cache  # best_script drafts the same story several times
def article_text(url):
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    except requests.RequestException:
        return ""
    if "charset" not in r.headers.get("content-type", "").lower():
        r.encoding = r.apparent_encoding  # requests would assume latin-1 and garble quotes and dashes
    return page_text(r.text)


def page_text(html):
    """First 6000 characters of readable text, starting at the headline so menus don't use up the budget."""
    html = re.sub(r"(?s)<(script|style|nav|footer|svg|noscript)\b.*?</\1>", " ", html)
    h1 = html.find("<h1")
    if h1 > 0 and len(re.sub(r"<[^>]+>", "", html[h1:])) > 1000:  # a late <h1> is not the headline
        html = html[h1:]
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", html)))[:6000]


# ---------- 2. script ----------
PROMPT = """You write viral 20-second YouTube Shorts for a channel called "Byte Brief".
Story title: {title}
Story URL: {url}
Article text (may be partial or empty): {text}

Rules:
- Only state facts supported by the title/article. No made-up numbers.
- If the article says the problem is already fixed or limited (patched, recalled, one country only), say so in the script.
- Pick ONE spicy, outrageous hot take on the story that many viewers will want to argue with
  (e.g. "This is the best thing that's happened to hackers all year", "Honestly? They deserved this bug.",
  "Your job is safer than ever, and that's the bad news"). It is clearly OPINION, never a false fact, and
  punches at companies, tech trends and industry habits, never at victims, groups of people or individuals.
- Line 1 IS that hot take, under 10 words, stated with total confidence, and it says the NAME of the app, company or
  gadget the story is about. Never "Hey guys", never a soft intro.
- 45-55 words total, short punchy sentences, plain English: hot take, the facts, why it matters, double down.
- Frame the story around what it means for an ordinary viewer (their money, data, devices, bills), not for developers.
- Voice: a witty, slightly sarcastic tech friend, not a news anchor. Weave in 2-3 jokes:
  meta humour (self-aware about being a 20-second Short, the algorithm, the viewer doom-scrolling at 2am,
  "your PM", "works on my machine", "just restart it", tech CEOs' keynote energy) and current internet/dev
  meme culture you are confident is real and widely known. Jokes ride on top of the facts, never replace or
  distort them; never mock victims of harm; no slurs, no politics. If the story is about a death, illness,
  layoffs, disaster or other sad news, skip the jokes AND the hot take and keep a warm, respectful tone.
- Second-to-last scene dares viewers to disagree in the comments ("Change my mind." / "Prove me wrong below.").
- The final scene is a complete, punchy closing sentence of its own: the sharpest joke or consequence, one that makes
  line 1 hit harder if the video replays. Never end on a dangling half-sentence like "because:" or "which means that:".
- 5 to 6 scenes, each ONE short sentence (fast cuts keep viewers watching).
- Each scene has "queries": 3 alternative 2-3 word searches for a stock photo/video library, best first, that
  LITERALLY show the sentence's subject in a modern tech setting, e.g. "developer laptop code", "data center
  servers", "hacker keyboard dark", "smartphone app screen", "cloud server room", "programmer office night".
  Concrete tech scenes only. NO metaphors (no padlocks, chains, stop signs, magnifying glasses, thinking people,
  gates), no brand or product names, no people's names.
- Each scene also has an "image": a 15-25 word photorealistic image prompt for the same shot (fallback only),
  with no text, letters, signs or screens with words in it.
- Each scene also has a "visual": what the screen shows while the line is spoken. Four kinds:
  {{"kind": "article", "big": str, "mark": str}}  a real screenshot of the article with "mark" highlighted. "mark" is
     3-10 consecutive words copied EXACTLY, character for character, from the article's headline or body text above
     (never from menus, never reworded). Use it for 2-3 scenes, always including scene 1. If the article text is empty, use none.
  {{"kind": "compare", "big": "", "compare": [{{"label": str, "value": str}}, {{"label": str, "value": str}}]}}  two bars.
     Only when the story really has two comparable numbers in the SAME unit, e.g. BEFORE "6 min" / AFTER "2 min". At most once.
  {{"kind": "photo", "big": str}}  the "image" picture. At most 2 scenes.
  {{"kind": "text", "big": str}}  just huge words. Good for the punchline and the final scene.
  "big" is 1-4 words (under 24 characters) of huge on-screen text: the single number or punch of that line, e.g. "$10,000",
  "7 YEARS", "THEY KNEW". Never the full sentence, never a bland label like "DATA ANALYSIS" or "TECHNOLOGY". Write numbers as digits, and only numbers the article states.
Return JSON: {{"hook": str (2-6 words: line 1's provocative claim squeezed down, e.g. "Patches beat sleep", never advice or a neutral summary),
"delivery": str (under 15 words: how a real person would say this script to a friend, matching its mood,
e.g. "dry and amused, fast pace, slight disbelief"; always brisk, except warm and calm for sad news),
"title": str (<70 chars, include #shorts. People find these by SEARCH: start with the exact name they would type, then what
happened in plain words they would also type, then the sting, e.g. "Anna's Archive is down again, and it's not coming back",
"How Muse AI got into your WhatsApp". Never a riddle that hides the subject, never the word "officially", no clickbait lies),
"description": str (first sentence says in plain words what happened and to which product, then 1-2 more + source URL + 5 hashtags),
"tags": [str, ...10: the phrases people would type to find this story, most likely first],
"sad": bool (true only for death, illness, layoffs, disaster),
"scenes": [{{"text": str, "queries": [str, str, str], "image": str, "visual": {{...}}}}]}}"""


def gemini(body, tries=12):
    r = None
    for attempt in range(tries):  # models get retired / overloaded / slow (404/429/503/timeout): rotate through the list
        model = GEMINI_MODELS[attempt % len(GEMINI_MODELS)]
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=body, timeout=180)
            if r.ok:
                break
            print(f"{model}: {r.status_code}, retrying")
        except requests.RequestException as e:
            print(f"{model}: {type(e).__name__}, retrying")
        time.sleep(15)
    return r


def write_script(story):
    r = gemini({
        "contents": [{"parts": [{"text": PROMPT.format(title=story["title"], url=story["url"], text=article_text(story["url"]))}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    })
    if r is None:
        sys.exit("Gemini unreachable")
    r.raise_for_status()
    data = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    if isinstance(data, list):  # Gemini sometimes wraps the object in a list
        data = data[0]
    assert data["title"] and 3 <= len(data["scenes"]) <= 10, data  # bad output -> fail run, post nothing
    # a field Gemini forgot must not kill the upload after 20 minutes of rendering
    data["tags"] = [str(t) for t in data.get("tags") or []]
    data["description"] = data.get("description") or data["title"]
    if story["url"] not in data["description"]:
        data["description"] += "\n\nSource: " + story["url"]
    for s in data["scenes"]:
        s.setdefault("image", s["text"])
    return data


def best_script(story, n=3):
    """Fewer, better uploads: draft n scripts, let Gemini judge which one a scroller would actually watch."""
    drafts = [write_script(story)]  # first draft must work, else the run fails as before
    for _ in range(n - 1):
        try:
            drafts.append(write_script(story))
        except (SystemExit, AssertionError, requests.RequestException, ValueError, KeyError, TypeError):
            pass
    listing = "\n\n".join(f"{i}. hook text: {d.get('hook')}\ntitle: {d['title']}\n" + " ".join(s["text"] for s in d["scenes"])
                           for i, d in enumerate(drafts))
    best = gemini_choice("You edit a YouTube Shorts channel. Which ONE of these scripts for the same story will make the most "
                         "viewers stop scrolling in the first second, watch to the end and comment? Judge the hook first, then "
                         "pace, humour, clarity, and whether the title starts with the name people would search for. Reject any draft with claims the others don't support.\n\n" + listing, len(drafts))
    print(f"best of {len(drafts)} drafts: {best}")
    return drafts[best]


# ---------- 3. voice ----------
async def _tts(text, mp3):
    import edge_tts

    words = []
    with open(mp3, "wb") as f:
        async for c in edge_tts.Communicate(text, VOICE, rate=os.getenv("TTS_RATE", "+10%"), boundary="WordBoundary").stream():
            if c["type"] == "audio":
                f.write(c["data"])
            elif c["type"] == "WordBoundary":  # offsets are in 100ns ticks
                words.append((c["offset"] / 1e7, (c["offset"] + c["duration"]) / 1e7, c["text"]))
    return words


def gemini_tts(text, out, style):
    """Gemini TTS: free tier, far more human than edge-tts, but ~10 requests/day and no word timings (see align)."""
    import base64
    for model in ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"):
        for _ in range(2):
            try:
                r = requests.post("https://generativelanguage.googleapis.com/v1beta/interactions", timeout=180,
                                  headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
                                  json={"model": model, "response_format": {"type": "audio"},
                                        "input": [{"type": "user_input", "content": [{"type": "text", "text": text,
                                                   "annotations": [{"type": "speech_metadata", "style": style}]}]}],
                                        "generation_config": {"speech_config": [{"voice": os.getenv("GEMINI_VOICE", "Puck")}]}})
                if r.ok:
                    audio = [c["data"] for s in r.json()["steps"] if s["type"] == "model_output"
                             for c in s["content"] if c["type"] == "audio"]
                    out.write_bytes(base64.b64decode(audio[-1]))
                    return True
                print(f"  {model}: {r.status_code} {r.text[:200]}")
            except (requests.RequestException, ValueError, KeyError, IndexError) as e:
                print(f"  {model}: {type(e).__name__}")
            time.sleep(15)
    return False


def align(text, heard):
    """Timings from speech recognition, spelling from the script. heard = [(start, end, word)]. None if they don't match."""
    norm = lambda w: re.sub(r"\W", "", w).lower()
    script = [w for w in text.split() if norm(w)]
    blocks = difflib.SequenceMatcher(None, [norm(w) for w in script], [norm(h[2]) for h in heard], False).get_matching_blocks()
    if sum(b.size for b in blocks) < 0.6 * len(script):
        return None
    times, i, j = [], 0, 0
    for b in blocks:  # words between two matches share the time between them evenly
        gap = b.a - i
        lo = times[-1][1] if times else 0.0
        hi = heard[b.b][0] if b.size else heard[-1][1] if b.b > j else lo + 0.3 * gap
        times += [(lo + (hi - lo) * k / gap, lo + (hi - lo) * (k + 1) / gap) for k in range(gap)]
        times += [heard[b.b + k][:2] for k in range(b.size)]
        i, j = b.a + b.size, b.b + b.size
    return [(s, e, w.strip('.,!?;:"\u201c\u201d')) for (s, e), w in zip(times, script)]


def pcm16k(path):
    """Audio as the 16 kHz float array Whisper wants. Its own file reader breaks on newer PyAV versions."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def tempo(n_words, seconds, wpm):
    """Speed-up that brings the voice to wpm words a minute. Never slows it down; past 1.4x it stops sounding human."""
    return min(1.4, max(1.0, wpm * seconds / 60 / n_words))


def quicken(path, n_words, wpm):
    """Gemini reads anywhere from 105 to 165 words a minute whatever the style says: cut dead air, then even out the pace."""
    cut, done = path.with_name("cut.wav"), path.with_name("quick.wav")
    ff("-i", str(path), "-af", "silenceremove=stop_periods=-1:stop_duration=0.3:stop_silence=0.15:stop_threshold=-40dB", str(cut))
    rate = tempo(n_words, len(pcm16k(cut)) / 16000, wpm)
    ff("-i", str(cut), "-af", f"atempo={rate:.3f}", str(done))
    done.replace(path)
    print(f"  pace: {rate:.2f}x")


def narrate(text, out, style, wpm=190):
    """Natural Gemini voice + recognised word timings; falls back to edge-tts so a run never dies on the voice."""
    if os.getenv("GEMINI_API_KEY") and gemini_tts(text, out, style):
        try:
            quicken(out, len(text.split()), wpm)
            from faster_whisper import WhisperModel
            segs, _ = WhisperModel("base.en", device="cpu", compute_type="int8").transcribe(pcm16k(out), word_timestamps=True)
            words = align(text, [(w.start, w.end, w.word) for s in segs for w in s.words])
            if words:
                print("voice: gemini"); return words
            print("  voice did not match the script")
        except Exception as e:  # model download / decode problems must not cost the day's Short
            print(f"  word timing: {type(e).__name__}: {e}")
    print("voice: edge-tts")
    return tts(text, out)


def tts(text, mp3):
    """edge-tts is a free unofficial endpoint that sometimes drops the socket: retry before failing the run."""
    for attempt in range(5):
        try:
            words = asyncio.run(_tts(text, mp3))
            if words:
                return words
        except Exception as e:  # edge_tts raises its own exception types
            print(f"tts attempt {attempt + 1}: {type(e).__name__}")
        time.sleep(20)
    sys.exit("TTS failed")


# ---------- 4. visuals: free stock (Pixabay video/photo if PIXABAY_KEY, else Openverse photos), AI image last ----------
UA = {"User-Agent": "ByteBriefBot/1.0 (https://github.com/wakeupp0712/auto-shorts)"}  # Wikimedia 429s generic UAs


def pixabay(query, kind):
    key = os.getenv("PIXABAY_KEY")
    if not key:
        return []
    url = "https://pixabay.com/api/videos/" if kind == "video" else "https://pixabay.com/api/"
    extra = {} if kind == "video" else {"image_type": "photo", "orientation": "vertical"}
    r = requests.get(url, params={"key": key, "q": query, "per_page": 15, "safesearch": "true", **extra}, timeout=30)
    if not r.ok:
        return []
    out = []
    for h in r.json().get("hits", []):
        if kind == "video":
            v = h["videos"].get("large") if h["videos"].get("large", {}).get("url") else h["videos"]["medium"]
            out.append((f"pxv{h['id']}", v["url"], v["width"], v["height"], None))
        else:
            out.append((f"pxi{h['id']}", h["largeImageURL"], h["imageWidth"], h["imageHeight"], None))
    return out


def wiki_thumb(url):
    """Wikimedia originals can be 6MB+; their 1920px thumbnail is plenty for 1080p and keeps vision requests small."""
    m = re.match(r"(https://upload\.wikimedia\.org/wikipedia/commons)/(\w/\w\w)/([^/]+\.jpe?g)$", url.split("?")[0], re.I)
    return f"{m[1]}/thumb/{m[2]}/{m[3]}/1920px-{m[3]}" if m else url


def openverse(query):
    # cc0/pdm/by only: all allow commercial reuse; by needs credit (added to the description)
    r = requests.get("https://api.openverse.org/v1/images/", headers=UA, timeout=30,
                     params={"q": query, "license": "cc0,pdm,by", "size": "large", "mature": "false", "page_size": 20})
    if not r.ok:
        print(f"  openverse: {r.status_code}")
        return []
    return [(f"ov{x['id']}", wiki_thumb(x["url"]), x.get("width") or 0, x.get("height") or 0,
             None if x["license"] in ("cc0", "pdm") else f'"{x["title"]}" by {x["creator"]} ({x["license"].upper()} {x["foreign_landing_url"]})')
            for x in r.json().get("results", [])]


def gemini_pick(scene, images):
    """Gemini vision: which candidate image best shows this narration line? Returns index or None."""
    import base64
    parts = [{"text": f'Narration line of a tech news video: "{scene["text"]}"\n'
              f"Below are {len(images)} candidate stock images numbered 0..{len(images)-1}. Pick the ONE that a viewer "
              "would instantly see as literally matching the line, sharp, modern, professional, no visible logos/brands, "
              'no unrelated people. Reply JSON {"best": index} or {"best": null} if none fits.'}]
    for i, b in enumerate(images):
        parts += [{"text": f"image {i}:"}, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b).decode()}}]
    for attempt in range(4):
        model = GEMINI_MODELS[attempt % len(GEMINI_MODELS)]
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=120,
                              json={"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json"}})
            if not r.ok:
                print(f"  vision {model}: {r.status_code}")
            if r.ok:
                best = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"]).get("best")
                return best if isinstance(best, int) and 0 <= best < len(images) else None
        except (requests.RequestException, ValueError, KeyError):
            pass
        time.sleep(10)
    return 0  # vision down (503/429): trust the top search hit rather than drop real stock for an AI image


def fetch_visual(scene, out_stem, used, prev=None):
    """Returns (path, is_video, credit). Real stock first (Gemini-vetted for relevance), AI image last."""
    queries = scene.get("queries") or [scene.get("query") or scene["text"]]
    if os.getenv("AI_FIRST") and cf_image(scene["image"], out_stem.with_suffix(".jpg")):
        print("scene: cloudflare AI image"); return out_stem.with_suffix(".jpg"), False, None
    spare = None  # a candidate Gemini rejected: still beats a crashed run
    for q in queries:
        for hid, url, w, h, credit in pixabay(q, "video")[:3]:  # stock video: big quality win, trust top hits
            if hid in used or min(w, h) < 720:
                continue
            try:
                r = requests.get(url, headers=UA, timeout=120)
            except requests.RequestException:
                continue
            if r.ok and len(r.content) > 100_000:
                used.add(hid)
                path = out_stem.with_suffix(".mp4")
                path.write_bytes(r.content)
                print(f"scene: {q!r} -> video {hid}"); return path, True, credit
        cands = []
        for hid, url, w, h, credit in pixabay(q, "photo") + openverse(q):
            if hid in used or min(w, h) < 1400 or len(cands) == 4:
                continue
            try:
                r = requests.get(url, headers=UA, timeout=25)
            except requests.RequestException:
                continue
            if r.ok and len(r.content) > 80_000 and r.headers.get("content-type", "").startswith("image/jpeg"):
                cands.append((hid, r.content, credit))
        print(f"  {q!r}: {len(cands)} candidates")
        if cands:
            spare = spare or cands[0]
            best = gemini_pick(scene, [c[1] for c in cands])
            if best is not None:
                hid, data, credit = cands[best]
                used.add(hid)
                path = out_stem.with_suffix(".jpg")
                path.write_bytes(data)
                print(f"scene: {q!r} -> stock {hid}"); return path, False, credit
    path = out_stem.with_suffix(".jpg")
    if not fetch_image(scene["image"], path, seed=abs(hash(scene["image"])) % 10**6):
        if spare:
            print(f"scene: AI image failed -> unvetted stock {spare[0]}")
            used.add(spare[0]); path.write_bytes(spare[1]); return path, False, spare[2]
        if prev:
            print("scene: AI image failed -> reusing previous visual"); return prev
        sys.exit(f"no image for {scene['image']}")
    ff("-i", str(path), "-vf", "crop=iw:ih*0.93:0:0", "-q:v", "2", str(path.with_name(path.stem + "c.jpg")))  # cut watermark
    return path.with_name(path.stem + "c.jpg"), False, None


def cf_image(prompt, out):
    """Cloudflare Workers AI FLUX schnell: free 10k neurons/day (~1k images), far more reliable than Pollinations."""
    acct, tok = os.getenv("CF_ACCOUNT_ID"), os.getenv("CF_API_TOKEN")
    if not (acct and tok):
        return False
    import base64
    try:  # ponytail: schnell is 1024x1024 only; the vertical crop softens it. FLUX.2 klein if it looks too soft
        r = requests.post(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/black-forest-labs/flux-1-schnell",
                          headers={"Authorization": f"Bearer {tok}"}, timeout=120,
                          json={"prompt": f"{prompt}, cinematic, photorealistic, no text", "steps": 8})
        img = r.json().get("result", {}).get("image") if r.ok else None
    except (requests.RequestException, ValueError):
        img = None
    if not img:
        print(f"  cloudflare: {r.status_code if 'r' in locals() else 'error'}")
        return False
    out.write_bytes(base64.b64decode(img))
    return True


def fetch_image(prompt, out, seed):
    """Last resort: AI image. Cloudflare FLUX if configured, else Pollinations (free, no key)."""
    if cf_image(prompt, out):
        return True
    url = "https://image.pollinations.ai/prompt/" + requests.utils.quote(f"{prompt}, cinematic, vertical, no text")
    # ponytail: free tier = 1 image / 45s per IP; only hit when stock search finds nothing
    for _ in range(5):
        try:
            r = requests.get(url, params={"width": 1080, "height": 1920, "nologo": "true", "seed": seed}, timeout=120)
            if r.ok and r.headers.get("content-type", "").startswith("image"):
                out.write_bytes(r.content)
                return True
        except requests.RequestException:
            pass
        time.sleep(46)
    return False


# ---------- 5. edit ----------
def scene_durations(scenes, total):
    """Split total seconds across scenes by word count."""
    counts = [max(1, len(s["text"].split())) for s in scenes]
    return [total * c / sum(counts) for c in counts]


def ass_time(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def write_ass(words, path, hook="", hook_end=2.2):
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV
Style: Default,DejaVu Sans,70,&H00FFFFFF,&H00000000,&H96000000,1,1,7,3,2,90,190,680
Style: Hook,DejaVu Sans,92,&H0000E5FF,&H00000000,&H96000000,1,1,8,4,8,70,70,260

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [f"Dialogue: 1,{ass_time(0)},{ass_time(hook_end)},Hook,,0,0,0,,{{\\fad(0,250)}}{hook.upper()}"] if hook else []
    for chunk in caption_chunks(words):
        for i, (s, e, _) in enumerate(chunk):
            end = chunk[i + 1][0] if i + 1 < len(chunk) else e  # no gaps between highlights
            text = " ".join(HILITE % w.upper() if j == i else w.upper() for j, (_, _, w) in enumerate(chunk))
            lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(end)},Default,,0,0,0,,{text}")
    path.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


# spoken word: yellow, slightly bigger; the rest of the phrase stays white
HILITE = r"{\c&H00E5FF&\fscx112\fscy112}%s{\r}"


def sentence_starts(text):
    """Word numbers that begin a sentence: the natural voice barely pauses there, so timing alone misses them."""
    toks = [w for w in text.split() if re.sub(r"\W", "", w)]
    return {i + 1 for i, w in enumerate(toks) if re.search(r"[.?!:][\"'\u201d\u2019)]*$", w)}


def caption_chunks(words, max_words=4, breaks=()):
    """Group word timings into short on-screen phrases; break on max_words, a pause > 0.25s or a new sentence."""
    chunks, cur = [], []
    for i, w in enumerate(words):
        if cur and (len(cur) == max_words or i in breaks or w[0] - cur[-1][1] > 0.25):
            chunks.append(cur)
            cur = []
        cur.append(w)
    return chunks + [cur] if cur else chunks


def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def make_video(script, work, story=None):
    voice = work / "voice.mp3"
    words = narrate(" ".join(s["text"] for s in script["scenes"]), voice,
                    script.get("delivery") or "natural and conversational, like telling a friend some news",
                    165 if script.get("sad") else 190)
    spoken = " ".join(s["text"] for s in script["scenes"])
    words = align(spoken, words) or words  # script spelling, one timing per word
    total = words[-1][1] + 0.6
    if story:
        try:
            video = motion.make(script, story["title"] + " " + article_text(story["url"]), story["url"], words,
                                scene_durations(script["scenes"], total), caption_chunks(words, breaks=sentence_starts(spoken)),
                                total, voice, work, cf_image)
            print("look: motion")
            return video
        except Exception as e:  # never lose the day's Short to the new look: draw it the old way
            print(f"look: AI images, motion failed: {type(e).__name__}: {e}")
    # hook text sits on screen for the whole first scene: sound-off scrollers decide in ~1s
    write_ass(words, work / "caps.ass", script.get("hook") or re.sub(r"#\w+", "", script["title"]).strip(),
              max(2.2, scene_durations(script["scenes"], total)[0]))

    segs, used, credits, prev = [], set(), [], None
    enc = ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p"]
    for i, (scene, dur) in enumerate(zip(script["scenes"], scene_durations(script["scenes"], total))):
        seg = work / f"seg{i}.mp4"
        src, is_video, credit = prev = fetch_visual(scene, work / f"src{i}", used, prev if i else None)
        if credit and credit not in credits:
            credits.append(credit)
        frames = max(1, round(dur * 30))
        if is_video:
            ff("-stream_loop", "-1", "-i", str(src), "-t", f"{dur:.3f}", "-an",
               "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},fps=30,setsar=1",
               *enc, str(seg))
        else:
            # Ken Burns: slow push-in / pull-out, rendered from a 2x canvas so the motion stays sharp
            z = (f"1.0+0.25*on/{frames}" if i == 0 else  # scene 1: stronger punch-in for the hook
                 f"1.0+0.12*on/{frames}" if i % 2 == 0 else f"1.12-0.12*on/{frames}")
            zoom = f"zoompan=z='{z}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={W}x{H}:fps=30"
            ff("-framerate", "30", "-loop", "1", "-i", str(src), "-frames:v", str(frames),
               "-vf", f"scale={2*W}:{2*H}:force_original_aspect_ratio=increase:flags=lanczos,crop={2*W}:{2*H},{zoom},setsar=1",
               *enc, str(seg))
        segs.append(seg)
    if credits:
        script["description"] += "\n\nVisuals: " + "; ".join(credits)

    (work / "list.txt").write_text("".join(f"file '{s.name}'\n" for s in segs))
    out = work / "final.mp4"
    # subtitles filter path is relative (cwd=work) to dodge Windows drive-colon escaping
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
                    "-i", "voice.mp3", "-vf", "subtitles=caps.ass", "-c:v", "libx264", "-preset", "medium",
                    "-crf", "17", "-pix_fmt", "yuv420p", "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000",
                    "-c:a", "aac", "-b:a", "192k", "-shortest",
                    "-movflags", "+faststart", "final.mp4"], check=True, cwd=work)
    return out


# ---------- 6. upload ----------
def yt_text(text, max_bytes):
    """YouTube rejects < and > in titles/descriptions and caps them in bytes, not characters."""
    return re.sub(r"[<>]", "", text).encode()[:max_bytes].decode(errors="ignore")


def upload(path, script):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], token_uri="https://oauth2.googleapis.com/token",
                        client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"])
    yt = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {"title": yt_text(script["title"], 100), "description": yt_text(script["description"], 4900),
                    "tags": script["tags"][:15], "categoryId": "28",  # 28 = Science & Technology
                    "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "status": {"privacyStatus": os.getenv("PRIVACY", "private"), "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": True},  # AI voice + some AI images: YouTube's disclosure label
    }
    res = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(path), resumable=True)).execute()
    print("uploaded https://youtu.be/" + res["id"])


def main():
    story = pick_story()
    print("story:", story["title"])
    script = best_script(story)
    print(json.dumps(script, indent=2))
    with tempfile.TemporaryDirectory() as d:
        video = make_video(script, Path(d), story)
        if os.getenv("DRY_RUN"):
            Path("final.mp4").write_bytes(video.read_bytes())
            print("dry run: saved final.mp4, not uploading")
            return
        upload(video, script)
    used = json.loads(USED.read_text()) if USED.exists() else []
    USED.write_text(json.dumps(used + [story["id"]]))


if __name__ == "__main__":
    main()
