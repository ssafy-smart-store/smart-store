<script setup>
import {computed, onMounted, onBeforeUnmount, ref} from 'vue';

const props = defineProps({
  robotIds: {type: Array, required: true},
  source: {type: String, default: ''},
  model: {type: String, default: 'RealSense D435i'}
});
const status = ref(null);
const streamsVisible = ref(false);
const connected = computed(() => Boolean(status.value?.connected && streamsVisible.value));
// 로봇이 작업에 카메라를 쓰는 동안 (SO-ARM ACT 실행 중) 서비스가 카메라를 놓아 준다
const busy = computed(() => Boolean(status.value?.busy) && !connected.value);
const target = computed(() => {
  if (!status.value?.enabled) return null;
  const position = status.value.position;
  if (!position) return '#camera-common';
  return props.robotIds.includes(position) ? '#camera-' + position : null;
});
const endpoint = '/api/admin/camera' + (props.source ? '/' + props.source : '');
const lifetime = new AbortController();
let poll;

async function refresh() {
  try {
    const response = await fetch(endpoint + '/status', {
      signal: AbortSignal.any([lifetime.signal, AbortSignal.timeout(3000)])
    });
    if (!response.ok) throw new Error('Camera status unavailable');
    status.value = await response.json();
    streamsVisible.value = status.value.connected;
  } catch {
    if (status.value) status.value = {...status.value, connected: false};
    streamsVisible.value = false;
  } finally {
    if (!lifetime.signal.aborted) poll = setTimeout(refresh, 1000);
  }
}

onMounted(refresh);
onBeforeUnmount(() => {
  lifetime.abort();
  clearTimeout(poll);
});
</script>

<template>
  <Teleport v-if="target" :to="target" defer>
    <section class="camera-monitor" :aria-label="model + ' 카메라'">
      <header class="camera-head">
        <h2>{{ status.position ? 'CCTV' : '공용 카메라' }} · {{ model }}</h2>
        <span role="status">{{ connected ? '연결됨' : busy ? '작업 중' : '연결 끊김' }}</span>
      </header>
      <div v-if="connected" class="camera-feed">
        <img :src="endpoint + '/rgb.mjpg'" alt="실시간 컬러 영상" @error="streamsVisible = false">
      </div>
      <p v-else-if="busy" class="camera-unavailable">로봇이 작업에 카메라를 사용하고 있습니다. 작업이 끝나면 영상이 다시 나옵니다.</p>
      <p v-else class="camera-unavailable">카메라 서비스와 USB 연결을 확인해 주세요.</p>
    </section>
  </Teleport>
</template>

<style scoped>
.camera-monitor{margin:12px 0 18px;border:1px solid #263d34;border-radius:10px;background:#14241f;color:#d5e3db;overflow:hidden}
:global(.robot-camera > .camera-monitor){margin:0;border:0;border-radius:0}
:global(.robot-camera:has(> .camera-monitor) > .camera-unassigned){display:none}
.camera-head h2{font-size:14px;margin:0}
.camera-feed{padding:12px}
.camera-feed img{display:block;width:100%;max-width:640px;margin-inline:auto;aspect-ratio:4/3;object-fit:contain;background:#101915;border-radius:6px}
.camera-unavailable{margin:0;padding:12px;font-size:13px}
</style>
