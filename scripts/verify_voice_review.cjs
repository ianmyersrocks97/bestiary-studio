const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const {pathToFileURL} = require('url');
const {chromium} = require('C:/Users/ianmy/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');

(async()=>{
 const work=path.resolve(__dirname,'../production/voice-intake-20261117');
 const inline=process.argv.includes('--inline');
 const qa=path.join(work,'browser-qa');fs.mkdirSync(qa,{recursive:true});
 const context=await chromium.launchPersistentContext(path.join(qa,'profile'),{
  executablePath:'C:/Users/ianmy/AppData/Local/ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-win64/chrome-headless-shell.exe',
  headless:true,viewport:{width:390,height:1000},args:['--disk-cache-size=1']});
 try{
  const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));
  await page.goto(pathToFileURL(path.join(work,inline?'inline-character-review.html':'character-review.html')).href);
  await page.waitForFunction(n=>document.querySelectorAll('#character option').length===n,inline?4:35);
  const report={options:await page.locator('#character option').count(),emotions:await page.locator('button.emotion').count(),checks:[],errors};
  for(const cid of (inline?['P-003','P-009','P-017','R-019']:['P-003','P-009','P-011','P-021','P-118'])){
   await page.selectOption('#character',cid);
   await page.getByRole('button',{name:'Idle',exact:true}).click();await page.waitForTimeout(300);
   const idle=await page.locator('#preview').evaluate(el=>el.toDataURL());
   await page.getByRole('button',{name:'Laugh',exact:true}).click();await page.waitForTimeout(300);
   const laugh=await page.locator('#preview').evaluate(el=>el.toDataURL());
   if(idle===laugh)throw Error(cid+' emotion did not change rendered pixels');
   report.checks.push({canonical_id:cid,eye_state_changes_pixels:true,
    active_laugh:await page.getByRole('button',{name:'Laugh',exact:true}).getAttribute('aria-pressed'),
    audio_controls:await page.locator(inline?'audio[src^="data:audio/"]':'audio[src^="clips/"]').count(),
    canvas_sha256:crypto.createHash('sha256').update(laugh).digest('hex')});
   if(!inline&&(cid==='P-009'||cid==='P-011'))await page.screenshot({path:path.join(qa,cid+'-phone.png')});
  }
  if(errors.length)throw Error(errors.join('\n'));
  fs.writeFileSync(path.join(qa,inline?'inline-verification.json':'verification.json'),JSON.stringify(report,null,2));
  console.log(JSON.stringify(report));
 }finally{await context.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
