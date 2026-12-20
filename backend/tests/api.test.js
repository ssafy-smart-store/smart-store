import {test} from 'node:test';
import assert from 'node:assert/strict';
import {setTimeout as delay} from 'node:timers/promises';
import WebSocket from 'ws';
import {createApp} from '../src/app.js';
import {getConfig} from '../src/config.js';

async function fixture({mockDelay=8}={}) {
  const ctx=createApp({...getConfig({}),dbPath:':memory:',port:0,mockDelay});
  await new Promise(resolve=>ctx.server.listen(0,'127.0.0.1',resolve));
  const base='http://127.0.0.1:'+ctx.server.address().port;
  async function request(path,body) {
    const res=await fetch(base+path,body===undefined?{}:{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)});
    return {status:res.status,data:await res.json()};
  }
  const order=(quantity=1,product_id=1)=>request('/api/orders',{customer_id:'guest-test',items:[{product_id,quantity}]});
  const waitFor=async(id,status)=>{
    for(let i=0;i<200;i++){
      const r=await request('/api/admin/orders/'+id);
      if(r.data.status===status)return r.data;
      await delay(10);
    }
    throw Error('Timeout '+id+' '+status);
  };
  return {...ctx,request,order,waitFor,base};
}
test('상품/주문/수량별 공정/재고: 정상 처리',async t=>{
  const f=await fixture();t.after(()=>f.close());
  assert.equal((await f.request('/api/health')).data.robot_mode,'MOCK');
  assert.equal((await f.request('/api/products')).data.products.length,3);
  const r=await f.order(2);assert.equal(r.status,201);assert.equal(r.data.total_price,6000);
  const data=await f.waitFor(r.data.order_id,'COMPLETED');
  assert.equal(data.tasks.length,14);assert.equal(data.progress.completed_units,2);
  assert.ok(data.tasks.every(x=>x.status==='COMPLETED'));
  assert.equal((await f.request('/api/products/1')).data.stock,18);
  assert.equal((await f.request('/api/orders/'+data.id)).data.tasks,undefined);
});
test('유효성 검사, 재고 부족, 주문 원자성',async t=>{
  const f=await fixture();t.after(()=>f.close());
  assert.equal((await f.order(0)).status,400);
  assert.equal((await f.order(1,99)).status,404);
  const res=await f.request('/api/orders',{customer_id:'guest',items:[{product_id:1,quantity:1},{product_id:99,quantity:1}]});
  assert.equal(res.status,404);
  assert.equal((await f.request('/api/products/1')).data.stock,20);
  assert.equal((await f.request('/api/admin/orders')).data.orders.length,0);
  await f.order(20);assert.equal((await f.order(1)).status,409);
});
test('ArUco 불일치 오류 바구니 분류, 대기열 정지, 재처리',async t=>{
  const f=await fixture();t.after(()=>f.close());
  await f.request('/api/dev/mock/fault',{command:'inspect',type:'MISMATCH'});
  const a=(await f.order()).data.order_id;
  const b=(await f.order(1,2)).data.order_id;
  const failed=await f.waitFor(a,'ERROR');
  const sort=failed.tasks.find(x=>x.command==='sort');
  assert.equal(sort.result.destination,'right_error');assert.equal(sort.result.matched,false);
  assert.equal((await f.request('/api/orders/'+b)).data.status,'PENDING');
  assert.equal((await f.request('/api/admin/orders/'+a+'/retry',{})).status,200);
  const done=await f.waitFor(a,'COMPLETED');
  assert.equal(done.progress.completed_units,1);
  await f.waitFor(b,'COMPLETED');
});
test('작업 중 정지 후 재처리',async t=>{
  const f=await fixture({mockDelay:35});t.after(()=>f.close());
  const id=(await f.order()).data.order_id;
  await f.waitFor(id,'PROCESSING');
  assert.equal((await f.request('/api/admin/orders/'+id+'/stop',{})).data.status,'STOPPED');
  assert.equal((await f.request('/api/admin/orders/'+id+'/retry',{})).status,200);
  await f.waitFor(id,'COMPLETED');
  assert.equal((await f.request('/api/admin/orders/'+id+'/stop',{})).status,409);
});
test('WebSocket 관리자 주문 상태 및 고객 주문별 이벤트',async t=>{
  const f=await fixture({mockDelay:25});t.after(()=>f.close());
  const ws=new WebSocket(f.base.replace('http:','ws:')+'/ws/admin');
  t.after(()=>ws.terminate());
  const messages=[];ws.on('message',m=>messages.push(JSON.parse(m)));
  await new Promise((resolve,reject)=>{ws.on('open',resolve);ws.on('error',reject);});
  const id=(await f.order()).data.order_id;
  const client=new WebSocket(f.base.replace('http:','ws:')+'/ws?order_id='+id);
  t.after(()=>client.terminate());
  const customer=[];client.on('message',m=>customer.push(JSON.parse(m)));
  await new Promise((resolve,reject)=>{client.on('open',resolve);client.on('error',reject);});
  await f.waitFor(id,'COMPLETED');
  await delay(30);
  assert.ok(messages.some(m=>m.type==='ORDER_UPDATED'&&m.data.id===id&&m.data.status==='COMPLETED'&&m.data.tasks));
  assert.ok(customer.some(m=>m.type==='ORDER_UPDATED'&&m.data.id===id&&m.data.status==='COMPLETED'&&!m.data.tasks));
});
test('장비 결과 API는 MOCK에서 차단',async t=>{
  const f=await fixture();t.after(()=>f.close());
  assert.equal((await f.request('/api/internal/robot-events',{})).status,404);
});

test('REAL Gateway 계약: HTTP 명령, 인증된 비동기 결과, 중복 처리',async t=>{
  const {createServer}=await import('node:http');
  const token='test-token';
  const commands=[];
  let backend;
  let callbackFailure;
  const gateway=createServer(async(req,res)=>{
    let raw='';
    for await (const part of req)raw+=part;
    const command=JSON.parse(raw);
    if(req.headers.authorization!=='Bearer '+token){
      res.writeHead(401);res.end();return;
    }
    commands.push(command);
    res.writeHead(202,{'Content-Type':'application/json'});res.end(JSON.stringify({accepted:true}));
    const body={task_id:command.task_id,command_id:command.command_id,order_id:command.order_id,robot:command.robot,status:'COMPLETED',result:command.command==='inspect'?{detected_marker_id:command.params.expected_marker_id}:{}};
    try {
      const send=()=>fetch(backend+'/api/internal/robot-events',{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+token},body:JSON.stringify(body)});
      const result=await send();
      assert.equal(result.status,200);await result.json();
      // 마지막 명령만 중복 보고하여 멱등 확인
      if(command.command==='navigate_standby'){
        const duplicate=await send();assert.equal(duplicate.status,200);assert.equal((await duplicate.json()).duplicate,true);
      }
    } catch(e){callbackFailure=e;}
  });
  await new Promise(resolve=>gateway.listen(0,'127.0.0.1',resolve));
  t.after(()=>new Promise(resolve=>gateway.close(resolve)));
  const config=getConfig({ROBOT_MODE:'REAL',GATEWAY_TOKEN:token,GATEWAY_URL:'http://127.0.0.1:'+gateway.address().port,DB_PATH:':memory:'});
  const f=createApp(config);
  await new Promise(resolve=>f.server.listen(0,'127.0.0.1',resolve));t.after(()=>f.close());
  backend='http://127.0.0.1:'+f.server.address().port;
  const unauth=await fetch(backend+'/api/internal/robot-events',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  assert.equal(unauth.status,401);
  const response=await fetch(backend+'/api/orders',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({customer_id:'guest',items:[{product_id:1,quantity:1}]})});
  assert.equal(response.status,201);
  const id=(await response.json()).order_id;
  let completed=false;
  for(let i=0;i<100;i++){
    const order=await (await fetch(backend+'/api/admin/orders/'+id)).json();
    if(order.status==='COMPLETED'){completed=true;break;}
    await delay(20);
  }
  await delay(50);
  assert.equal(completed,true);
  assert.equal(commands.length,7);
  assert.equal(commands.find(x=>x.command==='sort').params.destination,'left_output');
  assert.ifError(callbackFailure);
});
