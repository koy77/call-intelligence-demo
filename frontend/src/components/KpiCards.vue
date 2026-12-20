<script setup lang="ts">
import { computed } from 'vue'
import type { Overview } from '../types'
import { formatMs, formatPct, formatScore } from '../lib/format'

const props = defineProps<{ overview: Overview | null }>()

const cards = computed(() => {
  const o = props.overview
  const failed = o?.by_status.failed ?? 0
  const progress = ['queued', 'transcribing', 'analyzing']
    .map((status) => o?.by_status[status] ?? 0)
    .reduce((sum, count) => sum + count, 0)
  const callsHint = o
    ? [
        `${o.calls_today} today`,
        `${o.calls_total} total`,
        failed ? `${failed} failed` : '',
        progress ? `${progress} in flight` : '',
      ]
        .filter(Boolean)
        .join(' · ')
    : 'waiting for data'
  const sentimentTone =
    o && o.avg_sentiment !== null ? (o.avg_sentiment >= 0.2 ? 'positive' : o.avg_sentiment <= -0.2 ? 'negative' : '') : ''
  return [
    {
      label: 'Calls analyzed',
      value: o ? o.calls_done.toLocaleString('en-US') : '—',
      hint: callsHint,
      tone: '',
    },
    {
      label: 'Avg sentiment',
      value: formatScore(o?.avg_sentiment),
      hint: '−1 (negative) … +1 (positive)',
      tone: sentimentTone,
    },
    {
      label: 'Negative share',
      value: formatPct(o?.negative_share),
      hint: 'calls ending below −0.2',
      tone: '',
    },
    {
      label: 'Avg processing',
      value: formatMs(o?.avg_processing_ms),
      hint: o && o.avg_talk_ratio !== null ? `agent talk ${formatPct(o.avg_talk_ratio)}` : 'ingest → analytics',
      tone: '',
    },
  ]
})
</script>

<template>
  <section class="kpi-grid">
    <article v-for="card in cards" :key="card.label" class="card kpi-card">
      <span class="kpi-label">{{ card.label }}</span>
      <strong class="kpi-value" :class="card.tone">{{ card.value }}</strong>
      <span class="kpi-hint">{{ card.hint }}</span>
    </article>
  </section>
</template>
