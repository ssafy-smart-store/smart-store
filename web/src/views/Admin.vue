<script setup>
import {ref,computed,onMounted,onBeforeUnmount} from 'vue';
import {LayoutDashboard,ShoppingBag,Package,ShoppingCart,Activity,Clock3,CheckCircle2,AlertTriangle,ArrowUpRight,RefreshCw,Search,ArrowLeft,ChevronRight,Truck,ScanLine,Workflow,Power,RotateCcw,PauseCircle,Menu,X,Radio,Box,ClipboardList} from 'lucide-vue-next';
import {api} from '../api.js';
import {useLive} from '../useLive.js';
import {money,number,orderNumber,dateTime,steps,robots as robotNames,progress} from '../format.js';
import Status from '../components/Status.vue';

const orders=ref([]),robotStates=ref([]),detail=ref(null),selectedId=ref(null);
const mode=ref('UNKNOWN'),healthy=ref(false),error=ref(''),detailError=ref(''),actionError=ref(''),loading=ref(true),detailLoading=ref(false),actionBusy=ref(false);
const search=ref(''),filter=ref('ALL'),confirmation=ref(null),mobileNav=ref(false),activeSection=ref('overview'),lastSync=ref(null);
let selectedSeq=0,refreshRunning=false;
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
const activeTasks=computed(()=>detail.value?.tasks||[]);
const inspectionResults=computed(()=>activeTasks.value.filter(t=>t.command==='inspect'&&t.result&&Object.hasOwn(t.result,'matched')));
const canStop=computed(()=>healthy.value&&['PENDING','PROCESSING'].includes(detail.value?.status));
const canRetry=computed(()=>healthy.value&&mode.value==='MOCK'&&['ERROR','STOPPED'].includes(detail.value?.status));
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
const livePath=ref('/ws/admin');
const {connected}=useLive(livePath,msg=>{
  lastSync.value=new Date().toISOString();
  if(msg.type==='ORDER_UPDATED'&&msg.data?.id){mergeOrder(msg.data);if(!selectedId.value)selectOrder(msg.data.id);}
  if(msg.type==='ROBOTS_UPDATED'&&Array.isArray(msg.data))setMode(msg.data);
},()=>refreshAll());
async function refreshAll(){
  if(refreshRunning)return;
  refreshRunning=true;
  error.value='';
  try{
    const [health,list,state]=await Promise.all([api.health(),api.orders(),api.robots()]);
    healthy.value=health.status==='ok';mode.value=health.robot_mode;
    acceptOrderList(list.orders||[]);setMode(state.robots||[]);lastSync.value=new Date().toISOString();
    if(selectedId.value)await fetchDetail(selectedId.value);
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
function requestAction(kind){
  if(actionBusy.value)return;
  confirmation.value={kind,id:detail.value.id};
  actionError.value='';
}
async function confirmAction(){
  const pending=confirmation.value;
  if(!pending||actionBusy.value)return;
  actionBusy.value=true;confirmation.value=null;actionError.value='';
  try{
    const updated=await (pending.kind==='stop'?api.stop(pending.id):api.retry(pending.id));
    mergeOrder(updated);await refreshAll();
  }catch(e){actionError.value=e.message;await refreshAll();}
  finally{actionBusy.value=false;}
}
function jump(id){activeSection.value=id;document.getElementById(id)?.scrollIntoView({behavior:'smooth',block:'start'});mobileNav.value=false;}
let poll;
onMounted(()=>{
  refreshAll();
  // Use REST on disconnection plus periodic health check to avoid stale mode or data.
  let tick=0;poll=setInterval(()=>{tick++;if(!connected.value||!healthy.value||tick%5===0)refreshAll();},2000);
});
onBeforeUnmount(()=>clearInterval(poll));
</script>
<template>
  <div class="admin-shell">
    <aside class="admin-sidebar" :class="{open:mobileNav}">
      <a href="/admin" class="brand admin-brand"><span class="brand-icon"><ShoppingBag :size="21"/></span><span>smart<span class="brand-accent">store</span><small>관리자 콘솔</small></span></a>
      <button v-if="mobileNav" class="icon-btn sidebar-close mobile-only" aria-label="메뉴 닫기" @click="mobileNav=false"><X :size="21"/></button><nav aria-label="관리자 메뉴">
        <button class="sidebar-link" :class="{selected:activeSection==='overview'}" @click="jump('overview')"><LayoutDashboard :size="18"/> 공정 현황</button>
        <button class="sidebar-link" :class="{selected:activeSection==='robots'}" @click="jump('robots')"><Activity :size="18"/> 로봇 작업 상태</button>
        <button class="sidebar-link" :class="{selected:activeSection==='orders'}" @click="jump('orders')"><ClipboardList :size="18"/> 주문 관리</button>
      </nav>
      <div class="sidebar-bottom"><span class="sidebar-mode"><span class="status-dot"></span>{{mode==='MOCK'?'MOCK 시뮬레이션':mode==='REAL'?'REAL 연동 모드':'서버 확인 중'}}</span><a href="/" class="sidebar-link"><ArrowLeft :size="18"/> 고객 화면으로 <ArrowUpRight :size="13"/></a></div>
    </aside>
    <div class="admin-main">
      <header class="admin-header">
        <div class="admin-header-title"><button class="icon-btn mobile-only" aria-label="메뉴 열기" @click="mobileNav=!mobileNav"><Menu/></button><span>운영 관리</span><ChevronRight :size="14"/><b>공정 현황</b></div>
        <div class="admin-header-actions"><span class="live-indicator" :class="{online:healthy&&connected}"><span></span>{{healthy?(connected?'실시간 연결':'REST 조회'):'서버 확인 필요'}}</span><button class="btn btn-outline btn-small" @click="refreshAll" aria-label="새로고침"><RefreshCw :size="15"/> 새로고침</button></div>
      </header>
      <main class="admin-content">
        <section id="overview" class="admin-heading"><div><h1>공정 현황</h1><p>주문부터 출고까지 로봇의 작업 상태를 확인합니다.</p></div><span class="muted small-text">마지막 갱신: {{dateTime(lastSync)}}</span></section>
        <div v-if="error" class="error-panel" role="alert"><AlertTriangle :size="20"/><span>{{error}}</span><button class="btn btn-outline" @click="refreshAll">다시 연결</button></div>
        <div class="stat-grid">
          <div class="stat-card"><div class="stat-top"><span>전체 주문</span><span class="stat-icon"><ShoppingCart :size="19"/></span></div><strong>{{number(stats.total)}}<small>건</small></strong></div>
          <div class="stat-card"><div class="stat-top"><span>대기</span><span class="stat-icon neutral"><Clock3 :size="19"/></span></div><strong>{{number(stats.pending)}}<small>건</small></strong></div>
          <div class="stat-card"><div class="stat-top"><span>처리 중</span><span class="stat-icon blue"><Activity :size="19"/></span></div><strong>{{number(stats.processing)}}<small>건</small></strong></div>
          <div class="stat-card"><div class="stat-top"><span>완료</span><span class="stat-icon green"><CheckCircle2 :size="19"/></span></div><strong>{{number(stats.completed)}}<small>건</small></strong></div>
          <div class="stat-card"><div class="stat-top"><span>오류·정지</span><span class="stat-icon amber"><AlertTriangle :size="19"/></span></div><strong>{{number(stats.issues)}}<small>건</small></strong></div>
        </div>
        <section id="robots" class="admin-section">
          <div class="section-row"><div><h2>로봇 작업 상태</h2><p class="muted small-text">Back이 추적한 작업 상태 · 실제 장비의 안전 상태와 별개</p></div><span class="mode-tag">{{mode}}</span></div>
          <div v-if="loading" class="empty-state compact">로봇 상태를 불러오는 중입니다.</div>
          <div v-else-if="!robotStates.length" class="empty-state compact">로봇 상태가 없습니다.</div>
          <div v-else class="robot-grid">
            <article v-for="r in robotStates" :key="r.robot" class="robot-card" :class="{working:r.status==='RUNNING'}">
              <div class="robot-top"><span class="robot-icon"><component :is="icons[r.robot]||Package" :size="23"/></span><Status :value="r.status"/></div>
              <h3>{{robotNames[r.robot]||r.robot}}</h3><p>{{steps[r.command]||'할당된 작업 없음'}}</p>
              <div class="robot-footer"><span>{{r.connection_status==='SIMULATED'?'가상 장비':'연결 미검증'}}</span><span>{{r.order_id?orderNumber(r.order_id):'—'}}</span></div>
            </article>
          </div>
        </section>
        <section id="orders" class="admin-section">
          <div class="section-row"><div><h2>주문 관리</h2><p class="muted small-text">목록에서 주문을 선택하면 작업 상세와 검수 결과를 확인할 수 있습니다.</p></div></div>
          <div v-if="stats.issues" class="queue-warning"><AlertTriangle :size="18"/><span>오류 또는 정지된 주문으로 인해 작업 대기열이 일시 정지될 수 있습니다.</span></div>
          <div class="orders-grid">
            <section class="panel order-list-panel">
              <div class="order-list-head"><h3>주문 목록 <span class="muted">{{orderList.length}}</span></h3><label class="search-field"><Search :size="16"/><input v-model="search" aria-label="주문 검색" placeholder="주문 번호 또는 상품 검색"/></label></div>
              <div class="order-filters" role="group" aria-label="주문 상태 필터"><button v-for="f in filters" :key="f[0]" :class="{selected:filter===f[0]}" @click="filter=f[0]">{{f[1]}}</button></div>
              <div class="order-table-wrap"><table class="order-table"><thead><tr><th>주문 번호</th><th>상품</th><th>상태</th><th>금액</th></tr></thead><tbody>
                <tr v-for="o in orderList" :key="o.id" :class="{selected:o.id===selectedId}" @click="selectOrder(o.id)">
                  <td><button class="order-id-button" @click.stop="selectOrder(o.id)">{{orderNumber(o.id)}}</button><small>{{dateTime(o.created_at)}}</small></td>
                  <td><span>{{o.items?.[0]?.product_name||'—'}}</span><small>{{o.progress.total_units}}개</small></td><td><Status :value="o.status"/></td><td class="money-cell">{{money(o.total_price)}}</td>
                </tr>
              </tbody></table><div v-if="!orderList.length" class="empty-state compact"><ClipboardList :size="32"/><p>{{loading?'불러오는 중입니다.':'표시할 주문이 없습니다.'}}</p></div></div>
            </section>
            <section class="panel order-detail-panel">
              <div v-if="detailError" class="inline-error">{{detailError}}</div>
              <div v-if="!detail" class="empty-state"><ClipboardList :size="36"/><p>{{detailLoading?'주문 상세를 불러오는 중입니다.':'주문을 선택해 주세요.'}}</p></div>
              <template v-else>
                <div class="order-detail-head"><div><span class="overline">주문 상세</span><h2>{{orderNumber(detail.id)}}</h2><p class="muted small-text">{{dateTime(detail.created_at)}}</p></div><Status :value="detail.status"/></div>
                <p v-if="detail.error" class="inline-error" role="alert"><AlertTriangle :size="17"/>{{detail.error}}</p>
                <div class="progress-block"><div class="progress-label"><div><h3>{{steps[detail.current_step]||'작업 대기'}}</h3><span class="muted small-text">정상 출고 {{detail.progress.completed_units}}/{{detail.progress.total_units}}개</span></div><strong>{{progress(detail)}}%</strong></div><div class="progress-rail"><div :style="{width:progress(detail)+'%'}"></div></div><span class="muted small-text">{{detail.progress.completed_tasks}}/{{detail.progress.total_tasks}}단계 완료</span></div>
                <div class="detail-subtitle">주문 상품</div>
                <div v-for="i in detail.items" :key="i.id" class="detail-item"><span>{{i.product_name}} × {{i.quantity}}<small>마커 ID {{i.marker_id}}</small></span><strong>{{money(i.quantity*i.unit_price)}}</strong></div>
                <div class="detail-total"><b>합계</b><strong>{{money(detail.total_price)}}</strong></div>
                <div class="detail-subtitle">ArUco 검수 결과</div>
                <div v-if="!inspectionResults.length" class="muted small-text">아직 검수 결과가 없습니다.</div>
                <article v-for="check in inspectionResults" :key="check.id" class="inspection-row" :class="check.result.matched?'match':'mismatch'"><component :is="check.result.matched?CheckCircle2:AlertTriangle" :size="18"/><div><strong>{{check.result.matched?'상품 일치':'상품 불일치'}}</strong><small>기대 ID {{check.result.expected_marker_id}} · 검출 ID {{check.result.detected_marker_id??'미검출'}}</small></div></article>
                <div class="detail-subtitle">작업 순서 <span class="muted">{{activeTasks.length}}</span></div>
                <div class="task-list">
                  <article v-for="t in activeTasks" :key="t.id" class="task-row" :class="{'task-active':t.status==='RUNNING'}"><span class="task-indicator" :class="t.status.toLowerCase()"><CheckCircle2 v-if="t.status==='COMPLETED'" :size="16"/><AlertTriangle v-else-if="t.status==='FAILED'" :size="16"/><span v-else>{{t.seq}}</span></span><div class="task-content"><b>{{steps[t.command]||t.command}}</b><small>{{robotNames[t.robot]||t.robot}} · {{detail.items.find(i=>i.id===t.order_item_id)?.product_name||'상품'}} / {{t.unit_index}}번째</small><small v-if="t.error" class="danger-text">{{t.error}}</small></div><Status :value="t.status"/></article>
                </div>
                <div class="detail-actions">
                  <button class="btn btn-danger-outline" :disabled="!canStop||actionBusy" @click="requestAction('stop')"><PauseCircle :size="17"/> 정지 요청</button>
                  <button class="btn btn-primary" :disabled="!canRetry||actionBusy" @click="requestAction('retry')"><RotateCcw :size="17"/> 재처리</button>
                </div>
                <p v-if="mode==='REAL'" class="muted small-text">실제 장비 재처리는 안전 복구 절차가 구현될 때까지 비활성화됩니다.</p>
                <p class="muted small-text">정지 요청은 소프트웨어 작업 정지이며 물리 비상정지를 대체하지 않습니다.</p>
                <div v-if="actionError" class="inline-error" role="alert">{{actionError}}</div>
              </template>
            </section>
          </div>
        </section>
      </main>
    </div>
    <div v-if="confirmation" class="modal-backdrop" @click.self="confirmation=null">
      <section class="confirm-modal" role="alertdialog" aria-modal="true" :aria-label="confirmation.kind==='stop'?'정지 요청 확인':'재처리 확인'"><button class="icon-btn modal-close" aria-label="닫기" @click="confirmation=null"><X :size="20"/></button><span class="modal-icon"><component :is="confirmation.kind==='stop'?PauseCircle:RotateCcw" :size="25"/></span><h2>{{orderNumber(confirmation.id)}} {{confirmation.kind==='stop'?'정지 요청':'재처리'}}</h2><p>{{confirmation.kind==='stop'?'이 주문의 소프트웨어 작업을 정지하도록 요청합니다. 대기열 진행도 일시 정지될 수 있습니다.':'실패 또는 정지된 가상 작업을 다시 대기열에 등록합니다.'}}</p><div class="modal-actions"><button class="btn btn-outline" @click="confirmation=null">취소</button><button class="btn" :class="confirmation.kind==='stop'?'btn-danger':'btn-primary'" @click="confirmAction">{{confirmation.kind==='stop'?'정지 확인':'재처리 확인'}}</button></div></section>
    </div>
  </div>
</template>
