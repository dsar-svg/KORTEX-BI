# Corta las tomas grabadas en clips H.264 para la composición. Segmentos: (toma, inicio, fin, velocidad).
# Escribe assets/marcas.json con las marcas de registrar e importar llevadas al tiempo de cada clip.
import json, pathlib, subprocess
here = pathlib.Path(__file__).parent
assets = here.parent / "assets"
assets.mkdir(exist_ok=True)
reg = json.load(open(here / "tomas" / "registrar.json"))
imp = json.load(open(here / "tomas" / "importar.json"))
clips = {
    # el llenado del formulario va a 1,5×; nivel, cuotas y guardado a velocidad real
    "registrar": [("registrar", reg["a"] - 0.4, reg["c"], 1.5), ("registrar", reg["c"], reg["fin"] - 1.5, 1)],
    "importar": [("importar", imp["a"] - 0.3, imp["vista"], 1.25), ("importar", imp["vista"], imp["fin"], 1)],
    "cartera": [("devaluacion", 7.2, 9.4, 1)],
    "devaluacion": [("devaluacion", 12.4, 31.5, 1)],
}


def clip_time(parts, t):
    """Instante t de la toma, en segundos del clip."""
    at = 0.0
    for _, a, b, speed in parts:
        if t <= b:
            return round(at + max(t - a, 0) / speed, 3)
        at += (b - a) / speed
    return round(at, 3)


marks = {"registrar": {k: clip_time(clips["registrar"], reg[k]) for k in "ace"},
         "importar": {k: clip_time(clips["importar"], imp[k]) for k in ("a", "vista", "confirmar")}}
marks["importar"]["card"] = imp["card"]
(assets / "marcas.json").write_text(json.dumps(marks, indent=2))
for name, parts in clips.items():
    inputs, graph = [], []
    for i, (take, a, b, speed) in enumerate(parts):
        inputs += ["-ss", str(a), "-to", str(b), "-i", str(here / "tomas" / f"{take}.webm")]
        graph.append(f"[{i}:v]setpts=(PTS-STARTPTS)/{speed},fps=30,format=yuv420p[v{i}]")
    graph.append("".join(f"[v{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[out]")
    out = assets / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(graph), "-map", "[out]",
                    "-c:v", "libx264", "-crf", "17", "-preset", "slow", "-movflags", "+faststart", "-an", str(out)], check=True)
    d = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)]).decode().strip()
    print(name, d)
print(json.dumps(marks))
