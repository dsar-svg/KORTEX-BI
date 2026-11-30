# Presentación de KÓRTEX

Proyecto editable en Hyperframes 0.10.1. El montaje, las animaciones y los tiempos de locución están en `index.html`, `frame.css` y `motion.js`. Desde esta carpeta, abre el editor o renderiza una copia con Node.js, Chrome y FFmpeg instalados.

```sh
npx hyperframes@0.10.1 preview .
npx hyperframes@0.10.1 render . --output renders/kortex-presentacion.mp4
```

El video de la landing se publica desde `frontend/public/videos` junto con la portada y la pista WebVTT en español.

## Créditos

- «Resonance» de Scott Buckley, versión alternativa. Extracto recortado y mezclado para la presentación. [Pista original](https://www.scottbuckley.com.au/library/resonance/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- Efectos de interacción y transición del [catálogo incluido en Hyperframes](https://github.com/heygen-com/hyperframes/tree/main/skills/media-use/audio/assets/sfx), procedentes de Pixabay e integrados en la mezcla. [Licencia de Pixabay](https://pixabay.com/service/license-summary/)
- Locución en español generada localmente con Kokoro, voz masculina Alex. El plano de oficina se generó con Higgsfield. El panel y la respuesta del agente se capturaron en la demo de KÓRTEX.
- Inter se distribuye con su [licencia OFL](assets/OFL-Inter.txt). GSAP se incluye con el aviso de licencia de su distribución.
