<script setup>
import {computed} from 'vue';
import {Package,AlertTriangle,CheckCircle2} from 'lucide-vue-next';
import {number} from '../format.js';
const props=defineProps({products:Array,stockError:String,loading:Boolean});
const totalStock=computed(()=>props.products.reduce((sum,p)=>sum+p.stock,0));
const lowStock=computed(()=>props.products.filter(p=>p.stock<=5).length);
function stockStatus(stock){return stock===0?'품절':stock<=5?'부족':'정상';}
</script>
<template>
      <section id="page-inventory" class="panel overview-stock inventory-page">
        <div class="overview-panel-head"><div><h2>재고 현황</h2><p class="muted small-text">주문 접수 시 차감되는 주문 가능 수량</p></div><span v-if="!stockError&&products.length" class="stock-total">{{number(totalStock)}}개</span></div>
        <p v-if="stockError" class="inline-error">재고 조회 실패: {{stockError}}</p>
        <div v-else-if="!products.length" class="empty-state compact">{{loading?'재고를 불러오는 중입니다.':'등록된 상품이 없습니다.'}}</div>
        <template v-else>
          <div class="stock-table-head"><span>상품</span><span>가용 수량</span><span>상태</span></div>
          <div v-for="p in products" :key="p.id" class="stock-table-row" :data-product="p.id">
            <span class="stock-product"><span class="stock-product-icon"><Package :size="18"/></span><strong>{{p.name}}</strong></span>
            <strong class="stock-quantity">{{number(p.stock)}}개</strong><span class="stock-badge" :class="{low:p.stock<=5,out:p.stock===0}">{{stockStatus(p.stock)}}</span>
          </div>
          <p class="stock-foot muted small-text"><AlertTriangle v-if="lowStock" :size="15"/><CheckCircle2 v-else :size="15"/>{{lowStock?'재고 부족 또는 품절 '+lowStock+'종':'재고 부족 상품 없음'}} · 부족 기준 5개 이하</p>
        </template>
      </section>
</template>
