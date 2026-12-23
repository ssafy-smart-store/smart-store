<script setup>
import {ref,computed,onMounted,onBeforeUnmount} from 'vue'
const data=ref({history:[]}),watching=ref(false),expected=ref(0),target=ref(20),notice=ref(''),pending=ref(false)
const s=computed(()=>data.value.status)
const people=computed(()=>s.value?.people)
const parcels=computed(()=>s.value?.parcel)
const detection={starting:'모델 준비 중',checking:'2초 연속 미검출 확인 중',clear:'손·발 미검출',detected:'손·발 감지',person:'기존 사람 감지',stale:'분석 지연',error:'모델 오류'}
const partsReady=computed(()=>Array.isArray(people.value?.targets))
const hold=computed(()=>s.value&&!s.value.synthetic&&(!s.value.camera||!partsReady.value||people.value.state!=='clear'))
const lastParts=computed(()=>[...new Set((people.value?.last_targets||[]).map(key=>({hand:'손·발',foot:'손·발',glove:'장갑',footwear:'신발'})[key]))].join(' · '))
const auto=computed(()=>!s.value?.physical&&!data.value.field?s.value?.vision?.auto:null)
const cameraSteps={waiting:'ID 2 확인 중',unload:'두봇 복귀 모의 시험',guide:'왼쪽 분류 모의 시험',running:'노란 상자 추적 중',checking:'화면 이탈 확인 중',complete:'왼쪽 화면 이탈 확인',review:'추적 중단 · 위치 확인 필요'}
const phases={waiting:'투입부에서 ID 3장 확인 대기',unload:'두봇 하역·복귀 중',guide:'분류기 정렬 중',running:'가상 이송 중',complete:'가상 출구 도착 · 상자 제거 대기',review:'중단 · 투입부가 비워질 때까지 대기'}
const blocks={busy:'다른 작업 중',lost:'마커 미검출',conflict:'다른 ID 또는 복수 판독',camera:'카메라 지연',dobot:'두봇 복귀 실패'}
const job=computed(()=>s.value?.job)
const busy=computed(()=>['release','armed','running'].includes(job.value?.state))
const states={release:'버튼 1 떼기',armed:'버튼 1 대기',running:'출력 중',complete:'출력 완료',timeout:'시간 초과',stopped:'중단',interrupted:'재시작 중단'}
const verdict={incomplete:'미완료',insufficient:'표본 부족',match:'ID 일치',review:'확인 필요'}
const reason={marker:'ID 불일치',camera:'카메라 이상',operator:'웹 정지',button2:'버튼 2',limit:'제한 시간',restart:'재시작',service_exit:'서비스 종료'}
const canRun=computed(()=>!hold.value&&!data.value.field&&s.value?.camera&&!s.value.fault&&!busy.value&&!pending.value&&
  (!s.value.physical||(data.value.healthy>=5&&s.value.vision?.stable&&s.value.vision.ids[0]===expected.value)))
let socket,retry,timer,last=0,closed=false
function offline(){
  data.value={history:data.value.history}
  watching.value=false
}
function connect(){
  socket=new WebSocket('ws://'+location.host+'/edge/live')
  socket.onmessage=e=>{
    last=Date.now()
    const next=JSON.parse(e.data)
    if(!next.online)watching.value=false
    data.value=next
  }
  socket.onclose=()=>{offline();if(!closed)retry=setTimeout(connect,1500)}
}
function viewer(){
  if(document.hidden)watching.value=false
  if(Date.now()-last>2600)offline()
  if(socket?.readyState===1)socket.send(watching.value?'watch':'off')
}
async function send(action,index){
  if(action!=='stop'&&(!canRun.value||pending.value))return
  if(action==='trial'&&s.value.physical&&!confirm('실제 벨트입니다. 방호·전원 차단 수단과 이동 여유를 확인했나요? 현장 버튼 1을 누르면 통신 단절 중에도 단발 운전이 계속될 수 있습니다.'))return
  pending.value=true
  notice.value=''
  watching.value=false
  viewer()
  try{
    const r=await fetch('/edge/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Edge':'1'},
      body:JSON.stringify({target:target.value,expected:expected.value,boot:s.value?.boot,physical:s.value?.physical,
        index,observed:s.value?.sorting?.scene?.[index]}),
      signal:AbortSignal.timeout(3000)})
    const result=await r.json()
    if(!r.ok)throw Error(result.error)
    notice.value=action==='stop'?'정지 요청 전달됨':action==='sort'?
      '가상 분류 · ID '+result.detected+' → '+(result.matched?'왼쪽 출고함':'오른쪽 오류함'):('접수 · '+result.id.slice(0,8))
  }catch(e){notice.value=e.message+' · 현장과 기록에서 실제 상태를 확인하세요.'}
  finally{pending.value=false}
}
onMounted(()=>{connect();timer=setInterval(viewer,750);document.addEventListener('visibilitychange',viewer)})
onBeforeUnmount(()=>{closed=true;clearTimeout(retry);clearInterval(timer);socket?.close();document.removeEventListener('visibilitychange',viewer)})
</script>

<template>
  <section class="belt">
    <div class="line"><h1>컨베이어 검수</h1>
      <strong :class="{warn:!s}">{{s?'Pi 연결 · '+data.rtt+' ms':'연결 대기 · 현장 상태 미확인'}}</strong>
    </div>
    <div v-if="['auto_exit','auto_pair'].includes(data.field)" class="test warn">실물 자동 이송 시험 중 · 현장 비상정지 장치 또는 버튼 2로 정지하세요. 웹은 조회 전용입니다.</div>
    <div v-else-if="data.field" class="test warn">실물 현장 콘솔 사용 중 · 웹은 카메라 조회 전용입니다. 벨트는 현장 버튼 1을 놓거나 버튼 2로 정지하세요. 웹 정지는 적용되지 않습니다.</div>
    <p v-else>{{!s?'연결이 복구되면 저장된 결과를 불러옵니다.':s.synthetic?'모의 카메라 · 가상 모터':s.physical?'실제 카메라 · 실제 모터':'실제 카메라 · 가상 모터'}} · 별도 시험 모드</p>
    <article v-if="s&&!s.synthetic" class="auto" :class="{blocked:hold}" role="status">
      <div class="line"><h2>Pi 손·발 감지 · YOLOv8n + 손바닥 감지</h2>
        <strong :class="{warn:hold}">{{!s.camera?'카메라 이상':!partsReady?'손·발 모델 대기':detection[people?.state]||'신호 없음'}}{{hold?' · 작업 보류':''}}</strong>
      </div>
      <div v-if="people?.ms!=null" class="line">
        <span>초당 {{people.hz}}회 · 추론 {{people.ms}} ms · 결과 나이 {{people.age_ms}} ms</span>
        <span v-if="partsReady">{{lastParts?'최근 후보 '+lastParts+' · ':''}}감지 누적 {{people.detections}}장</span>
      </div>
      <small>신발·장갑도 감지합니다. 손끝이나 가려진 발은 놓칠 수 있습니다. 가상 작업만 자동 재개하며 실물 단발 시험은 중단 후 다시 준비해야 합니다.</small>
    </article>
    <article v-if="auto?.simulated" class="auto">
      <div class="line"><h2>{{auto.camera_path?'ID 2 출구 감시':'자동 분류 시뮬레이션'}}</h2><strong>{{auto.state==='paused'?'일시정지':(auto.camera_path?cameraSteps:phases)[auto.state]}}</strong></div>
      <div class="line"><span>{{auto.marker==null?'투입 대기':'ID '+auto.marker+' → '+(auto.direction==='left'?'왼쪽':'오른쪽')}}</span>
        <span>두봇 모의 복귀 {{auto.returned?'완료':'대기'}} · {{auto.progress}}%</span></div>
      <progress :aria-label="auto.camera_path?'화면 수평 이동률':'가상 이송률'" :value="auto.progress" max="100"></progress>
      <small v-if="auto.state==='paused'">손·발 감지 상태와 상품 ID를 다시 확인한 뒤 가상 작업을 재개합니다.</small>
      <small v-else-if="auto.camera_path">{{blocks[auto.reason]||'화면 위치 기준 · 실제 낙하는 별도 확인'}} · 실물 벨트와 서보 출력 꺼짐</small>
      <small v-else>{{blocks[auto.reason]||'오른쪽 투입부에 상자 한 개를 놓으면 자동으로 시작합니다.'}} 실제 장비는 움직이지 않으며 주문과 재고는 유지됩니다.</small>
    </article>
    <div class="deck">
      <article>
        <div class="line"><h2>실시간 판독</h2><span>{{s?.camera?'Pi 분석 중':s?.error||'수신 대기'}}</span></div>
        <div class="id">{{s?.vision?.ids.length?'ID '+s.vision.ids.join(' · '):'—'}}</div>
        <p v-if="parcels">YOLO 상자 후보 {{parcels.centers.length}}개<span v-for="([x,y,score],i) in parcels.centers" :key="i"> · 가로 {{Math.round(x*100)}}%, 세로 {{Math.round(y*100)}}% ({{Math.round(score*100)}}%)</span></p>
        <p>{{s?.sorting?.scene?.length===2?'두 상품 분리 인식 · 3장 연속':s?.vision?.stable?'3장 연속 인식':'안정된 ID 대기'}} {{s?.vision?.merged?' · 두 면 통합':''}}</p>
        <div class="screen">
          <img v-if="watching&&data.video&&data.jpg" :src="'data:image/jpeg;base64,'+data.jpg" alt="컨베이어 저화질 영상">
          <span v-else>{{busy?'시험 중 영상 중단':!watching?'CCTV 꺼짐':data.video?'첫 영상 대기':'통신 안정화 후 자동 표시'}}</span>
        </div>
        <div class="line"><button :disabled="!s||busy" @click="watching=!watching;viewer()">{{watching?'CCTV 끄기':'CCTV 보기'}}</button>
        <small>통신 여유 시 초당 1장</small></div>
      </article>
      <article v-if="data.field">
        <h2>{{data.field==='calibrate'?'서보 위치 보정':'실물 분류 시험'}}</h2>
        <p v-if="data.field==='auto_pair'">현장 콘솔에서 한 번 준비하면 앞쪽 ID 2는 왼쪽, 뒤쪽 ID 3은 오른쪽으로 이송합니다.</p>
        <p v-else>현장 콘솔에서만 조작합니다. 한 번에 상품 하나만 사용하세요.</p>
        <p>아래 기록은 웹에서 시작한 기존 작업입니다. 현장 콘솔의 결과는 별도로 저장합니다.</p>
      </article>
      <article v-else>
        <div class="line"><h2>저속 단발 시험</h2><b>{{!s?'상태 미확인':states[job?.state]||'대기'}}</b></div>
        <div class="fields"><label>기대 마커<select v-model="expected" :disabled="busy">
          <option v-for="id in [0,1,3,10,11,12,13]" :key="id" :value="id">{{({0:'빨간색',1:'주황색',3:'파란색'})[id]}} ID {{id}}</option></select></label>
          <label>출력 횟수<select v-model="target" :disabled="busy"><option :value="20">20펄스</option><option :value="200">200펄스</option></select></label></div>
        <div class="fields"><button class="go" :disabled="!canRun" @click="send('trial')">{{s?.physical?'실제 운전 준비':'가상 시험 시작'}}</button>
        <button class="stop" :disabled="!s" @click="send('stop')">정지 요청</button></div>
        <p v-if="s?.physical" class="warn">현장 버튼 1을 15초 안에 눌러 시작합니다. 연결이 끊겨도 단발 출력이 계속됩니다. 버튼 2는 소프트웨어 정지입니다. 독립 전원 차단 수단을 확보하세요.</p>
        <p v-else-if="s">모터 GPIO를 사용하지 않습니다. 카메라 판독과 결과 저장만 시험합니다.</p>
        <p v-if="s?.fault" class="warn">제어부 오류 · 운전 금지</p>
        <p v-if="notice" role="status">{{notice}}</p>
        <dl v-if="job">
          <div><dt>최근 출력 기록</dt><dd>{{job.physical?'실제 모터':'가상 모터'}} · {{new Date(job.at).toLocaleTimeString('ko-KR')}}</dd></div>
          <div><dt>펄스</dt><dd>{{job.count}} / {{job.target}}</dd></div>
          <div><dt>단일 ID {{job.expected}} 일치</dt><dd>{{job.matched}} / {{job.samples}}장</dd></div>
          <div><dt>미검출 · 다른 ID · 복수</dt><dd>{{job.missed}} · {{job.other}} · {{job.multiple}}</dd></div>
          <div><dt>두 면 통합 · 최장 연속</dt><dd>{{job.merged}} · {{job.longest}}장</dd></div>
          <div><dt>판독 결과</dt><dd>{{job.reason?.startsWith('yolo_')?'YOLO 중단 · '+detection[job.reason.slice(5)]:reason[job.reason]||verdict[job.result]||'집계 중'}}</dd></div>
        </dl>
        <p v-if="job?.multiple">여러 상품이 잡힌 {{job.multiple}}장은 단일 상품 일치 수에서 제외됩니다. 두 상품의 분류 결과는 아래 가상 분류 시험에서 확인하세요.</p>
        <small>출력 횟수만으로 실제 이동을 확인할 수 없습니다.</small>
      </article>
    </div>
    <article v-if="s?.sorting&&!data.field" class="sorting">
      <div class="line"><h2>가상 분류 시험</h2><b>기대 ID {{expected}} · 서보 비활성</b></div>
      <p>위에서 기대 마커를 선택하세요. 화면 속 상품을 한 개씩 선택하면 일치 시 왼쪽 출고함, 불일치 시 오른쪽 오류함에 가상 기록을 남깁니다. 실제 상품과 주문은 변경되지 않습니다.</p>
      <div class="fields" v-if="s.sorting.scene.length">
        <button v-for="(id,i) in s.sorting.scene" :key="id" :disabled="!canRun" @click="send('sort',i)">
          {{s.sorting.scene.length===1?'단일':i===0?'화면 왼쪽':'화면 오른쪽'}} 상품 ID {{id}} 가상 분류
        </button>
      </div>
      <p v-else>화면에서 상품이 겹치지 않고 3장 연속 인식돼야 합니다.</p>
      <div class="fields">
        <div v-for="bin in ['left_output','right_error']" :key="bin" class="bin">
          <b :class="{warn:bin==='right_error'}">{{bin==='left_output'?'왼쪽 출고함 · 일치':'오른쪽 오류함 · 불일치'}}</b>
          <p v-for="r in s.sorting.recent.filter(r=>r.destination===bin)" :key="r.id">
            {{new Date(r.at).toLocaleTimeString('ko-KR')}} · 기대 {{r.expected}} / 판독 {{r.detected}} · {{r.requested?'서버':'수동'}}
          </p>
        </div>
      </div>
      <small>Pi에 저장한 최근 6건 · 화면에서 보이는 순서와 분류함 방향은 서로 다릅니다.</small>
    </article>
    <article><h2>동기화된 시험 기록</h2>
      <p v-if="!data.history.length">저장된 시험이 없습니다.</p>
      <div v-for="row in data.history" :key="row.id" class="record">
        <span>{{new Date(row.at).toLocaleString('ko-KR')}}</span><code>{{row.id.slice(0,8)}}</code>
        <span>{{row.physical?'실제':'가상'}} · {{row.count}}/{{row.target}}펄스</span>
        <span>ID {{row.expected}} · {{row.matched}}/{{row.samples}}장</span>
        <b>{{states[row.state]}} · {{verdict[row.result]}}</b>
      </div>
    </article>
  </section>
</template>

<style scoped>
.belt{color:#173d35;display:grid;gap:16px;min-width:0}
.belt .auto{gap:8px;padding:16px 20px;background:#f5fbf9}
.belt .blocked{background:#fff4ee;border-color:#dfaa90}
.auto progress{width:100%;accent-color:#16614d;height:10px}
.belt h1,.belt h2,.belt p{margin:0}
.test{padding:14px;background:#d7f0e5;border-radius:10px;font-weight:650;line-height:1.6}
.bin{background:#f4f8f6;padding:14px;border-radius:12px;font-size:14px}.bin p{margin-top:8px}
@media(max-width:650px){.sorting .fields{grid-template-columns:minmax(0,1fr)}}
.belt h1{font-size:26px}.belt h2{font-size:18px}
.belt p,.belt small,.belt label{color:#566c67;font-size:14px;line-height:1.65}
.deck,.fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.line,.record,dl div{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
article{display:flex;flex-direction:column;gap:14px;background:white;padding:22px;border:1px solid #dfe8e5;border-radius:18px;min-width:0}
.id{font-size:40px;font-weight:750}.screen{background:#132f2b;color:#d3e7df;border-radius:12px;display:grid;place-items:center;min-height:160px;height:230px}
.screen img{max-height:230px;max-width:100%;object-fit:contain}
.belt button,.belt select{font:inherit;font-size:14px;background:white;color:#264d44;border:1px solid #b6cac3;border-radius:10px;padding:11px;cursor:pointer}
.belt button:disabled{opacity:.48;cursor:default}.belt select{display:block;width:100%;margin-top:6px}
.belt .go{background:#16614d;color:white}.belt .stop,.belt .warn{color:#a1332d}.belt .stop{border-color:#ca6e64}
dl div,.record{padding:12px 0;border-top:1px solid #e5eeeb;font-size:14px}dd{margin:0;font-weight:700}
@media(max-width:940px){.deck{grid-template-columns:minmax(0,1fr)}article{padding:16px}.fields{gap:8px}.belt button{padding:10px 6px}}
</style>
