// Graba las tomas del portal para el video de ventas financiadas.
// Uso: NODE_PATH=<carpeta con playwright>/node_modules node grabar.cjs <sesion.json> [toma...]
// El portal debe correr contra la base kortex_video (KORTEX_URL, por defecto :3000; ver README).
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
const { execFileSync } = require('node:child_process');

const BASE = process.env.KORTEX_URL || 'http://localhost:3000';
const size = { width: 1440, height: 900 };
const out = path.join(__dirname, 'tomas');
fs.mkdirSync(out, { recursive: true });

// Cursor visible: el modo headless no dibuja el puntero.
const cursor = () => {
  const draw = () => {
    if (document.getElementById('kx-cursor')) return;
    const c = document.createElement('div');
    c.id = 'kx-cursor';
    c.innerHTML = '<svg width="26" height="26" viewBox="0 0 24 24"><path d="M4 2l16 9-7 1.6L9.6 20z" fill="#0b1f3a" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    Object.assign(c.style, { position: 'fixed', left: '-40px', top: '-40px', zIndex: 2147483647, pointerEvents: 'none', transition: 'transform .08s' });
    document.body.appendChild(c);
    addEventListener('mousemove', (e) => { c.style.left = e.clientX - 4 + 'px'; c.style.top = e.clientY - 2 + 'px'; }, true);
    addEventListener('mousedown', (e) => {
      c.style.transform = 'scale(.85)';
      const r = document.createElement('div');
      Object.assign(r.style, { position: 'fixed', left: e.clientX - 18 + 'px', top: e.clientY - 18 + 'px', width: '36px', height: '36px', borderRadius: '50%',
        border: '3px solid #14b8a6', zIndex: 2147483646, pointerEvents: 'none', transition: 'all .45s ease-out', opacity: '1' });
      document.body.appendChild(r);
      requestAnimationFrame(() => { r.style.transform = 'scale(1.8)'; r.style.opacity = '0'; });
      setTimeout(() => r.remove(), 600);
    }, true);
    addEventListener('mouseup', () => { c.style.transform = ''; }, true);
  };
  if (document.body) draw(); else addEventListener('DOMContentLoaded', draw);
};

let mouse = { x: 720, y: 450 };
async function moveTo(page, locator, dx = 0.5, dy = 0.5) {
  await locator.scrollIntoViewIfNeeded();
  const b = await locator.boundingBox();
  const x = b.x + b.width * dx, y = b.y + b.height * dy;
  const steps = Math.max(12, Math.round(Math.hypot(x - mouse.x, y - mouse.y) / 18));
  await page.mouse.move(x, y, { steps });
  mouse = { x, y };
  await page.waitForTimeout(180);
}
async function click(page, locator) { await moveTo(page, locator); await page.mouse.down(); await page.waitForTimeout(90); await page.mouse.up(); await page.waitForTimeout(350); }
async function type(page, locator, text) { await click(page, locator); await locator.fill(''); await page.keyboard.type(text, { delay: 45 }); await page.waitForTimeout(250); }
async function smoothScroll(page, dy, ms = 1800) {
  await page.evaluate(([dy, ms]) => new Promise((done) => {
    const y0 = scrollY, t0 = performance.now();
    const step = (t) => { const k = Math.min(1, (t - t0) / ms); scrollTo(0, y0 + dy * (k < .5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2)); k < 1 ? requestAnimationFrame(step) : done(); };
    requestAnimationFrame(step);
  }), [dy, ms]);
}
async function skipTour(page) { await page.getByRole('button', { name: 'Saltar recorrido' }).click({ timeout: 2500 }).catch(() => {}); }

const takes = {
  // Cada paso dura lo que su locución (voz/3a…3e) más un respiro, para que la voz y la pantalla vayan juntas.
  async registrar(page, mark) {
    const voice = (n) => Number(execFileSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0',
      path.join(__dirname, '..', 'voz', n + '.mp3')]).toString());
    const step = async (name, file, focus, actions) => {
      const t = Date.now();
      mark(name);
      await actions();
      const left = voice(file) * 1000 + 900 - (Date.now() - t);
      if (left > 0) await page.waitForTimeout(left);
      const b = await focus().boundingBox();
      mark(name + '_box', b && { x: b.x, y: b.y, w: b.width, h: b.height });
    };
    await page.goto(BASE + '/finanzas/ventas-financiadas', { waitUntil: 'load' });
    await page.waitForTimeout(5000); await skipTour(page); await page.waitForTimeout(800);
    await page.mouse.move(900, 300);
    mark('inicio');
    await page.waitForTimeout(600);
    const form = page.locator('form').filter({ has: page.locator('input[name=customer_name]') });
    const product = form.locator('fieldset input');
    await step('a', '3a-cliente', () => form.locator('fieldset').first(), async () => {
      await click(page, page.getByRole('button', { name: 'Registrar venta financiada' }));
      await page.waitForTimeout(1000);
      await moveTo(page, form.locator('select').first()); await page.waitForTimeout(700);
      await type(page, form.locator('input[name=customer_name]'), 'Andrea Salazar');
      await type(page, product.nth(0), 'H1-01-1');
      await type(page, product.nth(1), 'Taladro industrial');
      await type(page, product.nth(3), '260');
      await type(page, product.nth(4), '172');
      await page.waitForTimeout(300);
      await moveTo(page, form.getByText(/Margen \$88,00/));
    });
    await step('c', '3c-nivel', () => form.getByText('Condiciones que aprobó Cashea').locator('xpath=..'), async () => {
      await click(page, form.getByRole('button', { name: 'Nivel 3 · Hoja' }));
      await page.waitForTimeout(900);
      await moveTo(page, form.getByText(/Mínimo 40 %/));
      await page.waitForTimeout(900);
      await moveTo(page, form.getByText('Financia Cashea'));
    });
    await step('e', '3e-calendario', () => page.getByRole('columnheader', { name: 'Vence' }).locator('xpath=ancestor::table'), async () => {
      await click(page, form.getByRole('button', { name: 'Guardar venta' }));
      await page.waitForTimeout(2000);
      await page.evaluate(() => scrollTo({ top: 0 }));
      await click(page, page.getByText('Andrea Salazar').first());
      await page.waitForTimeout(1200);
      await smoothScroll(page, 330, 1400);
    });
    mark('fin');
  },
  async devaluacion(page, mark) {
    await page.goto(BASE + '/finanzas/ventas-financiadas', { waitUntil: 'load' });
    await page.waitForTimeout(5000); await skipTour(page); await page.waitForTimeout(800);
    mark('inicio');
    await page.waitForTimeout(800);
    await moveTo(page, page.getByText('Pérdida vs. Binance').first()); mark('kpi');
    await page.waitForTimeout(2000);
    await click(page, page.getByText('Miguel Suárez').first()); mark('detalle');
    await page.evaluate(() => scrollTo({ top: 0 }));
    await page.waitForTimeout(2000);
    await moveTo(page, page.getByText('Margen esperado', { exact: true }).first()); mark('esperado');
    await page.waitForTimeout(1600);
    await moveTo(page, page.getByText('Margen con tasa BCV', { exact: true }).first()); mark('bcv');
    await page.waitForTimeout(1600);
    await moveTo(page, page.getByText('Margen con tasa Binance', { exact: true }).first()); mark('binance');
    await page.waitForTimeout(1600);
    await moveTo(page, page.getByText('Margen perdido Binance', { exact: true }).first()); mark('perdido');
    await page.waitForTimeout(2200);
    await moveTo(page, page.getByText('Subida de la tasa desde la venta').first()); mark('subida');
    await page.waitForTimeout(1800);
    await smoothScroll(page, 360, 2200); mark('cuotas');
    await moveTo(page, page.getByRole('columnheader', { name: 'Tasa Binance' }));
    await page.waitForTimeout(3000); mark('fin');
  },
  // Ventas financiadas anteriores: plantilla Excel de Migración (paso 4). Requiere el lote de históricas ya cargado (ver README).
  async importar(page, mark) {
    const file = path.join(__dirname, 'excel', 'ventas-financiadas.xlsx');
    await page.goto(BASE + '/migracion', { waitUntil: 'load' });
    await page.waitForTimeout(6000); await skipTour(page);
    const card = page.getByRole('heading', { name: '4. Ventas históricas y financiadas' }).locator('..');
    await card.evaluate((el) => scrollTo({ top: el.getBoundingClientRect().top + scrollY - 24 }));
    await page.waitForTimeout(800); await page.mouse.move(900, 300);
    const b = await card.boundingBox();
    mark('card', { x: b.x, y: b.y, w: b.width, h: b.height });
    mark('a');
    await page.waitForTimeout(400);
    await moveTo(page, card.locator('select')); await card.locator('select').selectOption('financiadas'); await page.waitForTimeout(500);
    await type(page, card.getByPlaceholder('Ej. Treinta'), 'Sistema anterior');
    const chooser = page.waitForEvent('filechooser');
    await click(page, card.getByLabel('Archivo Excel de ventas'));
    await (await chooser).setFiles(file); await page.waitForTimeout(600);
    await click(page, card.getByRole('button', { name: 'Vista previa' })); mark('vista');
    await card.getByText('Primeros 10 documentos nuevos').waitFor();
    await page.waitForTimeout(400);
    await moveTo(page, card.getByText('Rosa Medina')); await page.waitForTimeout(1600);
    await click(page, card.getByRole('button', { name: 'Confirmar importación' })); mark('confirmar');
    await card.getByText(/Lote registrado/).waitFor();
    await moveTo(page, card.getByText(/Lote registrado/));
    await page.waitForTimeout(2000); mark('fin');
  },
};

(async () => {
  const [session, ...names] = process.argv.slice(2);
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    for (const name of names.length ? names : Object.keys(takes)) {
      const context = await browser.newContext({ viewport: size, deviceScaleFactor: 1, storageState: session, recordVideo: { dir: out, size } });
      await context.addInitScript(cursor);
      const page = await context.newPage();
      const t0 = Date.now();
      const marks = {};
      mouse = { x: 720, y: 450 };
      await takes[name](page, (k, v) => { marks[k] = v === undefined ? (Date.now() - t0) / 1000 : v; });
      const video = page.video();
      await context.close();
      await video.saveAs(path.join(out, name + '.webm'));
      await video.delete();
      fs.writeFileSync(path.join(out, name + '.json'), JSON.stringify(marks, null, 2));
      console.log(name, JSON.stringify(marks));
    }
  } finally { await browser.close(); }
})().catch((e) => { console.error(e); process.exitCode = 1; });
