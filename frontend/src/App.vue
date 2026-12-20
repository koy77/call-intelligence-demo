<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import CallDetail from './components/CallDetail.vue'
import CallsTable from './components/CallsTable.vue'
import IngestPanel from './components/IngestPanel.vue'
import KpiCards from './components/KpiCards.vue'
import TopicBars from './components/TopicBars.vue'
import TrendChart from './components/TrendChart.vue'
import { fetchCalls, fetchOverview, fetchTimeseries } from './lib/api'
import { useLiveSocket } from './composables/useLiveSocket'
import type { AnalyticsWsMessage, CallSummary, IngestResponse, Overview, TimeseriesPoint } from './types'

const overview = ref<Overview | null>(null)
const timeseries = shallowRef<TimeseriesPoint[]>([])
const calls = shallowRef<CallSummary[]>([])
const total = ref(0)
const loading = ref(false)
const error = ref<string | null>(null)
const query = ref('')
const statusFilter = ref('')
const selectedId = ref<string | null>(null)

let listSeq = 0
async function refreshCalls() {
  const seq = ++listSeq
  loading.value = true
  try {
    const response = await fetchCalls({
      q: query.value.trim() || undefined,
      status: statusFilter.value || undefined,
      limit: 50,
    })
    if (seq !== listSeq) return
    calls.value = response.items
    total.value = response.total
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    if (seq === listSeq) loading.value = false
  }
}

async function refreshStats() {
  try {
    const [nextOverview, nextTimeseries] = await Promise.all([fetchOverview(), fetchTimeseries(14)])
    overview.value = nextOverview
    timeseries.value = nextTimeseries
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  }
}

let refreshTimer: number | null = null
function scheduleRefresh() {
  if (refreshTimer !== null) window.clearTimeout(refreshTimer)
  refreshTimer = window.setTimeout(() => {
    refreshTimer = null
    void refreshStats()
    void refreshCalls()
  }, 200)
}

const analyticsSocket = useLiveSocket<AnalyticsWsMessage>({
  url: () => '/ws/analytics',
  onMessage: (message) => {
    if (message.type === 'snapshot') {
      overview.value = message.overview
      timeseries.value = message.timeseries
    } else if (message.type === 'event') {
      scheduleRefresh()
    }
  },
})
const liveStatus = analyticsSocket.status

let searchTimer: number | null = null
watch(query, () => {
  if (searchTimer !== null) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => {
    searchTimer = null
    void refreshCalls()
  }, 250)
})
watch(statusFilter, () => void refreshCalls())

function onIngested(payload: IngestResponse) {
  selectedId.value = payload.id
  void refreshCalls()
  void refreshStats()
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function onSelect(id: string) {
  selectedId.value = id
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

onMounted(() => {
  void refreshStats()
  void refreshCalls()
  analyticsSocket.start()
})

onBeforeUnmount(() => {
  analyticsSocket.stop()
  if (refreshTimer !== null) window.clearTimeout(refreshTimer)
  if (searchTimer !== null) window.clearTimeout(searchTimer)
})
</script>

<template>
  <div class="app">
    <header class="topbar">
      <div class="brand">
        <span class="logo-dot"></span>
        <div>
          <strong>CallIntel</strong>
          <span class="muted"> · conversation intelligence demo</span>
        </div>
      </div>
      <div class="top-status">
        <span class="live" :class="`live-${liveStatus}`">{{ liveStatus }}</span>
        <span class="muted small">FastAPI · Celery · Redis · PostgreSQL · Vue 3</span>
      </div>
    </header>

    <main>
      <p v-if="error" class="banner error">{{ error }}</p>
      <KpiCards :overview="overview" />

      <CallDetail
        v-if="selectedId"
        :call-id="selectedId"
        @close="selectedId = null"
        @changed="scheduleRefresh"
      />

      <div class="grid-main">
        <div class="col-left">
          <CallsTable
            :calls="calls"
            :total="total"
            :loading="loading"
            :selected-id="selectedId"
            :q="query"
            :status="statusFilter"
            @update:q="query = $event"
            @update:status="statusFilter = $event"
            @select="onSelect"
          />
          <TrendChart :points="timeseries" />
        </div>
        <div class="col-right">
          <IngestPanel @ingested="onIngested" />
          <TopicBars :topics="overview?.top_topics ?? []" />
        </div>
      </div>

      <footer class="footer muted small">
        POST /api/calls → Celery worker → PostgreSQL + per-call event log → Redis pub/sub → WebSocket → this dashboard.
      </footer>
    </main>
  </div>
</template>
