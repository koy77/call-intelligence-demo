<script setup lang="ts">
import type { CallSummary } from '../types'
import { formatClock, formatScore, sentimentClass, shortId, titleCase } from '../lib/format'

defineProps<{
  calls: CallSummary[]
  total: number
  loading: boolean
  selectedId: string | null
  q: string
  status: string
}>()

const emit = defineEmits<{
  (e: 'update:q', value: string): void
  (e: 'update:status', value: string): void
  (e: 'select', id: string): void
}>()

const statuses = ['', 'queued', 'transcribing', 'analyzing', 'done', 'failed']
</script>

<template>
  <div class="card panel table-panel">
    <header class="panel-head">
      <div>
        <h3>Calls <span class="count">{{ total }}</span></h3>
        <p class="muted">Live queue, transcripts and scores</p>
      </div>
      <div class="table-controls">
        <input
          :value="q"
          class="input small"
          type="search"
          placeholder="Search transcripts…"
          aria-label="Search transcripts"
          @input="emit('update:q', ($event.target as HTMLInputElement).value)"
        />
        <select
          :value="status"
          class="input small"
          aria-label="Filter by status"
          @change="emit('update:status', ($event.target as HTMLSelectElement).value)"
        >
          <option v-for="s in statuses" :key="s" :value="s">{{ s ? titleCase(s) : 'All statuses' }}</option>
        </select>
      </div>
    </header>
    <div class="table-wrap">
      <table class="calls">
        <thead>
          <tr>
            <th>Call</th>
            <th>Customer</th>
            <th>Status</th>
            <th>Sentiment</th>
            <th>Topics</th>
            <th>Time</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!calls.length && !loading">
            <td colspan="6" class="muted empty">No calls yet — run a sample transcript to start the pipeline.</td>
          </tr>
          <tr v-if="loading && !calls.length">
            <td colspan="6" class="muted empty">Loading…</td>
          </tr>
          <tr
            v-for="call in calls"
            :key="call.id"
            :class="{ selected: call.id === selectedId }"
            tabindex="0"
            @click="emit('select', call.id)"
            @keydown.enter="emit('select', call.id)"
          >
            <td>
              <div class="cell-main">{{ call.external_id || shortId(call.id) }}</div>
              <div class="cell-sub">{{ call.channel }} · {{ call.segments_count ?? 0 }} turns</div>
            </td>
            <td>
              <div class="cell-main">{{ call.customer || '—' }}</div>
              <div class="cell-sub">{{ call.agent ? `agent ${call.agent}` : 'any agent' }}</div>
            </td>
            <td>
              <span class="status" :class="`status-${call.status}`">{{ titleCase(call.status) }}</span>
            </td>
            <td>
              <span class="score" :class="sentimentClass(call.overall_sentiment)">
                {{ formatScore(call.overall_sentiment) }}
              </span>
            </td>
            <td>
              <span v-for="t in call.topics.slice(0, 2)" :key="t" class="chip">{{ t }}</span>
              <span v-if="call.topics.length > 2" class="chip muted">+{{ call.topics.length - 2 }}</span>
            </td>
            <td class="cell-sub">{{ formatClock(call.finished_at || call.created_at) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
