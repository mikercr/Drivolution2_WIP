<script setup lang="ts">
import { computed } from 'vue'
const props = defineProps<{ visit: {
  executionStatus?: string
  arrivalTime?: string
  processingStartTime?: string
  processingEndTime?: string
} }>()
const names: Record<string, string> = {
  AwaitingProcessing: 'Waiting for start', Processing: 'Processing',
  ProcessingCompleted: 'Processing complete', EndInferred: 'End inferred', RouteCompleted: 'Route complete'
}
function seconds(a?: string, b?: string) {
  return a && b ? Math.round((Date.parse(b) - Date.parse(a)) / 1000) + ' s' : '—'
}
const description = computed(() => {
  const v = props.visit
  return 'Arrival ' + (v.arrivalTime || '—') + ' · Start ' + (v.processingStartTime || '—') +
    ' · End ' + (v.processingEndTime || '—')
})
</script>
<template>
  <small v-if="visit.executionStatus" class="block text-xs font-medium" :title="description">
    {{ names[visit.executionStatus] || visit.executionStatus }}
    <span v-if="visit.processingStartTime" class="block font-normal">
      Wait {{ seconds(visit.arrivalTime, visit.processingStartTime) }}
      · Process {{ seconds(visit.processingStartTime, visit.processingEndTime) }}
    </span>
  </small>
</template>
