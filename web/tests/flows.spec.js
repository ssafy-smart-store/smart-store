import {test,expect} from '@playwright/test';

test('customer cart persists, place order, live tracking and admin inspection',async({page,context})=>{
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'상품 A',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'상품 A 담기',exact:true}).click();
  await page.getByRole('button',{name:'상품 A 수량 증가',exact:true}).click();
  await expect(page.locator('.total-row strong')).toHaveText('6,000원');
  await page.reload();
  await expect(page.locator('.total-row strong')).toHaveText('6,000원');
  await page.getByRole('button',{name:'상품 A 수량 감소',exact:true}).click();
  await page.getByRole('button',{name:'상품 B 담기',exact:true}).click();
  await expect(page.locator('.total-row strong')).toHaveText('7,500원');
  await page.screenshot({path:'test-results/customer-desktop.png',fullPage:true});
  const admin=await context.newPage();
  await admin.goto('/admin');
  await expect(admin.locator('.admin-header .live-indicator')).toHaveText('실시간 연결');
  await page.getByRole('button',{name:'주문하기',exact:true}).click();
  await expect(page.locator('.success-banner')).toHaveText('주문이 접수되었습니다.');
  await expect(page.locator('.tracking-header h2')).toHaveText('ORD-0001');
  await expect(admin.getByRole('button',{name:'ORD-0001',exact:true})).toBeVisible();
  await admin.getByRole('button',{name:'ORD-0001',exact:true}).click();
  await expect(admin.locator('.order-detail-head .status')).toHaveText('완료');
  await expect(page.locator('.tracking-header .status')).toHaveText('완료');
  await expect(page.locator('.progress-label>strong')).toHaveText('100%');
  await expect(admin.locator('.inspection-row.match')).toHaveCount(2);
  await admin.evaluate(()=>window.scrollTo(0,0));
  await admin.screenshot({path:'test-results/admin-desktop.png',fullPage:true});
  await page.getByRole('button',{name:'상품 더 보기'}).click();
  await expect(page.locator('.cart-empty')).toBeVisible();
});

test('ArUco mismatch arrives in admin then retry completes',async({page,request})=>{
  const fault=await request.post('/api/dev/mock/fault',{data:{command:'inspect',type:'MISMATCH'}});
  expect(fault.ok()).toBeTruthy();
  const order=await request.post('/api/orders',{data:{customer_id:'guest-mismatch',items:[{product_id:3,quantity:1}]}});
  expect(order.status()).toBe(201);
  const {order_id:id}=await order.json();
  await page.goto('/admin');
  await page.getByRole('button',{name:'ORD-'+String(id).padStart(4,'0'),exact:true}).click();
  await expect(page.locator('.order-detail-head .status')).toHaveText('오류');
  await expect(page.locator('.inspection-row.mismatch')).toContainText('상품 불일치');
  await expect(page.locator('.queue-warning')).toBeVisible();
  await page.getByRole('button',{name:'재처리',exact:true}).click();
  await page.getByRole('button',{name:'재처리 확인',exact:true}).click();
  await expect(page.locator('.order-detail-head .status')).toHaveText('완료');
  await expect(page.locator('.inspection-row.match')).toHaveCount(1);
});

test('admin stop and retry, mobile customer layout',async({page,request})=>{
  const order=await request.post('/api/orders',{data:{customer_id:'guest-stop',items:[{product_id:1,quantity:2}]}});
  const {order_id:id}=await order.json();
  await page.goto('/admin');
  await page.getByRole('button',{name:'ORD-'+String(id).padStart(4,'0'),exact:true}).click();
  await page.getByRole('button',{name:'정지 요청',exact:true}).click();
  await page.getByRole('button',{name:'정지 확인',exact:true}).click();
  await expect(page.locator('.order-detail-head .status')).toHaveText('정지');
  await page.getByRole('button',{name:'재처리',exact:true}).click();
  await page.getByRole('button',{name:'재처리 확인',exact:true}).click();
  await expect(page.locator('.order-detail-head .status')).toHaveText('완료');
  await page.setViewportSize({width:390,height:844});
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'상품 A',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'상품 A 담기',exact:true}).click();
  await expect(page.getByRole('button',{name:'주문하기',exact:true})).toBeEnabled();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/customer-mobile.png',fullPage:true});
  await page.goto('/admin');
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
  await expect(page.locator('.tracking-header .status')).toHaveText('완료');
  await expect(page.locator('.progress-label>strong')).toHaveText('100%');
});
