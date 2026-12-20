import {test,expect} from '@playwright/test';
const ADMIN='http://127.0.0.1:5173/admin';
const ORDERS=ADMIN+'#orders',ROBOTS=ADMIN+'#robots',INVENTORY=ADMIN+'#inventory';

test('customer cart persists, place order, live tracking and admin inspection',async({page,context,request})=>{
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'상품 A',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'상품 A 담기',exact:true}).click();
  await page.getByRole('button',{name:'상품 A 수량 증가',exact:true}).click();
  await expect(page.locator('.total-row strong')).toHaveText('6,000원');
  await page.reload();
  await expect(page.locator('.total-row strong')).toHaveText('6,000원');
  await page.getByRole('button',{name:'상품 A 수량 감소',exact:true}).click();
  await page.getByRole('button',{name:'상품 B 담기',exact:true}).click();
  await page.getByRole('button',{name:'상품 C 담기',exact:true}).click();
  await expect(page.locator('.total-row strong')).toHaveText('13,500원');
  await page.screenshot({path:'test-results/customer-desktop.png',fullPage:true});
  const admin=await context.newPage();
  await admin.goto(ORDERS);
  await expect(admin.locator('.admin-header .live-indicator')).toHaveText('실시간 연결');
  await page.getByRole('button',{name:'주문하기',exact:true}).click();
  await expect(page.locator('.success-banner')).toHaveText('주문이 접수되었습니다.');
  await expect(page.locator('.tracking-header h2')).toHaveText('ORD-0001');
  await expect(admin.getByRole('button',{name:'ORD-0001',exact:true})).toBeVisible();
  await admin.getByRole('button',{name:'ORD-0001',exact:true}).click();
  await expect(page.locator('.arrival-card h3')).toHaveText('상품 이송 중');
  await expect(page.locator('.order-arrival-steps .process-step')).toHaveCount(3);
  await expect(page.locator('.tracking-main')).not.toContainText('전체 공정');
  await expect(page.locator('.tracking-main')).not.toContainText('진열대 이동');
  await expect.poll(async()=>{
    const data=await (await request.get('/api/orders/1')).json();
    return data.progress.completed_units;
  },{intervals:[100,200,300,500]}).toBe(1);
  await expect(page.locator('.arrival-card h3')).toHaveText('상품 이송 중');
  await page.screenshot({path:'test-results/customer-in-transit.png',fullPage:true});
  await expect(page.locator('.arrival-card h3')).toHaveText('상품 도착');
  await expect(page.locator('.arrival-card p')).toHaveText('주문하신 3개 상품이 모두 도착했습니다.');
  await page.screenshot({path:'test-results/customer-arrived.png',fullPage:true});
  await expect(admin.locator('.order-detail-head .status')).toHaveText('완료');
  await expect(admin.locator('.inspection-row')).toHaveCount(0);
  await expect(admin.getByRole('button',{name:'정지 요청',exact:true})).toHaveCount(0);
  const completed=(await (await request.get('/api/admin/orders/1')).json());
  expect(completed.tasks.filter(t=>t.command==='inspect'&&t.result?.matched)).toHaveLength(3);
  await admin.evaluate(()=>window.scrollTo(0,0));
  await admin.screenshot({path:'test-results/admin-desktop.png',fullPage:true});
  await page.getByRole('button',{name:'상품 더 보기'}).click();
  await expect(page.locator('.cart-empty')).toBeVisible();
});

test('ArUco mismatch arrives in admin then retry completes',async({page,request,context})=>{
  const fault=await request.post('/api/dev/mock/fault',{data:{command:'inspect',type:'MISMATCH'}});
  expect(fault.ok()).toBeTruthy();
  const order=await request.post('/api/orders',{data:{customer_id:'guest-mismatch',items:[{product_id:3,quantity:1}]}});
  expect(order.status()).toBe(201);
  const {order_id:id}=await order.json();
  await page.goto(ORDERS);
  await page.getByRole('button',{name:'ORD-'+String(id).padStart(4,'0'),exact:true}).click();
  await expect(page.locator('.order-detail-head .status')).toHaveText('오류');
  await expect(page.locator('.inspection-row')).toHaveCount(0);
  await page.getByRole('button',{name:'로봇 작업 상태',exact:true}).click();
  await expect(page.locator('.operation-current .status')).toHaveText('오류');
  await expect(page.locator('.inspection-row.mismatch')).toContainText('상품 불일치');
  const customer=await context.newPage();
  await customer.goto('/#orders');
  await customer.getByRole('textbox',{name:'주문 번호'}).fill(String(id));
  await customer.getByRole('button',{name:'조회',exact:true}).click();
  await expect(customer.locator('.arrival-card h3')).toHaveText('준비 지연');
  await expect(customer.locator('.arrival-card')).not.toContainText('상품 분류');
  await expect(page.getByRole('button',{name:'컨베이어 재처리',exact:true})).toBeDisabled();
  await page.getByRole('button',{name:'컨베이어 정지 요청',exact:true}).click();
  await page.getByRole('button',{name:'정지 확인',exact:true}).click();
  await expect(page.getByRole('button',{name:'컨베이어 재처리',exact:true})).toBeEnabled();
  await page.getByRole('button',{name:'컨베이어 재처리',exact:true}).click();
  await page.getByRole('button',{name:'재처리 확인',exact:true}).click();
  await page.getByRole('button',{name:'주문 관리',exact:true}).click();
  await expect(page.locator('.order-detail-head .status')).toHaveText('완료');
  const done=(await (await request.get('/api/admin/orders/'+id)).json());
  expect(done.tasks.filter(t=>t.command==='inspect'&&t.result?.matched)).toHaveLength(1);
  await expect(customer.locator('.arrival-card h3')).toHaveText('상품 도착');
});

test('admin stop and retry, mobile customer layout',async({page,request})=>{
  await page.goto(ROBOTS);
  await expect(page.locator('.admin-header .live-indicator')).toHaveText('실시간 연결');
  const order=await request.post('/api/orders',{data:{customer_id:'guest-stop',items:[{product_id:1,quantity:2}]}});
  const {order_id:id}=await order.json();
  const card=page.locator('[data-robot="turtlebot3"]');
  await card.getByRole('button',{name:'TurtleBot3 정지 요청',exact:true}).click();
  await page.getByRole('button',{name:'정지 확인',exact:true}).click();
  await expect(card.locator('.robot-top .status')).toHaveText('정지');
  await page.screenshot({path:'test-results/robot-manual-stop.png',fullPage:true});
  await card.getByRole('button',{name:'TurtleBot3 재처리',exact:true}).click();
  await page.getByRole('button',{name:'재처리 확인',exact:true}).click();
  await page.getByRole('button',{name:'주문 관리',exact:true}).click();
  await page.getByRole('button',{name:'ORD-'+String(id).padStart(4,'0'),exact:true}).click();
  await expect(page.locator('.order-detail-head .status')).toHaveText('완료');
  await page.setViewportSize({width:390,height:844});
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'상품 A',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'상품 A 담기',exact:true}).click();
  await expect(page.getByRole('button',{name:'주문하기',exact:true})).toBeEnabled();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/customer-mobile.png',fullPage:true});
  await page.goto(ORDERS);
  await expect(page.locator('.order-table tbody tr').first()).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/admin-mobile.png',fullPage:true});
});

test('customer falls back to REST when WebSocket is unavailable',async({page})=>{
  await page.addInitScript(()=>{window.WebSocket=class {constructor(){throw new Error('test socket unavailable');}};});
  await page.goto('/');
  await page.getByRole('button',{name:'상품 C 담기',exact:true}).click();
  await page.getByRole('button',{name:'주문하기',exact:true}).click();
  await expect(page.locator('.tracking-header .live-indicator')).toHaveText('주기적 조회');
  await expect(page.locator('.arrival-card h3')).toHaveText('상품 도착');
});

test('admin robot error cards and simulated Home/restart',async({page,request})=>{
  await page.goto(ROBOTS);
  await expect(page.locator('.admin-header .live-indicator')).toHaveText('실시간 연결');
  await expect(page.locator('.robot-camera')).toHaveCount(4);
  await expect(page.locator('.camera-offline')).toHaveText(['미연결','미연결','미연결','미연결']);
  const idle=page.locator('[data-robot="dobot"]');
  await expect(idle.getByRole('button',{name:'Dobot 재처리',exact:true})).toBeDisabled();
  await idle.getByRole('button',{name:'Dobot 정지 요청',exact:true}).click();
  await page.getByRole('button',{name:'정지 확인',exact:true}).click();
  await expect(idle.locator('.robot-top .status')).toHaveText('정지');
  await expect(idle.getByRole('button',{name:'Dobot 재처리',exact:true})).toBeEnabled();
  await expect(page.getByRole('button',{name:'SO-101 재처리',exact:true})).toBeDisabled();
  await idle.getByRole('button',{name:'Dobot 재처리',exact:true}).click();
  await page.getByRole('button',{name:'재처리 확인',exact:true}).click();
  await expect(idle.locator('.robot-top .status')).toHaveText('대기');
  await expect(idle.getByRole('button',{name:'Dobot 재처리',exact:true})).toBeDisabled();
  const devices=[['turtlebot3','TurtleBot3'],['so101','SO-101'],['dobot','Dobot'],['conveyor','컨베이어']];
  for(const [id,name] of devices){
    const card=page.locator('[data-robot="'+id+'"]');
    await expect(card.getByRole('button',{name:name+' Home 복귀 후 재시작',exact:true})).toHaveCount(0);
    await expect(card.getByRole('button',{name:name+' 정지 요청',exact:true})).toBeEnabled();
    await expect(card.getByRole('button',{name:name+' 오류 재현',exact:true})).toHaveCount(0);
    expect((await request.post('/api/admin/robots/'+id+'/mock-fault',{data:{}})).status()).toBe(200);
    await expect(card.locator('.robot-top .status')).toHaveText('오류');
    await expect(card.locator('.robot-error-detail')).toBeVisible();
    await expect(card.getByRole('button',{name:name+' 오류 재현',exact:true})).toHaveCount(0);
    await expect(card.getByRole('button',{name:name+' Home 복귀 후 재시작',exact:true})).toBeEnabled();
  }
  await page.locator('.robot-grid').screenshot({path:'test-results/robot-errors.png'});
  for(const [id,name] of devices){
    const card=page.locator('[data-robot="'+id+'"]');
    await card.getByRole('button',{name:name+' Home 복귀 후 재시작',exact:true}).click();
    await expect(card.locator('.robot-top .status')).toHaveText('Home 복귀 중');
    if(id==='turtlebot3')await page.locator('.robot-grid').screenshot({path:'test-results/robot-recovering.png'});
    await expect(card.locator('.robot-top .status')).toHaveText('재시작 중');
    await expect(card.locator('.robot-top .status')).toHaveText('대기');
    await expect(card.getByRole('button',{name:name+' Home 복귀 후 재시작',exact:true})).toHaveCount(0);
    await expect(card.locator('.robot-recovered-detail')).toHaveText('가상 복구 완료 · 대기');
  }
  await page.locator('.robot-grid').screenshot({path:'test-results/robot-recovered.png'});
  const states=(await (await request.get('/api/admin/robots')).json()).robots;
  expect(states.every(r=>r.status==='IDLE'&&!!r.recovered_at)).toBe(true);
});

test('Home recovery automatically resumes failed unload and completes order without retry button',async({page,request,context})=>{
  await request.post('/api/dev/mock/fault',{data:{command:'unload',type:'FAIL'}});
  const {order_id:id}=await (await request.post('/api/orders',{data:{customer_id:'guest-auto-recovery',items:[{product_id:1,quantity:1}]}})).json();
  await page.goto(ORDERS);
  await page.getByRole('button',{name:'ORD-'+String(id).padStart(4,'0'),exact:true}).click();
  await expect(page.locator('.order-detail-head .status')).toHaveText('오류');
  await expect(page.getByRole('button',{name:'재처리',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'로봇 작업 상태',exact:true}).click();
  await expect(page.getByRole('button',{name:'Dobot 재처리',exact:true})).toBeDisabled();
  const card=page.locator('[data-robot="dobot"]');
  await expect(card.locator('.robot-top .status')).toHaveText('오류');
  const before=await (await request.get('/api/admin/orders/'+id)).json();
  expect(before.tasks.filter(t=>t.status==='COMPLETED').map(t=>t.command)).toEqual(['navigate_shelf','pick','navigate_conveyor']);
  const customer=await context.newPage();
  await customer.goto('/#orders');
  await customer.getByRole('textbox',{name:'주문 번호'}).fill(String(id));
  await customer.getByRole('button',{name:'조회',exact:true}).click();
  await expect(customer.locator('.arrival-card h3')).toHaveText('준비 지연');
  await card.getByRole('button',{name:'Dobot Home 복귀 후 재시작',exact:true}).click();
  await expect(card.locator('.robot-top .status')).toHaveText('Home 복귀 중');
  await expect(card.locator('.robot-recovery-detail')).toContainText('복구 후 실패한 공정 자동 재개');
  await page.locator('.robot-grid').screenshot({path:'test-results/auto-resume-recovering.png'});
  await page.getByRole('button',{name:'주문 관리',exact:true}).click();
  await expect(page.locator('.order-detail-head .status')).toHaveText('완료');
  await expect(customer.locator('.arrival-card h3')).toHaveText('상품 도착');
  const after=await (await request.get('/api/admin/orders/'+id)).json();
  for(const t of after.tasks)expect(t.attempt).toBe(t.command==='unload'?2:1);
  for(const t of before.tasks.filter(t=>t.status==='COMPLETED'))expect(after.tasks.find(x=>x.id===t.id).command_id).toBe(t.command_id);
  await page.locator('.order-detail-panel').screenshot({path:'test-results/auto-resume-completed.png'});
});

test('four separate pages, order-only summaries, live inventory, camera controls and navigation',async({page,request})=>{
  await page.goto(ADMIN);
  await expect(page).toHaveURL(ADMIN+'#overview');
  await expect(page.locator('#page-overview')).toBeVisible();
  await expect(page.locator('.stat-grid')).toHaveCount(0);
  await expect(page.locator('.overview-stock')).toHaveCount(0);
  await expect(page.locator('.recent-order')).toHaveCount(0);
  await page.getByRole('button',{name:'재고 현황',exact:true}).click();
  await expect(page).toHaveURL(INVENTORY);
  await expect(page.locator('#page-inventory')).toBeVisible();
  const initial=(await (await request.get('/api/products')).json()).products.find(p=>p.id===2).stock;
  const stock=page.locator('[data-product="2"] .stock-quantity');
  await expect(stock).toHaveText(initial+'개');
  const {order_id:id}=await (await request.post('/api/orders',{data:{customer_id:'route-stock-test',items:[{product_id:2,quantity:1}]}})).json();
  await expect(stock).toHaveText((initial-1)+'개');
  await page.screenshot({path:'test-results/admin-inventory-page.png',fullPage:true});
  await page.getByRole('button',{name:'공정 현황',exact:true}).click();
  await expect(page.locator('.flow-stage.active')).toBeVisible();
  await page.screenshot({path:'test-results/admin-overview-active.png',fullPage:true});
  await page.getByRole('button',{name:'로봇 작업 상태',exact:true}).click();
  await expect(page).toHaveURL(ROBOTS);
  await expect(page.locator('.robot-camera')).toHaveCount(4);
  await expect(page.locator('.operation-panel')).toBeVisible();
  await expect(page.getByRole('button',{name:/정지 요청$/})).toHaveCount(4);
  await expect(page.getByRole('button',{name:/재처리$/})).toHaveCount(4);
  await expect(page.locator('#page-orders')).toHaveCount(0);
  await page.reload();
  await expect(page.locator('#page-robots')).toBeVisible();
  await page.screenshot({path:'test-results/admin-robots-page.png',fullPage:true});
  await page.getByRole('button',{name:'주문 관리',exact:true}).click();
  await expect(page).toHaveURL(ORDERS);
  await expect(page.locator('.stat-grid')).toBeVisible();
  expect(await page.evaluate(()=>document.querySelector('.orders-grid').getBoundingClientRect().top-document.querySelector('.stat-grid').getBoundingClientRect().bottom)).toBeGreaterThanOrEqual(20);
  await expect(page.locator('.operation-panel')).toHaveCount(0);
  await expect(page.locator('.robot-camera')).toHaveCount(0);
  const label='ORD-'+String(id).padStart(4,'0');
  await page.getByRole('button',{name:label,exact:true}).click();
  await expect(page.locator('.order-detail-head h2')).toHaveText(label);
  await expect(page.locator('.order-detail-head .status')).toHaveText('완료');
  await expect(page.locator('.order-detail-panel')).not.toContainText('ArUco 검수 결과');
  await expect(page.locator('.order-detail-panel')).not.toContainText('작업 순서');
  await expect(page.getByRole('button',{name:'정지 요청',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'재처리',exact:true})).toHaveCount(0);
  await page.screenshot({path:'test-results/admin-orders-page.png',fullPage:true});
  await page.goBack();await expect(page.locator('#page-robots')).toBeVisible();
  await page.goForward();await expect(page.locator('#page-orders')).toBeVisible();
  await page.setViewportSize({width:390,height:844});
  await page.getByRole('button',{name:'메뉴 열기'}).click();
  await page.getByRole('button',{name:'재고 현황',exact:true}).click();
  await expect(page.locator('#page-inventory')).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/admin-inventory-mobile.png',fullPage:true});
  const remaining=(await (await request.get('/api/products')).json()).products.find(p=>p.id===2).stock;
  if(remaining>5){
    await request.post('/api/orders',{data:{customer_id:'low-stock-test',items:[{product_id:2,quantity:remaining-5}]}});
    await expect(stock).toHaveText('5개');
    await expect(page.locator('[data-product="2"] .stock-badge')).toHaveText('부족');
  }
});


test('stale customer order is removed without opening WebSocket',async({page})=>{
  await page.addInitScript(()=>{
    localStorage.setItem('smart-store-recent-orders',JSON.stringify([{id:999999,status:'PENDING'}]));
    window.orderSocketAttempts=[];
    const Original=window.WebSocket;
    window.WebSocket=class extends Original{
      constructor(url,...args){if(String(url).includes('/ws?order_id='))window.orderSocketAttempts.push(String(url));super(url,...args);}
    };
  });
  await page.goto('/#orders');
  await expect(page.getByText('현재 서버에 해당 주문이 없습니다. 주문 번호를 확인해 주세요.')).toBeVisible();
  await expect(page.locator('.recent-order')).toHaveCount(0);
  expect(await page.evaluate(()=>window.orderSocketAttempts)).toEqual([]);
});
