import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Package } from '../types'
import { fetchPackages, createPackage, publishVersion, yankVersion } from '../api/client'
import type { DependencySpec } from '../types'

export const usePackagesStore = defineStore('packages', () => {
  const packages = ref<Package[]>([])
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function loadPackages() {
    loading.value = true
    error.value = null
    try {
      packages.value = await fetchPackages()
    } catch (e: any) {
      error.value = e.response?.data?.detail || e.message
    } finally {
      loading.value = false
    }
  }

  async function addPackage(name: string, description: string) {
    try {
      const pkg = await createPackage(name, description)
      packages.value.push(pkg)
      return pkg
    } catch (e: any) {
      error.value = e.response?.data?.detail || e.message
      throw e
    }
  }

  async function addVersion(packageName: string, version: string, deps: DependencySpec[]) {
    try {
      await publishVersion(packageName, version, deps)
      await loadPackages()
    } catch (e: any) {
      error.value = e.response?.data?.detail || e.message
      throw e
    }
  }

  async function yank(packageName: string, version: string) {
    try {
      await yankVersion(packageName, version)
      await loadPackages()
    } catch (e: any) {
      error.value = e.response?.data?.detail || e.message
      throw e
    }
  }

  return { packages, loading, error, loadPackages, addPackage, addVersion, yank }
})
