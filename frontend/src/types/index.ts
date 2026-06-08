export interface Package {
  id: number
  name: string
  description: string
  created_at: string
  versions: VersionBrief[]
}

export interface VersionBrief {
  id: number
  version: string
  yanked: boolean
  published_at: string
}

export interface DependencySpec {
  name: string
  constraint: string
}

export interface VersionDetail {
  id: number
  version: string
  major: number
  minor: number
  patch: number
  prerelease: string
  yanked: boolean
  published_at: string
  dependencies: DependencySpec[]
}

export interface GraphNode {
  id: string
  version: string
  status: 'resolved' | 'conflict' | 'root'
  x?: number
  y?: number
  fx?: number | null
  fy?: number | null
}

export interface GraphLink {
  source: string | GraphNode
  target: string | GraphNode
  constraint: string
  conflict: boolean
}

export interface GraphData {
  nodes: GraphNode[]
  links: GraphLink[]
}

export interface ConflictPair {
  package: string
  constraint_a: string
  source_a: string
  path_a: string[]
  constraint_b: string
  source_b: string
  path_b: string[]
}

export interface ResolveResponse {
  success: boolean
  resolution_id: number
  lockfile: Record<string, any> | null
  conflict_explanation: string | null
  conflict_pairs: ConflictPair[]
  graph: GraphData | null
  circular_dependencies: string[][]
  diamond_dependencies: DiamondDep[]
}

export interface DiamondDep {
  package: string
  sources: string[]
  paths: string[][]
}

export interface PackageChange {
  package: string
  old_version: string | null
  new_version: string | null
  change_type: 'added' | 'removed' | 'upgraded' | 'downgraded'
}

export interface ImpactChain {
  target: string
  old_version: string | null
  new_version: string | null
  chain: string[]
  all_chains: string[][]
  reason: string
}

export interface ImpactTree {
  package: string
  old_version: string | null
  new_version: string | null
  children: ImpactTree[]
}

export interface UpgradeImpactResponse {
  feasible: boolean
  new_lockfile: Record<string, any> | null
  changed_packages: PackageChange[]
  impact_chains: ImpactChain[]
  impact_tree: ImpactTree | null
  conflict_explanation: string | null
}
