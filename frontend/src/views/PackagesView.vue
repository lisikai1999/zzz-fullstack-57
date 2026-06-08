<template>
  <div>
    <div class="flex items-center justify-between mb-6">
      <h2 class="text-2xl font-bold text-gray-800">Packages</h2>
      <button
        @click="showForm = true"
        class="bg-blue-600 text-white px-4 py-2 rounded text-sm hover:bg-blue-700"
      >
        New Package
      </button>
    </div>

    <div v-if="showForm" class="bg-white p-4 rounded shadow mb-6">
      <h3 class="font-medium mb-3">Create Package</h3>
      <div class="flex gap-3">
        <input v-model="newName" placeholder="Package name" class="border rounded px-3 py-1.5 flex-1 text-sm" />
        <input v-model="newDesc" placeholder="Description" class="border rounded px-3 py-1.5 flex-1 text-sm" />
        <button @click="create" class="bg-green-600 text-white px-4 py-1.5 rounded text-sm">Create</button>
        <button @click="showForm = false" class="text-gray-500 text-sm">Cancel</button>
      </div>
    </div>

    <div v-if="store.loading" class="text-gray-500">Loading...</div>
    <div v-else-if="store.error" class="text-red-600">{{ store.error }}</div>

    <div class="grid gap-4">
      <div
        v-for="pkg in store.packages"
        :key="pkg.id"
        class="bg-white p-4 rounded shadow"
      >
        <div class="flex justify-between items-start">
          <div>
            <h3 class="font-semibold text-gray-900">{{ pkg.name }}</h3>
            <p class="text-sm text-gray-500">{{ pkg.description || 'No description' }}</p>
          </div>
          <button @click="selectedPkg = pkg.name; showVersionForm = true" class="text-blue-600 text-sm hover:underline">
            + Version
          </button>
        </div>
        <div class="mt-2 flex flex-wrap gap-2">
          <span
            v-for="v in pkg.versions"
            :key="v.id"
            :class="['text-xs px-2 py-0.5 rounded', v.yanked ? 'bg-red-100 text-red-700 line-through' : 'bg-gray-100 text-gray-700']"
          >
            {{ v.version }}
          </span>
        </div>
      </div>
    </div>

    <div v-if="showVersionForm" class="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
      <div class="bg-white rounded-lg p-6 w-[500px] max-h-[80vh] overflow-auto">
        <h3 class="font-medium mb-3">Publish Version for {{ selectedPkg }}</h3>
        <input v-model="newVersion" placeholder="Version (e.g. 1.2.3)" class="border rounded px-3 py-1.5 w-full mb-3 text-sm" />
        <div class="mb-2 text-sm font-medium text-gray-600">Dependencies:</div>
        <div v-for="(dep, i) in newDeps" :key="i" class="flex gap-2 mb-2">
          <input v-model="dep.name" placeholder="Package name" class="border rounded px-2 py-1 text-sm flex-1" />
          <input v-model="dep.constraint" placeholder="Constraint (e.g. ^1.0.0)" class="border rounded px-2 py-1 text-sm flex-1" />
          <button @click="newDeps.splice(i, 1)" class="text-red-500 text-sm">x</button>
        </div>
        <button @click="newDeps.push({ name: '', constraint: '' })" class="text-blue-600 text-sm mb-3">+ Add dependency</button>
        <div class="flex gap-2 mt-4">
          <button @click="publishVer" class="bg-green-600 text-white px-4 py-1.5 rounded text-sm">Publish</button>
          <button @click="showVersionForm = false" class="text-gray-500 text-sm">Cancel</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { usePackagesStore } from '../stores/packages'

const store = usePackagesStore()
const showForm = ref(false)
const showVersionForm = ref(false)
const newName = ref('')
const newDesc = ref('')
const selectedPkg = ref('')
const newVersion = ref('')
const newDeps = ref<{ name: string; constraint: string }[]>([])

onMounted(() => store.loadPackages())

async function create() {
  if (!newName.value) return
  await store.addPackage(newName.value, newDesc.value)
  newName.value = ''
  newDesc.value = ''
  showForm.value = false
}

async function publishVer() {
  if (!newVersion.value || !selectedPkg.value) return
  const deps = newDeps.value.filter(d => d.name && d.constraint)
  await store.addVersion(selectedPkg.value, newVersion.value, deps)
  newVersion.value = ''
  newDeps.value = []
  showVersionForm.value = false
}
</script>
