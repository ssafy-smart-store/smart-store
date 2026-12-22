import { DatabaseSync } from 'node:sqlite';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';

export function openDb(path) {
  if (path !== ':memory:') mkdirSync(dirname(path), {recursive:true});
  const db = new DatabaseSync(path);
  db.exec(`
    PRAGMA foreign_keys = ON;
    PRAGMA journal_mode = WAL;
    PRAGMA synchronous = FULL;
    CREATE TABLE IF NOT EXISTS products (
      id INTEGER PRIMARY KEY,
      name TEXT NOT NULL,
      description TEXT NOT NULL,
      price INTEGER NOT NULL CHECK(price>=0),
      stock INTEGER NOT NULL CHECK(stock>=0),
      marker_id INTEGER NOT NULL UNIQUE,
      shelf_pose TEXT NOT NULL,
      pickup_position TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS orders (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      customer_id TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'PENDING',
      total_price INTEGER NOT NULL,
      current_step TEXT,
      wait_reason TEXT,
      error TEXT,
      created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
      updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    );
    CREATE TABLE IF NOT EXISTS order_items (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      order_id INTEGER NOT NULL REFERENCES orders(id),
      product_id INTEGER NOT NULL REFERENCES products(id),
      product_name TEXT NOT NULL,
      unit_price INTEGER NOT NULL,
      quantity INTEGER NOT NULL CHECK(quantity>0),
      marker_id INTEGER NOT NULL,
      shelf_pose TEXT NOT NULL,
      pickup_position TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS robot_tasks (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      order_id INTEGER NOT NULL REFERENCES orders(id),
      order_item_id INTEGER NOT NULL REFERENCES order_items(id),
      unit_index INTEGER NOT NULL,
      seq INTEGER NOT NULL,
      robot TEXT NOT NULL,
      command TEXT NOT NULL,
      params TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'PENDING',
      command_id TEXT UNIQUE,
      attempt INTEGER NOT NULL DEFAULT 0,
      result TEXT,
      error TEXT,
      updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
      UNIQUE(order_id, seq)
    );
    CREATE TABLE IF NOT EXISTS pose_reference (
      scope TEXT PRIMARY KEY, reading TEXT NOT NULL, saved_at INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS recovery_checks (
      id INTEGER PRIMARY KEY, command_id TEXT NOT NULL, incident TEXT NOT NULL,
      checked_at INTEGER NOT NULL, test TEXT NOT NULL, verdict TEXT NOT NULL,
      reference TEXT, measured TEXT
    );
    CREATE TABLE IF NOT EXISTS offers (
      key TEXT PRIMARY KEY,
      details TEXT NOT NULL,
      expires INTEGER NOT NULL,
      order_id INTEGER UNIQUE REFERENCES orders(id)
    );
    CREATE TABLE IF NOT EXISTS simulation_runs (
      command_id TEXT PRIMARY KEY,
      task_id INTEGER NOT NULL REFERENCES robot_tasks(id),
      request TEXT NOT NULL,
      motion_result TEXT,
      scene TEXT,
      finished_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS robot_faults (
      robot TEXT PRIMARY KEY,
      status TEXT NOT NULL,
      mode TEXT NOT NULL,
      code TEXT NOT NULL,
      error TEXT NOT NULL,
      order_id INTEGER REFERENCES orders(id),
      task_id INTEGER REFERENCES robot_tasks(id),
      command TEXT,
      updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
      recovered_at TEXT
    );
    CREATE TABLE IF NOT EXISTS robot_holds (robot TEXT PRIMARY KEY);
    CREATE INDEX IF NOT EXISTS tasks_order_seq ON robot_tasks(order_id,seq);
    CREATE INDEX IF NOT EXISTS orders_status ON orders(status,id);
  `);
  const seed = db.prepare('INSERT OR IGNORE INTO products VALUES (?,?,?,?,?,?,?,?)');
  const products = [
    [1,'티셔츠','의류 · 티셔츠',3000,6,10,{x:1.0,y:0.5,yaw:0},{slot:'A'}],
    [2,'후드티','의류 · 후드티',4500,6,11,{x:1.0,y:0.5,yaw:0},{slot:'B'}],
    [3,'청바지','의류 · 청바지',6000,6,12,{x:1.0,y:0.5,yaw:0},{slot:'C'}],
    [4,'니트','의류 · 니트',7500,6,13,{x:1.0,y:0.5,yaw:0},{slot:'D'}],
  ];
  // 좌표는 Mock용 예시이며 실제 Nav2 맵 좌표로 교체 필요.
  for (const [id,n,d,p,s,m,pose,pick] of products) seed.run(id,n,d,p,s,m,JSON.stringify(pose),JSON.stringify(pick));
  return db;
}
export function transaction(db, work) {
  db.exec('BEGIN IMMEDIATE');
  try { const value=work(); db.exec('COMMIT'); return value; }
  catch(e) { db.exec('ROLLBACK'); throw e; }
}
export function httpError(status, message) { return Object.assign(new Error(message),{status}); }
const publicProductColumns = 'id,name,description,price,stock';
export function listProducts(db) {return db.prepare('SELECT '+publicProductColumns+' FROM products ORDER BY id').all();}
export function productById(db,id) {
  const p=db.prepare('SELECT '+publicProductColumns+' FROM products WHERE id=?').get(id);
  if(!p) throw httpError(404,'상품을 찾을 수 없습니다.');
  return p;
}
export function getOrder(db, id, admin=false) {
  const o=db.prepare('SELECT * FROM orders WHERE id=?').get(id);
  if(!o) throw httpError(404,'주문을 찾을 수 없습니다.');
  const items=db.prepare(`SELECT id,product_id,product_name,unit_price,quantity,marker_id FROM order_items WHERE order_id=? ORDER BY id`).all(id);
  const tasks=db.prepare('SELECT * FROM robot_tasks WHERE order_id=? ORDER BY seq').all(id);
  let completed=0;
  // 정상 분류가 완료된 상품 수. 재시도된 작업은 다시 집계한다.
  for(const task of tasks) if(task.command==='sort' && task.status==='COMPLETED' && JSON.parse(task.result||'{}').matched===true) completed++;
  const details=admin&&db.prepare('SELECT details FROM offers WHERE order_id=?').get(id)?.details;
  const ondo=details?JSON.parse(details):null;
  if(ondo){delete ondo.owner;delete ondo.version;}
  return {...o,...(ondo?{ondo}:{}),items:items.map(({marker_id,...rest})=>admin?{...rest,marker_id}:rest),
    progress:{completed_units:completed,total_units:items.reduce((n,i)=>n+i.quantity,0),completed_tasks:tasks.filter(t=>t.status==='COMPLETED').length,total_tasks:tasks.length},
    ...(admin?{tasks:tasks.map(t=>({...t,params:JSON.parse(t.params),result:t.result?JSON.parse(t.result):null}))}:{})};
}
export function createOrder(db, body,offerKey=null) {
  if(!body || typeof body.customer_id!=='string' || !body.customer_id.trim() || body.customer_id.length>100)
    throw httpError(400,'customer_id가 필요합니다.');
  if(!Array.isArray(body.items)||!body.items.length||body.items.length>20) throw httpError(400,'items는 1~20개 상품 배열이어야 합니다.');
  const quantities=new Map();
  for(const i of body.items) {
    if(!Number.isSafeInteger(i?.product_id)||i.product_id<=0||!Number.isSafeInteger(i.quantity)||i.quantity<1||i.quantity>20)
      throw httpError(400,'product_id와 quantity는 양의 정수여야 합니다. (수량 최대 20)');
    quantities.set(i.product_id,(quantities.get(i.product_id)||0)+i.quantity);
  }
  if([...quantities.values()].reduce((a,b)=>a+b,0)>20) throw httpError(400,'주문당 상품 수량 합계 최대 20개');
  return transaction(db,()=>{
    const productRows=[...quantities].map(([id,qty])=>{
      const p=db.prepare('SELECT * FROM products WHERE id=?').get(id);
      if(!p) throw httpError(404,'상품 ID '+id+' 없음');
      if(p.stock<qty) throw httpError(409,p.name+' 재고 부족');
      return {...p,qty};
    });
    const total=productRows.reduce((n,p)=>n+p.price*p.qty,0);
    const id=Number(db.prepare('INSERT INTO orders(customer_id,total_price) VALUES (?,?)').run(body.customer_id.trim(),total).lastInsertRowid);
    let seq=0;
    const conveyorPose={x:2.0,y:0.5,yaw:0}; // 실제 지도에서 수정
    const standbyPose={x:0,y:0,yaw:0};
    const insertTask=db.prepare('INSERT INTO robot_tasks(order_id,order_item_id,unit_index,seq,robot,command,params) VALUES (?,?,?,?,?,?,?)');
    for(const p of productRows) {
      db.prepare('UPDATE products SET stock=stock-? WHERE id=?').run(p.qty,p.id);
      const itemId=Number(db.prepare('INSERT INTO order_items(order_id,product_id,product_name,unit_price,quantity,marker_id,shelf_pose,pickup_position) VALUES (?,?,?,?,?,?,?,?)').run(id,p.id,p.name,p.price,p.qty,p.marker_id,p.shelf_pose,p.pickup_position).lastInsertRowid);
      for(let u=1;u<=p.qty;u++) {
        const product={product_id:p.id,marker_id:p.marker_id};
        const tasks=[
          ['turtlebot3','navigate_shelf',{...product,...JSON.parse(p.shelf_pose)}],
          ['so101','pick',{...product,pickup_position:JSON.parse(p.pickup_position)}],
          ['turtlebot3','navigate_conveyor',conveyorPose],
          ['dobot','unload',{...product,source:'turtlebot_tray',destination:'conveyor'}],
          ['conveyor','inspect',{...product,expected_marker_id:p.marker_id}],
          ['conveyor','sort',{...product}],
          ['turtlebot3','navigate_standby',standbyPose]
        ];
        for (const [robot,command,params] of tasks) insertTask.run(id,itemId,u,++seq,robot,command,JSON.stringify(params));
      }
    }
    if(offerKey){
      const updated=db.prepare('UPDATE offers SET order_id=? WHERE key=? AND order_id IS NULL AND expires>?').run(id,offerKey,Date.now());
      if(!updated.changes)throw httpError(409,'추천이 만료되었습니다. 다시 조회하세요.');
    }
    return getOrder(db,id);
  });
}
