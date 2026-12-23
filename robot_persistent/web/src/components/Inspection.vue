<script setup>
import {computed,ref} from 'vue';
import {ScanLine,Video,VideoOff} from 'lucide-vue-next';
import {orderNumber,steps} from '../format.js';

const props=defineProps({frame:String,records:Array,active:Object});
const selected=ref(null);
const current=computed(()=>props.records.find(r=>r.command_id===selected.value) || props.records[0]);
const labels={MATCH:'일치',MISMATCH:'불일치',AMBIGUOUS:'복수 검출',UNSTABLE:'판독 불안정','NO MARKER':'미검출','CAMERA ERROR':'촬영 오류'};
const clock=t=>new Date(t).toLocaleTimeString('ko-KR',{hour12:false});
const src=data=>'data:image/jpeg;base64,'+data;
</script>

<template>
  <section class="panel inspection">
    <header>
      <h2><ScanLine :size="20"/> 컨베이어 검수</h2>
      <span class="phase">{{active?orderNumber(active.id)+' · '+(steps[active.current_step]||'주문 대기'):'주문 대기'}}</span>
    </header>
    <div class="inspection-body">
      <div class="feed">
        <img v-if="frame" :src="src(frame)" alt="컨베이어 실시간 영상"/>
        <div v-else class="waiting"><VideoOff :size="22"/>카메라 연결 대기</div>
        <span v-if="frame" class="live"><Video :size="14"/> 실시간</span>
      </div>
      <div class="readings">
        <div class="title">
          <h3>{{current===records[0]?'최근 판독':'선택한 판독'}}</h3>
          <button v-if="current!==records[0]" @click="selected=null">최신 결과 보기</button>
          <small v-else>ArUco · 4×4</small>
        </div>
        <template v-if="current">
          <div class="result">
            <img v-if="current.image" :src="src(current.image)" alt="OpenCV 검수 결과"/>
            <div>
              <strong :class="{bad:current.status!=='MATCH'}">{{labels[current.status]}}</strong>
              <p>{{orderNumber(current.order_id)}} · {{current.product_name}} ({{current.unit}}/{{current.quantity}})</p>
              <p>주문 ID <b>{{current.expected}}</b>　검출 ID <b>{{current.detected_marker_id??'—'}}</b></p>
              <small>{{clock(current.time)}} · {{current.frames.length}}프레임</small>
            </div>
          </div>
          <div class="history">
            <button v-for="r in records" :key="r.time" :class="{chosen:r===current}" @click="selected=r.command_id">
              <span>{{orderNumber(r.order_id)}}</span><span>{{r.product_name}}</span>
              <span>{{r.expected}} → {{r.detected_marker_id??'—'}}</span>
              <strong :class="{bad:r.status!=='MATCH'}">{{labels[r.status]}}</strong>
            </button>
          </div>
        </template>
        <div v-else class="empty-read"><ScanLine :size="30"/>상품이 카메라에 도착하면 판독 결과가 표시됩니다.</div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.inspection{margin-top:16px;padding:18px 20px}
header,.title,h2,.live{display:flex;align-items:center;gap:8px}
header,.title{justify-content:space-between;flex-wrap:wrap}
h2,h3,p{margin:0}h2{font-size:18px}h3{font-size:15px}
small,.phase,.empty-read{color:#61766e;font-size:13px}
.inspection-body{display:grid;grid-template-columns:minmax(240px, .9fr) minmax(340px,1.25fr);gap:24px;margin-top:14px}
.feed{display:grid;place-items:center;position:relative;background:#192b27;min-height:204px;border-radius:10px;overflow:hidden}
.feed img{width:100%;height:100%;object-fit:contain;position:absolute}
.live{position:absolute;left:10px;top:10px;background:#0a302edf;color:#c7ffe1;padding:6px 10px;font-size:12px;border-radius:6px}
.waiting,.empty-read{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;text-align:center}
.waiting{color:white;font-size:13px}.empty-read{min-height:150px}
.readings{min-width:0}.result{display:flex;align-items:center;gap:16px;margin:12px 0;font-size:13px;line-height:1.8}
.result img{width:38%;max-width:186px;border-radius:7px}
strong,button{color:#12724c}.result strong{font-size:17px}.bad{color:#b53429}
.history{max-height:98px;overflow:auto}
button{border:0;background:none;cursor:pointer;font-size:12px}
.history button{width:100%;display:grid;grid-template-columns:1.25fr 1fr 1fr 1fr;text-align:left;border-top:1px solid #e6ede8;padding:8px 6px;color:#354942}
.history strong{text-align:right}.history button:hover,.chosen{background:#eff7f2}
@media(max-width:940px){.inspection-body{grid-template-columns:1fr;gap:14px}.feed{aspect-ratio:4/3;max-height:300px;width:100%}.inspection{padding:14px}.result{gap:10px;font-size:12px}}
</style>
