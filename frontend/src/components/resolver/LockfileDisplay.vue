<template>
  <div class="bg-white rounded shadow p-4">
    <h3 class="font-medium text-gray-700 mb-3">Lockfile</h3>
    <div v-if="diamonds.length" class="mb-3 bg-yellow-50 border border-yellow-200 p-2 rounded">
      <p class="text-sm font-medium text-yellow-700 mb-1">Diamond Dependencies Detected:</p>
      <div v-for="d in diamonds" :key="d.package" class="text-xs text-yellow-600">
        <span class="font-mono">{{ d.package }}</span> is depended on by:
        <span class="font-mono">{{ d.sources.join(', ') }}</span>
      </div>
    </div>
    <div class="font-mono text-xs bg-gray-50 rounded p-3 overflow-auto max-h-[400px]">
      <div v-for="(pkg, name) in lockfile.packages" :key="String(name)" class="mb-2">
        <div class="text-gray-900 font-semibold">{{ name }}@{{ pkg.version }}</div>
        <div v-if="Object.keys(pkg.dependencies || {}).length" class="ml-4 text-gray-600">
          <div v-for="(constraint, dep) in pkg.dependencies" :key="String(dep)">
            └ {{ dep }}: {{ constraint }}
          </div>
        </div>
      </div>
    </div>
    <div class="mt-3 flex items-center gap-2">
      <button @click="copyLockfile" class="text-blue-600 text-xs hover:underline">Copy JSON</button>
      <span v-if="copied" class="text-green-600 text-xs">Copied!</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import type { DiamondDep } from '../../types'

const props = defineProps<{
  lockfile: Record<string, any>
  diamonds: DiamondDep[]
}>()

const copied = ref(false)

function copyLockfile() {
  navigator.clipboard.writeText(JSON.stringify(props.lockfile, null, 2))
  copied.value = true
  setTimeout(() => { copied.value = false }, 2000)
}
</script>
