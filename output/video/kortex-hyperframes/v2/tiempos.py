import json, subprocess, pathlib
here = pathlib.Path(__file__).parent
fps = 30
ids = ["1-inicio","2-conexion","3-pulso","4-canales","5-capital","6-financiadas","7-agente","8-cierre"]
lead, tail, end_tail = 0.35, 0.55, 1.6
t, out = 0.0, []
for i, n in enumerate(ids):
    d = float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(here/"voz"/f"{n}.wav")]))
    length = lead + d + (end_tail if i == len(ids)-1 else tail)
    frames = round(length*fps)
    out.append({"id": n.split("-",1)[1], "file": f"{n}.wav", "start": round(t,3), "voiceStart": round(t+lead,3), "voice": round(d,3), "duration": round(frames/fps,3)})
    t += frames/fps
json.dump({"duration": round(t,3), "scenes": out}, open(here/"tiempos.json","w"), indent=2)
print(round(t,3)); [print(s["id"], s["start"], s["duration"]) for s in out]
