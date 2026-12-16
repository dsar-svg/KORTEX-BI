import type { TourStep } from ".";

export const analysis: Record<string, TourStep[]> = {
  "/dashboard": [
    {
      title: "Tu negocio de un vistazo",
      body: "Aquí ves en una sola pantalla cómo van tus ventas, tu cartera y tu inventario. Úsala al empezar el día. Los números siguen el período y el almacén que elijas en los filtros de arriba.",
    },
    {
      title: "Números clave",
      body: "Cada tarjeta resume un dato del período: ventas, cartera vencida y más. El porcentaje compara con el período anterior. Toca una tarjeta con «Ver detalle» para abrir su gráfica o lista.",
      text: "Ventas Netas",
      area: true,
    },
    {
      title: "Cómo se mueven tus ingresos",
      body: "Esta gráfica muestra tus ingresos a lo largo del período. Si puedes ver costos, también verás cómo se mueven frente a lo que gastas.",
      text: "Evolución de Ingresos",
      area: true,
    },
    {
      title: "Tus mejores productos",
      body: "Los productos que más aportaron en el período, con sus ventas. «Ver ventas» te lleva al detalle comercial.",
      text: "Top Productos",
      area: true,
    },
    {
      title: "Lo que pide atención",
      body: "Productos que se quedaron sin existencia y facturas vencidas de tus clientes. Si no hay nada urgente, lo verás vacío.",
      text: "Alertas Operativas",
      area: true,
    },
    {
      title: "Descarga el informe",
      body: "Guarda esta pantalla en PDF o en Excel para compartirla con tu equipo o tu contador.",
      text: "Exportar a PDF",
    },
    {
      title: "Cómo revisar tu mes",
      body: "1. Elige el período y el almacén en los filtros de arriba.\n2. Mira las tarjetas y toca la que quieras ampliar.\n3. Revisa las alertas.\n4. Descarga el informe con «Exportar a PDF».",
    },
  ],

  "/ventas": [
    {
      title: "Cómo vendes",
      body: "Aquí ves cuánto vendiste, quién vendió más y qué clientes te compran más. Úsala para revisar el mes o comparar vendedores y almacenes.",
    },
    {
      title: "Atajos del informe",
      body: "Estos enlaces te llevan directo a cada parte de la página sin tener que bajar a buscarla.",
      text: "Top clientes",
    },
    {
      title: "Resumen de ventas",
      body: "Ventas netas del período, comparadas con el anterior, y lo que vendes en promedio por factura. Si puedes ver costos, también verás tu utilidad. Toca una tarjeta para ver su detalle.",
      text: "Ventas Netas",
      area: true,
    },
    {
      title: "Quién vende más",
      body: "Compara las ventas por vendedor o por almacén. Cambia la vista con el selector de la esquina.",
      text: "Rendimiento por",
      area: true,
    },
    {
      title: "Tus clientes más importantes",
      body: "Los 10 clientes que más te compran y cuánto suman juntos. Así ves de quién depende la mayor parte de tus ventas. Puedes bajar la lista en Excel.",
      text: "Ranking Top 10 Clientes",
      area: true,
    },
    {
      title: "Cómo ver quién vende más",
      body: "1. Elige el período en los filtros de arriba.\n2. En el gráfico de rendimiento elige «Vendedor» o «Almacén».\n3. Baja al ranking de clientes.\n4. Descárgalo con «Exportar a Excel».",
    },
  ],

  "/inventario": [
    {
      title: "Tu inventario al día",
      body: "Aquí ves qué productos faltan, cuáles no se mueven y qué conviene comprar. Úsala antes de hacer un pedido a tus proveedores.",
    },
    {
      title: "Productos agotados",
      body: "Cuántos productos tienen existencia en cero o menos. Toca la tarjeta para ver la lista. Según tus permisos, también verás rotación, días de cobertura y dinero parado en mercancía.",
      text: "SKUs en Quiebre",
      area: true,
    },
    {
      title: "Mercancía que no se mueve",
      body: "Productos con existencia que llevan más de 60 días sin venderse. Son buenos candidatos para una oferta.",
      text: "Alertas de Existencias",
      area: true,
    },
    {
      title: "Qué tan vieja es",
      body: "Reparte tu inventario según los días que lleva sin venderse, para ver cuánto está quieto.",
      text: "Antigüedad del Inventario",
      area: true,
    },
    {
      title: "Qué comprar",
      body: "Cantidad sugerida para reponer cada producto, calculada con lo que has vendido para cubrir 30 días.",
      text: "Sugerencias de Reordenamiento",
      area: true,
    },
    {
      title: "Cómo armar un pedido",
      body: "1. Elige el almacén en los filtros de arriba.\n2. Revisa los productos agotados.\n3. Baja a «Sugerencias de Reordenamiento» y mira la compra sugerida.\n4. Descarga la lista con «Exportar a Excel».",
    },
  ],

  "/clientes": [
    {
      title: "Conoce a tus clientes",
      body: "Aquí ves quién te compra, quién dejó de comprar y cuánto pesa cada cliente en tus ventas. Úsala para planear visitas y llamadas.",
    },
    {
      title: "Resumen de clientes",
      body: "Cuántos clientes compraron, cuánto compra cada uno en promedio, cuánto suman los 10 mayores y cuántos están en riesgo. «Ver clientes en riesgo» filtra la lista por ti.",
      text: "Clientes con compras",
      area: true,
    },
    {
      title: "Busca un cliente",
      body: "Escribe el nombre del cliente y la lista se filtra sola.",
      selector: "main input[aria-label=\"Buscar clientes por nombre\"]",
    },
    {
      title: "Filtra por estado",
      body: "Muestra todos, solo los activos, los que llevan más de 60 días sin comprar o los que te deben dinero.",
      text: "Todos",
    },
    {
      title: "Ordena la lista",
      body: "Ordena por lo que más compran. Si puedes ver costos, también por el margen que te dejan.",
      text: "Ordenar por",
    },
    {
      title: "La ficha del cliente",
      body: "Toca el nombre de un cliente para abrir su ficha: compras, saldo por cobrar, cómo ha comprado mes a mes y sus 5 productos favoritos.",
      text: "Última compra",
      area: true,
    },
    {
      title: "Cómo recuperar clientes",
      body: "1. Toca «Ver clientes en riesgo» o el botón «En riesgo +60d».\n2. Abre la ficha de cada cliente tocando su nombre.\n3. Descarga la lista con «Exportar a Excel» para llamarlos.",
    },
  ],

  "/finanzas": [
    {
      title: "Tu dinero y tu cartera",
      body: "Aquí ves cuánto te deben, qué tan rápido cobras y qué vence pronto. Úsala para organizar la cobranza de la semana.",
    },
    {
      title: "Lo que te deben",
      body: "Total por cobrar de tus facturas, el dinero en bancos y caja si está conectado, y cuántos días tardas en cobrar. Toca una tarjeta con «Ver detalle» para ampliarla.",
      text: "Total por Cobrar",
      area: true,
    },
    {
      title: "Días de tu dinero",
      body: "Cuántos días tardas en cobrar, cuánto dura tu inventario y cuándo pagas a proveedores. El ciclo de caja te dice cuántos días tu dinero está fuera.",
      text: "Capital de trabajo",
      area: true,
    },
    {
      title: "Qué tan vencida está",
      body: "Agrupa lo que te deben según los días de atraso de cada factura.",
      text: "Antigüedad de Cartera",
      area: true,
    },
    {
      title: "Lo que vence pronto",
      body: "Cobros, y pagos si están disponibles, que vencen en los próximos 30 días. «Ver proyección de caja» te lleva al planificador.",
      text: "Vencimientos en los próximos",
      area: true,
    },
    {
      title: "Quién te debe",
      body: "Lista de clientes con saldo vencido. Cámbiala a «Por factura» para ver cada documento y bájala en Excel.",
      text: "Clientes con Saldo Vencido",
      area: true,
    },
    {
      title: "Cómo preparar la cobranza",
      body: "1. En «Clientes con Saldo Vencido» elige «Por factura».\n2. Revisa los días de mora y el saldo de cada una.\n3. Descarga la lista con «Exportar a Excel» y repártela.",
    },
  ],

  "/finanzas/planificador": [
    {
      title: "¿Te alcanza el dinero?",
      body: "Proyecta tu caja semana a semana: parte de lo que tienes en bancos y caja, suma lo que vas a cobrar y resta lo que debes pagar a proveedores. Disponible para Dirección desde el Plan Brújula.",
    },
    {
      title: "Elige la fuente",
      body: "Elige Operación para consultar las cuentas de KÓRTEX o una razón social del ERP para usar sus datos sincronizados.",
      text: "Fuente",
    },
    {
      title: "Cuánto tiempo ver",
      body: "La proyección cubre 30 días. Con el Plan Estratega puedes ver 60 o 90 días y simular que tus clientes paguen 7 o 14 días tarde.",
      text: "Horizonte",
    },
    {
      title: "La respuesta rápida",
      body: "Te dice si el dinero alcanza en todo el período o en qué semana te faltaría y cuánto.",
      text: "¿Alcanza la caja?",
      area: true,
    },
    {
      title: "Semana por semana",
      body: "Cobros, pagos y saldo de cierre de cada semana. Los pagos a proveedores ya vencidos se cuentan en la primera semana.",
      text: "Cobros y pagos esperados",
      area: true,
    },
    {
      title: "Cómo revisar tu caja",
      body: "1. Elige la razón social.\n2. Elige el horizonte y, si tienes Estratega, el escenario de cobro.\n3. Mira «¿Alcanza la caja?».\n4. Revisa la tabla para ver en qué semana baja el saldo.",
    },
  ],

  "/agente": [
    {
      title: "Pregúntale a tus datos",
      body: "Escribe una pregunta con tus palabras sobre ventas, cartera o inventario y recibe la respuesta con tablas y gráficas. Usa el período y el almacén de los filtros de arriba.",
    },
    {
      title: "Ideas para empezar",
      body: "Toca una de estas preguntas para hacerla sin escribir.",
      text: "¿Qué productos dejan",
    },
    {
      title: "Escribe tu pregunta",
      body: "Escribe aquí y pulsa Enter para enviar. Usa Shift + Enter si quieres otra línea.",
      selector: "main textarea[aria-label=\"Pregunta para el Agente Estratega\"]",
    },
    {
      title: "Tus consultas anteriores",
      body: "Abre las conversaciones que hiciste. Se guardan mientras dure tu sesión en este navegador.",
      text: "Historial",
    },
    {
      title: "Empieza de cero",
      body: "Abre una conversación nueva sin el contexto de las preguntas anteriores.",
      text: "Nueva consulta",
    },
    {
      title: "Cómo hacer una consulta",
      body: "1. Elige el período y el almacén en los filtros de arriba.\n2. Escribe tu pregunta y pulsa Enter.\n3. Revisa la respuesta, la tabla o la gráfica.\n4. Descárgala con «Exportar a Excel» o «Exportar a PDF».",
    },
  ],

  "/equipo": [
    {
      title: "Tu equipo",
      body: "Aquí creas los usuarios de tu empresa y decides qué puede ver cada uno: módulos, almacenes y costos.",
    },
    {
      title: "Usuarios creados",
      body: "Toca un usuario para editar sus permisos. La cuenta inicial de Dirección no se puede editar aquí.",
      text: "Usuarios de la empresa",
      area: true,
    },
    {
      title: "Agregar a alguien",
      body: "Limpia el formulario para crear un usuario nuevo.",
      text: "Nuevo usuario",
    },
    {
      title: "Qué papel cumple",
      body: "Un gerente de área puede ver más módulos. Un ejecutivo comercial solo ve ventas, clientes y finanzas, y necesitas su nombre exacto como vendedor en el ERP.",
      text: "Rol",
    },
    {
      title: "Qué puede ver",
      body: "Marca los módulos que podrá abrir. Más abajo eliges sus almacenes o razones sociales permitidos.",
      text: "Módulos permitidos",
      area: true,
    },
    {
      title: "Costos y márgenes",
      body: "Solo para gerentes de área: márcalo si esa persona puede ver lo que te cuestan los productos y cuánto ganas.",
      text: "Permitir ver costos",
    },
    {
      title: "Cómo crear un usuario",
      body: "1. Toca «Nuevo usuario».\n2. Escribe nombre, correo y contraseña inicial.\n3. Elige el rol.\n4. Marca módulos y almacenes.\n5. Toca «Guardar usuario».",
      text: "Guardar usuario",
    },
  ],

  "/suscripcion": [
    {
      title: "Tu plan",
      body: "Aquí ves el plan que tienes y lo que incluye cada plan. Los precios están en dólares.",
    },
    {
      title: "Plan actual",
      body: "Este es el plan que usa tu empresa hoy.",
      text: "Tu suscripción",
      area: true,
    },
    {
      title: "Compara los planes",
      body: "Cada tarjeta muestra el precio mensual y anual, cuántos almacenes, razones sociales y usuarios permite, y cada cuánto se actualizan tus datos.",
      selector: "main section[aria-label^=\"Plan \"]",
    },
    {
      title: "Qué trae cada uno",
      body: "Debajo de los límites está la lista de funciones de cada plan. Tu plan se marca con la etiqueta «Plan activo».",
    },
    {
      title: "Cómo comparar planes",
      body: "1. Ubica tu plan con la etiqueta «Plan activo».\n2. Revisa sus límites de almacenes, empresas y usuarios.\n3. Compara la lista de funciones con los otros planes.",
    },
  ],

  "/configuracion": [
    {
      title: "Ajustes de tu cuenta",
      body: "Aquí eliges cómo se calcula el costo de tu inventario y qué correos de KÓRTEX quieres recibir.",
    },
    {
      title: "Costo del inventario",
      body: "Elige promedio ponderado, FIFO o LIFO. El cambio aplica desde ese momento: las ventas ya registradas conservan su costo. Solo la cuenta de Dirección ve esta tarjeta.",
      text: "Valuación de inventario",
      area: true,
    },
    {
      title: "Correos que recibes",
      body: "Los correos llegan a la dirección que aparece como destinatario.",
      text: "Notificaciones por correo",
      area: true,
    },
    {
      title: "Resumen por correo",
      body: "Desactívalo, recíbelo cada lunes a las 7:30 a. m. o, con el Plan Estratega, a diario con ayuda de IA.",
      text: "Resumen ejecutivo",
      area: true,
    },
    {
      title: "Avisos importantes",
      body: "Te avisa por correo cuando hay productos con existencia crítica o facturas con más de 30 días vencidas. Disponible desde el Plan Brújula.",
      text: "Alertas operativas",
    },
    {
      title: "Cómo recibir el resumen",
      body: "1. En «Resumen ejecutivo» elige «Semanal».\n2. Activa «Alertas operativas» si quieres avisos.\n3. Toca «Guardar preferencias».",
      text: "Guardar preferencias",
    },
  ],
};
