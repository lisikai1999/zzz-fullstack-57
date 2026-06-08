<template>
  <div>
    <h2 class="text-2xl font-bold text-gray-800 mb-6">Dependency Resolver</h2>

    <div class="bg-white rounded shadow p-4 mb-6">
      <h3 class="font-medium mb-3">Requirements</h3>
      <div v-for="(_, i) in requirements" :key="i" class="flex gap-2 mb-2">
        <input v-model="requirements[i].name" placeholder="Package name" class="border rounded px-3 py-1.5 text-sm flex-1" />
        <input v-model="requirements[i].constraint" placeholder="Constraint (e.g. ^1.0.0)" class="border rounded px-3 py-1.5 text-sm flex-1" />
        <button @click="requirements.splice(i, 1)" class="text-red-500 text-sm px-2">x</button>
      </div>
      <div class="flex gap-2 mt-3">
        <button @click="requirements.push({ name: '', constraint: '' })" class="text-blue-600 text-sm">+ Add requirement</button>
        <button
          @click="doResolve"
          :disabled="store.loading"
          class="ml-auto bg-blue-600 text-white px-4 py-1.5 rounded text-sm hover:bg-blue-700 disabled:opacity-50"
        >
          {{ store.loading ? 'Resolving...' : 'Resolve' }}
        </button>
      </div>
    </div>

    <div v-if="store.error" class="bg-red-50 border border-red-200 text-red-700 p-3 rounded mb-4 text-sm">
      {{ store.error }}
    </div>

    <div v-if="store.result" class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div>
        <div v-if="store.result.success" class="bg-green-50 border border-green-200 p-3 rounded mb-4">
          <span class="text-green-700 font-medium text-sm">Resolution successful</span>
        </div>
        <div v-else class="bg-red-50 border border-red-200 p-3 rounded mb-4">
          <span class="text-red-700 font-medium text-sm">Resolution failed</span>
        </div>

        <ConflictReport v-if="!store.result.success" :explanation="store.result.conflict_explanation" :circular="store.result.circular_dependencies" :conflictPairs="store.result.conflict_pairs" />
        <LockfileDisplay v-if="store.result.lockfile" :lockfile="store.result.lockfile" :diamonds="store.result.diamond_dependencies" />
      </div>

      <div v-if="store.result.graph">
        <DependencyGraph :graph="store.result.graph" :conflictPairs="store.result.conflict_pairs" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useResolutionStore } from '../stores/resolution'
import DependencyGraph from '../components/graph/DependencyGraph.vue'
import LockfileDisplay from '../components/resolver/LockfileDisplay.vue'
import ConflictReport from '../components/resolver/ConflictReport.vue'

const store = useResolutionStore()
const requirements = ref<{ name: string; constraint: string }[]>([
  { name: '', constraint: '' },
])

function doResolve() {
  const reqs: Record<string, string> = {}
  for (const r of requirements.value) {
    if (r.name && r.constraint) reqs[r.name] = r.constraint
  }
  if (Object.keys(reqs).length === 0) return
  store.resolve(reqs)
}
</script>
