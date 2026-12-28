from main import ass_time, scene_durations

assert ass_time(0) == "0:00:00.00"
assert ass_time(75.5) == "0:01:15.50"
d = scene_durations([{"text": "a b c"}, {"text": "d"}], 40)
assert d == [30, 10] and sum(d) == 40
print("ok")

from main import caption_chunks
ws = [(0, .2, "a"), (.2, .4, "b"), (.4, .6, "c"), (.6, .8, "d"), (.8, 1, "e"), (1, 1.2, "f"), (2, 2.2, "g")]
assert [len(c) for c in caption_chunks(ws)] == [4, 2, 1]  # split at 5 words, then at the 0.8s pause
print("chunks ok")

from watch import crossed
assert crossed(0, 120, [10, 100, 250]) == [10, 100] and crossed(100, 100, [100]) == []
print("watch ok")

from main import wiki_thumb
assert wiki_thumb("https://upload.wikimedia.org/wikipedia/commons/a/ab/Server_room.jpg") == \
    "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Server_room.jpg/1920px-Server_room.jpg"
assert wiki_thumb("https://live.staticflickr.com/1/2_o.jpg") == "https://live.staticflickr.com/1/2_o.jpg"
print("thumb ok")

from main import yt_text
assert yt_text("a <b> é", 100) == "a b é" and yt_text("é" * 3, 5) == "éé"
print("yt_text ok")

import json, tempfile, main
from pathlib import Path
main.pixabay = lambda q, kind: []
main.openverse = lambda q: []
main.fetch_image = lambda prompt, out, seed: False  # AI image service down
with tempfile.TemporaryDirectory() as d:
    prev = (Path(d) / "x.jpg", False, None)
    assert main.fetch_visual({"text": "t", "queries": ["q"], "image": "p"}, Path(d) / "s", set(), prev) == prev
print("fallback ok")

class R:  # fake Gemini response
    def __init__(self, text): self.text = text
    def json(self): return {"candidates": [{"content": {"parts": [{"text": self.text}]}}]}
main.gemini = lambda body, tries=12: R('{"best": 2}')
assert main.viral_pick(["a", "b", "c"]) == 2
main.gemini = lambda body, tries=12: R('{"best": 9}')  # out of range
assert main.viral_pick(["a", "b"]) == 0
main.gemini = lambda body, tries=12: None  # Gemini down
assert main.viral_pick(["a"]) == 0
print("viral_pick ok")

R.raise_for_status = lambda self: None
main.article_text = lambda url: ""
main.gemini = lambda body, tries=12: R('[{"title": "t", "scenes": [{"text": "a"}, {"text": "b"}, {"text": "c"}]}]')  # list-wrapped
got = main.write_script({"title": "x", "url": "u"})
assert got["title"] == "t" and got["tags"] == [] and "u" in got["description"] and got["scenes"][0]["image"] == "a"  # forgotten fields
print("write_script ok")

draft = lambda t: R(json.dumps({"title": t, "scenes": [{"text": "a"}] * 3}))
main.gemini = lambda body, tries=12: R('{"best": 1}') if "Reply JSON" in body["contents"][0]["parts"][0]["text"] else draft("d")
assert main.best_script({"title": "x", "url": "u"})["title"] == "d"
calls = iter([draft("first"), None, None, R('{"best": 0}')])  # drafts 2-3 fail: still posts draft 1
main.gemini = lambda body, tries=12: next(calls)
assert main.best_script({"title": "x", "url": "u"})["title"] == "first"
print("best_script ok")

import os
os.environ.pop("CF_API_TOKEN", None)
assert main.cf_image("x", Path("unused.jpg")) is False  # not configured -> fall through to Pollinations
print("cf_image ok")

from watch import stayed
assert stayed({"views": 10, "engagedViews": 4}) == 40
assert stayed({"views": 10}) is None and stayed({"views": 0, "engagedViews": 0}) is None
with tempfile.TemporaryDirectory() as d:
    main.write_ass([(0, 0.5, "hi")], Path(d) / "c.ass", "Hot take", 3.4)
    assert "0:00:03.40,Hook" in (Path(d) / "c.ass").read_text(encoding="utf-8")
print("stayed + hook ok")

from main import align
h = [(0.0, 0.4, " GTA"), (0.5, 0.9, " six"), (1.0, 1.4, " costs"), (1.5, 2.0, " money.")]
a = align("GTA VI costs money.", h)  # misheard word keeps the script's spelling and lands between its neighbours
assert [w for _, _, w in a] == ["GTA", "VI", "costs", "money"] and 0.4 <= a[1][0] < a[1][1] <= 1.0
assert a[2][:2] == (1.0, 1.4)
assert len(align("one two three four", [(0, 1, "one"), (1, 2, "two"), (2, 3, "three")])) == 4  # last word missed
assert align("totally different words here", h) is None and align("some words", []) is None
main.gemini_tts, main.tts = (lambda *a: False), (lambda t, o: "edge")
os.environ["GEMINI_API_KEY"] = "x"
assert main.narrate("t", "o", "s") == "edge"  # Gemini voice down: edge-tts takes over
assert main.tempo(50, 50 / 160 * 60, 190) == 190 / 160 and main.tempo(50, 30, 190) == 1.4 and main.tempo(50, 10, 190) == 1.0
print("voice ok")

import motion
assert motion.numbers("$10k and 10,000") == {"10", "10000"} and "3000000" in motion.numbers("3 million")
assert motion.value("6:00")[0] == 360 and motion.value("$1,200")[0] == 1200 and motion.value("no") is None
sc = lambda text, **v: {"text": text, "image": "i", "visual": v}
got = motion.plan([
    sc("One guy fixed it.", kind="article", big="FIXED", mark="cut loading times"),
    sc("From six to two.", kind="compare", compare=[{"label": "BEFORE", "value": "6 min"}, {"label": "AFTER", "value": "2 min"}]),
    sc("Units differ.", kind="compare", compare=[{"label": "A", "value": "6 min"}, {"label": "B", "value": "50 sec"}]),
    sc("They paid him.", kind="text", big="$10,000"),
    sc("Invented number here folks.", kind="text", big="99 MILLION"),
    {"text": "No visual at all.", "image": "i"},
    sc("Junk.", kind="compare", compare="x", big=7)], "cut loading times from 6 min to 2 min, 50 sec, paid $10k")
assert [g["kind"] for g in got] == ["article", "compare", "text", "text", "text", "photo", "text"]
assert got[1]["compare"][1]["share"] == 2 / 6 and got[3]["count"]["to"] == 10000
assert got[4]["big"] == "Invented number here folks"  # made-up number never reaches the screen
two = [{"text": "a b"}, {"text": "c d"}]
assert motion.starts(two, [(0, 1, "a"), (1, 2, "b"), (3, 4, "c"), (4, 5, "d")], [2, 2]) == [0.0, 2.92]
assert motion.starts(two, [(0, 1, "a")], [2, 2]) == [0, 2]
print("motion plan ok")

body = "<nav>Menu</nav><div>Sign in</div><h1>It&#39;s real</h1><p>" + "word " * 300 + "</p>"
assert main.page_text(body).startswith(" It's real word") and "Sign in" in main.page_text("<div>Sign in</div><h1>x</h1>")
print("page_text ok")
assert "5" in motion.numbers("Five links") and "1" not in motion.numbers("phone")
print("number words ok")

class J:
    def __init__(self, d): self.d = d
    def json(self): return self.d
real_get, main.USED = main.requests.get, Path("no_such_file.json")
main.requests.get = lambda u, **k: J([1, 2]) if "topstories" in u else J({"id": 1, "title": "t", "score": 200, "url": "blocked" if "/1." in u else "open"})
main.viral_pick = lambda titles: 0
main.article_text = lambda url: "word " * 300 if url == "open" else ""
assert main.pick_story()["url"] == "open"
main.article_text = lambda url: ""  # nothing readable: still posts something
assert main.pick_story()["url"] == "blocked"
main.requests.get = real_get
print("pick_story ok")

from main import sentence_starts
assert sentence_starts("Be the owner. AirDrop opened it? Yes") == {3, 6}
assert [len(c) for c in caption_chunks([(i, i + 1, "w") for i in range(6)], breaks={3})] == [3, 3]
print("sentence captions ok")

import shutil, subprocess
if shutil.which("node"):  # a typo in the browser scripts would silently cost every Short its article shots
    for f in ("capture.js", "render.js"):
        subprocess.run(["node", "--check", str(motion.HERE / f)], check=True)
    print("scripts ok")
