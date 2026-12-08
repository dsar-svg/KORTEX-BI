# Presentación de KÓRTEX

Proyecto editable en Hyperframes 0.10.1. El montaje, las animaciones y los tiempos están en `index.html`, `frame.css` y `motion.js`. Desde esta carpeta, abre el editor o renderiza una copia con Node.js, Chrome y FFmpeg instalados.

```sh
npx hyperframes@0.10.1 preview .
npx hyperframes@0.10.1 render . --output renders/kortex-presentacion.mp4
```

El video de la landing se publica desde `frontend/public/videos` junto con la portada y la pista WebVTT en español. La versión anterior (36 s) está en `v1-respaldo/`.

## Versión 2 (66 s)

Ocho escenas: apertura, conexión con o sin sistema, Pulso Ejecutivo con alertas, mayor y detal, ciclo de caja, ventas financiadas, Agente Estratega y cierre. El guion está en `guion-v2.md` y el texto exacto de cada locución en `v2/voz/*.txt`.

Para rehacer el audio o los subtítulos tras cambiar una locución:

```sh
python v2/tiempos.py      # duración de cada escena según la voz
python v2/mezcla.py       # música + efectos + voz -> assets/mezcla-v2.m4a
python v2/subtitulos.py   # -> v2/kortex-presentacion-es.vtt
```

Si cambian los tiempos, actualiza `data-start` y `data-duration` en `index.html`.

Las pantallas del portal se grabaron con `v2/captura/grabar-portal.cjs` sobre un portal local con datos de demostración (empresa ficticia «Grupo Horizonte»). Requiere el backend en `127.0.0.1:8000`, el frontend en `localhost:3189` y una sesión guardada en `v2/captura/sesion-horizonte.json`, que no se versiona.

## Créditos

- «Resonance» de Scott Buckley, versión alternativa. Extracto recortado y mezclado para la presentación. [Pista original](https://www.scottbuckley.com.au/library/resonance/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- Efectos de interacción y transición del [catálogo incluido en Hyperframes](https://github.com/heygen-com/hyperframes/tree/main/skills/media-use/audio/assets/sfx), procedentes de Pixabay e integrados en la mezcla. [Licencia de Pixabay](https://pixabay.com/service/license-summary/)
- Locución en español generada con Higgsfield (Text to Speech V2, motor ElevenLabs, voz de catálogo «Andre»). No se usan voces clonadas.
- Tomas de la tienda de tecnología y del pago en caja generadas con Higgsfield (Seedance 2.5, 720p).
- Pantallas del portal grabadas en la demo local de KÓRTEX con datos ficticios. El panel de mayor y detal y la respuesta del agente vienen de la versión 1.
- Inter se distribuye con su [licencia OFL](assets/OFL-Inter.txt). GSAP se incluye con el aviso de licencia de su distribución.
