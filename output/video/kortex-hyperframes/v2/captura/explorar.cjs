const path=require('node:path');
const {chromium}=require(path.join(process.env.TEMP,'kortex-browser-check/node_modules/playwright'));
const base='http://localhost:3189';
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  const context=await browser.newContext({viewport:{width:1440,height:900},deviceScaleFactor:2});
  const page=await context.newPage();
  await page.goto(base+'/login',{waitUntil:'load'});
  await page.waitForTimeout(6000);
  await page.fill('#login-email','dueno@ferreteria.kortex.com');
  await page.fill('#login-password',process.env.DEMO_PW);
  await page.getByRole('button',{name:'Ingresar'}).click();
  await page.waitForURL(u=>!u.pathname.startsWith('/login'),{timeout:60000});
  console.log('logged in');
  await context.storageState({path:path.join(__dirname,'sesion.json')});
  for (const p of ['/dashboard','/finanzas','/finanzas/ventas-financiadas','/finanzas/planificador','/finanzas/demo-caja','/inventario','/clientes','/ventas']) {
    await page.goto(base+p,{waitUntil:'load'}); await page.waitForTimeout(7000);
    const name=p.replace(/\//g,'_');
    await page.screenshot({path:path.join(__dirname,'explora'+name+'.png'),fullPage:true});
    const h=await page.evaluate(()=>document.body.scrollHeight);
    console.log(p,h,(await page.locator('h1,h2,h3').allInnerTexts()).slice(0,16).join(' | '));
  }
  await browser.close();
})().catch(e=>{console.error(e);process.exitCode=1;});
