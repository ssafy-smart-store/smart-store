import {randomUUID,timingSafeEqual} from 'node:crypto';
import {getOrder,httpError,transaction} from './db.js';
const now="strftime('%Y-%m-%dT%H:%M:%fZ','now')";
export const robots=['turtlebot3','so101','dobot','conveyor'];

export class Orchestrator {
  constructor(db,config,emit=()=>{}) {
    this.db=db; this.config=config; this.emit=emit;
    this.active=null; this.timer=null; this.closed=false; this.scheduled=false;
    this.fault=null;
    // 재시작 직전 실행 중이던 물리 작업은 자동 재전송하지 않는다.
    db.exec(`UPDATE robot_tasks SET status='FAILED',error='서버 재시작: 작업 결과 미확인',updated_at=${now} WHERE status IN ('RUNNING','STOP_REQUESTED');
      UPDATE orders SET status='ERROR',error='서버 재시작: 작업 결과 미확인',updated_at=${now} WHERE status IN ('PROCESSING','STOP_REQUESTED');`);
  }
  orderUpdate(id,status,step=null,error=null) {
    this.db.prepare(`UPDATE orders SET status=?,current_step=?,error=?,updated_at=${now} WHERE id=?`).run(status,step,error,id);
  }
  publish(id) {
    this.emit({type:'ORDER_UPDATED',data:getOrder(this.db,id,true)});
    this.emit({type:'ROBOTS_UPDATED',data:this.robotStates()});
  }
  robotStates() {
    return robots.map(robot=>{
      const t=this.db.prepare("SELECT id,order_id,command,status FROM robot_tasks WHERE robot=? AND status IN ('RUNNING','STOP_REQUESTED') ORDER BY id DESC LIMIT 1").get(robot);
      return {robot,status:t?t.status:'IDLE',order_id:t?.order_id??null,task_id:t?.id??null,command:t?.command??null,mode:this.config.mode,
        // Back의 작업 상태일 뿐 물리 장비의 온라인/안전 상태가 아니다.
        connection_status:this.config.mode==='MOCK'?'SIMULATED':'UNVERIFIED'};
    });
  }
  kick() {
    if(this.closed||this.scheduled||this.active) return;
    this.scheduled=true;
    setImmediate(()=>{this.scheduled=false;if(!this.closed) this.advance();});
  }
  advance() {
    if(this.closed||this.active)return;
    // 오류/정지 주문은 관리자가 확인할 때까지 전체 작업 큐를 멈춘다.
    if(this.db.prepare("SELECT id FROM orders WHERE status IN ('ERROR','STOPPED','STOP_REQUESTED') LIMIT 1").get())return;
    const o=this.db.prepare("SELECT * FROM orders WHERE status IN ('PROCESSING','PENDING') ORDER BY CASE WHEN status='PROCESSING' THEN 0 ELSE 1 END,id LIMIT 1").get();
    if(!o)return;
    const task=this.db.prepare("SELECT * FROM robot_tasks WHERE order_id=? AND status='PENDING' ORDER BY seq LIMIT 1").get(o.id);
    if(!task) {
      this.orderUpdate(o.id,'COMPLETED','COMPLETED'); this.publish(o.id); this.kick(); return;
    }
    const params=JSON.parse(task.params);
    if(task.command==='sort') {
      const inspection=this.db.prepare("SELECT result FROM robot_tasks WHERE order_id=? AND seq=? AND command='inspect' AND status='COMPLETED'").get(o.id,task.seq-1);
      const result=inspection?.result?JSON.parse(inspection.result):null;
      if(!result||typeof result.matched!=='boolean'){
        this.orderUpdate(o.id,'ERROR','sort','검수 결과 없음');this.publish(o.id);return;
      }
      params.matched=result.matched; params.detected_marker_id=result.detected_marker_id;
      params.destination=result.matched?'left_output':'right_error';
    }
    const commandId=randomUUID();
    this.db.prepare(`UPDATE robot_tasks SET status='RUNNING',command_id=?,attempt=attempt+1,error=NULL,result=NULL,updated_at=${now} WHERE id=?`).run(commandId,task.id);
    this.orderUpdate(o.id,'PROCESSING',task.command);
    const request={task_id:task.id,command_id:commandId,order_id:o.id,order_item_id:task.order_item_id,unit_index:task.unit_index,robot:task.robot,command:task.command,params};
    this.active=request;this.publish(o.id);
    if(this.config.mode==='MOCK') {
      this.timer=setTimeout(()=>{
        if(this.closed||this.active?.command_id!==commandId)return;
        const fault=this.fault;
        if(fault && fault.command===task.command){
          this.fault=null;
          if(fault.type==='FAIL'){this.finish(request,'FAILED',{},'MOCK 작업 실패');return;}
          if(fault.type==='MISMATCH'){this.finish(request,'COMPLETED',{detected_marker_id:params.expected_marker_id===999?998:999});return;}
        }
        this.finish(request,'COMPLETED',task.command==='inspect'?{detected_marker_id:params.expected_marker_id}:{});
      },this.config.mockDelay);
    } else {
      this.timer=setTimeout(()=>{if(this.active?.command_id===commandId)this.finish(request,'FAILED',{},'Gateway 작업 시간 초과 (실제 상태 미확인)');},this.config.taskTimeout);
      this.sendGateway('/robot/commands',request).catch(e=>{
        if(this.active?.command_id===commandId)this.finish(request,'FAILED',{},'Gateway 명령 접수 실패: '+e.message);
      });
    }
  }
  async sendGateway(path,payload) {
    const response=await fetch(this.config.gatewayUrl+path,{method:'POST',headers:{'content-type':'application/json',authorization:'Bearer '+this.config.gatewayToken},body:JSON.stringify(payload),signal:AbortSignal.timeout(5000)});
    if(!response.ok)throw new Error('HTTP '+response.status);
    const ack=await response.json();
    if(ack.accepted!==true)throw new Error('accepted=false');
  }
  verifyToken(auth) {
    const expected=Buffer.from('Bearer '+this.config.gatewayToken),actual=Buffer.from(auth||'');
    return this.config.gatewayToken.length>0&&expected.length===actual.length&&timingSafeEqual(expected,actual);
  }
  handleEvent(body) {
    const t=this.db.prepare('SELECT * FROM robot_tasks WHERE id=?').get(Number(body?.task_id)||0);
    if(!t||typeof body.command_id!=='string'||t.command_id!==body.command_id||body.order_id!==t.order_id||body.robot!==t.robot)throw httpError(409,'작업 식별 정보가 일치하지 않습니다.');
    if(!['COMPLETED','FAILED','STOPPED'].includes(body.status))throw httpError(400,'잘못된 작업 결과 상태');
    if(t.status===body.status)return {accepted:true,duplicate:true};
    if(this.active?.command_id!==body.command_id)throw httpError(409,'종료되었거나 현재 실행 중이지 않은 명령');
    const result=body.result??{};
    if(!result||typeof result!=='object'||Array.isArray(result))throw httpError(400,'result는 JSON 객체여야 합니다.');
    if(t.status==='STOP_REQUESTED'&&body.status!=='STOPPED'&&body.status!=='FAILED')throw httpError(409,'정지 결과 확인 필요');
    if(body.status==='STOPPED'&&t.status!=='STOP_REQUESTED')throw httpError(409,'정지 요청이 없습니다.');
    if(t.command==='inspect'&&body.status==='COMPLETED'&&(!Object.hasOwn(result,'detected_marker_id')||(result.detected_marker_id!==null&&!Number.isSafeInteger(result.detected_marker_id))))throw httpError(400,'검출 마커 ID 또는 null 필요');
    this.finish(this.active,body.status,result,body.error?String(body.error).slice(0,500):null);
    return {accepted:true};
  }
  finish(request,status,result={},error=null) {
    if(this.active?.command_id!==request.command_id)return;
    clearTimeout(this.timer);this.timer=null;this.active=null;
    let orderStatus='PROCESSING';
    if(status==='FAILED'){orderStatus='ERROR';error=error||'작업 실패';}
    if(status==='STOPPED'){orderStatus='STOPPED';error=error||'관리자 작업 정지';}
    if(status==='COMPLETED'&&request.command==='inspect'){
      const detected=result.detected_marker_id;
      result={...result,expected_marker_id:request.params.expected_marker_id,matched:detected===request.params.expected_marker_id};
    }
    if(status==='COMPLETED'&&request.command==='sort'){
      result={...result,matched:request.params.matched,destination:request.params.destination};
      if(request.params.matched===false){orderStatus='ERROR';error='상품 마커 불일치 또는 미검출: 오류 바구니 분류 완료';}
    }
    transaction(this.db,()=>{
      this.db.prepare(`UPDATE robot_tasks SET status=?,result=?,error=?,updated_at=${now} WHERE id=?`).run(status,JSON.stringify(result),error,request.task_id);
      this.orderUpdate(request.order_id,orderStatus,request.command,error);
    });
    this.publish(request.order_id);
    if(orderStatus==='PROCESSING')this.kick();
  }
  async stop(id) {
    const o=getOrder(this.db,id);
    if(!['PENDING','PROCESSING'].includes(o.status))throw httpError(409,'대기 또는 처리 중인 주문만 정지할 수 있습니다.');
    if(this.active?.order_id===id) {
      const active=this.active;
      if(this.config.mode==='MOCK')this.finish(active,'STOPPED',{},'관리자 작업 정지');
      else {
        // 명령 전송 실패나 응답 지연 시에도 물리 정지가 확인됐다고 표시하지 않는다.
        this.db.prepare(`UPDATE robot_tasks SET status='STOP_REQUESTED',updated_at=${now} WHERE id=?`).run(active.task_id);
        this.orderUpdate(id,'STOP_REQUESTED',active.command);this.publish(id);
        try {await this.sendGateway('/robot/commands/stop',active);}
        catch(e){if(this.active?.command_id===active.command_id)this.finish(active,'FAILED',{},'정지 요청 실패: 실제 상태 미확인');}
      }
    } else {
      this.orderUpdate(id,'STOPPED',o.current_step,'관리자 대기 주문 정지');this.publish(id);
    }
    return getOrder(this.db,id,true);
  }
  retry(id) {
    const o=getOrder(this.db,id,true);
    if(!['ERROR','STOPPED'].includes(o.status))throw httpError(409,'오류/정지 주문만 재처리 가능');
    if(this.config.mode==='REAL')throw httpError(409,'REAL 재처리는 실제 장비 상태 확인 및 복구 절차 구현 후 활성화해야 합니다.');
    transaction(this.db,()=>{
      const failed=o.tasks.find(t=>['FAILED','STOPPED'].includes(t.status));
      const mismatched=o.tasks.find(t=>t.command==='sort'&&t.status==='COMPLETED'&&t.result?.matched===false);
      if(mismatched){
        // 오류 바구니로 배출된 상품 단위를 처음부터 가상 재처리.
        this.db.prepare(`UPDATE robot_tasks SET status='PENDING',result=NULL,error=NULL,command_id=NULL,updated_at=${now} WHERE order_id=? AND order_item_id=? AND unit_index=?`).run(id,mismatched.order_item_id,mismatched.unit_index);
      }else if(failed){
        this.db.prepare(`UPDATE robot_tasks SET status='PENDING',result=NULL,error=NULL,command_id=NULL,updated_at=${now} WHERE id=?`).run(failed.id);
      }
      this.orderUpdate(id,'PENDING',null,null);
    });
    this.publish(id);this.kick();return getOrder(this.db,id,true);
  }
  injectFault(body) {
    if(this.config.mode!=='MOCK')throw httpError(404,'MOCK 전용');
    const commands=['navigate_shelf','pick','navigate_conveyor','unload','inspect','sort','navigate_standby'];
    if(!commands.includes(body?.command)||!['FAIL','MISMATCH'].includes(body?.type)||(body.type==='MISMATCH'&&body.command!=='inspect'))throw httpError(400,'지원되지 않는 가상 오류');
    this.fault={command:body.command,type:body.type};return {accepted:true,fault:this.fault};
  }
  close(){this.closed=true;clearTimeout(this.timer);this.active=null;}
}
