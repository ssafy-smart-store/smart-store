<script setup>
import {computed,ref,watch,onBeforeUnmount} from 'vue';
import {Truck,Workflow,Box,ScanLine,CheckCircle2,AlertCircle,Radio,PlugZap,Power,Minus} from 'lucide-vue-next';
import {api} from '../api.js';

const props=defineProps({data:Object,online:Boolean});
const icons={turtlebot3:Truck,so101:Workflow,dobot:Box,conveyor:ScanLine};
const labels={OFFLINE:'연결 끊김',UNCHECKED:'미점검',CHECKING:'응답 대기',TIMEOUT:'응답 시간 초과',EXPIRED:'재점검 필요',READY:'준비 완료',NOT_READY:'준비 안 됨'};
const reasons={BUSY:'작업 중',STALE:'상태 정보 만료',FAULT:'장비 오류',UNKNOWN:'상태 확인 불가'};
const error=ref(''),fresh=ref(false),filter=ref('all');
let expiry;
watch(()=>props.data, value=>{
  fresh.value=!!value;
  clearTimeout(expiry);
  expiry=setTimeout(()=>{fresh.value=false;},3000);
},{immediate:true});
watch(()=>props.online,online=>{if(!online)fresh.value=false;});
onBeforeUnmount(()=>clearTimeout(expiry));
const live=computed(()=>props.online&&fresh.value);
const robots=computed(()=>props.data?.robots||[]);
const count=computed(()=>robots.value.filter(r=>r.connected).length);
const ready=computed(()=>robots.value.filter(r=>r.status==='READY').length);
const logs=computed(()=>(props.data?.logs||[]).filter(l=>filter.value==='all'||filter.value===l.robot));
const names=computed(()=>Object.fromEntries(robots.value.map(r=>[r.id,r.name])));
const clock=at=>new Date(at).toLocaleTimeString('ko-KR',{hour12:false});
async function send(id,mode){
  if(!live.value)return;
  error.value='';
  try{
    if(mode)await api.simulate(id,mode);
    else await api.check(id);
  }catch(e){error.value=e.message;}
}
</script>

<template>
  <section class="preflight">
    <div class="summary panel">
      <div v-if="live" class="totals" aria-live="polite">
        <span><Radio :size="19"/> 연결 <b>{{count}} / {{robots.length}}</b></span>
        <span><CheckCircle2 :size="18"/> 준비 완료 <b>{{ready}} / {{robots.length}}</b></span>
      </div>
      <span v-else>서버 응답 대기 중 · 장비 상태 확인 불가</span>
      <button class="btn btn-primary" :disabled="!live||!count" @click="send('all')"><PlugZap :size="17"/>전체 준비 확인</button>
    </div>
    <p v-if="error" role="alert">{{error}}</p>
    <div v-if="live" class="devices">
      <article v-for="r in robots" :key="r.id" class="panel device" :data-device="r.id" :data-state="r.status">
        <header>
          <div class="symbol"><component :is="icons[r.id]" :size="22"/></div>
          <div><h2>{{r.name}}</h2><small>{{r.station}}</small></div>
          <span class="badge" :class="r.status">{{labels[r.status]}}</span>
        </header>
        <div class="network">
          <span :class="r.connected?'ok':'bad'">● {{r.connected?'연결됨':'미연결'}}</span>
          <span>{{r.local?'가상':'외부'}} · {{r.pid?'PID '+r.pid:'대기'}}</span>
          <span>{{r.age===null?'신호 없음':(r.age/1000).toFixed(1)+'초 전'}}</span>
        </div>
        <div class="checks">
          <span v-for="(label,key) in r.checks" :key="key">
            <CheckCircle2 v-if="r.result?.checks[key]===true" class="ok" :size="15"/>
            <AlertCircle v-else-if="r.result?.checks[key]===false" class="bad" :size="15"/>
            <Minus v-else :size="15"/>{{label}}
          </span>
        </div>
        <div class="response">
          <span v-if="r.result">{{reasons[r.result.state]||clock(r.result.at)}} · {{r.result.elapsed}} ms · {{r.remaining}}초 유효</span>
          <span v-else>{{r.status==='TIMEOUT'?'연결 중이지만 점검 응답이 없습니다.':r.connected?'준비 신호를 보내 상태를 확인하세요.':'상태 신호를 기다리고 있습니다.'}}</span>
          <button class="btn btn-outline btn-small" :aria-label="r.name+' 준비 확인'" :disabled="!r.connected||r.status==='CHECKING'" @click="send(r.id)">준비 확인</button>
        </div>
        <div v-if="r.local" class="controls">
          <label>가상 조건
            <select :aria-label="r.name+' 가상 조건'" :value="r.mode" :disabled="!r.running" @change="send(r.id,$event.target.value)">
              <option value="normal">정상</option><option value="busy">작업 중</option><option value="fault">점검 실패</option>
              <option value="silent">응답 없음</option><option value="no_heartbeat">상태 신호 중단</option>
            </select>
          </label>
          <button class="drop" :disabled="!r.running" @click="send(r.id,'drop_done')">완료 응답 1회 누락</button>
          <button :aria-label="r.name+(r.running?' 연결 해제':' 다시 연결')" @click="send(r.id,r.running?'stop':'start')"><Power :size="14"/>{{r.running?'연결 해제':'다시 연결'}}</button>
        </div>
        <div v-else class="controls">외부 상태 수신 · {{r.peer||'연결 대기'}}</div>
      </article>
    </div>
    <section class="panel log">
      <header><h2>통신 기록</h2><small>최근 200건</small>
        <select v-model="filter" aria-label="장비별 기록"><option value="all">전체 장비</option><option v-for="r in robots" :value="r.id" :key="r.id">{{r.name}}</option></select>
      </header>
      <div class="rows">
        <div v-for="(l,i) in logs" :key="i" class="entry">
          <time>{{clock(l.at)}}</time><b>{{names[l.robot]}}</b>
          <code :class="{ok:['READY','STAGE_DONE_ACK','RESUME'].includes(l.kind),bad:['OFFLINE','TIMEOUT','NOT_READY','ERROR','PAUSE','BLOCKED'].includes(l.kind)}">{{l.kind}}</code>
          <span>{{l.message}}</span><code :title="l.requestId">{{l.requestId?.slice(0,8)||'—'}}</code>
        </div>
      </div>
    </section>
  </section>
</template>

<style scoped>
.drop{font-size:12px;color:#90512a;background:none;border:0;cursor:pointer;padding:6px}
.preflight{display:grid;gap:16px;margin-top:18px;color:#193b31;min-width:0}
.summary,.totals,.totals span,header,.network,.checks,.checks span,.response,.controls,.controls button{display:flex;align-items:center;gap:8px}
.summary,.network,.controls,.response{justify-content:space-between}
.summary,.totals,.checks,.network,.controls{flex-wrap:wrap}
.summary{padding:16px 20px}.totals{gap:24px;font-size:14px}.totals b{font-size:19px;font-variant-numeric:tabular-nums}
.devices{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.device{padding:18px 20px 0;min-width:0;overflow:hidden}
h2{font-size:17px;margin:0;line-height:1.5}small,.network,.response,.controls,time{font-size:12px;color:#64766f}
.symbol{display:grid;place-items:center;background:#ebf4ee;color:#256547;border-radius:12px;width:42px;height:42px}
.badge{margin-left:auto;border-radius:6px;background:#eef2ef;color:#51665e;padding:5px 9px;font-size:12px;font-weight:700}
.READY,.ok{color:#13734b}.READY{background:#dcf5e7}.OFFLINE,.TIMEOUT,.NOT_READY,.bad,[role=alert]{color:#ab352d}
.OFFLINE,.TIMEOUT,.NOT_READY{background:#fff0ed}.EXPIRED,.CHECKING{background:#fff3d8;color:#885300}
.network{margin:14px 0}.checks{border-top:1px solid #e5ece7;padding:13px 0;gap:10px 20px;font-size:13px}
.response{min-height:39px;line-height:1.5}.response button{flex-shrink:0}
.controls{background:#f7f9f7;margin:14px -20px 0;padding:10px 20px;border-top:1px solid #e5ece7}
select{background:white;border:1px solid #dae3dd;padding:5px;border-radius:6px;margin-left:6px;font-size:12px;color:#284638}
.controls button{color:#446158;background:none;border:0;font-size:12px;cursor:pointer;padding:6px 0}
.log{padding:16px 20px;min-width:0}.log select{margin-left:auto}.rows{max-height:260px;overflow:auto;margin-top:12px}
.entry{display:grid;grid-template-columns:90px 110px 150px 1fr 75px;align-items:center;gap:8px;border-top:1px solid #e8eee9;padding:9px 0;font-size:13px}
.entry code{font-size:12px;overflow-wrap:anywhere}.entry code:last-child{color:#71827b}
@media(max-width:1040px){.devices{grid-template-columns:1fr}.entry{grid-template-columns:82px 1fr 1fr}.entry span{grid-column:1/3}}
@media(max-width:560px){.totals{font-size:12px;gap:12px}.totals b{font-size:15px}.summary button{width:100%}.device,.log,.summary{padding:14px}.controls{margin:12px -14px -14px;padding:8px 14px}.checks{gap:8px;font-size:12px}.badge{font-size:11px;padding:5px}h2{font-size:15px}.entry{font-size:12px;grid-template-columns:74px 1fr auto}}
</style>
