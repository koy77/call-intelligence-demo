<script setup lang="ts">
import { ref } from 'vue'
import { createCall, uploadCall } from '../lib/api'
import { SAMPLE_TRANSCRIPTS } from '../lib/samples'
import type { IngestResponse } from '../types'

const emit = defineEmits<{ (e: 'ingested', payload: IngestResponse): void }>()

const transcript = ref('')
const agent = ref('')
const customer = ref('')
const channel = ref('voice')
const externalId = ref('')
const busy = ref(false)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)

function useSample(id: string) {
  const sample = SAMPLE_TRANSCRIPTS.find((item) => item.id === id)
  if (!sample) return
  transcript.value = sample.transcript
  agent.value = sample.agent
  customer.value = sample.customer
  channel.value = 'voice'
  error.value = null
  notice.value = null
}

async function submit() {
  if (busy.value) return
  error.value = null
  notice.value = null
  if (!transcript.value.trim()) {
    error.value = 'Paste a transcript (Agent:/Customer: lines) or pick a sample.'
    return
  }
  busy.value = true
  try {
    const response = await createCall({
      transcript: transcript.value,
      channel: channel.value,
      agent: agent.value || undefined,
      customer: customer.value || undefined,
      external_id: externalId.value.trim() || undefined,
    })
    notice.value = response.replayed
      ? 'Already ingested — opened the existing call.'
      : 'Call queued — watch it process live.'
    emit('ingested', response)
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    busy.value = false
  }
}

async function onFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  busy.value = true
  error.value = null
  notice.value = null
  try {
    const response = await uploadCall(file, {
      external_id: externalId.value.trim(),
      channel: channel.value,
      agent: agent.value,
      customer: customer.value,
    })
    notice.value = `Uploaded ${file.name} — processing started.`
    emit('ingested', response)
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    busy.value = false
    input.value = ''
  }
}
</script>

<template>
  <div class="card panel">
    <header class="panel-head">
      <div>
        <h3>Ingest a call</h3>
        <p class="muted">Transcript text, or a .txt / audio file upload</p>
      </div>
    </header>
    <div class="sample-row">
      <button
        v-for="sample in SAMPLE_TRANSCRIPTS"
        :key="sample.id"
        class="sample-btn"
        type="button"
        @click="useSample(sample.id)"
      >
        {{ sample.label }}
      </button>
    </div>
    <textarea
      v-model="transcript"
      class="input textarea"
      rows="8"
      placeholder="Agent: Thank you for calling…&#10;Customer: I was charged twice…"
    ></textarea>
    <div class="form-row">
      <label class="field">
        <span>Customer</span>
        <input v-model="customer" class="input" placeholder="Andriy M." />
      </label>
      <label class="field">
        <span>Agent</span>
        <input v-model="agent" class="input" placeholder="Olena K." />
      </label>
      <label class="field narrow">
        <span>Channel</span>
        <select v-model="channel" class="input">
          <option value="voice">voice</option>
          <option value="chat">chat</option>
        </select>
      </label>
      <label class="field">
        <span>External ID (idempotency)</span>
        <input v-model="externalId" class="input" placeholder="optional" />
      </label>
    </div>
    <p v-if="error" class="banner error">{{ error }}</p>
    <p v-if="notice" class="banner ok">{{ notice }}</p>
    <div class="form-actions">
      <button class="btn primary" type="button" :disabled="busy" @click="submit">
        {{ busy ? 'Working…' : 'Analyze call' }}
      </button>
      <label class="btn ghost file-btn">
        Upload .txt / audio
        <input type="file" accept=".txt,.wav,.mp3,.m4a,.ogg,.opus,.webm,.flac" hidden @change="onFile" />
      </label>
    </div>
  </div>
</template>
