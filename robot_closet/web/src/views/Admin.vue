<script setup>
import {ref,computed,watch,onMounted,onBeforeUnmount} from 'vue';
import {LayoutDashboard,ShoppingBag,Package,ShoppingCart,Activity,Clock3,CheckCircle2,AlertTriangle,ArrowUpRight,RefreshCw,Search,ArrowLeft,ChevronRight,Truck,ScanLine,Workflow,Power,RotateCcw,PauseCircle,Menu,X,Radio,Box,ClipboardList,Home,VideoOff} from 'lucide-vue-next';
import {api} from '../api.js';
import {useLive} from '../useLive.js';
import {money,number,orderNumber,dateTime,steps,robots as robotNames,progress,statuses} from '../format.js';
import Status from '../components/Status.vue';
import Inspection from '../components/Inspection.vue';
import Readiness from './Readiness.vue';
import Overview from './Overview.vue';
import Inventory from './Inventory.vue';

const orders=ref([]),robotStates=ref([]),products=ref([]),stockError=ref(''),detail=ref(null),selectedId=ref(null);
const robotIds=computed(()=>robotStates.value.map(robot=>robot.robot));
const preflight=ref(null);
const stage=computed(()=>preflight.value?.stage);
const sensorTest=ref('normal');
watch(()=>stage.value?.incident,()=>{sensorTest.value='normal';});
const resumeError=ref(''),sending=ref(false);
async function restartStation(){
  if(!confirm('RoboDK를 다시 열고 저장된 공정 상태를 복원할까요? 진행 중인 동작은 해당 공정의 처음부터 다시 시작합니다.'))return;
  try{await api.restartStation();}
  catch(e){error.value=e.message;}
}
async function resume(){
  if(!stage.value?.paused||sending.value)return;
  sending.value=true;
  resumeError.value='';
  try{await api.resume(stage.value.incident,sensorTest.value);}
  catch(e){resumeError.value=e.message;}
  finally{sending.value=false;}
}
const queue=computed(()=>orders.value.filter(o=>o.status==='PENDING').sort((a,b)=>a.id-b.id));
const firstWaiting=computed(()=>queue.value[0]);
const pages={readiness:{title:'장비 준비 점검',description:'장비별 연결과 작업 준비 상태를 확인합니다. 주문은 네 장비가 모두 준비되면 순서대로 시작합니다.'},overview:{title:'공정 현황',description:'현재 공정의 진행률과 장비 현황을 확인합니다.'},robots:{title:'로봇 작업 상태',description:'장비별 작업, 카메라 영역 및 개별 제어를 확인합니다.'},orders:{title:'주문 관리',description:'주문 상태 집계, 주문 목록과 상품 내역을 확인합니다.'},inventory:{title:'재고 현황',description:'상품별 주문 가능 수량과 재고 부족 여부를 확인합니다.'}};
function readRoute(){const id=location.hash.slice(1);return Object.hasOwn(pages,id)?id:'readiness';}
const robotBusy=ref(null),robotError=ref(''),actionNotice=ref('');
const mode=ref('UNKNOWN'),healthy=ref(false),error=ref(''),detailError=ref(''),actionError=ref(''),loading=ref(true),detailLoading=ref(false),actionBusy=ref(false);
const search=ref(''),filter=ref('ALL'),confirmation=ref(null),mobileNav=ref(false),activeSection=ref(readRoute()),lastSync=ref(null);
let selectedSeq=0,refreshRunning=false,stockSeq=0;
const orderList=computed(()=>orders.value.filter(o=>{
  const matchesFilter=filter.value==='ALL'||(filter.value==='ISSUES'?['ERROR','STOPPED','STOP_REQUESTED'].includes(o.status):o.status===filter.value);
  const terms=[orderNumber(o.id),String(o.id),o.customer_id,...(o.items||[]).map(i=>i.product_name)].join(' ').toLowerCase();
  return matchesFilter&&terms.includes(search.value.toLowerCase().trim());
}));
const stats=computed(()=>({
  total:orders.value.length,
  pending:orders.value.filter(o=>o.status==='PENDING').length,
  processing:orders.value.filter(o=>o.status==='PROCESSING').length,
  completed:orders.value.filter(o=>o.status==='COMPLETED').length,
  issues:orders.value.filter(o=>['ERROR','STOPPED','STOP_REQUESTED'].includes(o.status)).length
}));
const controlDetail=ref(null),controlError=ref('');
const controlOrders=computed(()=>orders.value.filter(o=>['PENDING','PROCESSING','ERROR','STOPPED','STOP_REQUESTED'].includes(o.status)));
const controlOrder=computed(()=>controlOrders.value.find(o=>o.status==='PROCESSING')||controlOrders.value.find(o=>['ERROR','STOPPED','STOP_REQUESTED'].includes(o.status))||controlOrders.value.at(-1));
const controlId=computed(()=>controlOrder.value?.id??null);
const robotBlocked=computed(()=>robotStates.value.some(r=>r.has_device_fault));
const activeTasks=computed(()=>controlDetail.value?.id===controlId.value?controlDetail.value.tasks||[]:[]);
const inspectionResults=computed(()=>activeTasks.value.filter(t=>t.command==='inspect'&&t.result&&Object.hasOwn(t.result,'matched')));
let controlSeq=0;
async function fetchControl(){
  const id=controlId.value,seq=++controlSeq;controlError.value='';
  if(!id){controlDetail.value=null;return;}
  try{const data=await api.orderDetail(id);if(seq===controlSeq&&id===controlId.value&&newer(controlDetail.value?.id===id?controlDetail.value:null,data))controlDetail.value=data;}
  catch(e){if(seq===controlSeq&&id===controlId.value)controlError.value=e.message;}
}
watch(controlId,()=>{controlDetail.value=null;fetchControl();});
function robotDescription(r){
  if(r.status==='HOMING')return '초기 Home 위치로 가상 복귀 중';
  if(r.status==='RESTARTING')return '가상 컨트롤러 재시작 중';
  if(r.status==='ERROR')return steps[r.command]||'장비 오류 발생';
  if(r.status==='STOPPED')return r.held?'작업 할당 정지 · 재처리로 재개':(steps[r.command]||'작업')+' · 관리자 정지';
  return steps[r.command]||'할당된 작업 없음';
}
async function robotAction(robot){
  if(robotBusy.value)return;
  robotBusy.value=robot;robotError.value='';
  try{
    const reply=await api.recoverRobot(robot);
    if(reply.robot)robotStates.value=robotStates.value.map(r=>r.robot===robot?reply.robot:r);
    await refreshAll();
  }catch(e){robotError.value=e.message;await refreshAll();}
  finally{robotBusy.value=null;}
}
const filters=[['ALL','전체'],['PENDING','대기'],['PROCESSING','처리 중'],['COMPLETED','완료'],['ISSUES','오류·정지']];
const icons={turtlebot3:Truck,so101:Workflow,dobot:Box,conveyor:ScanLine};
function setMode(robots){
  robotStates.value=robots;
  if(robots[0]?.mode)mode.value=robots[0].mode;
}
function newer(old,data){return !old||!old.updated_at||!data.updated_at||data.updated_at>=old.updated_at;}
function mergeOrder(data){
  const old=orders.value.find(o=>o.id===data.id);
  if(newer(old,data)){
    orders.value=[data,...orders.value.filter(o=>o.id!==data.id)].sort((a,b)=>b.id-a.id);
  }
  if(data.id===selectedId.value&&data.tasks&&newer(detail.value,data)){detail.value=data;detailLoading.value=false;detailError.value='';}
  if(data.id===controlId.value&&data.tasks&&newer(controlDetail.value?.id===data.id?controlDetail.value:null,data))controlDetail.value=data;
}
function acceptOrderList(list){
  const next=list.map(data=>{
    const old=orders.value.find(o=>o.id===data.id);
    return newer(old,data)?data:old;
  });
  // Retain events received while GET was in flight; DB contains persistent orders.
  for(const item of orders.value)if(!next.some(x=>x.id===item.id))next.push(item);
  orders.value=next.sort((a,b)=>b.id-a.id);
  if(!selectedId.value&&orders.value.length)selectOrder(orders.value[0].id);
}
const frame=ref(''),recent=ref([]);
let expiry;
function remember(records){
  const entries=new Map([...recent.value,...records].map(row=>[row.command_id,row]));
  recent.value=[...entries.values()].sort((a,b)=>b.time-a.time).slice(0,12);
}
async function syncInspections(){
  try{remember(await api.inspections());}catch{ /* 다음 연결에서 동기화 */ }
}
const livePath=ref('/ws/admin');
const {connected}=useLive(livePath,msg=>{
  if(msg.type==='PREFLIGHT'){
    preflight.value=msg.data;
    lastSync.value=new Date().toISOString();
    return;
  }
  if(msg.type==='CAMERA_FRAME'){
    frame.value=msg.data;
    clearTimeout(expiry);
    expiry=setTimeout(()=>{frame.value='';},3500);
    return;
  }
  if(msg.type==='CAMERA_OFFLINE')frame.value='';
  if(msg.type==='INSPECTION')remember([msg.data]);
  lastSync.value=new Date().toISOString();
  if(msg.type==='ORDER_UPDATED'&&msg.data?.id){const isNew=!orders.value.some(o=>o.id===msg.data.id);mergeOrder(msg.data);if(!selectedId.value)selectOrder(msg.data.id);if(isNew)refreshStock();}
  if(msg.type==='ROBOTS_UPDATED'&&Array.isArray(msg.data))setMode(msg.data);
},()=>{refreshAll();syncInspections();});
async function refreshStock(){
  const seq=++stockSeq;
  try{const data=await api.products();if(seq===stockSeq){products.value=data.products||[];stockError.value='';}}
  catch(e){if(seq===stockSeq)stockError.value=e.message;}
}
async function refreshAll(){
  if(refreshRunning)return;
  refreshRunning=true;
  error.value='';
  try{
    const [health,list,state]=await Promise.all([api.health(),api.orders(),api.robots(),refreshStock()]);
    healthy.value=health.status==='ok';mode.value=health.robot_mode;
    acceptOrderList(list.orders||[]);setMode(state.robots||[]);lastSync.value=new Date().toISOString();
    if(selectedId.value)await fetchDetail(selectedId.value);
    if(activeSection.value==='robots')await fetchControl();
  }catch(e){healthy.value=false;error.value=e.message;}
  finally{loading.value=false;refreshRunning=false;}
}
async function fetchDetail(id){
  const seq=selectedSeq;
  try{
    const data=await api.orderDetail(id);
    if(seq===selectedSeq&&id===selectedId.value)mergeOrder(data);
  }catch(e){if(seq===selectedSeq)detailError.value=e.message;}
  finally{if(seq===selectedSeq)detailLoading.value=false;}
}
function selectOrder(id){
  selectedSeq++;selectedId.value=id;detail.value=null;detailError.value='';actionError.value='';confirmation.value=null;detailLoading.value=true;
  fetchDetail(id);
}
function requestAction(kind,r){
  if(actionBusy.value||!healthy.value||(kind==='retry'&&!r.can_retry))return;
  confirmation.value={kind,robot:r.robot,id:r.order_id,task_id:r.task_id,command_id:r.command_id,command:r.command,scope:r.retry_scope,status:r.status,held:r.held,deviceFault:r.has_device_fault};
  actionError.value='';actionNotice.value='';
}
async function confirmAction(){
  const pending=confirmation.value;
  if(!pending||actionBusy.value)return;
  const r=robotStates.value.find(x=>x.robot===pending.robot);
  if(!r||r.order_id!==pending.id||r.task_id!==pending.task_id||r.command_id!==pending.command_id||r.status!==pending.status||(pending.kind==='retry'&&!r.can_retry)){
    confirmation.value=null;actionError.value='대상 로봇의 작업이 변경되었습니다. 다시 확인해 주세요.';return;
  }
  actionBusy.value=true;confirmation.value=null;actionError.value='';
  try{
    const body={order_id:pending.id,task_id:pending.task_id,command_id:pending.command_id};
    const updated=await (pending.kind==='stop'?api.stopRobot(pending.robot,body):api.retryRobot(pending.robot,body));
    if(updated.order)mergeOrder(updated.order);
    actionNotice.value=robotNames[pending.robot]+' · '+updated.message;
    await refreshAll();
  }catch(e){actionError.value=e.message;await refreshAll();}
  finally{actionBusy.value=false;}
}
function syncRoute(){activeSection.value=readRoute();if(activeSection.value==='robots')fetchControl();mobileNav.value=false;confirmation.value=null;document.title=pages[activeSection.value].title+' | Smart Store 관리자';window.scrollTo(0,0);}
function jump(id){if(!Object.hasOwn(pages,id))return;if(location.hash!=='#'+id)location.hash=id;syncRoute();}
function openOrder(id){selectOrder(id);filter.value='ALL';search.value='';jump('orders');}
let poll;
onMounted(()=>{
  if(!Object.hasOwn(pages,location.hash.slice(1)))history.replaceState(null,'','#readiness');
  syncInspections();syncRoute();window.addEventListener('hashchange',syncRoute);refreshAll();
  // Use REST on disconnection plus periodic health check to avoid stale mode or data.
  let tick=0;poll=setInterval(()=>{tick++;if(!connected.value||!healthy.value||tick%5===0)refreshAll();},2000);
});
onBeforeUnmount(()=>{clearTimeout(expiry);clearInterval(poll);window.removeEventListener('hashchange',syncRoute);});
</script>
<template>
  <div class="admin-shell">
    <aside class="admin-sidebar" :class="{open:mobileNav}">
      <a href="/admin" class="brand admin-brand"><span class="brand-icon"><ShoppingBag :size="21"/></span><span>smart<span class="brand-accent">store</span><small>관리자 콘솔</small></span></a>
      <button v-if="mobileNav" class="icon-btn sidebar-close mobile-only" aria-label="메뉴 닫기" @click="mobileNav=false"><X :size="21"/></button><nav aria-label="관리자 메뉴">
        <button class="sidebar-link" :class="{selected:activeSection==='readiness'}" @click="jump('readiness')"><Radio :size="18"/> 장비 준비 점검</button>
        <button v-if="mode==='ROBODK'" class="sidebar-link" :class="{selected:activeSection==='overview'}" :aria-current="activeSection==='overview'?'page':undefined" @click="jump('overview')"><LayoutDashboard :size="18"/> 공정 현황</button>
        <button v-if="mode==='ROBODK'" class="sidebar-link" :class="{selected:activeSection==='robots'}" :aria-current="activeSection==='robots'?'page':undefined" @click="jump('robots')"><Activity :size="18"/> 로봇 작업 상태</button>
        <button v-if="mode==='ROBODK'" class="sidebar-link" :class="{selected:activeSection==='orders'}" :aria-current="activeSection==='orders'?'page':undefined" @click="jump('orders')"><ClipboardList :size="18"/> 주문 관리</button>
        <button v-if="mode==='ROBODK'" class="sidebar-link" :class="{selected:activeSection==='inventory'}" :aria-current="activeSection==='inventory'?'page':undefined" @click="jump('inventory')"><Package :size="18"/> 재고 현황</button>
      </nav>
      <div class="sidebar-bottom"><span class="sidebar-mode"><span class="status-dot"></span>{{mode==='ROBODK'?'RoboDK 시뮬레이션':'통신 점검 모드'}}</span></div>
    </aside>
    <div class="admin-main">
      <header class="admin-header">
        <div class="admin-header-title"><button class="icon-btn mobile-only" aria-label="메뉴 열기" @click="mobileNav=!mobileNav"><Menu/></button><span>운영 관리</span><ChevronRight :size="14"/><b>{{pages[activeSection].title}}</b></div>
        <div class="admin-header-actions"><span class="live-indicator" :class="{online:healthy&&connected}"><span></span>{{healthy?(connected?'실시간 연결':'REST 조회'):'서버 확인 필요'}}</span><button class="btn btn-outline btn-small" @click="refreshAll" aria-label="새로고침"><RefreshCw :size="15"/> 새로고침</button></div>
      </header>
      <main class="admin-content">
        <section class="admin-heading"><div><h1>{{pages[activeSection].title}}</h1><p>{{pages[activeSection].description}}</p></div><span class="muted small-text">마지막 갱신: {{dateTime(lastSync)}}</span></section>
        <div v-if="error" class="error-panel" role="alert"><AlertTriangle :size="20"/><span>{{error}}</span><button class="btn btn-outline" @click="refreshAll">다시 연결</button></div>
        <section v-if="preflight?.station" class="station-bar">
          <span>RoboDK · {{connected?({READY:'연결됨',STARTING:'저장된 상태 복원 중',OFFLINE:'연결 끊김'})[preflight.station]:'서버 재연결 중'}}</span>
          <button class="btn btn-outline btn-small" :disabled="!connected||preflight.station==='STARTING'" @click="restartStation">RoboDK 재시작</button>
        </section>
        <section v-if="stage"  class="stage-panel" :class="{interrupted:stage.paused}" role="status">
          <div>
            <strong>{{orderNumber(stage.orderId)}} · {{steps[stage.command]}} · {{robotNames[stage.robot]}}</strong>
            <p v-if="stage.paused">{{stage.confirmed?'공정 중단':'정지 확인 중'}} · {{stage.reason}} · {{new Date(stage.since).toLocaleTimeString('ko-KR')}}</p>
            <p v-else>{{stage.phase==='MOVING'?'시뮬레이션 진행 중':stage.phase==='STAGE_START'?'시작 응답 대기':'완료 응답 대기'}}</p>
            <small v-if="stage.restored&&stage.phase!=='STAGE_DONE'">저장된 위치를 복원한 뒤 중단된 공정의 처음부터 다시 시작합니다. 완료된 공정은 유지됩니다.</small>
            <small v-else-if="stage.paused">{{stage.phase==='STAGE_DONE'?'동작은 끝났습니다. 완료 신호만 다시 보냅니다.':'연결 복구 후 네 장비를 확인하고 현재 공정부터 이어갑니다.'}}</small>
            <p v-if="stage.paused&&resumeError">{{resumeError}}</p>
          </div>
          <label v-if="stage.paused" class="sensor">가상 측정 조건
            <select v-model="sensorTest" :disabled="stage.checking" aria-label="가상 측정 조건">
              <option value="normal">RoboDK 현재 상태</option>
              <option value="product">상품 위치 오차 +50 mm</option>
              <option value="robot">Dobot 관절 오차 +10°</option>
              <option value="missing">측정값 누락</option>
            </select>
            <small>허용 오차 5 mm · 2°</small>
          </label>
          <button v-if="stage.paused" class="btn btn-primary"  :disabled="!connected||preflight.station!=='READY'||sending||stage.checking||!stage.confirmed" @click="resume">{{stage.checking?'장비 확인 중':stage.restored?'점검 후 공정 복구':'점검 후 재개'}}</button>
          <button v-if="stage.paused&&activeSection!=='readiness'" class="btn btn-outline" @click="jump('readiness')">장비 점검 보기</button>
        </section>
        <section v-if="firstWaiting"  class="queue-notice" role="status">
          <div>
            <strong>주문 대기 {{queue.length}}건 · {{orderNumber(firstWaiting.id)}}</strong>
            <p>{{firstWaiting.wait_reason || '앞선 작업이 끝나면 장비 준비 상태를 확인합니다.'}}</p>
            <small v-if="firstWaiting.wait_reason">준비가 안 되면 5초 후 다시 확인합니다. 모두 준비되면 자동으로 시작합니다.</small>
          </div>
          <button class="btn btn-outline btn-small" @click="activeSection==='readiness'?openOrder(firstWaiting.id):jump('readiness')">
            {{activeSection==='readiness'?'대기 주문 보기':'장비 점검 보기'}}
          </button>
        </section>
        <Inspection v-if="['overview','robots'].includes(activeSection)" :frame="connected?frame:''" :records="recent" :active="controlOrder"/>
        <Readiness v-if="activeSection==='readiness'" :data="preflight" :online="connected"/>
        <Overview v-else-if="activeSection==='overview'" :orders="orders" :robots="robotStates" :healthy="healthy" :loading="loading" @navigate="jump" @open-order="openOrder"/>
        <Inventory v-else-if="activeSection==='inventory'" :products="products" :stock-error="stockError" :loading="loading"/>
        <section v-else-if="activeSection==='robots'" id="page-robots" class="admin-section page-section">
          <div class="section-row"><p class="muted small-text">Back이 추적한 작업 상태 · 실제 장비의 안전 상태와 별개</p><span class="mode-tag">{{mode}}</span></div>
          <div id="camera-common"></div>
          <div v-if="robotBlocked" class="queue-warning" role="status"><AlertTriangle :size="18"/><span>로봇 오류 또는 복구 중입니다. {{mode==='MOCK'?'모든 장비가 복구되면 실패한 공정부터 자동 재개합니다.':'RoboDK 창과 실행 로그를 확인해 주세요.'}}</span></div>
          <p class="operation-safety"><AlertTriangle :size="16"/> 보류한 장비는 현재 동작까지 마치고 다음 작업을 기다립니다. 재처리를 누르면 작업을 이어갑니다.</p>
          <div v-if="actionNotice" class="robot-action-notice" role="status">{{actionNotice}}</div>
          <div v-if="robotError||actionError" class="inline-error" role="alert">{{robotError||actionError}}</div>
          <div v-if="loading" class="empty-state compact">로봇 상태를 불러오는 중입니다.</div>
          <div v-else-if="!robotStates.length" class="empty-state compact">로봇 상태가 없습니다.</div>
          <div v-else class="robot-grid">
            <article v-for="r in robotStates" :key="r.robot" :data-robot="r.robot" class="robot-card" :class="{'robot-fault':r.status==='ERROR','robot-recovering':['HOMING','RESTARTING'].includes(r.status)}">
              <div class="robot-top"><span class="robot-icon"><component :is="icons[r.robot]||Package" :size="23"/></span><Status :value="r.status"/></div>
              <h3>{{robotNames[r.robot]||r.robot}}</h3><p>{{robotDescription(r)}}</p>
              <div v-if="r.status==='ERROR'" class="robot-error-detail"><AlertTriangle :size="17"/><div><strong>{{r.error||'작업 오류'}}</strong><small v-if="r.fault_code">{{r.fault_code}}</small><small v-if="r.has_device_fault&&mode==='MOCK'">오류로 가상 작업 자동 정지</small></div></div>
              <div v-else-if="['HOMING','RESTARTING'].includes(r.status)" class="robot-recovery-detail" aria-live="polite"><RefreshCw :size="17" class="recovery-spin"/><div><strong>{{r.status==='HOMING'?'Home 복귀 중':'재시작 중'}}</strong><small>{{r.order_id?'복구 후 실패한 공정 자동 재개':'가상 장비 복구 절차 진행 중'}}</small></div></div>
              <div v-else-if="r.recovered_at&&r.status==='IDLE'" class="robot-recovered-detail"><CheckCircle2 :size="17"/><span>가상 복구 완료 · 대기</span></div>
              <div class="robot-footer"><span>{{r.connection_status==='SIMULATED'?'가상 장비':'연결 미검증'}}</span><span>{{r.order_id?orderNumber(r.order_id):'—'}}</span></div>
              <div v-if="mode==='MOCK'&&r.has_device_fault" class="robot-fault-action">
                <button v-if="r.status==='ERROR'&&r.has_device_fault" class="btn btn-primary" :disabled="!healthy||!r.can_recover||!!robotBusy||actionBusy" @click="robotAction(r.robot)" :aria-label="robotNames[r.robot]+' Home 복귀 후 재시작'"><Home :size="15"/> Home 복귀 후 재시작</button>
                <button v-else-if="['HOMING','RESTARTING'].includes(r.status)" class="btn btn-outline" disabled><RefreshCw :size="15"/> 복구 중</button>
              </div>
              <div v-else-if="r.has_device_fault" class="muted small-text real-recovery-note">시뮬레이터를 다시 시작해 주세요.</div>
              <div class="robot-action-buttons robot-control-actions">
                <button class="btn btn-danger-outline" :disabled="!healthy||actionBusy" @click="requestAction('stop',r)" :aria-label="robotNames[r.robot]+' 작업 보류'"><PauseCircle :size="15"/> 작업 보류</button>
                <button class="btn btn-primary" :disabled="!healthy||actionBusy||!r.can_retry" @click="requestAction('retry',r)" :aria-label="robotNames[r.robot]+' 재처리'"><RotateCcw :size="15"/> 재처리</button>
              </div>
              <p v-if="r.retry_scope==='PRODUCT_UNIT'" class="muted small-text">{{r.can_retry?'검수 불일치: 해당 상품 1개를 처음부터 가상 재처리합니다.':'검수 불일치: 작업 보류를 확인한 뒤 해당 상품을 재처리하세요.'}}</p>
            </article>
          </div>
          <section class="panel operation-panel" aria-label="공정 진단">
            <div class="overview-panel-head"><div><h2>공정 진단</h2><p class="muted small-text">진행 중 또는 정지·오류 주문의 검수 및 작업 순서</p></div></div>
            <div v-if="controlOrder" class="operation-current"><strong>{{orderNumber(controlOrder.id)}}</strong><Status :value="controlOrder.status"/><span>{{steps[controlOrder.current_step]||'작업 대기'}}</span></div>
            <p v-else class="muted small-text">진단할 주문이 없습니다.</p>
            <p v-if="controlOrder?.error" class="inline-error">{{controlOrder.error}}</p>
            <p v-if="controlError" class="inline-error">{{controlError}}</p>
            <div v-if="controlOrder" class="operation-diagnostics">
              <div><div class="detail-subtitle">ArUco 검수 결과</div><p v-if="!inspectionResults.length" class="muted small-text">아직 검수 결과가 없습니다.</p>
                <article v-for="check in inspectionResults" :key="check.id" class="inspection-row" :class="check.result.matched?'match':'mismatch'"><component :is="check.result.matched?CheckCircle2:AlertTriangle" :size="18"/><div><strong>{{check.result.matched?'상품 일치':'상품 불일치'}}</strong><small>기대 ID {{check.result.expected_marker_id}} · 검출 ID {{check.result.detected_marker_id??'미검출'}}</small></div></article>
              </div>
              <div><div class="detail-subtitle">작업 순서 <span class="muted">{{activeTasks.length}}</span></div><div class="task-list">
                <article v-for="t in activeTasks" :key="t.id" class="task-row" :class="{'task-active':t.status==='RUNNING'}"><span class="task-indicator" :class="t.status.toLowerCase()">{{t.seq}}</span><div class="task-content"><b>{{steps[t.command]||t.command}}</b><small>{{robotNames[t.robot]||t.robot}}</small><small v-if="t.error" class="danger-text">{{t.error}}</small></div><Status :value="t.status"/></article>
              </div></div>
            </div>
          </section>
        </section>
        <section v-else id="page-orders" class="admin-section page-section">
        <div class="stat-grid">
          <div class="stat-card"><div class="stat-top"><span>전체 주문</span><span class="stat-icon"><ShoppingCart :size="19"/></span></div><strong>{{number(stats.total)}}<small>건</small></strong></div>
          <div class="stat-card"><div class="stat-top"><span>대기</span><span class="stat-icon neutral"><Clock3 :size="19"/></span></div><strong>{{number(stats.pending)}}<small>건</small></strong></div>
          <div class="stat-card"><div class="stat-top"><span>처리 중</span><span class="stat-icon blue"><Activity :size="19"/></span></div><strong>{{number(stats.processing)}}<small>건</small></strong></div>
          <div class="stat-card"><div class="stat-top"><span>완료</span><span class="stat-icon green"><CheckCircle2 :size="19"/></span></div><strong>{{number(stats.completed)}}<small>건</small></strong></div>
          <div class="stat-card"><div class="stat-top"><span>오류·정지</span><span class="stat-icon amber"><AlertTriangle :size="19"/></span></div><strong>{{number(stats.issues)}}<small>건</small></strong></div>
        </div>


          <div v-if="stats.issues" class="queue-warning"><AlertTriangle :size="18"/><span>오류 또는 정지된 주문으로 인해 작업 대기열이 일시 정지될 수 있습니다.</span></div>
          <div class="orders-grid">
            <section class="panel order-list-panel">
              <div class="order-list-head"><h3>주문 목록 <span class="muted">{{orderList.length}}</span></h3><label class="search-field"><Search :size="16"/><input v-model="search" aria-label="주문 검색" placeholder="주문 번호 또는 상품 검색"/></label></div>
              <div class="order-filters" role="group" aria-label="주문 상태 필터"><button v-for="f in filters" :key="f[0]" :class="{selected:filter===f[0]}" @click="filter=f[0]">{{f[1]}}</button></div>
              <div class="order-table-wrap"><table class="order-table"><thead><tr><th>주문 번호</th><th>상품</th><th>상태</th><th>금액</th></tr></thead><tbody>
                <tr v-for="o in orderList" :key="o.id" :class="{selected:o.id===selectedId}" @click="selectOrder(o.id)">
                  <td><button class="order-id-button" @click.stop="selectOrder(o.id)">{{orderNumber(o.id)}}</button><small>{{dateTime(o.created_at)}}</small></td>
                  <td><span>{{o.items?.[0]?.product_name||'—'}}</span><small>{{o.progress.total_units}}개</small></td><td><strong v-if="stage?.paused&&stage.orderId===o.id">공정 중단</strong><Status v-else :value="o.status"/><small v-if="o.status==='PENDING'">{{o.wait_reason?'장비 준비 대기':'순서 대기'}}</small></td><td class="money-cell">{{money(o.total_price)}}</td>
                </tr>
              </tbody></table><div v-if="!orderList.length" class="empty-state compact"><ClipboardList :size="32"/><p>{{loading?'불러오는 중입니다.':'표시할 주문이 없습니다.'}}</p></div></div>
            </section>
            <section class="panel order-detail-panel">
              <div v-if="detailError" class="inline-error">{{detailError}}</div>
              <div v-if="!detail" class="empty-state"><ClipboardList :size="36"/><p>{{detailLoading?'주문 상세를 불러오는 중입니다.':'주문을 선택해 주세요.'}}</p></div>
              <template v-else>
                <div class="order-detail-head"><div><span class="overline">주문 상세</span><h2>{{orderNumber(detail.id)}}</h2><p class="muted small-text">{{dateTime(detail.created_at)}}</p></div><Status :value="detail.status"/></div>
                <div v-if="detail.ondo" class="queue-notice">
                  <div>
                    <b>온도옷장 · {{detail.ondo.forecast.city}} · {{detail.ondo.place}}</b>
                    <p>{{detail.ondo.forecast.input.sky}} · 기온 {{detail.ondo.forecast.input.temp_c}}°C · 체감 {{detail.ondo.forecast.input.feels_like_c}}°C</p>
                    <small>{{detail.ondo.offer.reason}}</small>
                  </div>
                </div>
                <p v-if="detail.wait_reason"  class="queue-notice">{{detail.wait_reason}}</p>
                <p v-if="detail.error"  class="inline-error" role="alert"><AlertTriangle :size="17"/>{{detail.error}}</p>
                <div class="order-quantity-summary"><span>정상 출고 수량</span><strong>{{detail.progress.completed_units}} / {{detail.progress.total_units}}개</strong></div>
                <div class="detail-subtitle">주문 상품</div>
                <div v-for="i in detail.items" :key="i.id" class="detail-item"><span>{{i.product_name}} × {{i.quantity}}<small>마커 ID {{i.marker_id}}</small></span><strong>{{money(i.quantity*i.unit_price)}}</strong></div>
                <div class="detail-total"><b>합계</b><strong>{{money(detail.total_price)}}</strong></div>
              </template>
            </section>
          </div>
        </section>
      </main>
    </div>
    <div v-if="confirmation" class="modal-backdrop" @click.self="confirmation=null">
      <section class="confirm-modal" role="alertdialog" aria-modal="true" :aria-label="confirmation.kind==='stop'?'작업 보류 확인':'재처리 확인'"><button class="icon-btn modal-close" aria-label="닫기" @click="confirmation=null"><X :size="20"/></button><span class="modal-icon"><component :is="confirmation.kind==='stop'?PauseCircle:RotateCcw" :size="25"/></span><h2>{{robotNames[confirmation.robot]}} {{confirmation.kind==='stop'?'작업 보류':'재처리'}}</h2><p v-if="confirmation.id">{{orderNumber(confirmation.id)}} · {{steps[confirmation.command]||confirmation.command}}</p><p v-else>현재 할당된 작업 없음</p><p>{{confirmation.kind==='stop'?'진행 중인 동작을 마친 뒤 이 장비의 다음 작업을 보류합니다.':confirmation.scope==='PRODUCT_UNIT'?'검수 불일치로 배출된 상품 1개는 처음부터 가상 재처리합니다. 다른 상품은 반복하지 않습니다.':confirmation.deviceFault?'장비 오류는 Home 복귀 후 재시작이 필요합니다.':confirmation.held?'해당 로봇의 작업 할당을 다시 허용합니다.':confirmation.scope==='TASK'?'정지된 공정만 재등록합니다. 완료된 공정은 유지합니다.':'재처리 대상이 있는지 확인합니다. 실행 중인 작업은 중복 실행하지 않습니다.'}}</p><div class="modal-actions"><button class="btn btn-outline" @click="confirmation=null">취소</button><button class="btn" :class="confirmation.kind==='stop'?'btn-danger':'btn-primary'" @click="confirmAction">{{confirmation.kind==='stop'?'보류 확인':'재처리 확인'}}</button></div></section>
    </div>
  </div>
</template>
<style scoped>
.sensor{display:grid;gap:4px;font-size:13px}.sensor select{background:white;border:1px solid #c7d8ce;border-radius:6px;padding:8px;color:#24483d}
.station-bar{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px;color:#38534c;font-size:14px}
.stage-panel{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:16px 20px;border:1px solid #b6dfd2;border-radius:14px;background:#eefaf6;color:#125640;margin-bottom:18px;line-height:1.55}
.stage-panel div{flex:1;min-width:200px}
.stage-panel p{margin:3px 0;font-size:15px}
.stage-panel.interrupted{background:#fff3ed;border-color:#f2baa5;color:#96371c}
.queue-notice{display:flex;gap:12px;align-items:center;justify-content:space-between;flex-wrap:wrap;background:#fffbeb;color:#85410e;border:1px solid #f2d298;border-radius:14px;padding:16px 20px;margin:0 0 18px;line-height:1.55}
.queue-notice p{font-size:15px;margin:3px 0}
.queue-notice small{color:#81552b}
</style>
