import {stageMonitor} from './stages.js';
import {spawn} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {readFileSync} from 'node:fs';
import net from 'node:net';
import tls from 'node:tls';
import {resolve} from 'node:path';

const root=resolve(import.meta.dirname,'../..');
const devices=JSON.parse(readFileSync(resolve(root,'agents/devices.json'),'utf8'));
const heartbeatLimit=3500, responseLimit=2500, validFor=30000;
const modes=['normal','busy','fault','silent','no_heartbeat'];

export function startPreflight(app, emit, controller) {
  const external=new Set((process.env.EXTERNAL_DEVICES||'').split(',').filter(Boolean));
  const robots=new Map();
  const logs=[];
  let closing=false,dirty=false,round=null;

  for(const [id,device] of Object.entries(devices)){
    const local=!external.has(id);
    const token=local?randomUUID():process.env['TOKEN_'+id.toUpperCase()];
    if(!token)throw Error(id+' 장비 인증 정보가 없습니다.');
    robots.set(id,{id,...device,local,token,mode:local?'normal':'external',status:'OFFLINE',result:null});
  }
  for(const id of external)if(!robots.has(id))throw Error('알 수 없는 장비 '+id);

  const stages=stageMonitor({app,robots,log,publish,checkOrder,controller,heartbeatLimit,responseLimit});
  function log(r,kind,message,requestId){
    logs.unshift({at:Date.now(),robot:r.id,kind,message,requestId});
    logs.length=Math.min(200,logs.length);
    dirty=true;
  }
  function reset(r,status){
    Object.assign(r,{status,pending:null,result:null});
    dirty=true;
  }
  function snapshot(){
    const now=performance.now();
    return {
      stage:stages.snapshot(),
      station:controller.config.simulator?.station,
      robots:[...robots.values()].map(r=>({
        id:r.id,name:r.name,station:r.station,checks:r.checks,local:r.local,mode:r.mode,
        running:Boolean(r.child),pid:r.pid,peer:r.socket?.remoteAddress,
        connected:Boolean(r.socket&&r.lastBeat),status:r.status,result:r.result,
        age:r.lastBeat?Math.round(now-r.lastBeat):null,
        remaining:r.result?Math.max(0,Math.ceil((r.expires-now)/1000)):null
      })),
      logs
    };
  }
  function publish(){
    emit({type:'PREFLIGHT',data:snapshot()});
    dirty=false;
  }
  function disconnect(r,reason){
    if(!r.socket)return;
    r.socket.destroy();
    r.socket=null;
    r.pid=null;
    r.lastBeat=null;
    log(r,'OFFLINE',reason,r.pending?.id);
    reset(r,'OFFLINE');
    if(!closing)stages.pause(r.name+' '+reason);
  }
  function timeout(r){
    log(r,'TIMEOUT','준비 응답 시간 초과',r.pending.id);
    reset(r,'TIMEOUT');
    stages.pause(r.name+' 준비 응답 시간 초과');
  }
  function receive(r,msg){
    const now=performance.now();
    if(msg.type==="STAGE_DONE_ACK"||msg.type==="STAGE_START_ACK")return stages.ack(r,msg);
    const checks=Object.fromEntries(Object.keys(r.checks).map(k=>
      [k,typeof msg.checks?.[k]==='boolean'?msg.checks[k]:null]));
    const state=['IDLE','FAULT','BUSY','STALE','UNKNOWN'].includes(msg.state)?msg.state:'UNKNOWN';
    const signature=JSON.stringify([state,checks]);
    if(msg.type==='HEARTBEAT'){
      if(!r.lastBeat){
        reset(r,'UNCHECKED');
        log(r,'ONLINE','상태 신호 수신');
      }else if(r.signature!==signature && !r.pending){
        reset(r,'UNCHECKED');
        log(r,'CHANGED','장비 상태 변경 · 재확인 필요');
      }
      r.signature=signature;
      r.lastBeat=now;
      r.unhealthy=r.local&&msg.mode==='silent'?'응답 없음':
        state!=='IDLE'||Object.values(checks).some(v=>v!==true)?'상태 이상':null;
      stages.tick();
      return;
    }
    if(msg.type!=='CHECK_RESULT'||!r.pending||r.pending.id!==msg.request_id)return;
    if(now-r.pending.start>=responseLimit)return timeout(r);
    const elapsed=Math.round((now-r.pending.start)*10)/10;
    const ready=msg.ready===true && state==='IDLE' && Object.values(checks).every(x=>x===true);
    r.signature=signature;
    r.status=ready?'READY':'NOT_READY';
    r.result={requestId:r.pending.id,state,checks,elapsed,at:Date.now()};
    r.expires=now+validFor;
    log(r,r.status,(ready?'준비 완료':'준비 안 됨')+' · '+elapsed+' ms',r.pending.id);
    r.pending=null;
  }

  function attach(socket,local){
    let r,buffer='';
    socket.setTimeout(5000,()=>socket.destroy());
    socket.setNoDelay(true);
    socket.setEncoding('utf8');
    socket.on('error',()=>socket.destroy());
    socket.on('close',()=>{if(r?.socket===socket)disconnect(r,'연결 종료');});
    socket.on('data',chunk=>{
      buffer+=chunk;
      if(buffer.length>16384)return socket.destroy();
      while(buffer.includes('\n')){
        const i=buffer.indexOf('\n');
        const line=buffer.slice(0,i);
        buffer=buffer.slice(i+1);
        try{
          const msg=JSON.parse(line);
          if(!r){
            const device=robots.get(msg.robot);
            if(msg.type!=='HELLO'||!device||device.local!==local||device.socket||
               msg.source!==(local?'virtual':'external')||msg.token!==device.token)return socket.destroy();
            r=device;
            r.socket=socket;
            r.pid=Number.isInteger(msg.pid)?msg.pid:null;
            r.joined=performance.now();
            if(local)r.child?.stdin.write(r.mode+'\n');
          }else if(r.socket===socket)receive(r,msg);
        }catch{return socket.destroy();}
      }
    });
  }

  function launch(r){
    if(r.child||closing)return;
    const python=resolve(root,'../.venv/Scripts/python.exe');
    const env=Object.fromEntries(Object.entries(process.env).filter(([k])=>!k.startsWith('TOKEN_')));
    const child=spawn(python,['-X','utf8','agent.py',r.id,'--virtual'],{
      cwd:resolve(root,'agents'),windowsHide:true,stdio:['pipe','ignore','inherit'],
      env:{...env,DEVICE_TOKEN:r.token}
    });
    r.child=child;
    child.stdin.on('error',()=>{});
    child.on('error',error=>log(r,'ERROR',error.message));
    child.once('close',()=>{
      if(r.child!==child)return;
      r.child=null;
      disconnect(r,'가상 장비 종료');
      dirty=true;
    });
    log(r,'START','가상 장비 시작');
  }

  function check(r,orderId){
    if(r.pending&&!orderId)return;
    const label=orderId?'주문 #'+orderId+' · ':'';
    if(!r.socket||!r.lastBeat){
      log(r,'OFFLINE',label+'연결되지 않아 요청 생략');
      return;
    }
    reset(r,'CHECKING');
    r.pending={id:randomUUID(),start:performance.now()};
    r.socket.write(JSON.stringify({type:'CHECK_READY',request_id:r.pending.id})+'\n');
    log(r,'CHECK_READY',label+'준비 확인 요청',r.pending.id);
    return r.pending.id;
  }

  app.get('/api/admin/preflight',(_,res)=>res.json(snapshot()));
  app.post('/api/admin/preflight/:id/check',(req,res)=>{
    const targets=req.params.id==='all'?[...robots.values()]:[robots.get(req.params.id)];
    if(!targets[0])return res.sendStatus(404);
    if(round)return res.status(409).json({error:'주문 준비 확인 중입니다.'});
    targets.forEach(r=>check(r));
    publish();
    res.status(202).json({accepted:true});
  });
  app.post('/api/admin/preflight/:id/simulate',(req,res)=>{
    const r=robots.get(req.params.id);
    if(!r?.local)return res.sendStatus(404);
    const mode=req.body?.mode;
    if(mode==='drop_done'&&r.child){
      r.child.stdin.write('drop_done\n');
      log(r,'TEST','다음 완료 응답 1회 누락');
    }else if(mode==='stop'){
      disconnect(r,'가상 장비 연결 해제');
      r.child?.stdin.end();
    }else if(mode==='start'){
      r.mode='normal';
      launch(r);
    }else if(modes.includes(mode)&&r.child){
      r.mode=mode;
      reset(r,r.lastBeat?'UNCHECKED':'OFFLINE');
      r.child.stdin.write(mode+'\n');
      log(r,'MODE','가상 조건 변경');
      if(['silent','fault','busy'].includes(mode))stages.pause(r.name+(mode==='silent'?' 응답 없음':' 상태 이상'));
    }else return res.sendStatus(400);
    publish();
    res.json({accepted:true});
  });

  const servers=[];
  if(external.size){
    const host=process.env.DEVICE_HOST||'127.0.0.1';
    const lan=tls.createServer({key:readFileSync(process.env.DEVICE_KEY),
      cert:readFileSync(process.env.DEVICE_CERT),minVersion:'TLSv1.2'},socket=>attach(socket,false));
    servers.push(lan.listen(5252,host));
  }
  const local=net.createServer(socket=>attach(socket,true));
  servers.push(local.listen(5251,'127.0.0.1',()=>{
    for(const r of robots.values())if(r.local)launch(r);
  }));

  function checkOrder(orderId,finish){
    const requests=[...robots.values()].map(r=>[r,check(r,orderId)]);
    round={requests,finish};
    publish();
  }

  function settle(now){
    if(!round || round.requests.some(([r])=>r.pending))return;
    const {requests,finish}=round;
    round=null;
    const blocked=[];
    for(const [r,id] of requests){
      let reason;
      if(!r.socket || r.socket.destroyed || !r.lastBeat || now-r.lastBeat>=heartbeatLimit)reason='연결 끊김';
      else if(r.status==='TIMEOUT')reason='응답 시간 초과';
      else if(!id || r.result?.requestId!==id)reason='재확인 필요';
      else if(r.result.state==='BUSY')reason='작업 중';
      else if(r.status!=='READY'||now>=r.expires||r.local&&r.mode!=='normal')reason='점검 실패';
      if(reason)blocked.push(r.name+' '+reason);
    }
    finish(blocked);
  }

  let last=0;
  const timer=setInterval(()=>{
    const now=performance.now();
    for(const r of robots.values()){
      if(r.socket && now-(r.lastBeat||r.joined)>heartbeatLimit)disconnect(r,'상태 신호 시간 초과');
      if(r.pending && now-r.pending.start>=responseLimit)timeout(r);
      if(r.result && now>=r.expires)reset(r,'EXPIRED');
    }
    stages.tick();
    settle(now);
    if(dirty||now-last>950){publish();last=now;}
  },100);
  function close(){
    closing=true;
    clearInterval(timer);
    for(const server of servers)server.close();
    for(const r of robots.values()){
      r.child?.stdin.end();
      r.socket?.destroy();
    }
  }
  return {close,checkOrder,stages};
}
