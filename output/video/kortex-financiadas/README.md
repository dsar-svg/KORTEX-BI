# Video: KÓRTEX y las ventas financiadas

Video de presentación para clientes (16:9, 1920×1080, 30 fps, 1:17). Pone el foco en cómo la devaluación se come el margen de las ventas financiadas (Cashea, Krece).

## Datos de la grabación

Las tomas salen del portal local, conectado a **`kortex_video`**, una copia de la base `kortex`. La base real no se toca.

- `captura/sembrar_video.py` carga en la copia tasas ilustrativas del 1/10 al 8/12/2026 y la muestra `DEMO-FIN-` de `demo_service` en Ferretería Industrial KÓRTEX (`dueno@ferreteria.kortex.com`).
- La API corre en `:8100` con `DATABASE_URL=.../kortex_video`, lanzada con `captura/api_video.py` desde `backend`. Ese lanzador trata la empresa demo como una real, porque KÓRTEX oculta la importación de ventas históricas en la empresa demo. Solo arranca contra `kortex_video`.
- El portal corre en `:3100` desde `frontend` con `KORTEX_SURFACE=client BACKEND_URL=http://127.0.0.1:8100`. `grabar.cjs` lo busca en `KORTEX_URL`.
- `captura/grabar.cjs` graba las tomas con Playwright (Chrome headless, 1440×900, con un cursor dibujado). El video usa `registrar`, `importar` y `devaluacion`. Las marcas de tiempo de cada toma quedan en `captura/tomas/<toma>.json`.
- La toma `registrar` crea la venta de «Andrea Salazar» en la copia. Antes de volver a grabarla, borra esa venta. Grábala antes que `importar`, para que el listado muestre solo las 16 ventas de la muestra.
- La toma `importar` usa `captura/excel/ventas-financiadas.xlsx` (3 ventas de Cashea anteriores al corte del 18/12/2026), armado con `captura/excel_importacion.py` sobre la plantilla v1 de KÓRTEX. Antes, el lote `ventas-historicas.xlsx` del mismo script tiene que estar cargado en Migración → paso 4 con origen «Sistema anterior». Para repetir la toma, revierte el lote de financiadas en esa misma pantalla.

## Montaje

- `index.html`, `frame.css` y `motion.js` forman la composición de Hyperframes: 1:17 y 8 escenas (gancho, registro, importación, BCV contra Binance, devaluación, cascada, cartera y cierre).
- `captura/cortar.py` saca de las tomas los clips de `assets/*.mp4` y lleva las marcas al tiempo de cada clip en `assets/marcas.json`. El llenado del formulario va a 1,5× y el primer tramo de la importación a 1,25×.
- `tiempos.py` calcula los tiempos a partir de la locución y de `assets/marcas.json`, y los escribe en `index.html`, `tiempos.js` y `tiempos.json`.
- La locución está en `voz/*.txt` y se generó con `voz_clonada.py`: Chatterbox Multilingual (licencia MIT), en local y en CPU, clonando la voz de `voz/referencia.wav` (un audio de Higgsfield del usuario). En el texto que lee la voz, «Cashea» se escribe «Cachea» y «BCV», «be, ce, ve». Revisa cada frase con una transcripción: a veces cambia palabras y conviene regenerarla.
- `mezcla.py` arma `assets/mezcla.m4a`: un colchón sintetizado con ffmpeg (sin licencias de terceros), los efectos de Hyperframes y la locución, con ducking.

```sh
npx hyperframes preview .
npx hyperframes render . --output renders/kortex-ventas-financiadas.mp4
```

## Cifras que muestra el video (datos de demostración)

- **Cartera de 90 días:** 16 ventas por $2.888,00. Margen esperado: $916,24. Pérdida contra Binance: $224,25, un 24 % del margen esperado.
- **Venta saldada de Miguel Suárez (Cashea, $216):**
  - Margen esperado: $62,64 (29,00 %).
  - Margen con tasa BCV: $67,82 (31,40 %).
  - Margen con tasa Binance: $42,83 (22,43 %).
  - Margen perdido contra Binance: $19,81, un 31,62 % del margen esperado.
  - Subida de la tasa desde la venta: BCV 15,89 %, Binance 18,45 %.
- **Ventas importadas:** Rosa Medina ($180), Jorge Blanco ($240) y Elena Paredes ($120), Cashea, con saldo al corte de $180 en total.
- **Venta simulada de Andrea Salazar:** un taladro de $260 con costo de $172. Cashea, Nivel 3 · Hoja, con inicial de $104 y 3 cuotas de $52 cada 14 días.
