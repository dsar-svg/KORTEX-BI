# Calcula el inicio y la duración de cada escena a partir de la locución y de las marcas de los clips (assets/marcas.json).
# Escribe tiempos.json (para mezcla.py), tiempos.js (para motion.js) y ajusta los data-start/data-duration de index.html.
import json, pathlib, re, subprocess
here = pathlib.Path(__file__).parent
voz = here / "assets" / "voz"
def dur(name):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(voz / f"{name}.mp3")]))
def clip(name):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(here / "assets" / f"{name}.mp4")]))
def r(x):
    return round(x * 30) / 30  # cuadros enteros

M = json.load(open(here / "assets" / "marcas.json"))
reg, imp = M["registrar"], M["importar"]
scenes = [  # id, voces [(archivo, desfase)], duración fija (o None: la da la voz)
    ("gancho", [("1-gancho", .6)], None),
    ("registrar", [(f"3{k}-{n}", reg[k] + .25) for k, n in (("a", "cliente"), ("c", "nivel"), ("e", "calendario"))], clip("registrar")),
    ("importar", [("4-importar", imp["a"] + .1)], max(clip("importar"), imp["a"] + .1 + dur("4-importar") + .5)),
    ("problema", [("5-problema", .5)], None),
    ("devaluacion", [("6-devaluacion", .4)], None),
    ("cascada", [], 6.0),
    ("cartera", [("7-cartera", .4)], None),
    ("cierre", [("8-cierre", .6)], None),
]
tail = {"cierre": 1.4, "devaluacion": 3.0, "problema": 1.6, "cartera": 1.2}
t, out, voices = 0.0, {}, []
for sid, vs, fixed in scenes:
    d = r(fixed if fixed else max(off + dur(f) for f, off in vs) + tail.get(sid, .55))
    out[sid] = {"start": r(t), "dur": d}
    for f, off in vs:
        voices.append({"file": f, "start": round(t + off, 3)})
    t += d
total = r(t)
out["registrar"].update(reg)
out["importar"].update({k: imp[k] for k in ("a", "vista", "confirmar")})
json.dump({"total": total, "scenes": out, "voices": voices}, open(here / "tiempos.json", "w"), indent=2)
(here / "tiempos.js").write_text("// Generado por tiempos.py\nwindow.T = " + json.dumps({"total": total, **out}) + ";\n", encoding="utf-8")

# Tiempos de las pantallas: el video dura lo que su escena, salvo cartera (luego entra el panel) y los clips más cortos.
video_len = {"cartera": clip("cartera"), "devaluacion": clip("devaluacion"), "importar": clip("importar")}
html = (here / "index.html").read_text(encoding="utf-8")
def put(el_id, start, d):
    global html
    pat = re.compile(rf'(id="{el_id}"[^>]*?data-start=")[^"]*(" data-duration=")[^"]*(")')
    html, n = pat.subn(lambda m: f"{m.group(1)}{start:g}{m.group(2)}{d:g}{m.group(3)}", html)
    assert n == 1, el_id
for sid, v in out.items():
    put(f"s-{sid}", v["start"], v["dur"])
    if f'id="v-{sid}"' in html:
        put(f"v-{sid}", v["start"], r(min(v["dur"], video_len.get(sid, v["dur"]))))
put("demo-tag", out["registrar"]["start"], r(out["cierre"]["start"] - out["registrar"]["start"]))
put("a-mezcla", 0, total)
html = re.sub(r'(data-composition-id="financiadas"[^>]*data-duration=")[^"]*"', rf'\g<1>{total:g}"', html)
(here / "index.html").write_text(html, encoding="utf-8")
print(total)
for sid, v in out.items():
    print(sid, v)
