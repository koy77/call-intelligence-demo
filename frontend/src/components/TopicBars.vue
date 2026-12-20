<script setup lang="ts">
import { computed } from 'vue'
import type { TopicCount } from '../types'
import { titleCase } from '../lib/format'

const props = defineProps<{ topics: TopicCount[] }>()
const max = computed(() => Math.max(1, ...props.topics.map((topic) => topic.calls)))
</script>

<template>
  <div class="card panel">
    <header class="panel-head">
      <div>
        <h3>Top topics</h3>
        <p class="muted">Across completed calls</p>
      </div>
    </header>
    <p v-if="!topics.length" class="muted empty">No completed calls yet.</p>
    <ul v-else class="topic-list">
      <li v-for="topic in topics" :key="topic.topic">
        <span class="topic-name">{{ titleCase(topic.topic) }}</span>
        <div class="topic-track">
          <div class="topic-fill" :style="{ width: `${(topic.calls / max) * 100}%` }"></div>
        </div>
        <span class="topic-count">{{ topic.calls }}</span>
      </li>
    </ul>
  </div>
</template>
