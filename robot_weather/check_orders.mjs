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
  await mode('busy');
  const shop=await browser.newPage();
  shop.setDefaultTimeout(10000);
  async function submit(){
    await shop.goto(url);
    await shop.locator('.add-btn').first().click();
    await shop.locator('.checkout').click();
    await shop.waitForURL('**/#orders');
  }
  await submit();
  const banner=page.locator('.queue-notice').first();
  await banner.getByText(/컨베이어 작업 중/).waitFor();
  await shop.getByText(/장비 준비를 기다리고/).waitFor();
  await submit();
  await banner.getByText(/주문 대기 2건/).waitFor();
  await page.screenshot({path:'waiting.png'});
  await mode('silent');
  await banner.getByText(/응답 시간 초과/).waitFor({timeout:14000});
  await click('컨베이어 연결 해제');
  await banner.getByText(/컨베이어 연결 끊김/).waitFor({timeout:10000});
  for(const id of [1,2]){
    const o=await order(id);
    assert.equal(o.status,'PENDING');
    assert(o.tasks.every(t=>t.attempt===0));
  }
  console.log('BUSY, TIMEOUT, OFFLINE: no commands sent');
  await click('컨베이어 다시 연결');
  for(const id of [1,2]){
    let last;
    for(let i=0;i<240;i++){
      const o=await order(id);
      const desc=[o.status,o.current_step,o.wait_reason,o.error].join(' ');
      if(last!==desc)console.log(id,desc);
      last=desc;
      assert.notEqual(o.status,'ERROR');
      if(id===1 && o.status!=='COMPLETED')assert.equal((await order(2)).status,'PENDING');
      if(o.status==='COMPLETED'){
        assert.equal(o.tasks.length,7);
        assert(o.tasks.every(t=>t.attempt===1));
        break;
      }
      if(o.wait_reason==='RoboDK 연결 대기' && i>45)throw Error('RoboDK offline');
      await delay(500);
    }
    assert.equal((await order(id)).status,'COMPLETED');
    const log=(await read()).logs.filter(l=>l.kind==='CHECK_READY'&&l.message.startsWith('주문 #'+id+' ·'));
    assert.equal(new Set(log.map(l=>l.robot)).size,4);
  }
  await banner.waitFor({state:'hidden'});
  console.log('Two orders completed once, fresh checks verified.');
}finally{
  await browser?.close();
  server.stdin.end('q\n');
  await exit;
}
