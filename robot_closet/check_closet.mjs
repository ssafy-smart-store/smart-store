import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {setTimeout as delay} from 'node:timers/promises';
import {chromium} from './web/node_modules/playwright/index.mjs';
import assert from 'node:assert/strict';

const server=spawn(process.execPath,['backend/src/server.js','--robodk','--temporary'],{stdio:['pipe','inherit','inherit']});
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

  const response=page.waitForResponse(r=>r.url().includes('/api/ondo/recommend'),{timeout:35000});
  await page.goto(url+'/ondo',{waitUntil:'domcontentloaded',timeout:30000});
  await page.locator('#switchMode').click();
  await page.fill('[name=loginId]','closetA');
  await page.fill('#access [name=password]','demo-test-2026');
  await page.fill('#access [name=nickname]','봄');

  await page.click('#enter');
  const result=await (await response).json();
  console.log(result.forecast||result.error,result.recommendations?.map(x=>[x.score,x.items.map(p=>p.name)]));
  assert(result.recommendations?.length);
  const owned=page.waitForResponse(r=>r.url().includes('/api/ondo/recommend'),{timeout:30000});
  await page.fill('#piece [name=name]','내 청바지');
  await page.selectOption('#piece [name=type]','pants');
  await page.click('#savePiece',{timeout:30000});
  const outfits=await (await owned).json();
  assert(outfits.recommendations.every(o=>o.items.some(i=>i.owned&&i.name==='내 청바지')));
  const cards=page.locator('.order-box button');
  await cards.first().waitFor();
  const updated=page.waitForResponse(r=>r.url().includes('/api/ondo/recommend'),{timeout:25000});
  await page.locator('#city').selectOption('서울');
  const seoul=await (await updated).json();
  assert.equal(seoul.forecast.city,'서울');
  console.log('서울',seoul.forecast.time,seoul.forecast.input);
  await cards.first().waitFor();
  assert.equal(seoul.recommendations[0].total,seoul.recommendations[0].items.find(i=>!i.owned).price);
  const request=page.waitForRequest(r=>r.url().endsWith('/api/ondo/orders'));
  await cards.first().click();
  const body=(await request).postDataJSON();
  await page.waitForURL('**#orders');
  const duplicate=await (await page.request.post(url+'/api/ondo/orders',{data:body})).json();
  assert.equal(duplicate.order_id,1);
  const orders=await fetch(url+'/api/admin/orders').then(r=>r.json());
  assert.equal(orders.orders.length,1);
  const invalid=await fetch(url+'/api/ondo/orders',{method:'POST',headers:{'content-type':'application/json'},body:'{}'});
  assert.equal(invalid.status,401);
  const api=page.request;
  const endpoint=url+'/api/ondo/';
  const stale=seoul.recommendations[1];
  const top={name:'내 니트',type:'top',style:'casual',color:'#FFFFFF',warmScore:4,water:false,grip:false};
  assert.equal((await api.post(endpoint+'closet',{data:top})).status(),200);
  assert.equal((await api.post(endpoint+'orders',{data:{key:stale.key}})).status(),409);
  const full=await (await api.get(endpoint+'recommend?city=서울&place=일상')).json();
  assert(full.recommendations.length);
  assert(full.recommendations.every(o=>!o.key&&o.total===0&&o.items.every(i=>i.owned)));
  const list=async()=> (await (await api.get(endpoint+'closet')).json()).clothes;
  const id=(await list()).find(p=>p.type==='top').id;
  assert.equal((await api.put(endpoint+'closet/'+id,{data:{...top,name:'울 니트'}})).status(),200);
  assert((await list()).some(p=>p.name==='울 니트'));
  await api.post(endpoint+'logout');
  assert.equal((await api.get(endpoint+'closet')).status(),401);
  const password='demo-test-2026';
  assert.equal((await api.post(endpoint+'signup',{data:{loginId:'closetB',password,nickname:'여름'}})).status(),200);
  assert.deepEqual(await list(),[]);
  assert.equal((await api.post(endpoint+'orders',{data:body})).status(),403);
  assert(!(await api.delete(endpoint+'closet/'+id)).ok());
  assert.equal((await api.post(endpoint+'login',{data:{loginId:'closetA',password}})).status(),200);
  assert.equal((await list()).length,2);
  assert((await api.delete(endpoint+'closet/'+id)).ok());
  assert.equal((await list()).length,1);
  console.log('PASS 계정 분리, 옷장 변경, 전부 보유, 중복 주문');
  let last;
  for(let n=0;n<240;n++){
    const order=await fetch(url+'/api/admin/orders/1').then(r=>r.json());
    if(last!==order.progress.completed_tasks)console.log(order.status,order.progress.completed_tasks,order.current_step);
    last=order.progress.completed_tasks;
    assert.notEqual(order.status,'ERROR');
    if(order.status==='COMPLETED'){
      assert.equal(order.ondo.forecast.city,'서울');
      assert.equal(order.items.length,1);
      assert.equal(order.tasks.length,7);
      assert(order.tasks.every(t=>t.attempt===1));
      const records=await fetch(url+'/api/admin/inspections').then(r=>r.json());
      assert.equal(records.length,1);
      assert(records.every(i=>i.expected===i.detected_marker_id));
      console.log('PASS',records.map(r=>[r.product_name,r.expected]));
      break;
    }
    await delay(1000);
  }
  assert.equal(last,7);
}finally{
  await browser?.close();
  server.stdin.end('q\n');
  assert.equal((await exit)[0],0);
}
