# Mezcla v2: música «Resonance» (CC BY 4.0) + efectos de Hyperframes + locución, en una sola pista.
import json, os, pathlib, subprocess
here = pathlib.Path(__file__).parent
work = pathlib.Path(os.environ["LOCALAPPDATA"]) / "Temp/kortex-hyperframes-tools/work"
sfx = work.parent / "node_modules/hyperframes/dist/skills/media-use/audio/assets/sfx"
t = json.load(open(here / "tiempos.json"))
total, s = t["duration"], {x["id"]: x["start"] for x in t["scenes"]}
cues = [  # archivo, inicio, duración, volumen
    ("whoosh-short.mp3", s["conexion"] - .20, .43, .23),
    ("whoosh.mp3", s["pulso"] - .23, .57, .20),
    ("whoosh-cinematic.mp3", s["canales"] - .22, .57, .17),
    ("whoosh-short.mp3", s["capital"] - .20, .43, .20),
    ("whoosh.mp3", s["financiadas"] - .23, .57, .18),
    ("whoosh-short.mp3", s["agente"] - .20, .43, .20),
    ("typing.mp3", s["agente"] + .61, .54, .15),
    ("whoosh-cinematic.mp3", s["cierre"] - .23, .56, .20),
    ("impact-bass-2.mp3", s["cierre"] + .27, .41, .17),
]
inputs = ["-ss", "9.6", "-i", str(work / "music-source.mp3")]
graph = [f"[0:a]atrim=duration={total},asetpts=PTS-STARTPTS,loudnorm=I=-27:TP=-9:LRA=9,aformat=sample_rates=48000:channel_layouts=stereo,afade=in:d=0.45,afade=out:st={total-1.6:.3f}:d=1.6[bed]"]
n = 1
for f, st, d, v in cues:
    inputs += ["-i", str(sfx / f)]
    graph.append(f"[{n}:a]atrim=duration={d},aformat=sample_rates=48000:channel_layouts=stereo,adelay={round(st*1000)}:all=1,volume={v}[fx{n}]"); n += 1
voices = []
for x in t["scenes"]:
    inputs += ["-i", str(here / "voz" / x["file"])]
    graph.append(f"[{n}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={round(x['voiceStart']*1000)}:all=1[v{n}]"); voices.append(f"[v{n}]"); n += 1
graph.append("".join(voices) + f"amix=inputs={len(voices)}:normalize=0:duration=longest,apad=whole_dur={total}[voz]")
graph.append("[voz]asplit=2[voz1][key]")
graph.append("[bed][key]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=350[duck]")
fx = "".join(f"[fx{i}]" for i in range(1, len(cues) + 1))
graph.append(f"[duck]{fx}[voz1]amix=inputs={len(cues)+2}:normalize=0:duration=first,atrim=duration={total},alimiter=limit=0.89:level=false[mix]")
out = here.parent / "assets" / "mezcla-v2.m4a"
subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(graph), "-map", "[mix]", "-c:a", "aac", "-b:a", "192k", str(out)], check=True)
print(out, subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(out)]).decode().strip())
