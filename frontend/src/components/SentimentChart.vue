<script setup lang="ts">
import { computed } from 'vue'
import type { Segment } from '../types'
import { sentimentClass } from '../lib/format'

const props = defineProps<{ segments: Segment[] }>()

const W = 520
const H = 110
const PAD = 12

const dots = computed(() => {
  const values = props.segments.map((segment) => segment.sentiment)
  const innerW = W - PAD * 2
  const innerH = H - PAD * 2
  const out: { x: number; y: number; cls: string; idx: number }[] = []
  values.forEach((value, idx) => {
    if (value === null || Number.isNaN(value)) return
    const clamped = Math.max(-1, Math.min(1, value))
    const x = values.length === 1 ? W / 2 : PAD + (idx * innerW) / (values.length - 1)
    const y = PAD + ((1 - clamped) / 2) * innerH
    out.push({ x, y, cls: sentimentClass(value), idx })
  })
  return out
})

const path = computed(() => {
  if (!dots.value.length) return ''
  return dots.value
    .map((point, i) => `${i === 0 ? 'M' : 'L'}${point.x.toFixed(1)},${point.y.toFixed(1)}`)
    .join(' ')
})
</script>

<template>
  <div class="sentiment-chart">
    <svg :viewBox="`0 0 ${W} ${H}`" role="img" aria-label="Sentiment per turn">
      <line :x1="0" :x2="W" :y1="H / 2" :y2="H / 2" class="chart-mid" />
      <path v-if="path" :d="path" class="chart-line" />
      <circle
        v-for="point in dots"
        :key="point.idx"
        :cx="point.x"
        :cy="point.y"
        r="4"
        :class="['chart-node', point.cls]"
      />
    </svg>
    <div class="chart-legend">
      <span><i class="legend-dot positive"></i>positive</span>
      <span><i class="legend-dot neutral"></i>neutral</span>
      <span><i class="legend-dot negative"></i>negative</span>
    </div>
  </div>
</template>
