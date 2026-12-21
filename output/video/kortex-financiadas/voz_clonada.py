# Locución con la voz de referencia (voz/referencia.mp3), clonada en local con Chatterbox Multilingual (MIT).
# Uso: <python con chatterbox-tts> voz_clonada.py <texto.txt> <salida.wav> [...pares]
# En el texto, «Cashea» se escribe «Cachea» para que lo pronuncie así.
import os, pathlib, sys, time

import torchaudio
from chatterbox.mtl_tts import ChatterboxMultilingualTTS

here = pathlib.Path(__file__).parent
ref = os.environ.get("VOZ_REF") or str(here / "voz" / "referencia.wav")
model = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
args = sys.argv[1:]
for src, dst in zip(args[::2], args[1::2]):
    t = time.time()
    text = pathlib.Path(src).read_text(encoding="utf-8").replace("Cashea", "Cachea")
    wav = model.generate(text, language_id="es", audio_prompt_path=ref, exaggeration=0.5, cfg_weight=0.5)
    torchaudio.save(dst, wav, model.sr)
    print(dst, f"{wav.shape[-1] / model.sr:.2f}s en {time.time() - t:.0f}s", flush=True)
