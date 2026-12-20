<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { fetchCall } from '../lib/api'
import { applyEvent, applySnapshot, type CallViewState } from '../lib/events'
import {
  formatClock,
  formatDuration,
  formatMs,
  formatPct,
  formatScore,
  sentimentClass,
  shortId,
  titleCase,
} from '../lib/format'
import { useLiveSocket } from '../composables/useLiveSocket'
import type { CallWsMessage } from '../types'
import SentimentChart from './SentimentChart.vue'

const props = defineProps<{ callId: string }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'changed'): void }>()

const state = ref<CallViewState | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
let requestSeq = 0
let needsHistory = true

const socket = useLiveSocket<CallWsMessage>({
  url: () =>
    `/ws/calls/${props.callId}?after_seq=${needsHistory ? 0 : (state.value?.lastSeq ?? 0)}`,
  onMessage: (message) => {
    if (message.type === 'snapshot') {
      needsHistory = false
      state.value = applySnapshot(message.call, message.last_seq, state.value ?? undefined)
      loading.value = false
    } else if (message.type === 'event') {
      if (!state.value) return
      const before = state.value.call.status
      state.value = applyEvent(state.value, message.event)
      if (state.value.call.status !== before) emit('changed')
    } else if (message.type === 'error') {
      error.value = message.error
      loading.value = false
    }
  },
})

const liveStatus = socket.status

async function load() {
  const seq = ++requestSeq
  socket.stop()
  state.value = null
  needsHistory = true
  loading.value = true
  error.value = null
  try {
    const detail = await fetchCall(props.callId)
    if (seq !== requestSeq) return
    state.value = applySnapshot(detail, detail.last_seq)
    loading.value = false
    socket.start()
  } catch (err) {
    if (seq !== requestSeq) return
    error.value = err instanceof Error ? err.message : String(err)
    loading.value = false
  }
}

watch(() => props.callId, load, { immediate: true })
onBeforeUnmount(() => socket.stop())

const call = computed(() => state.value?.call ?? null)
const fallbackReason = computed(() => state.value?.fallbackReason ?? null)
const recentEvents = computed(() => [...(state.value?.events ?? [])].reverse().slice(0, 14))
const transcript = computed(() => [...(call.value?.segments ?? [])].sort((a, b) => a.idx - b.idx))
</script>

<template>
  <section class="card detail-panel">
    <header class="detail-head">
      <div>
        <div class="crumb">Call · {{ call ? call.external_id || shortId(call.id) : props.callId }}</div>
        <h2 v-if="call">
          {{ call.customer || 'Unknown customer' }}
          <span class="muted">→ {{ call.agent ? `agent ${call.agent}` : 'any agent' }}</span>
        </h2>
        <h2 v-else>Loading call…</h2>
        <div v-if="call" class="meta-row">
          <span class="status" :class="`status-${call.status}`">{{ titleCase(call.status) }}</span>
          <span class="chip">{{ call.channel }}</span>
          <span class="chip">source: {{ call.transcript_source || call.source }}</span>
          <span class="chip">analyzer: {{ call.analyzer || 'pending' }}</span>
          <span v-if="call.duration_ms" class="chip">duration {{ formatDuration(call.duration_ms) }}</span>
          <span v-if="call.processing_ms" class="chip">processed in {{ formatMs(call.processing_ms) }}</span>
          <span class="live" :class="`live-${liveStatus}`">{{ liveStatus }}</span>
        </div>
      </div>
      <button class="btn ghost" type="button" @click="emit('close')">Close</button>
    </header>

    <p v-if="error" class="banner error">{{ error }}</p>
    <p v-if="loading" class="muted">Loading transcript and analysis…</p>

    <template v-if="call">
      <p v-if="call.error" class="banner error">Pipeline error: {{ call.error }}</p>
      <p v-if="fallbackReason" class="banner warn">
        LLM analyzer was unavailable — deterministic fallback used: {{ fallbackReason }}
      </p>

      <div class="detail-grid">
        <div class="detail-main">
          <div v-if="call.summary" class="summary-box">
            <h4>Summary</h4>
            <p>{{ call.summary }}</p>
            <div v-if="call.flags.length" class="flag-row">
              <span v-for="flag in call.flags" :key="flag" class="flag" :class="`flag-${flag}`">
                {{ titleCase(flag) }}
              </span>
            </div>
          </div>
          <div v-if="transcript.length" class="chart-card">
            <h4>Sentiment per turn</h4>
            <SentimentChart :segments="transcript" />
          </div>
          <div class="transcript">
            <h4>Transcript</h4>
            <p v-if="!transcript.length && call.status !== 'failed'" class="muted">Waiting for transcription…</p>
            <article
              v-for="segment in transcript"
              :key="segment.idx"
              class="turn"
              :class="`turn-${segment.speaker}`"
            >
              <div class="turn-head">
                <span class="speaker">{{ titleCase(segment.speaker) }}</span>
                <span class="turn-score" :class="sentimentClass(segment.sentiment)">
                  {{ formatScore(segment.sentiment) }}
                </span>
                <span v-if="segment.topic" class="chip">{{ segment.topic }}</span>
                <span v-for="flag in segment.flags" :key="flag" class="flag small">{{ flag }}</span>
              </div>
              <p>{{ segment.text }}</p>
            </article>
          </div>
        </div>

        <aside class="detail-side">
          <div class="side-block">
            <h4>Topics</h4>
            <div class="chip-row">
              <span v-for="topic in call.topics" :key="topic" class="chip">{{ topic }}</span>
              <span v-if="!call.topics.length" class="muted">—</span>
            </div>
          </div>
          <div class="side-block">
            <h4>Action items</h4>
            <ul v-if="call.action_items.length" class="actions">
              <li v-for="(item, index) in call.action_items" :key="index">{{ item }}</li>
            </ul>
            <p v-else class="muted">None captured</p>
          </div>
          <div class="side-block">
            <h4>Talk ratio</h4>
            <div class="ratio">
              <div
                class="ratio-fill"
                :style="{ width: `${Math.round((call.talk_ratio_agent ?? 0) * 100)}%` }"
              ></div>
            </div>
            <p class="muted small">
              Agent {{ formatPct(call.talk_ratio_agent) }} · Customer
              {{ formatPct(call.talk_ratio_agent === null ? null : 1 - call.talk_ratio_agent) }}
            </p>
          </div>
          <div class="side-block">
            <h4>Event log</h4>
            <ol v-if="recentEvents.length" class="events">
              <li v-for="event in recentEvents" :key="event.seq">
                <span class="ev-seq">#{{ event.seq }}</span>
                <span class="ev-type">{{ event.type }}</span>
                <span class="ev-time">{{ formatClock(event.ts) }}</span>
              </li>
            </ol>
            <p v-else class="muted">No events yet.</p>
          </div>
        </aside>
      </div>
    </template>
  </section>
</template>
