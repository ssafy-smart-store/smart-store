import {transaction} from './db.js';
import {createVerifier} from './verification.js';
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {resolve} from 'node:path';
import {createApp} from './app.js';
import {getConfig} from './config.js';

const root=resolve(import.meta.dirname,'../..');
const port=5250;
const withStation=process.argv.includes('--robodk');
const url='http://127.0.0.1:'+port;
let worker,closing=false;
const simulator={
  ready:false,recent:[],station:withStation?'STARTING':null,
  restart(){
    if(closing||this.station==='STARTING')return false;
    offline('관리자 요청으로 RoboDK 재시작');
    this.station='STARTING';
    if(worker)worker.once('close',launch);
    else launch();
    return true;
  },
  send(task){
    if(task.order_id===interruptedOrder){
      interruptedOrder=null;
      stages.restore(task,null,'공정 사이에 재시작됨');
    }else stages.start(task);
  },
  write(task){
    if(!this.ready || !worker.stdin.writable)throw Error('RoboDK 연결 종료');
    worker.stdin.write(JSON.stringify(task)+'\n');
  }
};
const config={...getConfig({}),mode:withStation?'ROBODK':'PREFLIGHT',simulator,dbPath:withStation&&!process.argv.includes('--temporary')?
  resolve(root,process.env.STORE_DB||'data/store.sqlite'):':memory:',taskTimeout:180000,
  corsOrigins:[url,'http://localhost:'+port],dist:resolve(root,'web/dist')};
const {server,orchestrator,close,db}=createApp(config);

const stages=orchestrator.preflight.stages;
simulator.verifier=createVerifier(db,simulator);
let interruptedOrder=null;
function restore(reason){
  const task=orchestrator.active;
  if(!task){
    interruptedOrder=db.prepare("SELECT id FROM orders WHERE status='PROCESSING' LIMIT 1").get()?.id;
    return;
  }
  const row=db.prepare('SELECT motion_result FROM simulation_runs WHERE command_id=?').get(task.command_id);
  const event=row.motion_result?JSON.parse(row.motion_result):null;
  stages.restore(task,event?()=>complete(task,event):null,reason);
}
function sceneItems(){
  return db.prepare(`SELECT scene FROM (
      SELECT s.scene,t.id,row_number() OVER(PARTITION BY t.order_item_id,t.unit_index ORDER BY t.seq DESC) AS pos
      FROM simulation_runs s JOIN robot_tasks t USING(command_id)
      WHERE s.scene IS NOT NULL AND t.status IN ('COMPLETED','RUNNING')
    ) WHERE pos=1 ORDER BY id`).all().map(row=>JSON.parse(row.scene));
}
function inspection(task,event,time){
  const row=db.prepare('SELECT product_name, quantity FROM order_items WHERE id=?').get(task.order_item_id);
  return {...row,...event.result,order_id:task.order_id,unit:task.unit_index,command_id:task.command_id,
    expected:task.params.expected_marker_id,time};
}
if(withStation){
  simulator.recent=db.prepare(`SELECT request,motion_result,finished_at FROM simulation_runs s
    JOIN robot_tasks t USING(command_id) WHERE t.command='inspect' AND t.status='COMPLETED'
    ORDER BY finished_at DESC LIMIT 12`).all().map(r=>inspection(JSON.parse(r.request),JSON.parse(r.motion_result),r.finished_at));
  restore('서버 재시작으로 공정 중단');
}
function offline(message){
  if(closing||simulator.station==='OFFLINE')return;
  simulator.ready=false;
  simulator.station='OFFLINE';
  if(worker){worker.retiring=true;worker.stdin.end();}
  console.error(message);
  orchestrator.emit({type:'CAMERA_OFFLINE'});
  restore(message);
}

function receive(line){
  const event=JSON.parse(line);
  if(event.type==='ready'){
    if(!event.reading)throw Error('초기 자세 측정 실패');
    if(!db.prepare('SELECT 1 FROM simulation_runs LIMIT 1').get())simulator.verifier.save('boundary',event.reading,true);
    simulator.ready=true;
    simulator.station='READY';
    orchestrator.kick();
    console.log('고객',url,'\n관리자',url+'/admin');
    return;
  }
  if(event.type==='frame'){
    orchestrator.emit({type:'CAMERA_FRAME',data:event.image});
    return;
  }
  if(event.type==='offline'){
    offline('가상 카메라 연결이 끊겼습니다. 창을 확인하고 시뮬레이션을 다시 시작하세요.');
    return;
  }
  const task=orchestrator.active;
  if(!task||task.command_id!==event.command_id)return;
  if(event.type==='measurement')return simulator.verifier.receive(event);
  if(event.type==='paused')simulator.verifier.save(event.incident,event.reading,true);
  if(event.type==='failed')return offline(event.error||'RoboDK 작업 중단');
  if(event.type==='done'){
    const {scene,reading,...response}=event;
    if(!scene)throw Error('공정 위치 정보 누락');
    transaction(db,()=>{
      simulator.verifier.save('boundary',reading);
      db.prepare('UPDATE simulation_runs SET scene=?,motion_result=?,finished_at=? WHERE command_id=?')
        .run(JSON.stringify(scene),JSON.stringify(response),Date.now(),task.command_id);
    });
  }
  stages.event(event,()=>complete(task,event));
}

function complete(task,event){
  const {image,...result}=event.result||{};
  orchestrator.handleEvent({...task,status:'COMPLETED',result});
  if(task.command==='inspect'){
    const data=inspection(task,event,Date.now());
    simulator.recent=[data,...simulator.recent].slice(0,12);
    orchestrator.emit({type:'INSPECTION',data});
  }
}

server.listen(port,'127.0.0.1',()=>{
  console.log('장비 점검',url+'/admin#readiness');
  if(process.argv.includes('--open')){
    spawn('rundll32.exe',['url.dll,FileProtocolHandler',url+'/admin#readiness'],{windowsHide:true,stdio:'ignore'}).unref();
  }
  if(!withStation)return;
  if(process.argv.includes('--open')){
    spawn('rundll32.exe',['url.dll,FileProtocolHandler',url+'/ondo'],{windowsHide:true,stdio:'ignore'}).unref();
  }
  launch();
});
function launch(){
  if(closing)return;
  const python=resolve(root,'../.venv/Scripts/python.exe');
  worker=spawn(python,['-X','utf8','-u','worker.py'],{
    cwd:resolve(root,'simulation'),stdio:['pipe','pipe','inherit'],
    env:{...process.env,PYTHONPATH:process.env.ROBODK_PYTHON||'C:/RoboDK/Python'}
  });
  const current=worker;
  function failed(e){
    if(worker===current&&!current.stdin.writableEnded)offline(e.message);
  }
  current.on('error',failed);
  current.stdin.on('error',failed);
  current.once('close',()=>{
    if(current!==worker)return;
    worker=null;
    if(!current.retiring)offline('RoboDK 연결 종료');
  });
  createInterface({input:current.stdout}).on('line',line=>{
    if(closing||current!==worker||current.stdin.writableEnded)return;
    try{receive(line);}catch(e){offline(e.message);}
  });
  current.stdin.write(JSON.stringify({items:sceneItems()})+'\n');
}
async function shutdown(){
  if(closing)return;
  closing=true;
  process.stdin.pause();
  worker?.stdin.end();
  await close();
}
process.on('SIGINT',shutdown);
process.on('SIGTERM',shutdown);
process.stdin.on('data',data=>{if(data.toString().trim().toLowerCase()==='q')shutdown();});
