<script setup>
import {computed} from 'vue';
import {Activity,ArrowRight,AlertTriangle,CheckCircle2,Clock3,Truck,Workflow,Box,ScanLine,Package,House,MapPin} from 'lucide-vue-next';
import Status from '../components/Status.vue';
import {orderNumber,dateTime,steps,robots as robotNames,progress,number} from '../format.js';
const props=defineProps({orders:Array,robots:Array,healthy:Boolean,loading:Boolean});
const emit=defineEmits(['navigate','open-order']);
const issueStates=['ERROR','STOPPED','STOP_REQUESTED'];
const blockedRobots=computed(()=>props.robots.filter(r=>['ERROR','HOMING','RESTARTING'].includes(r.status)));
const issues=computed(()=>props.orders.filter(o=>issueStates.includes(o.status)));
const activeRobot=computed(()=>props.robots.find(r=>r.status==='RUNNING'));
const current=computed(()=>props.orders.find(o=>o.id===activeRobot.value?.order_id)||props.orders.find(o=>o.status==='PROCESSING')||issues.value[0]||props.orders.filter(o=>o.status==='PENDING').at(-1));
const queueBlocked=computed(()=>blockedRobots.value.length>0||issues.value.length>0);
const stages=[
  {command:'navigate_shelf',label:'진열대 이동',robot:'TurtleBot3',icon:MapPin},
  {command:'pick',label:'상품 집기',robot:'SO-101',icon:Workflow},
  {command:'navigate_conveyor',label:'상품 운반',robot:'TurtleBot3',icon:Truck},
  {command:'unload',label:'상품 하역',robot:'Dobot',icon:Box},
  {command:'inspect',label:'마커 검수',robot:'컨베이어',icon:ScanLine},
  {command:'sort',label:'상품 분류',robot:'컨베이어',icon:Package},
  {command:'navigate_standby',label:'대기 복귀',robot:'TurtleBot3',icon:House}
];
const currentStep=computed(()=>activeRobot.value?.command||current.value?.current_step);
const working=computed(()=>props.robots.filter(r=>r.status==='RUNNING').length);
const delivered=computed(()=>props.orders.reduce((sum,o)=>sum+(o.progress?.completed_units||0),0));
const requested=computed(()=>props.orders.reduce((sum,o)=>sum+(o.progress?.total_units||0),0));
</script>
<template>
  <section id="page-overview" class="overview-layout">
    <section class="panel flow-panel">
      <div class="overview-panel-head"><div><h2>실시간 공정 흐름</h2><p class="muted small-text">현재 공정 단계와 진행률</p></div><button class="btn btn-outline btn-small" @click="emit('navigate','robots')">로봇 상태 <ArrowRight :size="14"/></button></div>
      <div class="flow-banner" :class="{blocked:queueBlocked,disconnected:!healthy}">
        <component :is="!healthy||queueBlocked?AlertTriangle:current?Activity:Clock3" :size="19"/>
        <div><strong>{{!healthy?(loading?'서버 연결 확인 중':'서버 연결 확인 필요'):queueBlocked?'공정 일시 정지':current?(current.status==='PENDING'?'작업 대기':'공정 진행 중'):'새 주문 대기 중'}}</strong><small>{{!healthy?'연결 상태를 확인해 주세요.':queueBlocked?'장비 오류 또는 정지 주문을 확인해 주세요.':current?orderNumber(current.id)+' · '+(steps[currentStep]||'작업 시작 대기'):'주문이 접수되면 작업이 시작됩니다.'}}</small></div>
        <Status v-if="current" :value="current.status"/>
      </div>
      <div class="flow-stages" aria-label="공정 순서">
        <div v-for="stage in stages" :key="stage.command" class="flow-stage" :class="{active:healthy&&currentStep===stage.command,failed:healthy&&queueBlocked&&currentStep===stage.command}">
          <span class="flow-stage-icon"><component :is="stage.icon" :size="22"/></span><strong>{{stage.label}}</strong><small>{{stage.robot}}</small>
        </div>
      </div>
      <div v-if="current" class="overview-current">
        <div class="overview-current-top"><div><strong>{{orderNumber(current.id)}}</strong></div><button class="btn btn-outline btn-small" @click="emit('open-order',current.id)">주문 상세 <ArrowRight :size="14"/></button></div>
        <div class="overview-progress-label"><span>정상 출고 {{current.progress.completed_units}} / {{current.progress.total_units}}개</span><strong>{{progress(current)}}%</strong></div>
        <div class="progress-rail"><div :style="{width:progress(current)+'%'}"></div></div>
        <p class="muted small-text">전체 공정 {{current.progress.completed_tasks}} / {{current.progress.total_tasks}}단계 완료</p>
      </div>
      <div v-else class="overview-current empty-current"><Clock3 :size="19"/><span>진행 중인 주문이 없습니다.</span></div>
    </section>
    <div class="overview-metrics">
      <div class="panel overview-metric"><Truck :size="21"/><div><span>정상 출고 누계</span><strong>{{number(delivered)}} <small>/ {{number(requested)}}개</small></strong></div></div>
      <div class="panel overview-metric"><Activity :size="21"/><div><span>작업 중인 장비</span><strong>{{number(working)}} <small>/ {{robots.length}}대</small></strong></div></div>
      <div class="panel overview-metric" :class="{alert:blockedRobots.length||issues.length}"><AlertTriangle :size="21"/><div><span>오류·복구 중 장비</span><strong>{{blockedRobots.length}} <small>/ {{robots.length}}대</small></strong></div></div>
    </div>
  </section>
</template>
