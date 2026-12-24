import {randomUUID} from 'node:crypto';

const labels={navigate_shelf:'진열대 이동',pick:'상품 집기',navigate_conveyor:'상품 운반',
  unload:'상품 하역',inspect:'마커 검수',sort:'상품 분류',navigate_standby:'대기 위치 복귀'};

export function stageMonitor({app,robots,log,publish,checkOrder,controller,heartbeatLimit,responseLimit}){
  let job;
  const sim=controller.config.simulator;
  function snapshot(){
    if(!job)return null;
    const {task,phase,reason,paused,confirmed,checking,since,incident}=job;
    return {orderId:task.order_id,taskId:task.task_id,command:task.command,robot:task.robot,
      phase,reason,paused,confirmed,checking,since,incident,restored:job.restored};
  }
  function record(kind,text){
    const {task}=job;
    log(robots.get(task.robot),kind,'#'+task.order_id+' · '+labels[task.command]+' · '+text,task.command_id);
  }
  function issues(){
    const failures=[];
    for(const r of robots.values()){
      if(!r.socket||r.socket.destroyed||!r.lastBeat||performance.now()-r.lastBeat>=heartbeatLimit)
        failures.push(r.name+' 연결 끊김');
      else if(r.unhealthy)failures.push(r.name+' '+r.unhealthy);
    }
    return failures;
  }
  function pause(reason){
    if(!job||job.paused)return;
    clearTimeout(controller.timer);
    job.paused=true;
    job.incident=randomUUID();
    job.since=Date.now();
    job.reason=reason;
    job.confirmed=job.phase!=='MOVING';
    job.request=null;
    if(!job.confirmed)sim.write({control:'pause',incident:job.incident,command_id:job.task.command_id});
    record('PAUSE',reason);
    publish();
  }
  function signal(type){
    const {robot,command_id,order_id,command,task_id}=job.task;
    const r=robots.get(robot);
    job.phase=type;
    job.request=randomUUID();
    job.deadline=performance.now()+responseLimit;
    r.socket.write(JSON.stringify({type,request_id:job.request,command_id,order_id,command,task_id})+'\n');
    record(type,type==='STAGE_START'?'시작 통지':'완료 통지');
    publish();
  }
  function restore(task,complete,reason){
    clearTimeout(controller.timer);
    job={task,complete,phase:complete?'STAGE_DONE':'STAGE_START',restored:true};
    pause(reason);
  }
  function start(task){
    job={task,phase:'STAGE_START',paused:false,checking:false};
    const failures=issues();
    if(failures.length)return pause(failures.join(' · '));
    signal('STAGE_START');
  }
  function ack(r,msg){
    if(!job||job.paused||!job.request||r.id!==job.task.robot||msg.type!==job.phase+'_ACK'||
      msg.request_id!==job.request||['command_id','task_id','order_id','command'].some(k=>msg[k]!==job.task[k]))return;
    if(performance.now()>=job.deadline)return pause(r.name+' 공정 응답 시간 초과');
    const failures=issues();
    if(failures.length)return pause(failures.join(' · '));
    job.request=null;
    if(job.phase==='STAGE_START'){
      record(msg.type,'시작 확인');
      job.phase='MOVING';
      sim.write(job.task);
      publish();
    }else{
      record(msg.type,'완료 확인');
      const complete=job.complete;
      job=null;
      complete();
      publish();
    }
  }
  function event(message,complete){
    if(!job||message.command_id!==job.task.command_id||job.phase!=='MOVING')return;
    if(message.type==='paused'){
      if(job.paused&&message.incident===job.incident){
        job.confirmed=true;
        record('PAUSED','정지 확인');
        publish();
      }
      return;
    }
    if(message.type!=='done')return;
    job.complete=complete;
    job.phase='STAGE_DONE';
    if(job.paused){
      job.confirmed=true;
      publish();
      return;
    }
    const failures=issues();
    if(failures.length)return pause(failures.join(' · '));
    signal('STAGE_DONE');
  }
  function tick(){
    if(!job||job.paused)return;
    const failures=issues();
    if(failures.length)return pause(failures.join(' · '));
    if(job.request&&performance.now()>=job.deadline)pause(robots.get(job.task.robot).name+' 공정 응답 시간 초과');
  }
  app.post('/api/admin/stage/resume',(req,res)=>{
    if(!job?.paused||!job.confirmed||job.checking||req.body?.incident!==job.incident)
      return res.status(409).json({error:'중단 상태를 다시 확인하세요.'});
    const test=req.body?.test??'normal';
    if(!['normal','product','robot','missing'].includes(test))return res.sendStatus(400);
    const current=job;
    job.checking=true;
    checkOrder(job.task.order_id,async blocked=>{
      if(job!==current)return;
      if(!blocked.length&&sim.ready){
        const connections=[...robots.values()].map(r=>[r,r.socket]);
        try{
          const errors=await sim.verifier.verify(current,test);
          if(job!==current)return;
          if(errors.length)blocked.push('상태 검증 실패 · '+errors.slice(0,3).join(' / '));
          if(connections.some(([r,s])=>r.socket!==s||r.status!=='READY'||r.pending))
            blocked.push('장비 상태 변경');
        }catch{
          if(job!==current)return;
          blocked.push('복구 상태를 확인할 수 없습니다.');
        }
      }
      job.checking=false;
      if(!sim.ready)blocked.push('RoboDK 연결 종료');
      blocked.push(...issues());
      if(blocked.length){
        job.reason=[...new Set(blocked)].join(' · ');
        record('BLOCKED',job.reason);
        publish();
        return;
      }
      job.restored=false;
      job.paused=false;
      job.reason=null;
      controller.armTimeout(job.task);
      record('VERIFIED','상품 위치 및 로봇 자세 일치');
      record('RESUME','재점검 통과');
      if(job.phase==='MOVING'){
        sim.write({control:'resume',command_id:job.task.command_id});
        publish();
      }else signal(job.phase);
    });
    res.status(202).json({accepted:true});
  });
  return {snapshot,start,tick,ack,pause,event,restore,clear(){job=null;}};
}
