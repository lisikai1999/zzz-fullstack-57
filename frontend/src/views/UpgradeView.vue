<template>
  <div>
    <h2 class="text-2xl font-bold text-gray-800 mb-6">Upgrade Impact Analysis</h2>

    <div class="bg-white rounded shadow p-4 mb-6">
      <h3 class="font-medium mb-3">Current Requirements</h3>
      <div v-for="(_, i) in requirements" :key="i" class="flex gap-2 mb-2">
        <input v-model="requirements[i].name" placeholder="Package name" class="border rounded px-3 py-1.5 text-sm flex-1" />
        <input v-model="requirements[i].constraint" placeholder="Constraint" class="border rounded px-3 py-1.5 text-sm flex-1" />
        <button @click="requirements.splice(i, 1)" class="text-red-500 text-sm px-2">x</button>
      </div>
      <button @click="requirements.push({ name: '', constraint: '' })" class="text-blue-600 text-sm">+ Add</button>

      <div class="border-t mt-4 pt-4">
        <h3 class="font-medium mb-3">Upgrade Target</h3>
        <div class="flex gap-3">
          <input v-model="upgradePkg" placeholder="Package to upgrade" class="border rounded px-3 py-1.5 text-sm flex-1" />
          <input v-model="targetVersion" placeholder="Target version (empty = latest)" class="border rounded px-3 py-1.5 text-sm flex-1" />
          <button
            @click="doAnalyze"
            :disabled="store.loading"
            class="bg-purple-600 text-white px-4 py-1.5 rounded text-sm hover:bg-purple-700 disabled:opacity-50"
          >
            {{ store.loading ? 'Analyzing...' : 'Analyze Impact' }}
          </button>
        </div>
      </div>
    </div>

    <div v-if="store.error" class="bg-red-50 border border-red-200 text-red-700 p-3 rounded mb-4 text-sm">
      {{ store.error }}
    </div>

    <div v-if="store.upgradeResult">
      <!-- Infeasible -->
      <div v-if="!store.upgradeResult.feasible" class="bg-red-50 border border-red-200 p-4 rounded">
        <p class="text-red-700 font-medium text-sm">Upgrade is not feasible</p>
        <pre v-if="store.upgradeResult.conflict_explanation" class="mt-2 text-xs text-red-600 whitespace-pre-wrap">{{ store.upgradeResult.conflict_explanation }}</pre>
      </div>

      <!-- Feasible: show full cascade -->
      <div v-else>
        <div class="bg-green-50 border border-green-200 p-4 rounded mb-4">
          <p class="text-green-700 font-medium text-sm">Upgrade is feasible</p>
          <p class="text-green-600 text-xs mt-1">{{ store.upgradeResult.changed_packages.length }} package(s) affected</p>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <!-- Direct changes -->
          <div class="bg-white rounded shadow p-4">
            <h4 class="font-medium text-gray-700 mb-3 text-sm">Package Changes</h4>
            <div class="space-y-1">
              <div
                v-for="change in store.upgradeResult.changed_packages"
                :key="change.package"
                :class="['text-sm px-3 py-2 rounded flex items-center justify-between', changeClass(change.change_type)]"
              >
                <span class="font-mono">{{ change.package }}</span>
                <span class="text-xs">
                  <span v-if="change.old_version" class="opacity-60">{{ change.old_version }}</span>
                  <span class="mx-1">→</span>
                  <span v-if="change.new_version" class="font-medium">{{ change.new_version }}</span>
                  <span v-else class="italic">removed</span>
                </span>
              </div>
            </div>
          </div>

          <!-- Transitive cascade -->
          <div class="bg-white rounded shadow p-4">
            <h4 class="font-medium text-gray-700 mb-3 text-sm">Transitive Impact Cascade</h4>
            <div v-if="store.upgradeResult.impact_chains && store.upgradeResult.impact_chains.length" class="space-y-3">
              <div
                v-for="(chain, i) in store.upgradeResult.impact_chains"
                :key="i"
                class="border rounded p-2"
              >
                <div class="flex items-center gap-2 mb-1">
                  <span class="font-mono text-sm font-medium text-gray-800">{{ chain.target }}</span>
                  <span class="text-xs text-gray-500">
                    {{ chain.old_version || '(new)' }} → {{ chain.new_version || '(removed)' }}
                  </span>
                </div>

                <!-- Dependency path visualization -->
                <div class="flex items-center gap-1 text-xs text-gray-500 mb-1">
                  <span v-for="(node, j) in chain.chain" :key="j" class="flex items-center">
                    <span :class="['px-1.5 py-0.5 rounded', j === 0 ? 'bg-purple-100 text-purple-700 font-medium' : 'bg-gray-100 text-gray-600']">
                      {{ node }}
                    </span>
                    <span v-if="j < chain.chain.length - 1" class="mx-0.5 text-gray-300">→</span>
                  </span>
                </div>

                <!-- Additional paths -->
                <div v-if="chain.all_chains && chain.all_chains.length > 1" class="mt-1">
                  <button @click="expandedChains[i] = !expandedChains[i]" class="text-xs text-blue-600 hover:underline">
                    {{ expandedChains[i] ? 'Hide' : 'Show' }} {{ chain.all_chains.length - 1 }} more path(s)
                  </button>
                  <div v-if="expandedChains[i]" class="mt-1 space-y-1">
                    <div v-for="(altPath, k) in chain.all_chains.slice(1)" :key="k" class="flex items-center gap-1 text-xs text-gray-400">
                      <span v-for="(node, j) in altPath" :key="j" class="flex items-center">
                        <span class="px-1 py-0.5 rounded bg-gray-50 text-gray-500">{{ node }}</span>
                        <span v-if="j < altPath.length - 1" class="mx-0.5">→</span>
                      </span>
                    </div>
                  </div>
                </div>

                <!-- Reason -->
                <div class="text-xs text-gray-500 italic">{{ chain.reason }}</div>
              </div>
            </div>
            <div v-else class="text-sm text-gray-500">No transitive impacts detected.</div>
          </div>
        </div>

        <!-- Impact Tree -->
        <div v-if="store.upgradeResult.impact_tree" class="bg-white rounded shadow p-4 mt-6">
          <h4 class="font-medium text-gray-700 mb-3 text-sm">Full Impact Tree</h4>
          <div class="pl-2">
            <ImpactTreeNode :node="store.upgradeResult.impact_tree" :depth="0" />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive } from 'vue'
import { useResolutionStore } from '../stores/resolution'
import ImpactTreeNode from '../components/ImpactTreeNode.vue'

const store = useResolutionStore()
const requirements = ref<{ name: string; constraint: string }[]>([{ name: '', constraint: '' }])
const upgradePkg = ref('')
const targetVersion = ref('')
const expandedChains = reactive<Record<number, boolean>>({})

function doAnalyze() {
  const reqs: Record<string, string> = {}
  for (const r of requirements.value) {
    if (r.name && r.constraint) reqs[r.name] = r.constraint
  }
  if (!upgradePkg.value) return
  Object.keys(expandedChains).forEach(k => delete expandedChains[k as any])
  store.analyzeUpgrade(reqs, upgradePkg.value, targetVersion.value || undefined)
}

function changeClass(type: string) {
  switch (type) {
    case 'added': return 'bg-green-50 text-green-800 border border-green-200'
    case 'removed': return 'bg-red-50 text-red-800 border border-red-200'
    case 'upgraded': return 'bg-blue-50 text-blue-800 border border-blue-200'
    case 'downgraded': return 'bg-yellow-50 text-yellow-800 border border-yellow-200'
    default: return 'bg-gray-50 text-gray-800'
  }
}
</script>
