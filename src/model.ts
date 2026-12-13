export type NodeType = 'start' | 'process' | 'decision' | 'end' | 'unknown'
export type BoundingBox = { x: number; y: number; width: number; height: number }
export type Point = [number, number]
export type Confidence = { score: number; reason: string }
export type Provenance = { kind: 'observed' | 'detected' | 'inferred' | 'authored' | 'edited'; evidence: string }
export type Edit = { at: string; field: string; before: string; after: string }
export type Label = { text: string; box?: BoundingBox; confidence: Confidence; provenance: Provenance }
export type Annotation = Label & { id: string; kind: 'note' | 'lane'; box: BoundingBox }
export type Symbol = 'data' | 'document' | 'reference' | 'storage' | 'subroutine'
export type Node = {
  id: string; type: NodeType; text: string; box: BoundingBox; ocrConfidence: Confidence
  confidence: Confidence; provenance: Provenance; history: Edit[]; symbol?: Symbol; outline?: Point[]
}
export type Edge = {
  id: string; source: string | null; target: string | null; direction: 'forward' | 'unknown'
  label?: Label; geometry: Point[]; confidence: Confidence; provenance: Provenance; history: Edit[]
  candidates?: string[]; uncertain?: boolean
}
export type Review = { id: string; kind: 'edge' | 'node' | 'notice'; subject?: string; title: string; detail: string }
export type Graph = {
  title: string; description?: string; width: number; height: number; source: string
  nodes: Node[]; edges: Edge[]; observations: Label[]; annotations?: Annotation[]; notices: Review[]; confirmed: string[]; reviewed: boolean
}
export type Sample = { id: string; title: string; description: string; tag: string; graphic: string; graph: Graph }
export const symbolName: Record<Symbol,string> = { data: 'Input / output', document: 'Document', reference: 'Reference', storage: 'Data store', subroutine: 'Subroutine' }
export const typeName: Record<NodeType, string> = { start: 'Start', process: 'Process', decision: 'Decision', end: 'End', unknown: 'Unclassified' }

export const nodeById = (graph: Graph, id: string | null | undefined) => graph.nodes.find(node => node.id === id)
export const outgoing = (graph: Graph, id: string) => graph.edges.filter(edge => edge.source === id)
export const incoming = (graph: Graph, id: string) => graph.edges.filter(edge => edge.target === id)
export const connected = (edge: Edge) => Boolean(edge.source && edge.target && edge.direction === 'forward' && !edge.uncertain)
export const center = (node: Node): Point => [node.box.x + node.box.width / 2, node.box.y + node.box.height / 2]

export function ordered(graph: Graph) {
  const visited = new Set<string>()
  const result: Node[] = []
  const starts = graph.nodes.filter(node => node.type === 'start')
  for (const first of [...starts, ...graph.nodes]) {
    const queue = [first]
    for (let i = 0; i < queue.length; i++) {
      const node = queue[i]
      if (visited.has(node.id)) continue
      visited.add(node.id)
      result.push(node)
      for (const edge of outgoing(graph, node.id).filter(connected)) {
        const next = nodeById(graph, edge.target)
        if (next) queue.push(next)
      }
    }
  }
  return result
}

export function loopEdges(graph: Graph) {
  const active = new Set<string>()
  const done = new Set<string>()
  const loops = new Set<string>()
  function visit(id: string) {
    active.add(id)
    for (const edge of outgoing(graph, id).filter(connected)) {
      if (!edge.target) continue
      if (active.has(edge.target)) loops.add(edge.id)
      else if (!done.has(edge.target)) visit(edge.target)
    }
    active.delete(id)
    done.add(id)
  }
  for (const node of ordered(graph)) if (!done.has(node.id)) visit(node.id)
  return loops
}

export function pathToEnd(graph: Graph, from?: string, preferred?: string) {
  const start = from || ordered(graph)[0]?.id
  if (!start) return []
  const queue = [{ id: start, route: [] as Edge[] }]
  const visited = new Set([start])
  for (let i = 0; i < queue.length; i++) {
    const { id, route } = queue[i]
    if ((route.length || !preferred) && nodeById(graph, id)?.type === 'end') return route
    const edges = outgoing(graph, id).filter(connected)
    for (const edge of route.length || !preferred ? edges : edges.filter(edge => edge.id === preferred)) {
      if (!edge.target || visited.has(edge.target)) continue
      visited.add(edge.target)
      queue.push({ id: edge.target, route: [...route, edge] })
    }
  }
  return []
}

export function routesToEnds(graph: Graph, from: string, limit = 8) {
  const canFinish = new Set(graph.nodes.filter(node => node.type === 'end').map(node => node.id))
  const stack = [...canFinish]
  while (stack.length) {
    const current = stack.pop()!
    for (const edge of incoming(graph,current).filter(connected)) {
      if (edge.source && !canFinish.has(edge.source)) {
        canFinish.add(edge.source)
        stack.push(edge.source)
      }
    }
  }
  if (!canFinish.has(from)) return []
  const results: Edge[][] = []
  const pending = [{ step: from, path: [] as Edge[], visited: new Set([from]) }]
  let inspected = 0
  while (pending.length && results.length < limit && inspected++ < 2000) {
    const current = pending.pop()!
    if (nodeById(graph,current.step)?.type === 'end') {
      if (current.path.length) results.push(current.path)
      continue
    }
    for (const edge of outgoing(graph,current.step).filter(connected).reverse()) {
      if (edge.target && canFinish.has(edge.target) && !current.visited.has(edge.target)) {
        pending.push({ step: edge.target, path: [...current.path,edge], visited: new Set([...current.visited,edge.target]) })
      }
    }
  }
  return results
}

export function reviews(graph: Graph): Review[] {
  const items: Review[] = graph.notices.filter(item => item.id !== 'components' && (item.id !== 'isolated-text' || !graph.annotations || graph.annotations.some(note => note.confidence.score < .66)))
  const visited = new Set<string>()
  let groups = 0
  for (const node of graph.nodes) {
    if (visited.has(node.id)) continue
    groups++
    const todo = [node.id]
    for (const id of todo) {
      if (visited.has(id)) continue
      visited.add(id)
      for (const edge of graph.edges) {
        if (!connected(edge)) continue
        if (edge.source === id && edge.target && !visited.has(edge.target)) todo.push(edge.target)
        if (edge.target === id && edge.source && !visited.has(edge.source)) todo.push(edge.source)
      }
    }
  }
  if (groups > 1) items.push({ id: 'components', kind: 'notice', title: 'Check disconnected parts',
    detail: `Confirmed connections form ${groups} separate groups. Look for a missing connection or confirm they are separate processes.` })
  for (const node of graph.nodes) {
    if (node.ocrConfidence.score < .66) items.push({
      id: 'text-' + node.id, subject: node.id, kind: 'node', title: 'Check this step’s text',
      detail: 'Read the highlighted area of the original and confirm or correct the detected label.',
    })
    if (node.type === 'unknown' || node.confidence.score < .66) items.push({
      id: 'shape-' + node.id, subject: node.id, kind: 'node', title: 'Check this step’s shape',
      detail: 'Choose the step type shown in the original.',
    })
    const outs = outgoing(graph, node.id)
    const names = new Set(outs.map(edge => edge.label?.text.trim().toLowerCase()).filter(Boolean))
    if (node.type === 'decision' && (outs.length < 2 || (names.size !== outs.length && !outs.some(edge => edge.uncertain)))) items.push({
      id: 'branches-' + node.id, subject: node.id, kind: 'node', title: 'Check these branches',
      detail: 'Give each branch a distinct label and verify that the decision leads to the right steps.',
    })
    if (node.type === 'start' && incoming(graph, node.id).some(connected)) items.push({
      id: 'start-' + node.id, subject: node.id, kind: 'node', title: 'Check this start step',
      detail: 'A connection leads into this starting point. Check its direction or the step type.',
    })
    if (graph.nodes.length > 1 && !graph.edges.some(edge => edge.source === node.id || edge.target === node.id)) items.push({
      id: 'isolated-' + node.id, subject: node.id, kind: 'node', title: 'Check this isolated step',
      detail: 'This step has no detected connections. Compare it with the original.',
    })
  }
  for (const edge of graph.edges) {
    if (!connected(edge) || edge.confidence.score < .66) items.push({
      id: 'edge-' + edge.id, subject: edge.id, kind: 'edge', title: 'Where does this arrow lead?',
      detail: edge.confidence.reason,
    })
    else if (edge.label && edge.label.confidence.score < .66) items.push({
      id: 'edge-' + edge.id, subject: edge.id, kind: 'edge', title: 'Check this branch label',
      detail: `Compare “${edge.label.text}” with the label on the original image.`,
    })
  }
  return items.filter(item => !graph.confirmed.includes(item.id))
}

export function stats(graph: Graph) {
  return {
    steps: graph.nodes.length, decisions: graph.nodes.filter(node => node.type === 'decision').length,
    branches: graph.edges.filter(edge => nodeById(graph, edge.source)?.type === 'decision').length,
    loops: loopEdges(graph).size, unresolved: graph.edges.filter(edge => !connected(edge)).length, checks: reviews(graph).length,
  }
}
export const plural = (number: number, singular: string, pluralWord = singular + 's') => number + ' ' + (number === 1 ? singular : pluralWord)
export function overview(graph: Graph) {
  const info = stats(graph)
  return `This flowchart has ${plural(info.steps, 'step')}, ${plural(info.decisions, 'decision')}, ${plural(info.branches, 'branch', 'branches')}, ${plural(info.loops, 'loop')}, and ${plural(info.unresolved, 'unresolved connection')}.`
}

export function reroute(source: Node, target: Node): Point[] {
  const [sx, sy] = center(source)
  const [tx, ty] = center(target)
  if (source.id === target.id) {
    const right = source.box.x + source.box.width
    return [[right, sy], [right + 30, sy], [right + 30, source.box.y - 20], [sx, source.box.y - 20], [sx, source.box.y]]
  }
  if (Math.abs(tx - sx) > Math.abs(ty - sy) * .8) {
    const sign = Math.sign(tx - sx)
    const a = sx + sign * source.box.width / 2
    const b = tx - sign * target.box.width / 2
    const middle = (a + b) / 2
    return [[a, sy], [middle, sy], [middle, ty], [b, ty]]
  }
  const sign = Math.sign(ty - sy) || 1
  const a = sy + sign * source.box.height / 2
  const b = ty - sign * target.box.height / 2
  const middle = (a + b) / 2
  return [[sx, a], [sx, middle], [tx, middle], [tx, b]]
}
