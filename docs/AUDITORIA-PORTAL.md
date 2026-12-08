# Auditoría del portal KÓRTEX (8 dic 2026)

Recorrido del portal local con la empresa demo (Grupo Horizonte, Plan Brújula): 11 pantallas en escritorio (1440 px) y en móvil (390 px), más una revisión del código del frontend.

## 1. Errores que se ven (corregir primero)

| # | Pantalla | Qué pasa | Corrección |
|---|---|---|---|
| 1 | Finanzas | "Antigüedad de Cartera" y "Vencimientos próximos 30 días" se dibujan en miniatura (unos 90 px) en una tarjeta vacía. | Dar alto fijo al contenedor del gráfico (`min-h`) y verificar que `ResponsiveContainer` mida después del montaje. |
| 2 | Ventas financiadas | "Evolución del saldo" sale en blanco. El encabezado dice "Distribuidora Horizonte", un nombre que no existe en la cuenta. | Mismo arreglo del contenedor. Usar el nombre real de la empresa o "Empresa de ejemplo". |
| 3 | Pulso | "Ingresos vs. Costos" con "Este mes" solo tiene 2 puntos (semanas) y la línea baja: parece una caída que no existe. | Agrupar por día si el período tiene ≤ 31 días. Con menos de 3 puntos, mostrar barras en lugar de línea. |
| 4 | Configuración | En la demo dice "Disponible desde Plan Brújula" con todo desactivado, aunque el plan es Brújula (el backend bloquea notificaciones a la demo). | En la demo, mostrar "No disponible en la cuenta de demostración". |
| 5 | Equipo | Si falla la carga, "Cargando usuarios…" no desaparece nunca (`equipo/page.tsx:63`). | Mostrar el error con un botón "Reintentar". |
| 6 | Clientes | El KPI dice 12 activos, pero la tabla marca unas 29 filas "Activo", varias con 0 compras. | Usar la misma definición de "activo" en el KPI y en la tabla. Las filas sin compras en el período van al final o se ocultan. |
| 7 | Finanzas | "1,5 días hasta liquidar factura" convive con clientes en 48–84 días de mora y confunde. | Renombrar a "Días de cobro (facturas ya pagadas)" y mostrar al lado "Mora promedio de la cartera abierta". |

## 2. Estructura y navegación

- **Agente Estratega** no está en el menú, pero su ruta abre una pantalla vacía ("no disponible") con filtros que no sirven. *Corrección:* mostrarlo en el menú con candado. Al entrar, mostrar una vista previa con preguntas de ejemplo y un botón "Mejorar a Estratega". Quitar los filtros de esa pantalla.
- **Reglas de plan repetidas** en 5 archivos (client-shell, dashboard, working-capital, planificador, clientes). *Corrección:* un helper único `can(session, "planner_90d")`, y que el módulo activo se detecte por prefijo de ruta, no por ruta exacta.
- **Suscripción:** no tiene botón para cambiar de plan, ni fecha de renovación, ni consumo (usuarios usados de los permitidos, razones sociales). Muestra roles internos (`owner_admin`, `sales_rep`). *Corrección:* agregar barras de consumo, un botón "Cambiar plan" (WhatsApp de ventas) y nombres de rol en español.
- **Equipo:** el formulario de crear usuario está siempre abierto y falta el Agente en "Módulos permitidos". *Corrección:* lista de usuarios arriba y un botón "Invitar usuario" que abre un panel lateral.
- **Ventas financiadas** importa un componente de `components/landing`, así que el portal depende de la landing. Mover ese componente a `components/analytics`.

## 3. Experiencia de uso (UX)

- **Cada cambio de filtro recarga la pantalla entera** (`dashboard.tsx:237`, `key={path}`): se pierde la vista y vuelve el esqueleto de carga. *Corrección:* quitar el `key`, mantener los datos anteriores atenuados mientras carga y cachear las respuestas por filtro (SWR o un mapa en memoria).
- **Cuatro estilos distintos de "cargando"** (esqueleto, spinner, texto, tarjeta) y ninguna pantalla ofrece "Reintentar". *Corrección:* un componente `<AsyncState>` con carga, error con reintento y vacío.
- **Flechitas ▾ en las tarjetas KPI y en las anclas** (Categorías, Productos, Alertas) que parecen menús pero no hacen nada. *Corrección:* quitar la flecha. Las anclas pueden ser pestañas o desaparecer.
- **La barra de filtros cambia según la pantalla.** *Corrección:* siempre el mismo orden. Los filtros que no aplican se muestran desactivados con un tooltip, no se ocultan.
- **Decimales mezclados:** "$20,493.20" (punto decimal) junto a "31,1%" (coma decimal). *Corrección:* un solo `Intl.NumberFormat` para todo el portal (es-VE o en-US, pero uno).
- **Planificador:** la respuesta "¿Alcanza la caja?" queda debajo del texto explicativo y los selectores. *Corrección:* la respuesta primero y los controles plegados. Ventas financiadas ya lo hace bien: es el modelo a copiar.

## 4. Visual

- La **matriz volumen/margen** de Ventas no tiene ejes ni leyenda. Agregar los nombres de cuadrante ("Estrellas", "Revisar precio"…).
- Fondo del **menú lateral cortado** a 900 px en páginas largas: usar `min-h-screen` y `sticky`.
- **Colores sueltos en hex** (`#920028`, `#005049`, colores repetidos en business-chart) y `text-[13px]` ×7: pasarlos a tokens (`text-crimson-strong`, `text-teal-strong`, `text-sm`).
- Las tarjetas KPI usan mucho espacio en blanco arriba (ícono + flecha). Se puede compactar a ícono y título en una sola línea, y poner la tendencia (+17,9 %) en todas las tarjetas, no solo en Ventas.

## 5. Móvil

- **Navegación:** solo se llega a los módulos por una hamburguesa gris de 24 px sin texto. El menú no retiene el foco ni se cierra con Escape. *Corrección:* barra inferior fija con Pulso, Ventas, Finanzas, Inventario y "Más".
- **Tablas que cortan el dato clave:** "Días de mora" (Finanzas), Pagos y Saldo (Planificador), "Compra sugerida" (Inventario), "Compras netas" (Clientes). *Corrección:* en < 640 px, convertir cada fila en una tarjeta con el dato clave grande. Mostrar 10 filas y "Ver más".
- **KPI apilados** ocupan unos 600 px. En una grilla 2×2 caben los cuatro en la primera pantalla.
- **Páginas de más de 3.000 px** (Pulso, Clientes, Finanzas): secciones plegables y tablas de 5 filas con "Ver todos".
- La pestaña "Ventas financiadas" queda cortada al borde. Hacer las pestañas desplazables con un degradado que indique que hay más.
- Los checkboxes de Equipo miden unos 16 px: el mínimo táctil es 44 px.

## 6. Accesibilidad

- Los gráficos no tienen etiqueta ni alternativa en tabla. Agregar un `aria-label` con el resumen ("Ventas bajaron 12 % frente al mes anterior") y la opción "Ver como tabla".
- El esqueleto de carga no se anuncia al lector de pantalla: agregar `aria-busy` y un texto oculto "Cargando".
- Hay estados que solo se distinguen por el color (rojo para la mora): agregar un ícono o un texto.

## 7. Rendimiento

- Las filas de los reportes se serializan con `JSON.stringify` en atributos `data-report-*` en cada render. Generarlas solo al exportar.
- El valor de `FilterContext` no está memoizado, así que todo el árbol se vuelve a dibujar.
- `lib/api.ts` usa `no-store`: cambiar de módulo vuelve a pedir todo. Cachear por 60 s en el cliente.

## Lo que ya funciona bien

- Respuestas directas tipo "¿Alcanza la caja? Sí".
- La franja de Capital de trabajo y el bloque oscuro del ciclo de caja.
- Coherencia general de tarjetas, tipografía y paleta.
- Ventas financiadas en móvil: la respuesta arriba y el detalle plegado.
- Filtros por chips en Clientes.
- Ninguna pantalla tiene scroll horizontal de página completa.
- La invitación a mejorar de plan es discreta.

## Orden sugerido

1. **Sprint 1, errores visibles:** puntos 1 a 7 de la sección 1 y los decimales unificados. Es lo que un cliente nota en una demo.
2. **Sprint 2, móvil:** barra inferior, tablas como tarjetas en móvil y KPI en 2×2.
3. **Sprint 3, fluidez:** filtros sin recarga, caché y `<AsyncState>` común.
4. **Sprint 4, ingresos:** Agente con vista previa, Suscripción con consumo y botón de cambio de plan, Equipo con panel lateral.
5. **Continuo:** tokens, accesibilidad de gráficos, helper de planes.
