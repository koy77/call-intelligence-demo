<script setup lang="ts">
import { computed } from 'vue'
import type { TimeseriesPoint } from '../types'
import { bars, linePoints, sentimentLinePath } from '../lib/chart'

const props = defineProps<{ points: TimeseriesPoint[] }>()

const W = 560
const H = 150
const callBars = computed(() => bars(props.points.map((p) => p.calls), W, H))
const sentiment = computed(() => props.points.map((p) => p.avg_sentiment))
const line = computed(() => sentimentLinePath(sentiment.value, W, H))
const dots = computed(() => linePoints(sentiment.value, W, H))
const maxCalls = computed(() => Math.max(1, ...props.points.map((p) => p.calls)))
const labels = computed(() => props.points.map((p) => p.date.slice(5)))
</script>

<template>
  <div class="card panel">
    <header class="panel-head">
      <div>
        <h3>14-day volume &amp; sentiment</h3>
        <p class="muted">Bars: calls per day · Line: average sentiment (−1…+1)</p>
      </div>
      <span class="pill">{{ maxCalls }} max/day</span>
    </header>
    <svg :viewBox="`0 0 ${W} ${H}`" class="chart" role="img" aria-label="Calls per day and average sentiment">
      <line :x1="0" :x2="W" :y1="H / 2" :y2="H / 2" class="chart-mid" />
      <rect
        v-for="bar in callBars"
        :key="bar.index"
        :x="bar.x"
        :y="bar.y"
        :width="bar.width"
        :height="bar.height"
        rx="2"
        class="chart-bar"
      />
      <path v-if="line" :d="line" class="chart-line" />
      <circle v-for="(dot, i) in dots" :key="i" :cx="dot.x" :cy="dot.y" r="2.6" class="chart-dot" />
    </svg>
    <div class="chart-axis" :style="{ gridTemplateColumns: `repeat(${Math.max(points.length, 1)}, 1fr)` }">
      <span v-for="(label, i) in labels" :key="label + i">{{ i % 2 === 0 ? label : '' }}</span>
    </div>
  </div>
</template>
