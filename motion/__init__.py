"""Motion-graphics look: real article screenshots, big type, comparisons and synthesized sound effects.
plan() turns Gemini's per-scene "visual" into something safe to draw; make() renders it in headless Chrome."""
import json, os, re, subprocess, wave
from pathlib import Path

HERE = Path(__file__).parent
WORDS = "one two three four five six seven eight nine ten eleven twelve".split()


def squash(s):
    return re.sub(r"\s+", "", s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')).lower()


def numbers(s):
    """Every number in s, with 10,000 = 10k = 10 thousand, so formatting differences don't look like invention."""
    out = {str(i) for i, w in enumerate(WORDS, 1) if re.search(rf"\b{w}\b", s.lower())}
    for n, unit in re.findall(r"(\d+(?:[.,]\d+)*)\s*(k\b|m\b|b\b|thousand|million|billion)?", s.lower()):
        n = n.replace(",", "")
        out.add(n)
        if unit and n.count(".") < 2:
            out.add(f"{float(n) * {'k': 1e3, 't': 1e3, 'm': 1e6, 'b': 1e9}[unit[0]]:.0f}")
    return out


def value(s):
    """'6:00' -> (360, unit) ; '$1,200' -> (1200, unit). None if it isn't one plain number."""
    m = re.fullmatch(r"(\D*)(\d[\d,]*(?:\.\d+)?)(?::(\d\d))?(\D*)", s.strip())
    if not m:
        return None
    n = float(m[2].replace(",", ""))
    return (n * 60 + int(m[3]) if m[3] else n), (m[1].strip().lower(), bool(m[3]), m[4].strip().lower())


def plan(scenes, facts):
    """Clean up what Gemini asked for. facts = title + article: any on-screen number must come from there or the narration."""
    out = []
    for i, sc in enumerate(scenes):
        v = sc.get("visual") if isinstance(sc.get("visual"), dict) else {}
        known = numbers(facts + " " + sc["text"])
        ok = lambda t: isinstance(t, str) and t.strip() and numbers(t.replace(":00", "")) <= known
        kind, big = v.get("kind"), " ".join(str(v.get("big") or "").split()[:5])
        s = {"id": f"m{i}", "kind": kind, "big": big if ok(big) and len(big) <= 32 else ""}
        if kind == "compare":
            c = v.get("compare")
            c = c if isinstance(c, list) and len(c) == 2 and all(isinstance(x, dict) for x in c) else [{}, {}]
            vals = [value(x["value"]) if ok(x.get("value")) and ok(x.get("label")) else None for x in c]
            # bars are only honest between two numbers in the same unit
            if all(vals) and vals[0][1] == vals[1][1] and max(vals)[0] > 0 and all(len(x["value"]) <= 12 and len(x["label"]) <= 24 for x in c):
                s["compare"] = [{"label": x["label"], "value": x["value"], "share": n[0] / max(vals)[0]} for x, n in zip(c, vals)]
            else:
                s["kind"] = "text"
        elif kind == "article" and isinstance(v.get("mark"), str) and 2 <= len(squash(v["mark"])) <= 90:
            s["mark"] = v["mark"]
        elif kind != "text":
            s["kind"] = "photo"
        if s["kind"] == "text" and not s["big"]:
            s["big"] = " ".join(re.sub(r"[^\w\s$%'’.,-]", "", sc["text"]).split()[:4]).strip(".,-")
        m = re.fullmatch(r"([^\d\s]{0,2})(\d[\d,]*)(?:\.(\d+))?([^\d\s]{0,3})", s["big"])
        if m:
            n = float(m[2].replace(",", "") + "." + (m[3] or "0"))
            if n >= 10 and not (1900 <= n <= 2100 and not m[1] and not m[4]):  # counting up to a year looks silly
                s["count"] = {"pre": m[1], "to": n, "dp": len(m[3] or ""), "post": m[4]}
        out.append(s)
    return out


def starts(scenes, words, durations):
    """When each scene's first word is spoken (exact if every word was timed, else by word share)."""
    counts = [sum(bool(re.sub(r"\W", "", w)) for w in s["text"].split()) for s in scenes]
    if sum(counts) == len(words) and all(counts):
        return [0.0] + [max(0.0, words[sum(counts[:i])][0] - 0.08) for i in range(1, len(counts))]
    return [sum(durations[:i]) for i in range(len(durations))]


def node(script, work, timeout):
    # web pages run in this process tree: it gets no API keys
    env = {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|CLIENT|ACCOUNT", k, re.I)}
    subprocess.run(["node", str(HERE / script), str(work)], check=True, timeout=timeout, env=env)


def sound(scenes, total, path, calm):
    """Whooshes, thumps and ticks made from scratch, so nothing can be copyright-claimed."""
    import numpy as np
    R = 48000
    a, g = np.zeros(int((total + .5) * R)), np.random.default_rng(1)

    def add(t, x, v):
        i = max(0, int(t * R)); x = x[:max(0, len(a) - i)]; a[i:i + len(x)] += v * x
    n = int(.3 * R)
    whoosh = np.convolve(g.normal(size=n), np.ones(24) / 24, "same") * np.sin(np.linspace(0, np.pi, n)) ** 2
    t = np.arange(int(.28 * R)) / R
    thump = np.sin(2 * np.pi * (55 * t + 6 * (1 - np.exp(-t * 30)))) * np.exp(-t * 14)
    t = np.arange(int(.03 * R)) / R
    tick = np.sin(2 * np.pi * 1900 * t) * np.exp(-t * 200)
    for i, s in enumerate(scenes):
        if i:
            add(s["start"] - .2, whoosh, .2 if calm else .5)
        if calm:  # sad story: no drums
            continue
        add(s["start"] + (s["at"] if i else 0), thump, .4)
        if s.get("count"):
            for k in np.arange(0, max(.6, s["at"]), .08):
                add(s["start"] + k, tick, .09)
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, R, 0, "NONE", ""))
        w.writeframes((np.clip(a, -1, 1) * 32000).astype("<i2").tobytes())


def make(script, facts, url, words, durations, chunks, total, voice, work, photo):
    """Full video at work/motion.mp4. photo(prompt, path) -> bool makes an AI image. Raises if it can't be drawn."""
    scenes, calm = plan(script["scenes"], facts), bool(script.get("sad"))
    marks = [{"id": s["id"], "text": s["mark"]} for s in scenes if s.get("mark")]
    caps = {}
    if marks and url:
        (work / "marks.json").write_text(json.dumps({"url": url, "marks": marks}))
        try:
            node("capture.js", work, 150)
            caps = json.loads((work / "caps.json").read_text())
        except (subprocess.SubprocessError, OSError, ValueError) as e:
            print(f"  article capture: {type(e).__name__}")
    begin = starts(script["scenes"], words, durations)
    for i, (s, sc) in enumerate(zip(scenes, script["scenes"])):
        s["start"], end = begin[i], begin[i + 1] if i + 1 < len(scenes) else total
        s["at"] = min(1.4, .4 * (end - begin[i]))
        if s["kind"] == "article":
            s["cap"] = caps.get(s["id"])
            s["kind"] = "article" if s["cap"] else "photo"  # page blocked us or the quote isn't there
        if s["kind"] == "photo" and not photo(sc["image"], work / f"{s['id']}.jpg"):
            s["kind"], s["big"] = "text", s["big"] or " ".join(sc["text"].split()[:4]).strip(".,!?")
        s["color"] = "k" if calm or s["kind"] == "compare" else "r" if i == len(scenes) - 1 else "yk"[i % 2]
    print("scenes:", ", ".join(s["kind"] for s in scenes))
    (work / "data.json").write_text(json.dumps({"scenes": scenes, "chunks": chunks, "total": total}))
    node("render.js", work, 900)
    sound(scenes, total, work / "sfx.wav", calm)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "30", "-i", "fr/%04d.jpg", "-i", str(voice), "-i", "sfx.wav",
                    "-filter_complex", "[1:a]aresample=48000,apad[v];[v][2:a]amix=inputs=2:duration=shortest:normalize=0,loudnorm=I=-14:TP=-1.5[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
                    "-ar", "48000", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", "-movflags", "+faststart", "motion.mp4"],
                   check=True, cwd=work)
    return work / "motion.mp4"
