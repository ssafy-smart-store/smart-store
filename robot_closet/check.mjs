import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {setTimeout as delay} from 'node:timers/promises';
import {chromium} from './web/node_modules/playwright/index.mjs';
import assert from 'node:assert/strict';

const server=spawn(process.execPath,['backend/src/server.js'],{stdio:['pipe','inherit','inherit']});
const exit=once(server,'exit');
const url='http://127.0.0.1:5250';
let browser;
try{
  browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  const page=await browser.newPage({viewport:{width:1440,height:1040}});
  page.setDefaultTimeout(9000);
  page.on('pageerror',e=>console.error(e));
  for(let n=0;n<80;n++){
    if(server.exitCode!==null)throw Error('Server startup failed');
    if(await fetch(url+'/api/health').then(r=>r.ok).catch(()=>false))break;
    await delay(100);
  }
  await page.goto(url+'/admin');
  const read=async()=>await (await fetch(url+'/api/admin/preflight')).json();
  const click=name=>page.getByRole('button',{name,exact:true}).click();
  const state=(id,status)=>page.locator('[data-device="'+id+'"][data-state="'+status+'"]').waitFor();
  const mode=name=>page.getByLabel('컨베이어 가상 조건').selectOption(name);
  const allReady=()=>page.locator('[data-state="READY"]').nth(3).waitFor();
  await page.locator('[data-state="UNCHECKED"]').nth(3).waitFor();
  const pids=(await read()).robots.map(r=>r.pid);
  assert.equal(new Set(pids).size,4);
  console.log('Independent processes',pids);
  await click('전체 준비 확인');
  await allReady();
  await page.screenshot({path:'preflight.png'});
  await click('컨베이어 연결 해제');
  await page.getByRole('button',{name:'컨베이어 다시 연결'}).waitFor();
  await state('conveyor','OFFLINE');
  await click('전체 준비 확인');
  await page.locator('[data-state="READY"]').nth(2).waitFor();
  const other=(await read()).robots.slice(0,3);
  assert.deepEqual(other.map(r=>r.pid),pids.slice(0,3));
  assert(other.every(r=>r.status==='READY'));
  await click('컨베이어 다시 연결');
  await state('conveyor','UNCHECKED');
  assert.notEqual((await read()).robots.at(-1).pid,pids[3]);
  console.log('Disconnect and restart OK');
  for(const [choice,status] of [['busy','NOT_READY'],['fault','NOT_READY'],['silent','TIMEOUT'],['normal','READY']]){
    await mode(choice);
    await delay(400);
    await click('컨베이어 준비 확인');
    await state('conveyor',status);
    console.log(choice,status);
  }
  await mode('no_heartbeat');
  await state('conveyor','OFFLINE');
  await mode('normal');
  await state('conveyor','UNCHECKED');
  await click('전체 준비 확인');
  await allReady();
  await page.setViewportSize({width:390,height:844});
  await page.screenshot({path:'mobile.png',fullPage:true});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
  console.log('Heartbeat recovery and mobile OK');
  await page.locator('[data-state="EXPIRED"]').nth(3).waitFor({timeout:35000});
  console.log('Ready expiry OK');
}finally{
  await browser?.close();
  server.stdin.end('q\n');
  await exit;
}
