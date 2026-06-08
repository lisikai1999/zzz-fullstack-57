import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { ResolveResponse, UpgradeImpactResponse } from '../types'
import { resolveDependencies, analyzeUpgradeImpact } from '../api/client'

export const useResolutionStore = defineStore('resolution', () => {
  const loading = ref(false)
  const result = ref<ResolveResponse | null>(null)
  const upgradeResult = ref<UpgradeImpactResponse | null>(null)
  const error = ref<string | null>(null)

  async function resolve(requirements: Record<string, string>) {
    loading.value = true
    error.value = null
    result.value = null
    try {
      result.value = await resolveDependencies(requirements)
    } catch (e: any) {
      error.value = e.response?.data?.detail || e.message
    } finally {
      loading.value = false
    }
  }

  async function analyzeUpgrade(
    currentRequirements: Record<string, string>,
    packageToUpgrade: string,
    targetVersion?: string
  ) {
    loading.value = true
    error.value = null
    upgradeResult.value = null
    try {
      upgradeResult.value = await analyzeUpgradeImpact(
        currentRequirements,
        packageToUpgrade,
        targetVersion
      )
    } catch (e: any) {
      error.value = e.response?.data?.detail || e.message
    } finally {
      loading.value = false
    }
  }

  return { loading, result, upgradeResult, error, resolve, analyzeUpgrade }
})
