<script setup>
import {Package} from 'lucide-vue-next';
defineProps({id:{type:Number,default:1},small:{type:Boolean,default:false}});
</script>
<template>
  <div class="product-visual" :class="['product-tone-'+((id-1)%3+1), {small}]" aria-label="임시 상품 이미지">
    <div class="package-art"><Package :size="small?23:54" :stroke-width="1.25"/></div>
  </div>
</template>
