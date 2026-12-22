import {mountOndo} from '../../integrations/ondo.mjs';
import {startPreflight} from './preflight.js';
import express from 'express';
import {createServer} from 'node:http';
import {WebSocketServer,WebSocket} from 'ws';
import {openDb,listProducts,productById,createOrder,getOrder,httpError} from './db.js';
import {Orchestrator} from './orchestrator.js';
import {getConfig} from './config.js';
import {addCameraRoutes} from './camera.js';

export function createApp(config=getConfig()) {
  const db=openDb(config.dbPath);
  const app=express();
  const server=createServer(app);
  const wss=new WebSocketServer({noServer:true,maxPayload:1024});
  const sockets=new Set();
  server.on('connection',socket=>{
    sockets.add(socket);
    socket.once('close',()=>sockets.delete(socket));
  });
  const connections=new Map();
  const orchestrator=new Orchestrator(db,config,event=>{
    for(const [ws,scope] of connections) {
      if(ws.readyState!==WebSocket.OPEN)continue;
      if(scope.admin){
        if(event.type==='CAMERA_FRAME'&&ws.bufferedAmount>150000)continue;
        ws.send(JSON.stringify(event));
      }
      else if(event.type==='ORDER_UPDATED'&&event.data.id===scope.orderId)
        ws.send(JSON.stringify({type:event.type,data:getOrder(db,scope.orderId)}));
    }
  });
  server.on('upgrade',(req,socket,head)=>{
    const url=new URL(req.url,'http://127.0.0.1');
    const origin=req.headers.origin;
    const admin=url.pathname==='/ws/admin';
    const orderId=Number(url.searchParams.get('order_id'));
    if((origin&&!config.corsOrigins.includes(origin))||(!admin&&(url.pathname!=='/ws'||!Number.isSafeInteger(orderId)||orderId<1))) {
      socket.end('HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n');return;
    }
    if(!admin)try{getOrder(db,orderId);}catch{socket.end('HTTP/1.1 404 Not Found\r\nConnection: close\r\nContent-Length: 0\r\n\r\n');return;}
    wss.handleUpgrade(req,socket,head,ws=>{
      connections.set(ws,{admin,orderId});
      ws.on('error',()=>ws.terminate());
      ws.on('close',()=>connections.delete(ws));
      if(admin)ws.send(JSON.stringify({type:'ROBOTS_UPDATED',data:orchestrator.robotStates()}));
      else ws.send(JSON.stringify({type:'ORDER_UPDATED',data:getOrder(db,orderId)}));
    });
  });
  app.disable('x-powered-by');
  app.use((req,res,next)=>{
    const origin=req.headers.origin;
    if(origin&&config.corsOrigins.includes(origin)){
      res.set('Access-Control-Allow-Origin',origin);
      res.set('Vary','Origin');
      res.set('Access-Control-Allow-Headers','Content-Type, Authorization');
      res.set('Access-Control-Allow-Methods','GET, POST, OPTIONS');
    } else if(origin){return res.status(403).json({error:'허용하지 않은 Origin'});}
    if(req.method==='OPTIONS')return res.sendStatus(204);
    next();
  });
  app.use(express.json({limit:'64kb'}));
  const idOf=req=>{
    const id=Number(req.params.id);
    if(!Number.isSafeInteger(id)||id<1)throw httpError(400,'ID는 양의 정수여야 합니다.');
    return id;
  };
  if(config.simulator){
    if(config.mode==='PREFLIGHT')app.get('/',(_,res)=>res.redirect('/admin#readiness'));
    app.use(express.static(config.dist));
    app.get('/admin',(_,res)=>res.sendFile('index.html',{root:config.dist}));
    app.get('/api/admin/inspections',(_,res)=>res.json(config.simulator.recent));
  }
  app.get('/api/health',(req,res)=>res.json({status:'ok',robot_mode:config.mode,database:'sqlite'}));
  app.get('/api/products',(req,res)=>res.json({products:listProducts(db)}));
  app.get('/api/products/:id',(req,res)=>res.json(productById(db,idOf(req))));
  const ondo=config.mode==='ROBODK'?mountOndo(app,express,db):null;
  app.post('/api/ondo/orders',async(req,res)=>{
    if(!ondo)throw httpError(409,'RoboDK 모드에서 주문하세요.');
    const closet=await ondo.snapshot(req);
    const key=req.body?.key;
    const offer=typeof key==='string'&&db.prepare('SELECT * FROM offers WHERE key=?').get(key);
    if(!offer)throw httpError(404,'추천을 다시 조회하세요.');
    const details=JSON.parse(offer.details);
    if(details.owner!==closet.owner)throw httpError(403,'본인의 추천만 주문할 수 있습니다.');
    if(offer.order_id)return res.json({order_id:offer.order_id});
    if(offer.expires<=Date.now())throw httpError(409,'추천이 만료되었습니다. 다시 조회하세요.');
    const {items}=details.offer;
    if(details.version!==closet.version||!items.length||items.some(p=>p.owned))
      throw httpError(409,'옷장이 변경됐습니다. 추천을 새로고침하세요.');
    const order=createOrder(db,{customer_id:'ondo-'+key,items:items.map(p=>({product_id:p.id,quantity:1}))},key);
    orchestrator.publish(order.id);
    orchestrator.kick();
    res.status(201).json({order_id:order.id});
  });
  app.post('/api/orders',(req,res)=>{
    if(config.mode==='PREFLIGHT')throw httpError(503,'RoboDK 연결을 확인해 주세요.');
    const order=createOrder(db,req.body);
    orchestrator.publish(order.id);
    res.status(201).json({order_id:order.id,status:order.status,total_price:order.total_price,message:'주문이 접수되었습니다.'});
    orchestrator.kick();
  });
  app.get('/api/orders/:id',(req,res)=>res.json(getOrder(db,idOf(req))));
  app.get('/api/admin/orders',(req,res)=>{
    const rows=db.prepare('SELECT id FROM orders ORDER BY id DESC').all();
    res.json({orders:rows.map(r=>getOrder(db,r.id))});
  });
  app.get('/api/admin/orders/:id',(req,res)=>res.json(getOrder(db,idOf(req),true)));
  app.get('/api/admin/robots',(req,res)=>res.json({robots:orchestrator.robotStates()}));
  app.post('/api/admin/robots/:robot/mock-fault',(req,res)=>res.json(orchestrator.mockRobotFault(req.params.robot)));
  app.post('/api/admin/robots/:robot/recover',(req,res)=>res.status(202).json(orchestrator.recoverRobot(req.params.robot)));
  app.post('/api/admin/robots/:robot/stop',async(req,res)=>res.json(await orchestrator.stopRobot(req.params.robot,req.body)));
  app.post('/api/admin/robots/:robot/retry',(req,res)=>res.json(orchestrator.retryRobot(req.params.robot,req.body)));
  app.post('/api/admin/orders/:id/retry',(req,res)=>res.json(orchestrator.retry(idOf(req))));
  app.post('/api/admin/orders/:id/stop',async(req,res)=>res.json(await orchestrator.stop(idOf(req))));
  app.post('/api/internal/robot-events',(req,res)=>{
    if(config.mode!=='REAL')throw httpError(404,'REAL 전용 API');
    if(!orchestrator.verifyToken(req.headers.authorization))throw httpError(401,'인증 실패');
    res.json(orchestrator.handleEvent(req.body));
  });
  app.post('/api/dev/mock/fault',(req,res)=>res.json(orchestrator.injectFault(req.body)));
  const closeCamera = addCameraRoutes(app, config.cameraUrl, config.cameraPosition);
  const closeSoArmCamera = addCameraRoutes(
    app, config.cameraPosition === 'so101' ? null : config.cameraUrl, 'so101', 'so101'
  );
  const closeTurtleBotCamera = addCameraRoutes(
    app, config.cameraPosition === 'turtlebot3' ? null : config.cameraUrl, 'turtlebot3', 'turtlebot3'
  );
  const closeDobotCamera = addCameraRoutes(
    app, config.cameraPosition === 'dobot' ? null : config.dobotCameraUrl, 'dobot', 'dobot'
  );
  const preflight=startPreflight(app,orchestrator.emit,orchestrator);
  orchestrator.preflight=preflight;
  if(config.mode==='ROBODK'){
    app.post('/api/admin/station/restart',(req,res)=>{
      if(!config.simulator.restart())return res.status(409).json({error:'이미 시작 중입니다.'});
      res.status(202).json({accepted:true});
    });
  }
  app.use((req,res)=>res.status(404).json({error:'API를 찾을 수 없습니다.'}));
  app.use((err,req,res,next)=>{
    const status=err.status||500;
    if(status>=500)console.error(err);
    res.status(status).json({error:status>=500?'서버 오류':err.message||'잘못된 요청'});
  });
  const close=async()=>{
    ondo?.close();
    preflight.close();
    orchestrator.close();
    closeCamera();
    closeSoArmCamera();
    closeTurtleBotCamera();
    closeDobotCamera();
    for(const ws of connections.keys())ws.terminate();
    wss.close();
    const stopped=new Promise(resolve=>server.close(resolve));
    // 브라우저가 요청을 보내기 전에 열어 둔 연결과 업그레이드된 연결도 정리한다.
    for(const socket of sockets)socket.destroy();
    await stopped;
    db.close();
  };
  return {app,server,db,orchestrator,close};
}
