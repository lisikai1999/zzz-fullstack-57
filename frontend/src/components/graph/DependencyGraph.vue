<template>
  <div class="bg-white rounded shadow p-4 relative">
    <div class="flex items-center justify-between mb-3">
      <h3 class="font-medium text-gray-700">Dependency Graph</h3>
      <div class="flex gap-3 text-xs">
        <span class="flex items-center gap-1"><span class="w-3 h-3 rounded-full bg-blue-500 inline-block"></span> Root</span>
        <span class="flex items-center gap-1"><span class="w-3 h-3 rounded-full bg-green-500 inline-block"></span> Resolved</span>
        <span class="flex items-center gap-1"><span class="w-3 h-3 rounded-full bg-red-500 inline-block"></span> Conflict</span>
        <span class="flex items-center gap-1"><span class="w-3 h-1 bg-orange-500 inline-block"></span> Conflict Path</span>
      </div>
    </div>

    <div class="flex gap-4">
      <div ref="graphContainer" class="border rounded overflow-hidden flex-1" style="height: 450px;"></div>

      <!-- Node drill-down panel -->
      <transition name="slide">
        <div v-if="selectedNode" class="w-64 border rounded p-3 bg-gray-50 overflow-auto" style="max-height: 450px;">
          <div class="flex justify-between items-center mb-2">
            <h4 class="font-semibold text-sm text-gray-800">{{ selectedNode.id }}</h4>
            <button @click="selectedNode = null" class="text-gray-400 hover:text-gray-600 text-sm">✕</button>
          </div>
          <div class="text-xs text-gray-600 mb-3">v{{ selectedNode.version }}</div>

          <div class="mb-3">
            <div class="text-xs font-medium text-gray-500 mb-1">Status</div>
            <span :class="['text-xs px-2 py-0.5 rounded', statusClass(selectedNode.status)]">
              {{ selectedNode.status }}
            </span>
          </div>

          <div v-if="nodeDeps.length" class="mb-3">
            <div class="text-xs font-medium text-gray-500 mb-1">Depends on</div>
            <div v-for="dep in nodeDeps" :key="dep.target" class="text-xs text-gray-700 py-0.5">
              <span class="font-mono cursor-pointer hover:text-blue-600" @click="focusNode(dep.target)">{{ dep.target }}</span>
              <span class="text-gray-400 ml-1">{{ dep.constraint }}</span>
            </div>
          </div>

          <div v-if="nodeDepBy.length" class="mb-3">
            <div class="text-xs font-medium text-gray-500 mb-1">Required by</div>
            <div v-for="dep in nodeDepBy" :key="dep.source" class="text-xs text-gray-700 py-0.5">
              <span class="font-mono cursor-pointer hover:text-blue-600" @click="focusNode(dep.source)">{{ dep.source }}</span>
              <span class="text-gray-400 ml-1">{{ dep.constraint }}</span>
            </div>
          </div>

          <div v-if="conflictPaths.length" class="mb-3">
            <div class="text-xs font-medium text-red-600 mb-1">Conflict paths</div>
            <div v-for="(path, i) in conflictPaths" :key="i" class="text-xs text-red-700 py-0.5 font-mono">
              {{ path.join(' → ') }}
            </div>
            <button @click="highlightConflictPaths" class="text-xs text-orange-600 hover:underline mt-1">
              Highlight on graph
            </button>
          </div>
        </div>
      </transition>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch, onUnmounted } from 'vue'
import * as d3 from 'd3'
import type { GraphData, GraphNode, GraphLink, ConflictPair } from '../../types'

const props = defineProps<{
  graph: GraphData
  conflictPairs?: ConflictPair[]
}>()

const graphContainer = ref<HTMLElement | null>(null)
const selectedNode = ref<GraphNode | null>(null)
const highlightedPaths = ref<Set<string>>(new Set())

let svg: d3.Selection<SVGSVGElement, unknown, null, undefined> | null = null
let simulation: d3.Simulation<any, any> | null = null
let linkElements: d3.Selection<any, any, any, any> | null = null
let nodeElements: d3.Selection<any, any, any, any> | null = null

const nodeDeps = computed(() => {
  if (!selectedNode.value) return []
  return props.graph.links.filter(
    l => (typeof l.source === 'string' ? l.source : (l.source as GraphNode).id) === selectedNode.value!.id
  ).map(l => ({
    target: typeof l.target === 'string' ? l.target : (l.target as GraphNode).id,
    constraint: l.constraint,
  }))
})

const nodeDepBy = computed(() => {
  if (!selectedNode.value) return []
  return props.graph.links.filter(
    l => (typeof l.target === 'string' ? l.target : (l.target as GraphNode).id) === selectedNode.value!.id
  ).map(l => ({
    source: typeof l.source === 'string' ? l.source : (l.source as GraphNode).id,
    constraint: l.constraint,
  }))
})

const conflictPaths = computed(() => {
  if (!selectedNode.value || !props.conflictPairs) return []
  const paths: string[][] = []
  for (const pair of props.conflictPairs) {
    if (pair.package === selectedNode.value.id) {
      if (pair.path_a.length) paths.push([...pair.path_a, pair.package])
      if (pair.path_b.length) paths.push([...pair.path_b, pair.package])
    }
    if (pair.path_a.includes(selectedNode.value.id)) {
      paths.push([...pair.path_a, pair.package])
    }
    if (pair.path_b.includes(selectedNode.value.id)) {
      paths.push([...pair.path_b, pair.package])
    }
  }
  return paths
})

function statusClass(status: string) {
  switch (status) {
    case 'root': return 'bg-blue-100 text-blue-700'
    case 'resolved': return 'bg-green-100 text-green-700'
    case 'conflict': return 'bg-red-100 text-red-700'
    default: return 'bg-gray-100 text-gray-700'
  }
}

function nodeColor(status: string) {
  switch (status) {
    case 'root': return '#3b82f6'
    case 'resolved': return '#22c55e'
    case 'conflict': return '#ef4444'
    default: return '#6b7280'
  }
}

function focusNode(nodeId: string) {
  const node = props.graph.nodes.find(n => n.id === nodeId)
  if (node) selectedNode.value = node
}

function highlightConflictPaths() {
  const pathSet = new Set<string>()

  if (!props.conflictPairs) return
  for (const pair of props.conflictPairs) {
    // BFS from $root to each source, then from source to conflict package
    const pathsToA = findGraphPaths('$root', pair.source_a, 3)
    const pathsFromAToConflict = findGraphPaths(pair.source_a, pair.package, 3)
    const pathsToB = findGraphPaths('$root', pair.source_b, 3)
    const pathsFromBToConflict = findGraphPaths(pair.source_b, pair.package, 3)

    for (const path of [...pathsToA, ...pathsFromAToConflict, ...pathsToB, ...pathsFromBToConflict]) {
      for (let i = 0; i < path.length - 1; i++) {
        pathSet.add(`${path[i]}->${path[i + 1]}`)
      }
    }
  }

  highlightedPaths.value = pathSet
  updateHighlighting()
}

function findGraphPaths(startId: string, endId: string, maxPaths: number = 3): string[][] {
  if (startId === endId) return [[startId]]

  const adjacency: Record<string, string[]> = {}
  for (const link of props.graph.links) {
    const src = typeof link.source === 'string' ? link.source : (link.source as GraphNode).id
    const tgt = typeof link.target === 'string' ? link.target : (link.target as GraphNode).id
    if (!adjacency[src]) adjacency[src] = []
    adjacency[src].push(tgt)
  }

  const results: string[][] = []
  const queue: { node: string; path: string[] }[] = [{ node: startId, path: [startId] }]

  while (queue.length > 0 && results.length < maxPaths) {
    const { node, path } = queue.shift()!
    const neighbors = adjacency[node] || []
    for (const neighbor of neighbors) {
      if (path.includes(neighbor)) continue
      const newPath = [...path, neighbor]
      if (neighbor === endId) {
        results.push(newPath)
        if (results.length >= maxPaths) break
      } else {
        queue.push({ node: neighbor, path: newPath })
      }
    }
  }

  return results
}

function highlightPathBetween(source: string, target: string) {
  const paths = findGraphPaths(source, target, 3)
  const pathSet = new Set<string>()
  for (const path of paths) {
    for (let i = 0; i < path.length - 1; i++) {
      pathSet.add(`${path[i]}->${path[i + 1]}`)
    }
  }
  highlightedPaths.value = pathSet
  updateHighlighting()
}

function updateHighlighting() {
  if (!linkElements || !nodeElements) return

  linkElements
    .attr('stroke', (d: any) => {
      const src = typeof d.source === 'string' ? d.source : d.source.id
      const tgt = typeof d.target === 'string' ? d.target : d.target.id
      if (highlightedPaths.value.has(`${src}->${tgt}`)) return '#f97316'
      if (d.conflict) return '#ef4444'
      return '#94a3b8'
    })
    .attr('stroke-width', (d: any) => {
      const src = typeof d.source === 'string' ? d.source : d.source.id
      const tgt = typeof d.target === 'string' ? d.target : d.target.id
      if (highlightedPaths.value.has(`${src}->${tgt}`)) return 3
      if (d.conflict) return 2
      return 1
    })
    .attr('stroke-dasharray', (d: any) => {
      const src = typeof d.source === 'string' ? d.source : d.source.id
      const tgt = typeof d.target === 'string' ? d.target : d.target.id
      if (highlightedPaths.value.has(`${src}->${tgt}`)) return '8,4'
      if (d.conflict) return '5,3'
      return 'none'
    })

  nodeElements.select('circle')
    .attr('stroke-width', (d: any) => {
      if (highlightedPaths.value.size > 0) {
        for (const key of highlightedPaths.value) {
          if (key.includes(d.id)) return 4
        }
      }
      return 2
    })
    .attr('stroke', (d: any) => {
      if (highlightedPaths.value.size > 0) {
        for (const key of highlightedPaths.value) {
          if (key.includes(d.id)) return '#f97316'
        }
      }
      return '#fff'
    })
}

function render() {
  if (!graphContainer.value) return
  const container = graphContainer.value
  container.innerHTML = ''
  highlightedPaths.value = new Set()

  const width = container.clientWidth
  const height = container.clientHeight

  const nodes: GraphNode[] = props.graph.nodes.map(n => ({ ...n }))
  const links: GraphLink[] = props.graph.links.map(l => ({ ...l }))

  svg = d3.select(container)
    .append('svg')
    .attr('width', width)
    .attr('height', height)

  const g = svg.append('g')

  const zoom = d3.zoom<SVGSVGElement, unknown>()
    .scaleExtent([0.2, 5])
    .on('zoom', (event) => {
      g.attr('transform', event.transform)
    })

  svg.call(zoom)

  // Arrow marker
  const defs = svg.append('defs')
  defs.append('marker')
    .attr('id', 'arrow-normal')
    .attr('viewBox', '0 -5 10 10')
    .attr('refX', 22)
    .attr('refY', 0)
    .attr('markerWidth', 6)
    .attr('markerHeight', 6)
    .attr('orient', 'auto')
    .append('path')
    .attr('d', 'M0,-5L10,0L0,5')
    .attr('fill', '#94a3b8')

  defs.append('marker')
    .attr('id', 'arrow-conflict')
    .attr('viewBox', '0 -5 10 10')
    .attr('refX', 22)
    .attr('refY', 0)
    .attr('markerWidth', 6)
    .attr('markerHeight', 6)
    .attr('orient', 'auto')
    .append('path')
    .attr('d', 'M0,-5L10,0L0,5')
    .attr('fill', '#ef4444')

  defs.append('marker')
    .attr('id', 'arrow-highlight')
    .attr('viewBox', '0 -5 10 10')
    .attr('refX', 22)
    .attr('refY', 0)
    .attr('markerWidth', 6)
    .attr('markerHeight', 6)
    .attr('orient', 'auto')
    .append('path')
    .attr('d', 'M0,-5L10,0L0,5')
    .attr('fill', '#f97316')

  linkElements = g.append('g')
    .selectAll('line')
    .data(links)
    .join('line')
    .attr('stroke', (d: any) => d.conflict ? '#ef4444' : '#94a3b8')
    .attr('stroke-width', (d: any) => d.conflict ? 2 : 1)
    .attr('stroke-dasharray', (d: any) => d.conflict ? '5,3' : 'none')
    .attr('marker-end', (d: any) => d.conflict ? 'url(#arrow-conflict)' : 'url(#arrow-normal)')

  nodeElements = g.append('g')
    .selectAll('g')
    .data(nodes)
    .join('g')
    .call(d3.drag<SVGGElement, GraphNode>()
      .on('start', (event, d: any) => {
        if (!event.active) simulation!.alphaTarget(0.3).restart()
        d.fx = d.x
        d.fy = d.y
      })
      .on('drag', (event, d: any) => {
        d.fx = event.x
        d.fy = event.y
      })
      .on('end', (event, d: any) => {
        if (!event.active) simulation!.alphaTarget(0)
        d.fx = null
        d.fy = null
      }) as any
    )

  nodeElements.append('circle')
    .attr('r', (d: any) => d.id === '$root' ? 14 : 10)
    .attr('fill', (d: any) => nodeColor(d.status))
    .attr('stroke', '#fff')
    .attr('stroke-width', 2)
    .attr('cursor', 'pointer')

  nodeElements.append('text')
    .text((d: any) => d.id === '$root' ? 'root' : d.id)
    .attr('dx', 14)
    .attr('dy', 4)
    .attr('font-size', '11px')
    .attr('fill', '#374151')

  nodeElements.append('text')
    .text((d: any) => d.version !== '*' ? `v${d.version}` : '')
    .attr('dx', 14)
    .attr('dy', 16)
    .attr('font-size', '9px')
    .attr('fill', '#6b7280')

  // Click handler for drill-down
  nodeElements.on('click', (_event: MouseEvent, d: any) => {
    selectedNode.value = d
    highlightedPaths.value = new Set()
    updateHighlighting()
  })

  simulation = d3.forceSimulation<GraphNode>(nodes)
    .force('link', d3.forceLink<GraphNode, GraphLink>(links).id((d: any) => d.id).distance(120))
    .force('charge', d3.forceManyBody().strength(-400))
    .force('center', d3.forceCenter(width / 2, height / 2))
    .force('collision', d3.forceCollide().radius(35))
    .on('tick', () => {
      linkElements!
        .attr('x1', (d: any) => d.source.x)
        .attr('y1', (d: any) => d.source.y)
        .attr('x2', (d: any) => d.target.x)
        .attr('y2', (d: any) => d.target.y)
      nodeElements!.attr('transform', (d: any) => `translate(${d.x},${d.y})`)
    })
}

onMounted(render)
watch(() => props.graph, () => { selectedNode.value = null; render() }, { deep: true })
onUnmounted(() => { if (simulation) simulation.stop() })
</script>

<style scoped>
.slide-enter-active, .slide-leave-active {
  transition: all 0.2s ease;
}
.slide-enter-from, .slide-leave-to {
  opacity: 0;
  transform: translateX(10px);
}
</style>
