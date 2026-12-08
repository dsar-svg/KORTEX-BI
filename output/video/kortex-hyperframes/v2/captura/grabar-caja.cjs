const fs=require('node:fs/promises');
const path=require('node:path');
const {chromium}=require(path.join(process.env.TEMP,'kortex-browser-check/node_modules/playwright'));
const size={width:1440,height:1000};
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{
    const context=await browser.newContext({viewport:size,deviceScaleFactor:1,recordVideo:{dir:__dirname,size}});
    const page=await context.newPage();
    const t0=Date.now();
    await page.goto('http://localhost:3189/',{waitUntil:'networkidle'});
    const consoleEl=page.locator('section[aria-label="Proyección de ventas financiadas"]');
    await consoleEl.scrollIntoViewIfNeeded();
    await page.evaluate(()=>{const el=document.querySelector('section[aria-label="Proyección de ventas financiadas"]');window.scrollBy(0,el.getBoundingClientRect().top-40);});
    await page.waitForTimeout(1500);
    const crop=await consoleEl.boundingBox();
    await consoleEl.screenshot({path:path.join(__dirname,'caja-ventas.png')});
    const marks={start:(Date.now()-t0)/1000};
    await page.waitForTimeout(1200);
    await consoleEl.getByRole('button',{name:'Flujo de caja'}).click();
    marks.flujo=(Date.now()-t0)/1000;
    await page.waitForTimeout(2200);
    await consoleEl.screenshot({path:path.join(__dirname,'caja-flujo.png')});
    await consoleEl.locator('select').nth(1).selectOption('7');
    marks.atraso=(Date.now()-t0)/1000;
    await page.waitForTimeout(2600);
    await consoleEl.screenshot({path:path.join(__dirname,'caja-atraso.png')});
    marks.end=(Date.now()-t0)/1000;
    const movie=page.video();
    await context.close();
    await movie.saveAs(path.join(__dirname,'caja.webm'));
    await fs.writeFile(path.join(__dirname,'caja-meta.json'),JSON.stringify({crop,marks},null,2));
    console.log(JSON.stringify({crop,marks}));
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
