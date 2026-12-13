import { useLayoutEffect, useId, useRef, useState } from 'react'
import type { PointerEvent as ReactPointer } from 'react'
import { Focus, LocateFixed, Minus, Plus } from 'lucide-react'
import { center, nodeById, symbolName, typeName } from './model'
import type { Edge, Graph, Node, Point } from './model'

export function shape(node: Node) {
  const { x, y, width: w, height: h } = node.box
  if (node.outline?.length) return <polygon points={node.outline.map(([px,py]) => `${x+px*w},${y+py*h}`).join(' ')}/>
  if (node.type === 'decision') return <polygon points={`${x+w/2},${y} ${x+w},${y+h/2} ${x+w/2},${y+h} ${x},${y+h/2}`} />
  return <rect x={x} y={y} width={w} height={h} rx={node.type === 'start' || node.type === 'end' ? h/2 : 6} />
}

function labelPosition(edge: Edge): Point {
  const box = edge.label?.box
  if (box) return [box.x + box.width / 2, box.y + box.height / 2]
  const index = Math.max(0, Math.floor((edge.geometry.length - 1) / 2))
  const a = edge.geometry[index] || [0, 0]
  const b = edge.geometry[index + 1] || a
  return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]
}

function wrap(text: string, limit: number) {
  const lines: string[] = []
  for (const word of text.split(/\s+/)) {
    if (lines.length && lines[lines.length - 1].length + word.length < limit) lines[lines.length - 1] += ' ' + word
    else lines.push(word)
  }
  return lines.flatMap(line => line.length > limit ? line.match(new RegExp('.{1,' + limit + '}', 'gu')) || [line] : [line])
}

function drawingUnit(graph: Graph) { return Math.max(.56, Math.min(graph.width, graph.height) / 470) }
function nodeFont(node: Node, unit: number) {
  return Math.min(16.5*unit,node.box.height*.42,node.box.width*.25)
}

export function GraphDrawing({ graph, selected, selectedEdge, onNode, onEdge, route = [], lit = 0, overlay = false, matches, candidates, selectedNote, onNote }: {
  graph: Graph; selected?: string; selectedEdge?: string; onNode?: (id: string) => void; onEdge?: (id: string) => void
  route?: Edge[]; lit?: number; overlay?: boolean; matches?: Set<string>; candidates?: Set<string>; selectedNote?: string; onNote?: (id: string) => void
}) {
  const marker = useId().replaceAll(':', '')
  const unit = drawingUnit(graph)
  const active = new Set(route.slice(0, lit).map(edge => edge.id))
  const currentNodes = new Set(route.slice(0, lit).flatMap(edge => [edge.source, edge.target]))
  return (
    <svg className={overlay ? 'drawing overlay-drawing' : 'drawing'} viewBox={`0 0 ${graph.width} ${graph.height}`} aria-label={overlay ? 'Detections on original image' : 'Interactive flowchart'} role={overlay ? undefined : "group"} aria-hidden={overlay || undefined}>
      <defs>
        {['normal', 'active', 'warning'].map(name => <marker key={name} id={marker + name} viewBox="0 0 9 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path className={`arrow-${name}`} d="M0 0 9 5 0 10z"/></marker>)}
      </defs>
      {graph.edges.filter(edge => edge.geometry.length > 1).map(edge => {
        const color = edge.uncertain || edge.direction === 'unknown' ? 'warning' : active.has(edge.id) || selected === edge.source || selectedEdge === edge.id ? 'active' : 'normal'
        const points = edge.geometry.map(point => point.join(',')).join(' ')
        const [x, y] = labelPosition(edge)
        const text = edge.label?.text
        const labelSize = Math.min(13*unit,edge.label?.box ? Math.max(7*unit,edge.label.box.height*1.12) : Infinity)
        const badgeWidth = Math.max(28*unit, (text?.length || 0) * labelSize*.59 + 14*unit)
        return <g key={edge.id} className={'svg-edge ' + color + (selectedEdge === edge.id ? ' edge-selected' : '')}
          onClick={onEdge ? event => { event.stopPropagation(); onEdge(edge.id) } : undefined}>
          <polyline className="wire-hit" points={points} fill="none" strokeWidth={17 * unit}/>
          <polyline className="wire" pathLength={!overlay && color !== 'warning' ? 1 : undefined} points={points} fill="none" strokeWidth={1.7 * unit} markerEnd={!overlay && edge.direction === 'forward' ? `url(#${marker + color})` : undefined}/>
          {!overlay && text && <g className="wire-label">
            <rect x={x - badgeWidth/2} y={y - labelSize*.87} width={badgeWidth} height={labelSize*1.74} rx={5*unit}/>
            <text x={x} y={y + .2*unit} fontSize={labelSize} textAnchor="middle" dominantBaseline="central">{text}</text>
          </g>}
        </g>
      })}
      {graph.nodes.map(node => {
        const [x, y] = center(node)
        const visible = matches?.has(node.id) ?? true
        const text = node.text || 'Untitled'
        let size = nodeFont(node,unit)
        const textWidth=node.box.width*(node.type==='decision' ? .68 : .90)
        let lines = wrap(text,Math.max(4,Math.floor(textWidth/(size*.55))))
        if (lines.length*size*1.18>node.box.height*.79) {
          size=Math.min(size, node.box.height*.74/(lines.length*1.18))
          lines=wrap(text,Math.max(4,Math.floor(textWidth/(size*.55))))
        }
        return <g key={node.id} className={`svg-node ${node.type} ${selected === node.id ? 'selected' : ''} ${currentNodes.has(node.id) ? 'on-route' : ''} ${candidates?.has(node.id) ? 'candidate' : ''}`}
          style={{ opacity: visible ? undefined : .27, '--shape-stroke': unit * 1.45 } as React.CSSProperties}
          role={onNode && !overlay ? 'button' : undefined} tabIndex={onNode && !overlay ? 0 : undefined}
          aria-label={onNode ? `${node.symbol ? symbolName[node.symbol] : typeName[node.type]}, ${node.text}` : undefined}
          aria-pressed={onNode ? selected === node.id : undefined}
          onClick={onNode ? event => { event.stopPropagation(); onNode(node.id) } : undefined}
          onKeyDown={onNode ? event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onNode(node.id) } } : undefined}>
          <title>{node.text}</title>
          {shape(node)}
          {!overlay && <text textAnchor="middle" dominantBaseline="central" fontSize={size}>
            {lines.map((line, index) => <tspan key={index} x={x} y={y + (index - (lines.length-1)/2) * (size * 1.18)}>{line}</tspan>)}
          </text>}
        </g>
      })}
      {(graph.annotations || []).map(note => {
        const {x,y,width,height} = note.box
        const active = note.id === selectedNote
        const lines = note.text.split('\n')
        const size = Math.min(13.5*unit,height/Math.max(1.3,lines.length*1.17),width/Math.max(1,...lines.map(line => line.length*.6)))
        const activate = onNote ? () => onNote(note.id) : undefined
        return <g key={note.id} className={'svg-annotation'+(active ? ' current' : '')}
          role={activate && !overlay ? 'button' : undefined} tabIndex={activate && !overlay ? 0 : undefined}
          aria-label={activate && !overlay ? (note.kind === 'lane' ? 'Section heading, ' : 'Annotation, ') + note.text : undefined}
          onClick={activate} onKeyDown={activate ? event => {
            if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); activate() }
          } : undefined}>
          <rect x={x-4*unit} y={y-4*unit} width={width+8*unit} height={height+8*unit}
            rx={3*unit} strokeWidth={(active ? 2.1 : 1.1)*unit}/>
          {!overlay && <text x={x} y={y} fontSize={size}>{lines.map((line,index) =>
            <tspan key={index} x={x} y={y+size*(index*1.18+1)}>{line}</tspan>)}</text>}
        </g>
      })}
    </svg>
  )
}

export function Canvas({ graph, selected, selectedEdge, onNode, onEdge, route, lit, matches, candidates, selectedNote, onNote }: {
  graph: Graph; selected?: string; selectedEdge?: string; onNode: (id: string) => void; onEdge: (id: string) => void
  route: Edge[]; lit: number; matches?: Set<string>; candidates?: Set<string>; selectedNote?: string; onNote?: (id: string) => void
}) {
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [dragging, setDragging] = useState(false)
  const stage = useRef<HTMLDivElement>(null)
  const priorSelection = useRef(selected)

  function focusStep(force = true) {
    const box = stage.current?.getBoundingClientRect()
    const node = nodeById(graph,selected)
    if (!box || !node) return
    const fit = Math.min(box.width/graph.width,box.height/graph.height)
    if (fit<=0) return
    const currentSize = nodeFont(node,drawingUnit(graph))*fit*zoom
    const [x,y] = center(node)
    const outside = Math.abs((x-graph.width/2)*fit*zoom+pan.x)>box.width*.45
      || Math.abs((y-graph.height/2)*fit*zoom+pan.y)>box.height*.45
    if (!force && currentSize>=10 && !outside) return
    const next = Math.min(20,Math.max(zoom,14/(nodeFont(node,drawingUnit(graph))*fit)))
    setZoom(next)
    setPan({ x: (graph.width/2-x)*fit*next, y: (graph.height/2-y)*fit*next })
  }

  useLayoutEffect(() => {
    if (priorSelection.current !== selected) focusStep(false)
    priorSelection.current = selected
  }, [selected])
  const drag = useRef<{ x: number; y: number; pan: typeof pan } | null>(null)
  function start(event: ReactPointer<HTMLDivElement>) {
    if (event.button !== 0 || (event.target as Element).closest('.svg-node, .svg-edge, .svg-annotation, button')) return
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = { x: event.clientX, y: event.clientY, pan }
    setDragging(true)
  }
  function move(event: ReactPointer<HTMLDivElement>) {
    if (!drag.current) return
    const initial = drag.current
    setPan({ x: initial.pan.x + event.clientX - initial.x, y: initial.pan.y + event.clientY - initial.y })
  }
  function stop() { drag.current = null; setDragging(false) }
  function scale(by: number) {
    const next = Math.max(.45, Math.min(20, Math.round((zoom+by*Math.max(1,zoom/1.6))*20)/20))
    setPan({ x: pan.x*next/zoom, y: pan.y*next/zoom })
    setZoom(next)
  }
  return <div className={'graph-area' + (dragging ? ' dragging' : '')} onPointerDown={start} onPointerMove={move} onPointerUp={stop} onPointerCancel={stop}>
    <div ref={stage} className="graph-stage">
      <div className="graph-transform" style={{ transform: `translate(${pan.x}px,${pan.y}px) scale(${zoom})` }}>
        <GraphDrawing {...{ graph, selected, selectedEdge, onNode, onEdge, route, lit, matches, candidates, selectedNote, onNote }} />
      </div>
    </div>
    <div className="graph-legend" aria-label="Canvas legend"><span><i/> Selected</span><span><i/> Needs review</span></div>
    <div className="zoom-controls" aria-label="Canvas zoom">
      <button title="Zoom out" aria-label="Zoom out" onClick={() => scale(-.15)} disabled={zoom <= .45}><Minus size={15}/></button>
      <output aria-label="Zoom level">{Math.round(zoom*100)}%</output>
      <button title="Zoom in" aria-label="Zoom in" onClick={() => scale(.15)} disabled={zoom >= 20}><Plus size={15}/></button>
      <button title="Focus selected step" aria-label="Focus selected step" onClick={() => focusStep()} disabled={!selected}><Focus size={15}/></button>
      <button className="fit" title="Fit to canvas" aria-label="Fit to canvas" onClick={() => { setPan({x: 0, y: 0}); setZoom(1) }}><LocateFixed size={15}/></button>
    </div>
  </div>
}
