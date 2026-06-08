<template>
  <div class="bg-white rounded shadow p-4">
    <h3 class="font-medium text-red-700 mb-3">Conflict Report</h3>

    <!-- Circular dependencies -->
    <div v-if="circular && circular.length" class="mb-4 bg-red-50 border border-red-200 p-3 rounded">
      <p class="text-sm font-medium text-red-700 mb-1">Circular Dependencies:</p>
      <div v-for="(cycle, i) in circular" :key="i" class="text-xs text-red-600 font-mono">
        {{ cycle.join(' → ') }}
      </div>
    </div>

    <!-- Minimal conflict pairs — the key insight -->
    <div v-if="conflictPairs && conflictPairs.length" class="mb-4">
      <div v-for="(pair, i) in conflictPairs" :key="i" class="bg-red-50 border border-red-200 rounded p-3 mb-3">
        <p class="text-sm font-semibold text-red-800 mb-2">
          Conflict on <span class="font-mono bg-red-100 px-1 rounded">{{ pair.package }}</span>
        </p>

        <div class="grid grid-cols-2 gap-3">
          <!-- Constraint A -->
          <div class="bg-white rounded p-2 border border-red-100">
            <div class="text-xs text-gray-500 mb-1">Required by</div>
            <div class="text-sm font-mono text-red-700 font-medium">{{ pair.source_a }}</div>
            <div class="text-xs text-gray-700 mt-1">
              needs <span class="font-mono bg-yellow-50 px-1">{{ pair.package }} {{ pair.constraint_a }}</span>
            </div>
            <div v-if="pair.path_a.length" class="text-xs text-gray-400 mt-1">
              via: {{ pair.path_a.join(' → ') }}
            </div>
          </div>

          <!-- Constraint B -->
          <div class="bg-white rounded p-2 border border-red-100">
            <div class="text-xs text-gray-500 mb-1">Required by</div>
            <div class="text-sm font-mono text-red-700 font-medium">{{ pair.source_b }}</div>
            <div class="text-xs text-gray-700 mt-1">
              needs <span class="font-mono bg-yellow-50 px-1">{{ pair.package }} {{ pair.constraint_b }}</span>
            </div>
            <div v-if="pair.path_b.length" class="text-xs text-gray-400 mt-1">
              via: {{ pair.path_b.join(' → ') }}
            </div>
          </div>
        </div>

        <div class="mt-2 text-xs text-red-600 font-medium text-center">
          ↑ These two constraints have no overlapping versions ↑
        </div>
      </div>
    </div>

    <!-- Full explanation trace (collapsible) -->
    <div v-if="explanation">
      <details class="text-sm">
        <summary class="cursor-pointer text-gray-600 hover:text-gray-800 text-xs">
          Show full resolution trace
        </summary>
        <div class="mt-2 bg-gray-50 rounded p-3 space-y-1">
          <div
            v-for="(line, i) in explanationLines"
            :key="i"
            class="text-xs font-mono text-gray-700 leading-relaxed"
          >
            {{ line }}
          </div>
        </div>
      </details>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { ConflictPair } from '../../types'

const props = defineProps<{
  explanation: string | null
  circular?: string[][]
  conflictPairs?: ConflictPair[]
}>()

const explanationLines = computed(() => {
  if (!props.explanation) return []
  return props.explanation.split('\n').filter(l => l.trim())
})
</script>
