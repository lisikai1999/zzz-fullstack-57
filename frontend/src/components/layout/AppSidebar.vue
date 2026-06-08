<template>
  <aside class="w-56 bg-gray-900 text-white min-h-screen p-4 flex flex-col">
    <h1 class="text-lg font-bold mb-6 px-2">Package Manager</h1>
    <nav class="flex flex-col gap-1">
      <router-link
        v-for="item in navItems"
        :key="item.path"
        :to="item.path"
        class="px-3 py-2 rounded text-sm hover:bg-gray-700 transition-colors"
        active-class="bg-gray-700 font-medium"
      >
        {{ item.label }}
      </router-link>
    </nav>
  </aside>
</template>

<script setup lang="ts">
const navItems = [
  { path: '/packages', label: 'Packages' },
  { path: '/resolver', label: 'Dependency Resolver' },
  { path: '/upgrade', label: 'Upgrade Impact' },
]
</script>
