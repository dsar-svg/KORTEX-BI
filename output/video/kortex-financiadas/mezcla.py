# Mezcla: colchón sintetizado (Am–F–C–G, sin licencias de terceros) + efectos de Hyperframes + locución por escena.
import json, os, pathlib, subprocess
here = pathlib.Path(__file__).parent
sfx = pathlib.Path(os.environ["TEMP"]) / "hf-tools/node_modules/hyperframes/dist/skills/media-use/audio/assets/sfx"
t = json.load(open(here / "tiempos.json"))
total, S = t["total"], {k: v["start"] for k, v in t["scenes"].items()}
R, I = t["scenes"]["registrar"], t["scenes"]["importar"]
voices = [(v["file"], v["start"]) for v in t["voices"]]
cues = [("whoosh.mp3", S["registrar"] - .2, .18),
        *[("click-soft.mp3", R["start"] + R[k] - .1, .25) for k in "ce"],
        ("whoosh-short.mp3", S["importar"] - .2, .2), ("click-soft.mp3", I["start"] + I["vista"] - .1, .25),
        ("click-soft.mp3", I["start"] + I["confirmar"] - .1, .25),
        ("whoosh-cinematic.mp3", S["problema"] - .2, .2), ("whoosh.mp3", S["devaluacion"] - .2, .18),
        ("impact-bass-2.mp3", S["devaluacion"] + 7.8, .22), ("whoosh-cinematic.mp3", S["cascada"] - .2, .2),
        ("impact-bass-2.mp3", S["cascada"] + 1.0, .18), ("whoosh-short.mp3", S["cartera"] - .2, .2),
        ("impact-bass-2.mp3", S["cartera"] + 2.0, .2), ("whoosh-cinematic.mp3", S["cierre"] - .2, .2)]

chords = [(220, 261.63, 329.63, 110), (174.61, 220, 261.63, 87.31), (196, 261.63, 329.63, 130.81), (196, 246.94, 293.66, 98)]
def pick(i):
    a, b, c, d = (ch[i] for ch in chords)
    return f"if(lt(mod(t,16),4),{a},if(lt(mod(t,16),8),{b},if(lt(mod(t,16),12),{c},{d})))"
env = "pow(sin(PI*mod(t,4)/4),0.6)"
notes = "+".join(f"{w}*sin(2*PI*{pick(i)}*t)" for i, w in enumerate((.22, .18, .14, .3)))
pad = f"aevalsrc='({notes})*{env}*0.5|({notes})*{env}*0.5':s=48000:d={total}"

inputs = ["-f", "lavfi", "-i", pad]
graph = [f"[0:a]lowpass=f=1400,aecho=0.8:0.85:120|260:0.35|0.25,volume=0.32,afade=in:d=1.5,afade=out:st={total-2.2}:d=2.2[bed]"]
n = 1
for f, st, v in cues:
    inputs += ["-i", str(sfx / f)]
    graph.append(f"[{n}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={round(st*1000)}:all=1,volume={v}[fx{n}]"); n += 1
fx = "".join(f"[fx{i}]" for i in range(1, n))
vs = []
for name, st in voices:
    inputs += ["-i", str(here / "assets" / "voz" / f"{name}.mp3")]
    graph.append(f"[{n}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={round(st*1000)}:all=1[v{n}]"); vs.append(f"[v{n}]"); n += 1
graph.append("".join(vs) + f"amix=inputs={len(vs)}:normalize=0,apad=whole_dur={total},loudnorm=I=-16:TP=-1.5[voz]")
graph.append("[voz]asplit=2[voz1][key]")
graph.append("[bed][key]sidechaincompress=threshold=0.03:ratio=5:attack=30:release=400[duck]")
graph.append(f"[duck]{fx}[voz1]amix=inputs={len(cues)+2}:normalize=0:duration=first,atrim=duration={total},alimiter=limit=0.9:level=false[mix]")
out = here / "assets" / "mezcla.m4a"
subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(graph),
                "-map", "[mix]", "-c:a", "aac", "-b:a", "192k", str(out)], check=True)
print(out)
