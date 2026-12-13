import { connected } from './model'
import type { Edge, Graph } from './model'

type DirectedEdge = Edge & { source: string; target: string }
type Ending = 'end' | 'endpoint' | 'review' | 'loop'
export type Route = {
  from: string
  to: string
  edges: DirectedEdge[]
  ending: Ending
  reviewEdge?: string
}

export const routeEnding: Record<Ending, string> = {
  end: 'Reaches an end step',
  endpoint: 'Last connected step',
  review: 'Stops at a connection needing review',
  loop: 'Returns to an earlier step',
}

function directed(edge: Edge): edge is DirectedEdge {
  return connected(edge)
}

export function exploreRoutes(graph: Graph, selected?: string) {
  const nodes = new Map(graph.nodes.map(node => [node.id, node]))
  const outgoing = new Map<string, DirectedEdge[]>()
  const targets = new Set<string>()
  const pending = new Map<string, string>()
  for (const edge of graph.edges) {
    if (directed(edge) && nodes.has(edge.source) && nodes.has(edge.target)) {
      const list = outgoing.get(edge.source) ?? []
      list.push(edge)
      outgoing.set(edge.source, list)
      targets.add(edge.target)
    } else {
      if (edge.source && !pending.has(edge.source)) pending.set(edge.source, edge.id)
      if (edge.target && edge.direction === 'unknown' && !pending.has(edge.target)) pending.set(edge.target, edge.id)
    }
  }

  const active = graph.nodes.filter(node => node.type !== 'end' && outgoing.has(node.id))
  const starts = active.filter(node => node.type === 'start').map(node => node.id)
  const roots = active.filter(node => !targets.has(node.id)).map(node => node.id)
  const origins = new Set([...starts, ...roots])
  // Cover separate cyclic components that have no entry node.
  const reached = new Set<string>()
  function visit(from: string) {
    const queue = [from]
    for (let index = 0; index < queue.length; index++) {
      const node = queue[index]
      if (reached.has(node)) continue
      reached.add(node)
      for (const edge of outgoing.get(node) ?? []) queue.push(edge.target)
    }
  }
  origins.forEach(visit)
  for (const node of active) {
    if (reached.has(node.id)) continue
    origins.add(node.id)
    visit(node.id)
  }

  function endingOf(id: string): Ending | undefined {
    if (nodes.get(id)?.type === 'end') return 'end'
    if (!outgoing.has(id)) return pending.has(id) ? 'review' : 'endpoint'
    return
  }

  function identify(from: string, to: string, edges: DirectedEdge[], ending: Ending): Route {
    return { from, to, edges, ending, reviewEdge: ending === 'review' ? pending.get(to) : undefined }
  }

  // Breadth-first traversal guarantees a reachable End is found even in a
  // graph with many intersecting branches or cycles.
  function destinations(from: string) {
    const routes: Route[] = []
    const parents = new Map<string, DirectedEdge>()
    const visited = new Set([from])
    const ahead = [from]
    function reconstruct(to: string) {
      const path: DirectedEdge[] = []
      for (let edge = parents.get(to); edge; edge = parents.get(edge.source)) path.push(edge)
      return path.reverse()
    }
    for (let i = 0; i < ahead.length; i++) {
      const to = ahead[i]
      const ending = to === from ? undefined : endingOf(to)
      if (ending) {
        routes.push(identify(from,to,reconstruct(to),ending))
        continue
      }
      if (to !== from && pending.has(to)) routes.push(identify(from,to,reconstruct(to),'review'))
      for (const edge of outgoing.get(to) ?? []) {
        if (visited.has(edge.target)) continue
        visited.add(edge.target)
        parents.set(edge.target,edge)
        ahead.push(edge.target)
      }
    }
    return routes
  }

  // Include alternative branches and show a cycle once before stopping.
  function alternatives(from: string, limit = 10) {
    const routes: Route[] = []
    const ahead = [{ to: from, edges: [] as DirectedEdge[], visited: new Set([from]) }]
    let inspected = 0
    while (ahead.length && inspected++ < 1200 && routes.length < limit) {
      const { to,edges,visited } = ahead.pop()!
      const ending = edges.length ? endingOf(to) : undefined
      if (ending) {
        routes.push(identify(from,to,edges,ending))
        continue
      }
      for (const edge of (outgoing.get(to) ?? []).slice().reverse()) {
        const nextEdges = [...edges,edge]
        if (visited.has(edge.target)) routes.push(identify(from,edge.target,nextEdges,'loop'))
        else ahead.push({ to: edge.target, edges: nextEdges, visited: new Set([...visited,edge.target]) })
        if (routes.length >= limit) break
      }
    }
    return routes
  }

  const rank: Record<Ending,number> = { end: 0, endpoint: 1, review: 2, loop: 3 }
  const strongest = (a: Route, b: Route) => rank[a.ending]-rank[b.ending]
    || Number(nodes.get(b.from)?.type === 'start')-Number(nodes.get(a.from)?.type === 'start')
    || (a.ending === 'end' ? a.edges.length-b.edges.length : b.edges.length-a.edges.length)
  const basic = [...origins].flatMap(from => {
    const paths = destinations(from)
    return paths.length ? paths : alternatives(from,1)
  }).sort(strongest)
  const preferred = basic[0]
  const selectedRoutes = selected && outgoing.has(selected)
    ? [...destinations(selected), ...alternatives(selected)].sort(strongest) : []
  const branching = [...new Set([preferred?.from, ...starts.slice(0,4)])].flatMap(from => from ? alternatives(from) : [])
  const options = new Map<string,Route>()
  for (const route of [preferred, ...selectedRoutes.slice(0,4), ...[...basic, ...branching].sort(strongest)]) {
    if (route) {
      const key = route.edges.map(edge => edge.id).join('/')
      if (!options.has(key)) options.set(key,route)
    }
    if (options.size === 12) break
  }
  return { preferred, options: [...options.entries()], reviewEdge: pending.values().next().value as string | undefined }
}
