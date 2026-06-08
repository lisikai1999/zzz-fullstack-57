<template>
  <div class="border-l border-gray-200 pl-3 py-1">
    <div class="flex items-center gap-2 cursor-pointer" @click="expanded = !expanded">
      <span v-if="node.children.length" class="text-xs text-gray-400">{{ expanded ? '▼' : '▶' }}</span>
      <span v-else class="text-xs text-gray-300 w-3">·</span>
      <span class="font-mono text-sm text-gray-800">{{ node.package }}</span>
      <span class="text-xs text-gray-500">
        {{ node.old_version || '(new)' }} → {{ node.new_version || '(removed)' }}
      </span>
    </div>
    <div v-if="expanded && node.children.length" class="ml-2 mt-1">
      <ImpactTreeNode v-for="(child, i) in node.children" :key="i" :node="child" :depth="depth + 1" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import type { ImpactTree } from '../types'

const props = defineProps<{
  node: ImpactTree
  depth: number
}>()

const expanded = ref(props.depth < 2)
</script>
