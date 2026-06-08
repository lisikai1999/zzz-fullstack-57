import axios from 'axios'
import type {
  Package,
  VersionDetail,
  ResolveResponse,
  UpgradeImpactResponse,
  DependencySpec,
} from '../types'

const api = axios.create({
  baseURL: '/api',
})

export async function fetchPackages(): Promise<Package[]> {
  const { data } = await api.get('/packages')
  return data
}

export async function createPackage(name: string, description: string): Promise<Package> {
  const { data } = await api.post('/packages', { name, description })
  return data
}

export async function getPackage(name: string): Promise<Package> {
  const { data } = await api.get(`/packages/${name}`)
  return data
}

export async function publishVersion(
  packageName: string,
  version: string,
  dependencies: DependencySpec[]
): Promise<VersionDetail> {
  const { data } = await api.post(`/packages/${packageName}/versions`, {
    version,
    dependencies,
  })
  return data
}

export async function yankVersion(packageName: string, version: string): Promise<void> {
  await api.delete(`/packages/${packageName}/versions/${version}`)
}

export async function resolveDependencies(
  requirements: Record<string, string>
): Promise<ResolveResponse> {
  const { data } = await api.post('/resolve', { requirements })
  return data
}

export async function analyzeUpgradeImpact(
  currentRequirements: Record<string, string>,
  packageToUpgrade: string,
  targetVersion?: string
): Promise<UpgradeImpactResponse> {
  const { data } = await api.post('/upgrade-impact', {
    current_requirements: currentRequirements,
    package_to_upgrade: packageToUpgrade,
    target_version: targetVersion || null,
  })
  return data
}
