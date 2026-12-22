<script setup>
import {statuses} from '../format.js';
defineProps({value:{type:String,default:'PENDING'}});
</script>
<template><span class="status" :class="'status-'+value.toLowerCase()"><span class="status-dot"></span>{{ statuses[value]||value }}</span></template>
