<script setup>
import {computed,onMounted,onBeforeUnmount,ref,watch,nextTick} from 'vue';
import {ShoppingBag,ShoppingCart,Package,ArrowRight,Plus,Minus,Trash2,Search,Truck,CheckCircle2,AlertCircle,RefreshCw,PackageCheck,ClipboardCheck} from 'lucide-vue-next';
import {api} from '../api.js';
import {useLive} from '../useLive.js';
import {money,orderNumber,dateTime,readLocal,writeLocal} from '../format.js';
import {arrivalState,arrivalLabels} from '../orderArrival.js';
import ProductVisual from '../components/ProductVisual.vue';

const guestKey='smart-store-guest';
const guestId=readLocal(guestKey,null)||'guest-'+(crypto.randomUUID?.()||Date.now().toString(36));
writeLocal(guestKey,guestId);
const products=ref([]);
const savedCart=readLocal('smart-store-cart',{});
const cart=ref(savedCart&&typeof savedCart==='object'&&!Array.isArray(savedCart)?Object.fromEntries(Object.entries(savedCart).filter(([id,q])=>Number.isSafeInteger(+id)&&+id>0&&Number.isSafeInteger(q)&&q>0)): {});
const savedOrders=readLocal('smart-store-recent-orders',[]);
const recent=ref(Array.isArray(savedOrders)?savedOrders.filter(x=>Number.isSafeInteger(x?.id)&&x.id>0).slice(0,20):[]);
const tab=ref(location.hash==='#orders'?'orders':'shop');
const activeOrderId=ref(null),order=ref(null),lookup=ref('');
const loading=ref(true),submitting=ref(false),catalogError=ref(''),orderError=ref(''),cartError=ref(''),notice=ref(''),trackingLoading=ref(false),search=ref('');
const uncertain=ref(readLocal('smart-store-order-uncertain',false)===true);
const orderSequence=ref(0);
const trackPath=computed(()=>activeOrderId.value&&order.value?.id===activeOrderId.value?'/ws?order_id='+activeOrderId.value:null);
const {connected}=useLive(trackPath,msg=>{
  if(msg.type==='ORDER_UPDATED'&&msg.data?.id===activeOrderId.value)applyOrder(msg.data,true);
},()=>refreshOrder());
const cartRows=computed(()=>products.value.filter(p=>cart.value[p.id]>0).map(p=>({...p,quantity:cart.value[p.id]})));
const cartCount=computed(()=>Object.values(cart.value).reduce((a,b)=>a+b,0));
const total=computed(()=>cartRows.value.reduce((s,p)=>s+p.price*p.quantity,0));
const invalidCart=computed(()=>cartCount.value>20||cartRows.value.length!==Object.keys(cart.value).length||cartRows.value.some(p=>p.quantity>p.stock));
const filtered=computed(()=>products.value.filter(p=>(p.name+' '+p.description).toLowerCase().includes(search.value.toLowerCase().trim())));
const arrival=computed(()=>arrivalState(order.value));
const arrivalSteps=[
  {code:'RECEIVED',label:'주문 접수',icon:ClipboardCheck},
  {code:'IN_TRANSIT',label:'상품 이송 중',icon:Truck},
  {code:'ARRIVED',label:'상품 도착',icon:PackageCheck}
];
const totalOrdered=computed(()=>order.value?.progress?.total_units||order.value?.items?.reduce((n,item)=>n+item.quantity,0)||0);
function stepState(index){
  if(arrival.value==='ARRIVED')return 'done';
  if(arrival.value==='DELAYED')return index===0?'done':index===1?'issue':'';
  if(arrival.value==='IN_TRANSIT')return index===0?'done':index===1?'active':'';
  return index===0?'active':'';
}
function cachedArrival(r){return r.arrival_status||arrivalState(r);}
watch(cart,v=>writeLocal('smart-store-cart',v),{deep:true});
watch(recent,v=>writeLocal('smart-store-recent-orders',v),{deep:true});
watch(uncertain,v=>writeLocal('smart-store-order-uncertain',v));
async function fetchProducts(){
  loading.value=true;catalogError.value='';
  try{products.value=(await api.products()).products||[];}
  catch(e){catalogError.value=e.message;}
  finally{loading.value=false;}
}
function add(p){
  notice.value='';cartError.value='';
  if(cartCount.value>=20){cartError.value='한 주문에 최대 20개까지 담을 수 있습니다.';return;}
  if((cart.value[p.id]||0)>=p.stock){cartError.value=p.name+'의 가용 재고를 초과했습니다.';return;}
  cart.value={...cart.value,[p.id]:(cart.value[p.id]||0)+1};
}
function decrease(p){
  const next={...cart.value},q=next[p.id]||0;
  if(q<=1)delete next[p.id];else next[p.id]=q-1;cart.value=next;cartError.value='';
}
function remove(id){const next={...cart.value};delete next[id];cart.value=next;cartError.value='';}
function setTab(v){
  tab.value=v;
  history.replaceState(null,'',v==='orders'?'#orders':'#shop');
  if(v==='shop')fetchProducts();
  if(v==='orders'&&!activeOrderId.value&&recent.value.length)selectOrder(recent.value[0].id);
}
async function showCart(){
  setTab('shop'); await nextTick(); document.getElementById('cart')?.scrollIntoView({behavior:'smooth',block:'start'});
}
function applyOrder(data,remember=false){
  if(data.id!==activeOrderId.value)return;
  if(order.value?.id===data.id&&order.value.updated_at&&data.updated_at&&data.updated_at<order.value.updated_at)return;
  order.value=data;orderError.value='';trackingLoading.value=false;
  if(remember||recent.value.some(x=>x.id===data.id)){
    const entry={id:data.id,status:data.status,arrival_status:arrivalState(data),total_price:data.total_price,created_at:data.created_at};
    const found=recent.value.some(x=>x.id===data.id);
    recent.value=found?recent.value.map(x=>x.id===data.id?{...x,...entry}:x):[entry,...recent.value].slice(0,20);
  }
}
async function refreshOrder(){
  const id=activeOrderId.value,seq=orderSequence.value;if(!id)return;
  try{const data=await api.order(id);if(seq===orderSequence.value)applyOrder(data,true);}
  catch(e){if(seq===orderSequence.value){
    if(e.status===404){
      orderSequence.value++;order.value=null;activeOrderId.value=null;
      recent.value=recent.value.filter(r=>r.id!==id);
      orderError.value='현재 서버에 해당 주문이 없습니다. 주문 번호를 확인해 주세요.';
    }else{orderError.value=e.message;}
    trackingLoading.value=false;
  }}
}
function selectOrder(id){
  if(!Number.isSafeInteger(Number(id))||Number(id)<1){orderError.value='올바른 주문 번호를 입력해 주세요.';return;}
  orderSequence.value++;activeOrderId.value=Number(id);lookup.value=String(id);order.value=null;trackingLoading.value=true;orderError.value='';
  refreshOrder();
}
async function checkout(){
  if(submitting.value||!cartRows.value.length||invalidCart.value||uncertain.value)return;
  submitting.value=true;cartError.value='';notice.value='';
  const items=cartRows.value.map(p=>({product_id:p.id,quantity:p.quantity}));
  try{
    const result=await api.createOrder({customer_id:guestId,items});
    cart.value={};
    recent.value=[{id:result.order_id,status:result.status,arrival_status:arrivalState(result),total_price:result.total_price},...recent.value.filter(x=>x.id!==result.order_id)].slice(0,20);
    notice.value='주문이 접수되었습니다.';
    tab.value='orders';history.replaceState(null,'','#orders');selectOrder(result.order_id);fetchProducts();
  }catch(e){
    uncertain.value=!!e.uncertain;
    cartError.value=e.uncertain?'주문 접수 여부를 확인할 수 없습니다. 관리자에게 주문을 확인한 후에만 다시 주문하세요.':e.message;
    if(e.status===409)fetchProducts();
  }finally{submitting.value=false;}
}
const incoming=new URLSearchParams(location.search);
const transfer=ref([]);
const originName=incoming.get('source')==='ondo'?'온도옷장':'외부 서비스';
function importItems(){
  for(const p of transfer.value)if(!cart.value[p.id]&&p.stock>0)add(p);
  transfer.value=[];
}
let poll;
onMounted(()=>{
  fetchProducts().then(()=>{
    const ids=new Set((incoming.get('products')||'').split(',').filter(id=>/^[1-9][0-9]*$/.test(id)));
    transfer.value=products.value.filter(p=>ids.has(String(p.id)));
    if(ids.size)history.replaceState(null,'',location.pathname);
  });
  const received=Number(incoming.get('order'));
  if(tab.value==='orders'&&Number.isSafeInteger(received)&&received>0){history.replaceState(null,'','/#orders');selectOrder(received);}
  else if(tab.value==='orders'&&recent.value.length)selectOrder(recent.value[0].id);
  poll=setInterval(()=>{if(activeOrderId.value&&!connected.value)refreshOrder();},2000);
});
onBeforeUnmount(()=>clearInterval(poll));
</script>
<template>
  <div class="customer-shell">
    <header class="store-header">
      <div class="store-nav">
        <a class="brand" href="/" aria-label="Smart Store 홈"><span class="brand-icon"><ShoppingBag :size="22"/></span><span>smart<span class="brand-accent">store</span><small>PHYSICAL AI</small></span></a>
        <nav class="store-tabs" aria-label="고객 메뉴">
          <button :class="{selected:tab==='shop'}" @click="setTab('shop')">상품</button>
          <button :class="{selected:tab==='orders'}" @click="setTab('orders')">주문 조회</button>
        </nav>
        <div class="header-actions"><button class="header-cart" @click="showCart" aria-label="장바구니 보기"><ShoppingCart :size="21"/><span>{{cartCount}}</span></button></div>
      </div>
    </header>
    <main class="store-main">
      <template v-if="tab==='shop'">
        <section v-if="transfer.length" class="transfer">
          <div><b>{{originName}} 추천 상품</b>
            <p>{{transfer.map(p=>p.name+(p.stock?'':' (품절)')).join(' · ')}}</p>
            <small>매장에서 판매하는 품목 기준입니다. 색상과 디자인은 다를 수 있습니다.</small>
          </div>
          <button class="btn btn-primary" @click="importItems" :disabled="!transfer.some(p=>p.stock)">추천 상품 담기</button>
          <button class="btn btn-outline" @click="transfer=[]">닫기</button>
        </section>
        <section class="store-heading">
          <div><h1>필요한 상품을<br class="mobile-only"/> 선택해 주세요.</h1><p>주문하신 상품은 로봇이 직접 준비해 출고합니다.</p></div>
          <a href="/ondo" class="btn btn-primary">온도옷장 추천</a>
        </section>
        <div class="shop-grid">
          <section class="catalog">
            <div class="section-row"><div><h2>상품 목록 <span class="muted count">{{products.length}}</span></h2><p class="muted small-text">상품은 한 벌씩 검수한 뒤 출고합니다.</p></div><label class="search-field"><Search :size="17"/><input v-model="search" placeholder="상품 검색" aria-label="상품 검색"/></label></div>
            <div v-if="loading" class="empty-state">상품을 불러오는 중입니다.</div>
            <div v-else-if="catalogError" class="empty-state error-panel"><AlertCircle/><p>{{catalogError}}</p><button class="btn btn-outline" @click="fetchProducts"><RefreshCw :size="16"/> 다시 불러오기</button></div>
            <div v-else-if="!filtered.length" class="empty-state">검색 조건에 맞는 상품이 없습니다.</div>
            <div v-else class="products">
              <article v-for="p in filtered" :key="p.id" class="product-card">
                <ProductVisual :id="p.id"/>
                <div class="product-info">
                  <div class="stock" :class="{'out-of-stock':!p.stock}"><span class="status-dot"></span>{{p.stock?'재고 '+p.stock+'개':'품절'}}</div>
                  <h3>{{p.name}}</h3><p>{{p.description}}</p>
                  <div class="product-bottom"><strong>{{money(p.price)}}</strong><button class="add-btn" :disabled="p.stock<= (cart[p.id]||0)||cartCount>=20||submitting" :aria-label="p.name+' 담기'" @click="add(p)"><Plus :size="18"/> 담기</button></div>
                </div>
              </article>
            </div>
          </section>
          <aside class="cart-panel" id="cart">
            <div class="cart-heading"><span class="cart-icon"><ShoppingCart :size="20"/></span><div><h2>장바구니</h2><p>{{cartCount}}개 상품</p></div></div>
            <div v-if="!cartCount" class="cart-empty"><ShoppingBag :size="36" :stroke-width="1.1"/><strong>장바구니가 비어 있어요.</strong><span>상품을 선택해 담아보세요.</span></div>
            <div v-else-if="!cartRows.length" class="cart-empty">상품 정보를 불러올 수 없습니다.</div>
            <div v-else class="cart-list">
              <article v-for="p in cartRows" :key="p.id" class="cart-row">
                <ProductVisual :id="p.id" small/>
                <div class="cart-item"><div class="cart-item-title"><strong>{{p.name}}</strong><button class="icon-btn" :disabled="submitting" :aria-label="p.name+' 삭제'" @click="remove(p.id)"><Trash2 :size="16"/></button></div><span class="muted small-text">{{money(p.price)}}</span>
                  <div class="cart-item-bottom"><div class="quantity"><button :disabled="submitting" :aria-label="p.name+' 수량 감소'" @click="decrease(p)"><Minus :size="15"/></button><b>{{p.quantity}}</b><button :disabled="submitting||p.quantity>=p.stock||cartCount>=20" :aria-label="p.name+' 수량 증가'" @click="add(p)"><Plus :size="15"/></button></div><strong>{{money(p.price*p.quantity)}}</strong></div>
                  <span v-if="p.quantity>p.stock" class="danger-text small-text">재고를 초과했습니다.</span>
                </div>
              </article>
            </div>
            <button v-if="cartCount&&cartRows.length!==Object.keys(cart).length" class="btn btn-outline clear-cart" :disabled="submitting" @click="cart={};cartError=''">장바구니 초기화</button>
            <div class="cart-total"><div><span>상품 수량</span><strong>{{cartCount}}개</strong></div><div class="total-row"><b>총 주문 금액</b><strong>{{money(total)}}</strong></div></div>
            <p v-if="cartError" class="inline-error" role="alert">{{cartError}}</p>
            <div v-if="uncertain" class="inline-error">접수 여부 확인 후 재주문해 주세요.<button class="link-button" @click="uncertain=false;cartError=''">관리자 확인 완료</button></div>
            <button class="btn btn-primary checkout" :disabled="!cartCount||loading||!!catalogError||invalidCart||submitting||uncertain" @click="checkout">{{submitting?'주문 접수 중...':'주문하기'}} <ArrowRight :size="18"/></button>
            <p class="cart-footnote">결제 없이 주문만 접수되는 시연용 스토어입니다.</p>
          </aside>
        </div>
      </template>
      <template v-else>
        <section v-if="transfer.length" class="transfer">
          <div><b>{{originName}} 추천 상품</b>
            <p>{{transfer.map(p=>p.name+(p.stock?'':' (품절)')).join(' · ')}}</p>
            <small>매장에서 판매하는 품목 기준입니다. 색상과 디자인은 다를 수 있습니다.</small>
          </div>
          <button class="btn btn-primary" @click="importItems" :disabled="!transfer.some(p=>p.stock)">추천 상품 담기</button>
          <button class="btn btn-outline" @click="transfer=[]">닫기</button>
        </section>
        <section class="store-heading"><div><h1>주문 조회</h1><p>주문한 모든 상품의 도착 여부를 확인하세요.</p></div><button class="btn btn-outline" @click="setTab('shop')">상품 더 보기 <ArrowRight :size="16"/></button></section>
        <div v-if="notice" class="success-banner"><CheckCircle2 :size="20"/>{{notice}}</div>
        <div class="tracking-grid">
          <aside class="panel tracking-sidebar"><h2>주문 찾기</h2><form class="lookup" @submit.prevent="selectOrder(Number(lookup))"><input v-model="lookup" inputmode="numeric" placeholder="주문 번호 (숫자)" aria-label="주문 번호"/><button class="btn btn-primary" type="submit">조회</button></form><h3>최근 조회 주문</h3>
            <p v-if="!recent.length" class="muted small-text">이 브라우저에서 조회한 주문이 없습니다.</p>
            <button v-for="r in recent" :key="r.id" class="recent-order" :class="{active:r.id===activeOrderId}" @click="selectOrder(r.id)"><span><strong>{{orderNumber(r.id)}}</strong><small>{{dateTime(r.created_at)}}</small></span><span class="arrival-badge" :class="cachedArrival(r).toLowerCase()">{{arrivalLabels[cachedArrival(r)]}}</span></button>
          </aside>
          <section class="panel tracking-main">
            <div v-if="orderError" class="error-panel"><AlertCircle :size="20"/><span>{{orderError}}</span><button class="btn btn-outline" @click="selectOrder(lookup)">다시 조회</button></div>
            <div v-if="trackingLoading&&!order" class="empty-state">주문 상태를 불러오는 중입니다.</div>
            <div v-else-if="!order" class="empty-state"><Package :size="40"/><p>주문 번호를 입력하거나 최근 주문을 선택하세요.</p></div>
            <template v-else>
              <div class="tracking-header"><div><span class="overline">주문 번호</span><h2>{{orderNumber(order.id)}}</h2><p class="muted small-text">{{dateTime(order.created_at)}} 주문</p></div><div class="tracking-status"><span class="arrival-badge" :class="arrival.toLowerCase()">{{arrivalLabels[arrival]}}</span><span class="live-indicator" :class="{online:connected}"><span></span>{{connected?'실시간 연결':'주기적 조회'}}</span></div></div>
              <section class="arrival-card" :class="arrival.toLowerCase()" aria-live="polite">
                <div class="arrival-icon"><component :is="arrival==='ARRIVED'?PackageCheck:arrival==='DELAYED'?AlertCircle:arrival==='IN_TRANSIT'?Truck:ClipboardCheck" :size="30" :stroke-width="1.8"/></div>
                <div class="arrival-copy">
                  <h3>{{arrivalLabels[arrival]}}</h3>
                  <p v-if="arrival==='ARRIVED'">주문하신 {{totalOrdered}}개 상품이 모두 도착했습니다.</p>
                  <p v-else-if="arrival==='DELAYED'">상품 준비가 지연되고 있습니다. 관리자에게 문의해 주세요.</p>
                  <p v-else-if="arrival==='IN_TRANSIT'">주문하신 {{totalOrdered}}개 상품을 준비하고 있습니다. 모든 상품이 도착하면 안내해 드립니다.</p>
                  <p v-else-if="order.wait_reason">장비 준비를 기다리고 있습니다. 준비가 끝나면 자동으로 시작합니다.</p>
                  <p v-else>주문하신 {{totalOrdered}}개 상품의 준비를 시작할 예정입니다.</p>
                </div>
              </section>
              <div class="process-strip order-arrival-steps" aria-label="주문 전체 상태"><div v-for="(s,i) in arrivalSteps" :key="s.code" class="process-step" :class="stepState(i)"><div class="step-circle"><component :is="s.icon" :size="23"/></div><span>{{s.label}}</span></div></div>
              <h3 class="tracking-items-heading">주문 상품</h3>
              <div v-for="p in order.items" :key="p.id" class="tracking-product"><ProductVisual :id="p.product_id" small/><div><strong>{{p.product_name}}</strong><p class="muted small-text">{{p.quantity}}개 × {{money(p.unit_price)}}</p></div><strong>{{money(p.quantity*p.unit_price)}}</strong></div>
              <div class="tracking-total"><span>총 주문 금액</span><strong>{{money(order.total_price)}}</strong></div>
            </template>
          </section>
        </div>
      </template>
    </main>
    <footer class="store-footer"><span>Smart Store · Physical AI Robot System</span><span>로컬 시연용 MVP</span></footer>
  </div>
</template>

<style scoped>
.transfer{margin:18px 0;padding:20px;display:flex;align-items:center;gap:12px;flex-wrap:wrap;background:#edf7f1;color:#164f3d;border-radius:16px;border:1px solid #c9e6d6}
.transfer div{flex:1;min-width:220px;line-height:1.6}.transfer p{margin:4px 0}
</style>
