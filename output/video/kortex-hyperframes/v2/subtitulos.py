import json, pathlib, re
here = pathlib.Path(__file__).parent
t = json.load(open(here / "tiempos.json"))
def stamp(s):
    ms = round(s * 1000); return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02}.{ms%1000:03}"
def wrap(text, width=38):
    lines, line = [], ""
    for w in text.split():
        if line and len(line) + len(w) + 1 > width: lines.append(line); line = ""
        line += (" " if line else "") + w
    return lines + ([line] if line else [])
out = ["WEBVTT", ""]
for x in t["scenes"]:
    text = (here / "voz" / x["file"].replace(".wav", ".txt")).read_text(encoding="utf-8").strip()
    groups = []
    for sentence in re.split(r"(?<=[.?!])\s+", text):
        w = wrap(sentence); groups += ["\n".join(w[i:i+2]) for i in range(0, len(w), 2)]
    chars = sum(len(g) for g in groups); start = x["voiceStart"]
    for i, g in enumerate(groups):
        end = x["voiceStart"] + x["voice"] if i == len(groups) - 1 else start + x["voice"] * len(g) / chars
        out += [f"{stamp(start)} --> {stamp(end)}", g, ""]; start = end
(here / "kortex-presentacion-es.vtt").write_text("\n".join(out), encoding="utf-8", newline="\n")
print("\n".join(out[:14]))
