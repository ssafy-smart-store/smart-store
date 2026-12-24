import {randomUUID,timingSafeEqual} from 'node:crypto';
import {getOrder,httpError,transaction} from './db.js';
const now="strftime('%Y-%m-%dT%H:%M:%fZ','now')";
export const robots=['turtlebot3','so101','dobot','conveyor'];
const simulatedFaults={
  turtlebot3:{code:'MOCK_NAV_TIMEOUT',message:'가상 이동 목표 도달 시간 초과'},
  so101:{code:'MOCK_PICK_FAILED',message:'가상 상품 집기 동작 실패'},
  dobot:{code:'MOCK_UNLOAD_FAILED',message:'가상 하역 동작 실패'},
  conveyor:{code:'MOCK_CONVEYOR_JAM',message:'가상 컨베이어 이송 장애'}
};


export class Orchestrator {
  constructor(db,config,emit=()=>{}) {
    this.db=db; this.config=config; this.emit=emit;
    this.active=null; this.timer=null; this.closed=false; this.scheduled=false;
    this.fault=null;this.recoveryTimer=null;this.recoveringRobot=null;
    if(config.mode==='ROBODK'){
      const running=db.prepare("SELECT request FROM simulation_runs JOIN robot_tasks USING(command_id) WHERE status='RUNNING'").get();
      if(running)this.active=JSON.parse(running.request);
      return;
    }
    // 복구 과정 중 서버가 종료되었다면 성공을 추정하지 않는다.
    db.exec(`UPDATE robot_faults SET status='ERROR',error=error||' / 서버 재시작: 복구 결과 미확인',updated_at=${now} WHERE status IN ('HOMING','RESTARTING');`);
    // 재시작 직전 실행 중이던 물리 작업은 자동 재전송하지 않는다.
    for(const t of db.prepare("SELECT * FROM robot_tasks WHERE status IN ('RUNNING','STOP_REQUESTED')").all()){
      this.recordFault(t.robot,'WORK_INTERRUPTED','서버 재시작: 작업 결과 미확인',{order_id:t.order_id,task_id:t.id,command:t.command});
    }
    db.exec(`UPDATE robot_tasks SET status='FAILED',error='서버 재시작: 작업 결과 미확인',updated_at=${now} WHERE status IN ('RUNNING','STOP_REQUESTED');
      UPDATE orders SET status='ERROR',error='서버 재시작: 작업 결과 미확인',updated_at=${now} WHERE status IN ('PROCESSING','STOP_REQUESTED');`);
  }
  orderUpdate(id,status,step=null,error=null) {
    this.db.prepare(`UPDATE orders SET status=?,current_step=?,wait_reason=NULL,error=?,updated_at=${now} WHERE id=?`).run(status,step,error,id);
  }
  publish(id) {
    this.emit({type:'ORDER_UPDATED',data:getOrder(this.db,id,true)});
    this.emit({type:'ROBOTS_UPDATED',data:this.robotStates()});
  }
  recordFault(robot,code,error,task={}) {
    this.db.prepare(`INSERT INTO robot_faults(robot,status,mode,code,error,order_id,task_id,command,updated_at,recovered_at)
      VALUES (?,'ERROR',?,?,?,?,?,?,${now},NULL)
      ON CONFLICT(robot) DO UPDATE SET status='ERROR',mode=excluded.mode,code=excluded.code,error=excluded.error,
      order_id=excluded.order_id,task_id=excluded.task_id,command=excluded.command,updated_at=excluded.updated_at,recovered_at=NULL`)
      .run(robot,this.config.mode,code,error,task.order_id??null,task.task_id??null,task.command??null);
  }
  faultsBlocked() {
    return !!this.db.prepare("SELECT robot FROM robot_faults WHERE status IN ('ERROR','HOMING','RESTARTING') LIMIT 1").get();
  }
  publishRobots(){this.emit({type:'ROBOTS_UPDATED',data:this.robotStates()});}
  retryTarget(order) {
    const mismatched=order.tasks.find(t=>t.command==='sort'&&t.status==='COMPLETED'&&t.result?.matched===false);
    if(mismatched)return {task:mismatched,scope:'PRODUCT_UNIT'};
    const failed=order.tasks.find(t=>['FAILED','STOPPED'].includes(t.status));
    return failed?{task:failed,scope:'TASK'}:null;
  }
  robotStates() {
    const retryTargets=this.db.prepare("SELECT id FROM orders WHERE status IN ('ERROR','STOPPED') ORDER BY id").all()
      .map(o=>this.retryTarget(getOrder(this.db,o.id,true))).filter(Boolean);
    const held=new Set(this.db.prepare("SELECT robot FROM robot_holds").all().map(r=>r.robot));
    return robots.map(robot=>{
      const t=this.db.prepare("SELECT id,order_id,command,command_id,status FROM robot_tasks WHERE robot=? AND status IN ('RUNNING','STOP_REQUESTED') ORDER BY id DESC LIMIT 1").get(robot);
      const f=this.db.prepare('SELECT * FROM robot_faults WHERE robot=?').get(robot);
      const blocked=f&&f.status!=='RECOVERED';
      const retry=retryTargets.find(x=>x.task.robot===robot);
      const target=retry?.task;
      const mock=this.config.mode==='MOCK'||this.config.mode==='ROBODK';
      const status=blocked?f.status:t?t.status:target?(retry.scope==='PRODUCT_UNIT'?(held.has(robot)?'STOPPED':'ERROR'):target.status==='STOPPED'?'STOPPED':'ERROR'):held.has(robot)?'STOPPED':'IDLE';
      return {robot,status,order_id:blocked?f.order_id:t?.order_id??target?.order_id??null,
        task_id:blocked?f.task_id:t?.id??target?.id??null,command:blocked?f.command:t?.command??target?.command??null,
        command_id:blocked?null:t?.command_id??target?.command_id??null,mode:this.config.mode,
        connection_status:mock?'SIMULATED':'UNVERIFIED',error:blocked?f.error:target&&retry.scope==='PRODUCT_UNIT'?'상품 마커 불일치: 상품 단위 재처리 필요':target?.error??null,
        fault_code:blocked?f.code:null,fault_mode:blocked?f.mode:null,has_device_fault:!!blocked,held:held.has(robot),
        recovered_at:f?.status==='RECOVERED'?f.recovered_at:null,
        retry_scope:!blocked&&!t?retry?.scope??null:null,
        can_stop:true,
        can_retry:mock&&status==='STOPPED'&&(held.has(robot)||target?.status==='STOPPED'),
        can_inject_fault:mock&&!!this.config.devFaults&&!blocked&&!target&&!this.recoveringRobot,
        can_recover:mock&&f?.mode==='MOCK'&&f.status==='ERROR'&&!this.active&&!this.recoveringRobot};
    });
  }
  robotReply(robot,message,order=null) {
    return {robot:this.robotStates().find(r=>r.robot===robot),message,order};
  }
  async stopRobot(robot,body) {
    if(!robots.includes(robot))throw httpError(404,'로봇을 찾을 수 없습니다.');
    const r=this.robotStates().find(r=>r.robot===robot);
    if(!this.matchesRobotTask(r,body))throw httpError(409,'선택한 로봇의 작업이 변경되었습니다. 다시 확인해 주세요.');
    if(['HOMING','RESTARTING'].includes(r.status)){
      // MOCK 복구 도중 정지하면 가상 복구 타이머도 취소하고 오류 상태 유지.
      if(this.config.mode==='MOCK'&&this.recoveringRobot===robot){
        clearTimeout(this.recoveryTimer);this.recoveryTimer=null;this.recoveringRobot=null;
        this.db.prepare(`UPDATE robot_faults SET status='ERROR',updated_at=${now} WHERE robot=?`).run(robot);
        this.publishRobots();
      }
      return this.robotReply(robot,'복구를 중단했습니다. 장비 오류를 확인해 주세요.');
    }
    if(r.status==='ERROR'&&r.retry_scope==='PRODUCT_UNIT'&&!r.has_device_fault){
      this.db.prepare('INSERT OR IGNORE INTO robot_holds(robot) VALUES (?)').run(robot);
      this.publishRobots();
      return this.robotReply(robot,'검수 오류 장비의 정지를 확인했습니다. 재처리할 수 있습니다.');
    }
    if(r.status==='ERROR'||r.status==='STOP_REQUESTED')return this.robotReply(robot,'이미 오류 또는 정지 요청 상태입니다.');
    if(r.status==='RUNNING'&&this.config.mode==='ROBODK'){
      this.db.prepare('INSERT OR IGNORE INTO robot_holds(robot) VALUES (?)').run(robot);
      this.publishRobots();
      return this.robotReply(robot,'진행 중인 동작을 마친 뒤 해당 장비의 다음 작업을 보류합니다.');
    }
    if(r.status==='RUNNING'&&this.active?.robot===robot){
      const order=await this.stop(r.order_id);
      return this.robotReply(robot,'해당 로봇 작업에 정지를 요청했습니다.',order);
    }
    if(r.status==='STOPPED')return this.robotReply(robot,'이미 정지 상태입니다.');
    // 대기 장비는 새 명령을 보내지 않고 해당 장비의 작업 할당을 보류한다.
    this.db.prepare('INSERT OR IGNORE INTO robot_holds(robot) VALUES (?)').run(robot);
    this.publishRobots();
    return this.robotReply(robot,'해당 로봇의 새 작업 할당을 정지했습니다.');
  }
  retryRobot(robot,body) {
    if(!robots.includes(robot))throw httpError(404,'로봇을 찾을 수 없습니다.');
    const r=this.robotStates().find(r=>r.robot===robot);
    if(!this.matchesRobotTask(r,body))throw httpError(409,'선택한 로봇의 작업이 변경되었습니다. 다시 확인해 주세요.');
    if(!r.can_retry)throw httpError(409,'정지 요청으로 정지된 장비만 재처리할 수 있습니다. 장비 오류는 Home 복귀 후 재시작을 이용하세요.');
    if(r.retry_scope){
      if(this.faultsBlocked()||this.active)return this.robotReply(robot,'다른 작업 또는 장비 오류의 종료를 기다려 주세요.');
      const order=this.retry(r.order_id);
      return this.robotReply(robot,'해당 작업의 재처리를 등록했습니다.',order);
    }
    if(r.held){
      this.db.prepare('DELETE FROM robot_holds WHERE robot=?').run(robot);
      this.publishRobots();this.kick();
      return this.robotReply(robot,'해당 로봇의 작업 할당을 재개했습니다.');
    }
    return this.robotReply(robot,'재처리할 작업이 없습니다. 새 작업을 기다립니다.');
  }
  matchesRobotTask(r,body) {
    if(!body||!['order_id','task_id','command_id'].every(k=>Object.hasOwn(body,k)))return false;
    return body.order_id===r.order_id&&body.task_id===r.task_id&&body.command_id===r.command_id;
  }
  mockRobotFault(robot) {
    if(this.config.mode!=='MOCK')throw httpError(403,'가상 오류는 MOCK 모드에서만 가능합니다.');
    if(!this.config.devFaults)throw httpError(404,'개발용 가상 장애 주입이 비활성화되어 있습니다.');
    if(!robots.includes(robot))throw httpError(404,'로봇을 찾을 수 없습니다.');
    const current=this.robotStates().find(r=>r.robot===robot);
    if(!current.can_inject_fault)throw httpError(409,'현재 해당 로봇의 가상 오류를 생성할 수 없습니다.');
    const fault=simulatedFaults[robot];
    if(this.active?.robot===robot){
      this.finish(this.active,'FAILED',{},fault.message,fault.code);
    }else{
      this.recordFault(robot,fault.code,fault.message);
      this.publishRobots();
    }
    return {robot:this.robotStates().find(r=>r.robot===robot)};
  }
  recoverRobot(robot) {
    // 실물 Home/재시작 명령은 장비별 안전 복구 검증 전에는 실행하지 않는다.
    if(this.config.mode!=='MOCK')throw httpError(403,'실제 장비 복구는 안전 절차 구현 및 검증 후 지원합니다.');
    if(!robots.includes(robot))throw httpError(404,'로봇을 찾을 수 없습니다.');
    const current=this.robotStates().find(r=>r.robot===robot);
    if(!current.can_recover)throw httpError(409,'복구 가능한 MOCK 오류 상태가 아니거나 다른 작업이 실행 중입니다.');
    this.recoveringRobot=robot;
    const update=(status)=>{
      this.db.prepare(`UPDATE robot_faults SET status=?,updated_at=${now},recovered_at=CASE WHEN ?='RECOVERED' THEN ${now} ELSE NULL END WHERE robot=?`).run(status,status,robot);
      this.publishRobots();
    };
    const delay=Math.max(100,this.config.mockRecoveryDelay??1000);
    update('HOMING');
    this.recoveryTimer=setTimeout(()=>{
      if(this.closed)return;
      update('RESTARTING');
      this.recoveryTimer=setTimeout(()=>{
        if(this.closed)return;
        this.recoveringRobot=null;this.recoveryTimer=null;
        // 복구 성공과 실패한 작업의 재등록을 같은 트랜잭션으로 처리한다.
        // 가상 복구가 완료된 장비의 정확한 실패 작업만 다시 실행한다.
        const fault=this.db.prepare('SELECT * FROM robot_faults WHERE robot=?').get(robot);
        let resumedOrder=null;
        transaction(this.db,()=>{
          this.db.prepare(`UPDATE robot_faults SET status='RECOVERED',updated_at=${now},recovered_at=${now} WHERE robot=?`).run(robot);
          if(fault?.mode==='MOCK'&&fault.order_id!=null&&fault.task_id!=null){
            const task=this.db.prepare("SELECT t.* FROM robot_tasks t JOIN orders o ON o.id=t.order_id WHERE t.id=? AND t.order_id=? AND t.robot=? AND t.status='FAILED' AND o.status='ERROR'").get(fault.task_id,fault.order_id,robot);
            if(task){
              this.db.prepare(`UPDATE robot_tasks SET status='PENDING',result=NULL,error=NULL,command_id=NULL,updated_at=${now} WHERE id=?`).run(task.id);
              this.orderUpdate(task.order_id,'PENDING',task.command,null);
              resumedOrder=task.order_id;
            }
          }
        });
        if(resumedOrder!==null)this.publish(resumedOrder);
        else this.publishRobots();
        // 다른 장비의 오류나 수동 정지 주문이 남아 있으면 기존 큐 차단 규칙을 유지한다.
        this.kick();
      },delay);
    },delay);
    return {robot:this.robotStates().find(r=>r.robot===robot)};
  }
  kick() {
    if(this.closed||this.scheduled||this.active) return;
    this.scheduled=true;
    setImmediate(()=>{this.scheduled=false;if(!this.closed) this.advance();});
  }
  waitForDevices(order,reason){
    if(order.wait_reason!==reason){
      this.db.prepare(`UPDATE orders SET current_step='preflight',wait_reason=?,updated_at=${now} WHERE id=?`).run(reason,order.id);
      this.publish(order.id);
    }
  }
  advance(approvedId) {
    if(this.closed||this.active||this.faultsBlocked())return;
    // 오류/정지 주문은 관리자가 확인할 때까지 전체 작업 큐를 멈춘다.
    if(this.db.prepare("SELECT id FROM orders WHERE status IN ('ERROR','STOPPED','STOP_REQUESTED') LIMIT 1").get())return;
    const o=this.db.prepare("SELECT * FROM orders WHERE status IN ('PROCESSING','PENDING') ORDER BY CASE WHEN status='PROCESSING' THEN 0 ELSE 1 END,id LIMIT 1").get();
    if(!o)return;
    if(this.config.mode==='ROBODK'&&!this.config.simulator.ready&&o.status==='PROCESSING')return;
    const task=this.db.prepare("SELECT * FROM robot_tasks WHERE order_id=? AND status='PENDING' ORDER BY seq LIMIT 1").get(o.id);
    if(!task) {
      this.orderUpdate(o.id,'COMPLETED','COMPLETED'); this.publish(o.id); this.kick(); return;
    }
    if((this.config.mode!=='ROBODK'||o.status!=='PENDING') && this.db.prepare('SELECT robot FROM robot_holds WHERE robot=?').get(task.robot))return;
    if(this.config.mode==='ROBODK' && o.status==='PENDING' && approvedId!==o.id){
      if(this.checking || this.recheck)return;
      this.checking=true;
      if(!o.wait_reason)this.waitForDevices(o,'장비 4대의 응답을 기다리고 있습니다.');
      this.preflight.checkOrder(o.id,blocked=>{
        this.checking=false;
        if(this.closed)return;
        if(!this.config.simulator.ready)blocked.push('RoboDK 연결 대기');
        for(const {robot} of this.db.prepare('SELECT robot FROM robot_holds').all())blocked.push(robot+' 작업 보류');
        if(!blocked.length)return this.advance(o.id);
        this.waitForDevices(o,blocked.join(' · '));
        this.recheck=setTimeout(()=>{this.recheck=null;this.kick();},5000);
      });
      return;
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
    const request={task_id:task.id,command_id:commandId,order_id:o.id,order_item_id:task.order_item_id,unit_index:task.unit_index,robot:task.robot,command:task.command,params};
    transaction(this.db,()=>{
      this.db.prepare(`UPDATE robot_tasks SET status='RUNNING',command_id=?,attempt=attempt+1,error=NULL,result=NULL,updated_at=${now} WHERE id=?`).run(commandId,task.id);
      this.orderUpdate(o.id,'PROCESSING',task.command);
      if(this.config.mode==='ROBODK'){
        this.db.prepare('INSERT INTO simulation_runs(command_id,task_id,request) VALUES (?,?,?)')
          .run(commandId,task.id,JSON.stringify(request));
      }
    });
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
      this.armTimeout(request);
      this.sendGateway('/robot/commands',request).catch(e=>{
        if(this.active?.command_id===commandId)this.finish(request,'FAILED',{},'Gateway 명령 접수 실패: '+e.message);
      });
    }
  }
  armTimeout(request){
    clearTimeout(this.timer);
    this.timer=setTimeout(()=>{
      if(this.active===request)this.finish(request,'FAILED',{},'공정 응답 시간 초과');
    },this.config.taskTimeout);
  }
  async sendGateway(path,payload) {
    if(this.config.mode==='ROBODK')return this.config.simulator.send(payload);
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
  finish(request,status,result={},error=null,faultCode=null) {
    if(this.active?.command_id!==request.command_id)return;
    this.preflight?.stages.clear();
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
      if(status==='FAILED')this.recordFault(request.robot,faultCode||'TASK_FAILED',error,request);
    });
    this.publish(request.order_id);
    if(orderStatus==='PROCESSING')this.kick();
  }
  async stop(id) {
    if(this.config.mode==='ROBODK')throw httpError(409,'장비별 작업 보류를 사용하세요.');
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
    if(this.faultsBlocked())throw httpError(409,'로봇 오류 복구를 먼저 완료해 주세요.');
    transaction(this.db,()=>{
      const target=this.retryTarget(o);
      const failed=target?.scope==='TASK'?target.task:null;
      const mismatched=target?.scope==='PRODUCT_UNIT'?target.task:null;
      if(mismatched){
        this.db.prepare('DELETE FROM robot_holds WHERE robot=?').run(mismatched.robot);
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
    if(this.config.mode!=='MOCK'||!this.config.devFaults)throw httpError(404,'개발용 가상 장애 주입이 비활성화되어 있습니다.');
    const commands=['navigate_shelf','pick','navigate_conveyor','unload','inspect','sort','navigate_standby'];
    if(!commands.includes(body?.command)||!['FAIL','MISMATCH'].includes(body?.type)||(body.type==='MISMATCH'&&body.command!=='inspect'))throw httpError(400,'지원되지 않는 가상 오류');
    this.fault={command:body.command,type:body.type};return {accepted:true,fault:this.fault};
  }
  close(){this.closed=true;clearTimeout(this.recheck);clearTimeout(this.timer);clearTimeout(this.recoveryTimer);this.active=null;}
}
