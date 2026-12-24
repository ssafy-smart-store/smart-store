import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {setTimeout as delay} from 'node:timers/promises';
import {chromium} from './web/node_modules/playwright/index.mjs';
import assert from 'node:assert/strict';

import {randomUUID} from 'node:crypto';
import net from 'node:net';
const env={...process.env,STORE_DB:'data/tests/'+randomUUID()+'.sqlite'};
let server,exit;
async function start(){
  server=spawn(process.execPath,['backend/src/server.js','--robodk'],{stdio:['pipe','inherit','inherit'],env});
  exit=once(server,'exit');
  for(let i=0;i<100;i++){
    if(server.exitCode!==null)throw Error('Server startup failed');
    if(await fetch(url+'/api/health').then(r=>r.ok).catch(()=>false))return;
    await delay(100);
  }
  throw Error('Startup timeout');
}
async function stop(){
  const idle=net.connect(5250,'127.0.0.1');
  await once(idle,'connect');
  const deadline=setTimeout(()=>server.kill(),15000);
  try{
    server.stdin.end('q\n');
    assert.equal((await exit)[0],0);
  }finally{
    clearTimeout(deadline);
    idle.destroy();
  }
}
const url='http://127.0.0.1:5250';
let browser;
try{
  browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  const page=await browser.newPage({viewport:{width:1440,height:1040}});
  page.setDefaultTimeout(9000);
  page.on('pageerror',e=>console.error(e));
  await start();
  await page.goto(url+'/admin');
  const read=async()=>await (await fetch(url+'/api/admin/preflight')).json();
  const click=name=>page.getByRole('button',{name,exact:true}).click();

  const mode=value=>page.getByLabel('컨베이어 가상 조건').selectOption(value);
  const order=async id=>(await fetch(url+'/api/admin/orders/'+id)).json();
  await page.locator('[data-state="UNCHECKED"]').nth(3).waitFor();
  await click('전체 준비 확인');
  await page.locator('[data-state="READY"]').nth(3).waitFor();

  const shop=await browser.newPage();
  shop.setDefaultTimeout(10000);
  async function submit(){
    await shop.goto(url);
    await shop.locator('.add-btn').first().click();
    await shop.locator('.checkout').click();
    await shop.waitForURL('**/#orders');
  }
  await submit();

  async function waitFor(test,ms=45000){
    const end=Date.now()+ms;
    let state;
    while(Date.now()<end){
      state=await read();
      if(test(state.stage,state))return state.stage;
      await delay(80);
    }
    throw Error(JSON.stringify([state.stage,(await order(1)).status,state.logs.slice(0,4)]));
  }
  const moving=cmd=>waitFor(s=>s?.command===cmd&&s.phase==='MOVING'&&!s.paused);
  const recover=()=>page.getByRole('button',{name:'점검 후 공정 복구'}).click({timeout:30000});
  const restored=()=>waitFor((s,p)=>s?.restored&&s.paused&&p.station==='READY'&&p.robots.every(r=>r.connected));
  const stock=async()=> (await fetch(url+'/api/products').then(r=>r.json())).products[0].stock;
  const inspections=()=>fetch(url+'/api/admin/inspections').then(r=>r.json());
  await moving('navigate_conveyor');
  await delay(400);
  const before=await order(1);
  assert.equal(before.progress.completed_tasks,2);
  assert.equal(await stock(),5);
  await stop();
  await start();
  assert.equal((await restored()).command,'navigate_conveyor');
  await delay(1100);
  assert.equal((await order(1)).progress.completed_tasks,2);
  assert.equal(await stock(),5);
  await page.getByRole('button',{name:'점검 후 공정 복구'}).waitFor({timeout:15000});
  for(const [mode,expected] of [['product','상품 '],['robot','Dobot J1'],['missing','측정값 없음']]){
    await page.getByLabel('가상 측정 조건').selectOption(mode);
    await recover();
    await waitFor(s=>s?.paused&&!s.checking&&s.reason.includes(expected),8000);
    assert.equal((await order(1)).progress.completed_tasks,2);
    console.log('Blocked',mode);
  }
  await page.getByLabel('가상 측정 조건').selectOption('normal');
  await page.screenshot({path:'restore.png'});
  console.log('Server restart restored paused delivery');
  await page.locator('[data-device="conveyor"] .drop').click();
  await recover();
  await moving('inspect');
  await waitFor(s=>s?.paused&&s.phase==='STAGE_DONE',10000);
  page.on('dialog',d=>d.accept());
  await click('RoboDK 재시작');
  assert.equal((await restored()).phase,'STAGE_DONE');
  await recover();
  await moving('sort');
  assert.equal((await inspections()).length,1);
  console.log('RoboDK restart preserved inspection');
  await waitFor(s=>!s);
  await delay(500);
  assert.equal((await order(1)).status,'COMPLETED');
  await stop();
  await start();
  await waitFor((s,p)=>!s&&p.station==='READY');
  const after=await order(1);
  assert.equal(after.status,'COMPLETED');
  assert(after.tasks.every(t=>t.attempt===1));
  assert.equal(after.tasks[2].command_id,before.tasks[2].command_id);
  assert.equal((await inspections()).length,1);
  assert.equal(await stock(),5);
  console.log('Completed order, seven stages, stock and inspection persisted');
}finally{
  await browser?.close();
  if(server?.exitCode===null)await stop();
}
