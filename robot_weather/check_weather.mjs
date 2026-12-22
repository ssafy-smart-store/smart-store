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

  const response=page.waitForResponse(r=>r.url().includes('/api/ondo/recommend'),{timeout:35000});
  await page.goto(url+'/ondo',{waitUntil:'domcontentloaded',timeout:30000});
  const result=await (await response).json();
  console.log(result.forecast||result.error,result.recommendations?.map(x=>[x.score,x.items.map(p=>p.name)]));
  assert(result.recommendations?.length);
  const cards=page.locator('.order-box button');
  await cards.first().waitFor();
  const updated=page.waitForResponse(r=>r.url().includes('/api/ondo/recommend'),{timeout:25000});
  await page.locator('#city').selectOption('서울');
  const seoul=await (await updated).json();
  assert.equal(seoul.forecast.city,'서울');
  console.log('서울',seoul.forecast.time,seoul.forecast.input);
  await cards.first().waitFor();
  await page.screenshot({path:'weather.png'});
  const request=page.waitForRequest(r=>r.url().endsWith('/api/ondo/orders'));
  await cards.first().click();
  const body=(await request).postDataJSON();
  await page.waitForURL('**#orders');
  const duplicate=await fetch(url+'/api/ondo/orders',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)}).then(r=>r.json());
  assert.equal(duplicate.order_id,1);
  const orders=await fetch(url+'/api/admin/orders').then(r=>r.json());
  assert.equal(orders.orders.length,1);
  const invalid=await fetch(url+'/api/ondo/orders',{method:'POST',headers:{'content-type':'application/json'},body:'{}'});
  assert.equal(invalid.status,404);
  let last;
  for(let n=0;n<240;n++){
    const order=await fetch(url+'/api/admin/orders/1').then(r=>r.json());
    if(last!==order.progress.completed_tasks)console.log(order.status,order.progress.completed_tasks,order.current_step);
    last=order.progress.completed_tasks;
    assert.notEqual(order.status,'ERROR');
    if(order.status==='COMPLETED'){
      assert.equal(order.ondo.forecast.city,'서울');
      assert.equal(order.items.length,2);
      assert.equal(order.tasks.length,14);
      assert(order.tasks.every(t=>t.attempt===1));
      const records=await fetch(url+'/api/admin/inspections').then(r=>r.json());
      assert.equal(records.length,2);
      assert(records.every(i=>i.expected===i.detected_marker_id));
      console.log('PASS',records.map(r=>[r.product_name,r.expected]));
      break;
    }
    await delay(1000);
  }
  assert.equal(last,14);
}finally{
  await browser?.close();
  server.stdin.end('q\n');
  assert.equal((await exit)[0],0);
}
