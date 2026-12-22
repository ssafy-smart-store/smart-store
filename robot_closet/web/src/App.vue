<script setup>
import Customer from './views/Customer.vue';
import Admin from './views/Admin.vue';
const isAdmin=window.location.pathname.startsWith('/admin');
document.title=isAdmin?'Smart Store | 관리자':'Smart Store | 고객';
</script>
<template><Admin v-if="isAdmin"/><Customer v-else/></template>
