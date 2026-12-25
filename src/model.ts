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

export function displayPath(points: Point[], unit: number): Point[] {
  const path = points.filter((point,index) => index === 0 || point[0] !== points[index-1][0] || point[1] !== points[index-1][1])
  // Short hooks picked up from the original arrowhead should not steer the SVG marker.
  for (let pass = 0; pass < 2; pass++) {
    const tip = path.at(-1)
    while (tip && path.length > 2) {
      const [a,b] = path.slice(-3,-1)
      const short = Math.hypot(tip[0]-b[0],tip[1]-b[1])
      const shaft = Math.hypot(b[0]-a[0],b[1]-a[1])
      const alignment = (b[0]-a[0])*(tip[0]-b[0]) + (b[1]-a[1])*(tip[1]-b[1])
      if (short > unit*5.5 || shaft < short*2.5 || alignment < .45*short*shaft) break
      path.splice(path.length-2,1)
    }
    path.reverse()
  }
  return path.length >= 2 ? path : points
}

function crossesBox(a: Point, b: Point, {x,y,width,height}: BoundingBox) {
  const padding = 3
  return Math.max(a[0],b[0]) > x-padding && Math.min(a[0],b[0]) < x+width+padding
    && Math.max(a[1],b[1]) > y-padding && Math.min(a[1],b[1]) < y+height+padding
}

export function reroute(source: Node, target: Node, nodes: Node[] = []): Point[] {
  const [sx, sy] = center(source)
  const [tx, ty] = center(target)
  if (source.id === target.id) {
    const right = source.box.x + source.box.width
    return [[right, sy], [right + 30, sy], [right + 30, source.box.y - 20], [sx, source.box.y - 20], [sx, source.box.y]]
  }
  const routes: Point[][] = []
  const xSign = Math.sign(tx-sx) || 1
  const ySign = Math.sign(ty-sy) || 1
  const ax = sx + xSign*source.box.width/2, bx = tx - xSign*target.box.width/2
  const ay = sy + ySign*source.box.height/2, by = ty - ySign*target.box.height/2
  if ((bx-ax)*xSign > 4) {
    for (const ratio of [.5,.25,.75]) {
      const middle = ax + (bx-ax)*ratio
      routes.push([[ax,sy],[middle,sy],[middle,ty],[bx,ty]])
    }
  }
  if ((by-ay)*ySign > 4) {
    for (const ratio of [.5,.25,.75]) {
      const middle = ay + (by-ay)*ratio
      routes.push([[sx,ay],[sx,middle],[tx,middle],[tx,by]])
    }
  }
  for (const sign of [-1,1]) {
    const a = sx+sign*source.box.width/2, b = tx+sign*target.box.width/2
    const out = sign*(Math.max(a*sign,b*sign)+Math.max(12,Math.min(source.box.height,target.box.height)*.35))
    routes.push([[a,sy],[out,sy],[out,ty],[b,ty]])
  }
  const obstacles = nodes.filter(node => node.id !== source.id && node.id !== target.id)
  const cost = (path: Point[]) => path.slice(1).reduce((sum,point,i) => {
    const previous = path[i]
    return sum + Math.hypot(point[0]-previous[0],point[1]-previous[1]) + 1e4*obstacles.filter(node => crossesBox(previous,point,node.box)).length
  },0)
  return routes.sort((a,b) => cost(a)-cost(b))[0]
}
