const fs=require('node:fs/promises');
const path=require('node:path');
const {chromium}=require(path.join(process.env.TEMP,'kortex-browser-check/node_modules/playwright'));
const base='http://localhost:3189';
const size={width:1440,height:900};
const glide=(page,to,ms)=>page.evaluate(([to,ms])=>new Promise(done=>{
  const from=scrollY, t0=performance.now();
  const ease=t=>t<.5?4*t*t*t:1-Math.pow(-2*t+2,3)/2;
  const step=now=>{const k=Math.min(1,(now-t0)/ms); scrollTo(0,from+(to-from)*ease(k)); k<1?requestAnimationFrame(step):done();};
  requestAnimationFrame(step);
}),[to,ms]);
const topOf=(page,text)=>page.evaluate(t=>{const el=[...document.querySelectorAll('h2,h3')].find(e=>e.textContent.trim()===t);return el.getBoundingClientRect().top+scrollY;},text);

async function take(browser,name,route,act){
  const context=await browser.newContext({viewport:size,storageState:path.join(__dirname,'sesion-horizonte.json'),recordVideo:{dir:__dirname,size}});
  const t0=Date.now();
  const page=await context.newPage();
  await page.goto(base+route,{waitUntil:'load'});
  await page.waitForTimeout(6000);
  await page.mouse.move(1300,860);
  const marks={ready:(Date.now()-t0)/1000};
  await act(page,marks,t0);
  marks.end=(Date.now()-t0)/1000;
  const movie=page.video();
  await context.close();
  await movie.saveAs(path.join(__dirname,name+'.webm'));
  await movie.delete();
  return marks;
}

(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  const marks={};
  try{
    marks.pulso=await take(browser,'rec-pulso','/dashboard',async(page)=>{
      await page.waitForTimeout(2600);
      const y=await topOf(page,'Alertas Operativas del ERP');
      await glide(page,y-150,3200);
      await page.waitForTimeout(3200);
    });
    marks.capital=await take(browser,'rec-capital','/finanzas',async(page)=>{
      await page.waitForTimeout(1000);
      const y=await topOf(page,'Capital de trabajo');
      await glide(page,y-200,2000);
      await page.waitForTimeout(600);
      const card=page.getByText('Ciclo de caja',{exact:true}).first();
      const b=await card.boundingBox();
      await page.mouse.move(b.x+40,b.y+20,{steps:25});
      await page.waitForTimeout(3600);
    });
    marks.financiadas=await take(browser,'rec-financiadas','/finanzas/ventas-financiadas',async(page,m,t0)=>{
      await page.waitForTimeout(1600);
      await page.getByText('Probar otro escenario').click();
      m.abre=(Date.now()-t0)/1000;
      await page.waitForTimeout(900);
      const sel=page.locator('label',{hasText:'Supuesto de cobro'}).locator('select');
      await sel.selectOption('14');
      m.atraso=(Date.now()-t0)/1000;
      await page.waitForTimeout(800);
      await glide(page,0,400);
      await page.waitForTimeout(3600);
    });
  } finally {await browser.close();}
  await fs.writeFile(path.join(__dirname,'marcas.json'),JSON.stringify(marks,null,2));
  console.log(JSON.stringify(marks));
})().catch(e=>{console.error(e);process.exitCode=1;});
