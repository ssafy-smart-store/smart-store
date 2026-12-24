import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {setTimeout as delay} from 'node:timers/promises';
import {chromium} from './web/node_modules/playwright/index.mjs';
import assert from 'node:assert/strict';

const server=spawn(process.execPath,['backend/src/server.js','--robodk','--temporary'],{stdio:['pipe','inherit','inherit']});
const exit=once(server,'exit');
const url='http://127.0.0.1:5240';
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
  const paused=()=>waitFor(s=>s?.paused&&s.confirmed,10000);
  const resume=()=>click('점검 후 재개');
  await moving('navigate_shelf');
  await delay(450);
  await click('컨베이어 연결 해제');
  const stalled=await paused();
  assert.equal(stalled.phase,'MOVING');
  await page.locator('.interrupted').waitFor();
  await page.screenshot({path:'paused.png'});
  await resume();
  await waitFor((s,p)=>s?.paused&&!s.checking&&p.logs.some(l=>l.kind==='BLOCKED'));
  await click('컨베이어 다시 연결');
  await waitFor((s,p)=>p.robots.every(r=>r.connected));
  assert.equal((await order(1)).progress.completed_tasks,0);
  await page.getByLabel('가상 측정 조건').selectOption('robot');
  await resume();
  await waitFor(s=>s?.reason?.includes('Dobot J1'),8000);
  await page.screenshot({path:'mismatch.png'});
  await page.getByLabel('가상 측정 조건').selectOption('normal');
  await resume();
  await moving('pick');
  await delay(250);
  await mode('silent');
  assert.equal((await paused()).command,'pick');
  await mode('normal');
  await delay(1200);
  await resume();
  await moving('navigate_conveyor');
  await page.locator('[data-device="conveyor"] .drop').click();
  await mode('no_heartbeat');
  const lost=await paused();
  console.log('Lost heartbeat',lost.command,lost.reason);
  await mode('normal');
  await waitFor((s,p)=>p.robots.every(r=>r.connected));
  await delay(400);
  await resume();
  await moving('inspect');
  const done=await paused();
  assert.equal(done.phase,'STAGE_DONE');
  assert.equal(done.command,'inspect');
  console.log('Missing ACK',done.reason);
  await resume();
  await waitFor(s=>!s);
  await delay(500);
  const o=await order(1);
  assert.equal(o.status,'COMPLETED');
  assert(o.tasks.every(t=>t.attempt===1));
  const {logs}=await read();
  for(const task of o.tasks){
    for(const kind of ['STAGE_START_ACK','STAGE_DONE_ACK']){
      assert.equal(logs.filter(l=>l.kind===kind&&l.requestId===task.command_id).length,1);
    }
  }
  assert.equal((await fetch(url+'/api/admin/inspections').then(r=>r.json())).length,1);
  console.log('Four pauses, blocked resume, seven stages, single inspection verified');
}finally{
  await browser?.close();
  server.stdin.end('q\n');
  await exit;
}
