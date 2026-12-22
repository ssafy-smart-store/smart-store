import {test} from 'node:test';
import assert from 'node:assert/strict';
import {setTimeout as delay} from 'node:timers/promises';
import WebSocket from 'ws';
import {createApp} from '../src/app.js';
import {getConfig} from '../src/config.js';

async function fixture({mockDelay=8,mockRecoveryDelay=150,...override}={}) {
  const ctx=createApp({...getConfig({}),dbPath:':memory:',port:0,mockDelay,mockRecoveryDelay,devFaults:true,...override});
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

async function waitRobot(f,robot,status){
  for(let i=0;i<200;i++){
    const state=(await f.request('/api/admin/robots')).data.robots.find(r=>r.robot===robot);
    if(state.status===status)return state;
    await delay(10);
  }
  throw Error('robot state timeout: '+robot+' '+status);
}
test('로봇별 독립 MOCK 오류, 대기열 정지, Home 복귀 후 재시작 및 대기 복구',async t=>{
  const f=await fixture();t.after(()=>f.close());
  for(const robot of ['turtlebot3','so101','dobot','conveyor']){
    const fault=await f.request('/api/admin/robots/'+robot+'/mock-fault',{});
    assert.equal(fault.status,200);assert.equal(fault.data.robot.status,'ERROR');assert.ok(fault.data.robot.fault_code);assert.ok(fault.data.robot.error);
  }
  const id=(await f.order()).data.order_id;
  await delay(40);
  assert.equal((await f.request('/api/orders/'+id)).data.status,'PENDING');
  for(const robot of ['turtlebot3','so101','dobot','conveyor']){
    const path='/api/admin/robots/'+robot+'/recover';
    const recover=await f.request(path,{});
    assert.equal(recover.status,202);assert.equal(recover.data.robot.status,'HOMING');
    assert.equal((await f.request(path,{})).status,409);
    await waitRobot(f,robot,'RESTARTING');
    const restored=await waitRobot(f,robot,'IDLE').catch(async(e)=>{
      // 마지막 장비의 경우 대기열 재개로 즉시 작업 중일 수 있음.
      const state=(await f.request('/api/admin/robots')).data.robots.find(r=>r.robot===robot);
      if(state.recovered_at)return state;throw e;
    });
    assert.ok(restored.recovered_at);
  }
  await f.waitFor(id,'COMPLETED');
});
for(const [robot,command] of [['turtlebot3','navigate_conveyor'],['so101','pick'],['dobot','unload'],['conveyor','sort']]){
  test(robot+' 작업 실패 → Home 복구 → 해당 공정부터 자동 재개 및 주문 완료',async t=>{
    const f=await fixture({mockDelay:85,mockRecoveryDelay:110});t.after(()=>f.close());
    const id=(await f.order(2)).data.order_id;
    // 두 번째 상품의 공정에서 오류를 주입해 정상 출고된 첫 상품 보존 여부도 확인한다.
    let active;
    for(let i=0;i<300;i++){
      const states=(await f.request('/api/admin/robots')).data.robots;
      const r=states.find(r=>r.robot===robot&&r.status==='RUNNING'&&r.command===command);
      if(r){
        const task=f.db.prepare('SELECT unit_index FROM robot_tasks WHERE id=?').get(r.task_id);
        if(task.unit_index===2){active=r;break;}
      }
      await delay(5);
    }
    assert.ok(active,'두 번째 상품 대상 공정 확인');
    const fault=await f.request('/api/admin/robots/'+robot+'/mock-fault',{});
    assert.equal(fault.status,200);assert.equal(fault.data.robot.task_id,active.task_id);
    const failed=await f.waitFor(id,'ERROR');
    assert.equal(failed.progress.completed_units,1);
    const task=failed.tasks.find(t=>t.id===active.task_id);
    assert.equal(task.status,'FAILED');assert.equal(task.attempt,1);
    assert.equal((await f.request('/api/admin/orders/'+id+'/retry',{})).status,409);
    assert.equal((await f.request('/api/admin/robots/'+robot+'/recover',{})).status,202);
    const done=await f.waitFor(id,'COMPLETED');
    assert.equal(done.progress.completed_units,2);
    assert.equal(done.tasks.find(t=>t.id===active.task_id).attempt,2);
    for(const t of done.tasks.filter(t=>t.id!==active.task_id))assert.equal(t.attempt,1);
    for(const t of failed.tasks.filter(t=>t.status==='COMPLETED')){
      const preserved=done.tasks.find(x=>x.id===t.id);
      assert.equal(preserved.command_id,t.command_id);
      assert.deepEqual(preserved.result,t.result);
    }
  });
}
test('다른 로봇 오류가 남으면 자동 재등록 작업이 대기하고 최종 복구 후 재개',async t=>{
  const f=await fixture({mockDelay:100,mockRecoveryDelay:110});t.after(()=>f.close());
  const id=(await f.order()).data.order_id;
  await waitRobot(f,'turtlebot3','RUNNING');
  assert.equal((await f.request('/api/admin/robots/so101/mock-fault',{})).status,200);
  await f.request('/api/admin/robots/turtlebot3/mock-fault',{});
  await f.request('/api/admin/robots/dobot/mock-fault',{});
  await f.request('/api/admin/robots/turtlebot3/recover',{});
  await waitRobot(f,'turtlebot3','IDLE');
  const waiting=(await f.request('/api/admin/orders/'+id)).data;
  assert.equal(waiting.status,'PENDING');assert.equal(waiting.tasks[0].attempt,1);
  await delay(150);
  assert.equal((await f.request('/api/admin/orders/'+id)).data.tasks[0].attempt,1);
  await f.request('/api/admin/robots/dobot/recover',{});
  await waitRobot(f,'dobot','IDLE');
  await f.request('/api/admin/robots/so101/recover',{});
  await f.waitFor(id,'COMPLETED');
});
test('기존 MOCK 작업 실패 주입도 로봇 오류 카드에 반영',async t=>{
  const f=await fixture();t.after(()=>f.close());
  await f.request('/api/dev/mock/fault',{command:'pick',type:'FAIL'});
  const id=(await f.order()).data.order_id;
  await f.waitFor(id,'ERROR');
  const fault=await waitRobot(f,'so101','ERROR');
  assert.equal(fault.fault_code,'TASK_FAILED');assert.equal(fault.order_id,id);
});
test('REAL 모드에서는 가상 오류와 자동 Home/재시작 전송 금지',async t=>{
  const f=await fixture({mode:'REAL',gatewayToken:'test-only'});t.after(()=>f.close());
  assert.equal((await f.request('/api/admin/robots/turtlebot3/mock-fault',{})).status,403);
  assert.equal((await f.request('/api/admin/robots/turtlebot3/recover',{})).status,403);
  assert.equal((await f.request('/api/admin/robots')).data.robots[0].can_recover,false);
});
test('복구 중 서버 재시작 후 실패 상태 유지 및 수동 재복구',async t=>{
  const {mkdtempSync,rmSync}=await import('node:fs');
  const {tmpdir}=await import('node:os');
  const {join}=await import('node:path');
  const dir=mkdtempSync(join(tmpdir(),'smart-store-recovery-')),dbPath=join(dir,'test.sqlite');
  let activeFixture;
  t.after(async()=>{
    await activeFixture?.close();
    rmSync(dir,{recursive:true,force:true});
  });
  const f=await fixture({dbPath,mockRecoveryDelay:1500});
  activeFixture=f;
  await f.request('/api/admin/robots/dobot/mock-fault',{});
  await f.request('/api/admin/robots/dobot/recover',{});
  await f.close();
  activeFixture=undefined;
  const next=await fixture({dbPath,mockRecoveryDelay:120});
  activeFixture=next;
  const state=await waitRobot(next,'dobot','ERROR');
  assert.match(state.error,/복구 결과 미확인/);
  await next.request('/api/admin/robots/dobot/recover',{});
  await waitRobot(next,'dobot','IDLE');
});

const robotTaskPayload=r=>({order_id:r.order_id,task_id:r.task_id,command_id:r.command_id});
test('로봇 범위 정지/재처리: 다른 로봇과 이전 명령 거부, 해당 작업만 재실행',async t=>{
  const f=await fixture({mockDelay:160});t.after(()=>f.close());
  const id=(await f.order()).data.order_id;
  const active=await waitRobot(f,'so101','RUNNING');
  const body=robotTaskPayload(active);
  assert.equal(active.can_stop,true);
  assert.equal((await f.request('/api/admin/robots/dobot/stop',body)).status,409);
  assert.equal((await f.request('/api/admin/robots/so101/stop',{...body,command_id:'wrong'})).status,409);
  assert.equal((await f.request('/api/admin/robots/so101/stop',body)).status,200);
  const stopped=await waitRobot(f,'so101','STOPPED');
  assert.equal(stopped.can_retry,true);
  assert.equal(stopped.has_device_fault,false);
  assert.equal(stopped.retry_scope,'TASK');
  const states=(await f.request('/api/admin/robots')).data.robots;
  assert.ok(states.filter(r=>r.robot!=='so101').every(r=>r.status==='IDLE'&&r.can_stop&&!r.can_retry));
  assert.equal((await f.request('/api/admin/robots/dobot/retry',body)).status,409);
  assert.equal((await f.request('/api/admin/robots/so101/retry',body)).status,200);
  const again=await waitRobot(f,'so101','RUNNING');
  assert.notEqual(again.command_id,body.command_id);
  assert.equal((await f.request('/api/admin/robots/so101/stop',body)).status,409);
  const done=await f.waitFor(id,'COMPLETED');
  for(const task of done.tasks)assert.equal(task.attempt,task.id===active.task_id?2:1);
});
test('컨베이어 검수 불일치: 장비 고장 아님, 대상 상품만 재처리',async t=>{
  const f=await fixture({mockDelay:40});t.after(()=>f.close());
  await f.request('/api/dev/mock/fault',{command:'inspect',type:'MISMATCH'});
  const id=(await f.order(2)).data.order_id;
  await f.waitFor(id,'ERROR');
  const r=await waitRobot(f,'conveyor','ERROR');
  assert.equal(r.has_device_fault,false);
  assert.equal(r.can_recover,false);
  assert.equal(r.can_retry,false);
  assert.equal(r.retry_scope,'PRODUCT_UNIT');
  assert.equal((await f.request('/api/admin/robots/conveyor/retry',robotTaskPayload(r))).status,409);
  assert.equal((await f.request('/api/admin/robots/conveyor/stop',robotTaskPayload(r))).status,200);
  const stopped=await waitRobot(f,'conveyor','STOPPED');
  assert.equal(stopped.can_retry,true);
  assert.equal((await f.request('/api/admin/robots/dobot/retry',robotTaskPayload(r))).status,409);
  assert.equal((await f.request('/api/admin/robots/conveyor/retry',robotTaskPayload(r))).status,200);
  const done=await f.waitFor(id,'COMPLETED');
  assert.equal(done.progress.completed_units,2);
  assert.ok(done.tasks.filter(t=>t.unit_index===2).every(t=>t.attempt===1));
});

test('대기 장비 정지: 다른 장비는 작업 완료, 대상 장비 할당 차단 및 재개',async t=>{
  const f=await fixture({mockDelay:110});t.after(()=>f.close());
  const noTask={order_id:null,task_id:null,command_id:null};
  const id=(await f.order()).data.order_id;
  const active=await waitRobot(f,'turtlebot3','RUNNING');
  assert.equal((await f.request('/api/admin/robots/so101/stop',noTask)).status,200);
  const held=await waitRobot(f,'so101','STOPPED');
  assert.equal(held.held,true);
  assert.equal(held.can_retry,true);
  assert.equal((await f.request('/api/admin/robots/turtlebot3/retry',robotTaskPayload(active))).status,409);
  await delay(260);
  const order=(await f.request('/api/admin/orders/'+id)).data;
  assert.equal(order.tasks[0].status,'COMPLETED');
  assert.equal(order.tasks[1].status,'PENDING');
  assert.equal(order.tasks[1].attempt,0);
  await f.request('/api/admin/robots/so101/retry',noTask);
  const done=await f.waitFor(id,'COMPLETED');
  assert.ok(done.tasks.every(t=>t.attempt===1));
});
test('다른 로봇 작업 중 독립 오류 발생: 오류 장비만 표시, 정상 작업은 취소하지 않음',async t=>{
  const f=await fixture({mockDelay:150});t.after(()=>f.close());
  const id=(await f.order()).data.order_id;
  await waitRobot(f,'turtlebot3','RUNNING');
  await f.request('/api/admin/robots/dobot/mock-fault',{});
  const states=(await f.request('/api/admin/robots')).data.robots;
  assert.deepEqual(states.filter(r=>r.status==='ERROR').map(r=>r.robot),['dobot']);
  assert.equal(states.find(r=>r.robot==='turtlebot3').status,'RUNNING');
  assert.ok(states.every(r=>!r.can_retry));
  await delay(250);
  assert.equal((await f.request('/api/admin/orders/'+id)).data.tasks[0].status,'COMPLETED');
  assert.equal((await waitRobot(f,'dobot','ERROR')).has_device_fault,true);
  await f.request('/api/admin/robots/dobot/recover',{});
  await f.waitFor(id,'COMPLETED');
});


test('기본 실행에서는 개발용 가상 장애 주입을 차단하고 주문은 정상 진행',async t=>{
  assert.equal(getConfig({}).devFaults,false);
  assert.equal(getConfig({ROBOT_MODE:'REAL',GATEWAY_TOKEN:'test',ENABLE_MOCK_FAULTS:'true'}).devFaults,false);
  const f=await fixture({devFaults:false});t.after(()=>f.close());
  assert.equal((await f.request('/api/admin/robots/turtlebot3/mock-fault',{})).status,404);
  assert.equal((await f.request('/api/dev/mock/fault',{command:'pick',type:'FAIL'})).status,404);
  assert.ok((await f.request('/api/admin/robots')).data.robots.every(r=>!r.can_inject_fault));
  const id=(await f.order()).data.order_id;await f.waitFor(id,'COMPLETED');
});
