from main import ass_time, scene_durations

assert ass_time(0) == "0:00:00.00"
assert ass_time(75.5) == "0:01:15.50"
d = scene_durations([{"text": "a b c"}, {"text": "d"}], 40)
assert d == [30, 10] and sum(d) == 40
print("ok")
