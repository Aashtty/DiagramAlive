import { useLayoutEffect, useId, useMemo, useRef, useState } from 'react'
import type { PointerEvent as ReactPointer, ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { Focus, LocateFixed, Minus, Network, Plus } from 'lucide-react'
import { center, connected, displayPath, nodeById, symbolName, typeName } from './model'
import type { Edge, Graph, Node, Point } from './model'

export function shape(node: Node) {
  const { x, y, width: w, height: h } = node.box
  if (node.outline?.length) return <polygon points={node.outline.map(([px,py]) => `${x+px*w},${y+py*h}`).join(' ')}/>
  if (node.type === 'decision') return <polygon points={`${x+w/2},${y} ${x+w},${y+h/2} ${x+w/2},${y+h} ${x},${y+h/2}`} />
  return <rect x={x} y={y} width={w} height={h} rx={node.type === 'start' || node.type === 'end' ? h/2 : 6} />
}

function labelPosition(edge: Edge, points: Point[]): Point {
  const box = edge.label?.box
  if (box) return [box.x + box.width / 2, box.y + box.height / 2]
  const lengths = points.slice(1).map((point,i) => Math.hypot(point[0]-points[i][0],point[1]-points[i][1]))
  let remaining = lengths.reduce((sum,value) => sum+value,0)/2
  for (const [index,length] of lengths.entries()) {
    if (length && remaining <= length) {
      const [a,b] = points.slice(index,index+2)
      return [a[0]+(b[0]-a[0])*remaining/length,a[1]+(b[1]-a[1])*remaining/length]
    }
    remaining -= length
  }
  return points[0]
}

function textUnits(text: string) {
  return [...text].reduce((width,char) => width + (/\s/.test(char) ? .31
    : /[ilI!.,'|]/.test(char) ? .29 : /[MWmw@]/.test(char) ? .78 : /[A-Z]/.test(char) ? .65 : .52),0)
}

function wrap(text: string, width: number) {
  const lines: string[] = []
  for (const word of text.split(/\s+/)) {
    const last = lines.at(-1)
    if (last && textUnits(last + ' ' + word) <= width) lines[lines.length-1] = last + ' ' + word
    else if (textUnits(word) <= width) lines.push(word)
    else {
      let part = ''
      for (const char of word) {
        if (part && textUnits(part + char) > width) { lines.push(part); part = '' }
        part += char
      }
      if (part) lines.push(part)
    }
  }
  return lines
}
function drawingUnit(graph: Graph) { return Math.max(.56, Math.min(graph.width, graph.height) / 470) }
function nodeFont(node: Node, unit: number) {
  return Math.min(16.5*unit,node.box.height*.42,node.box.width*.25)
}

type DrawingActions = {
  onNode?: (id: string) => void; onEdge?: (id: string) => void; onEditNode?: (id: string) => void
  onEditEdge?: (id: string) => void; onPlace?: (point: Point) => void
}

export function GraphDrawing({ graph, selected, selectedEdge, onNode, onEdge, onEditNode, onEditEdge, onPlace, route = [], lit = 0, overlay = false, matches, candidates, selectedNote, onNote, viewport, onFocusNode }: {
  graph: Graph; selected?: string; selectedEdge?: string; onNode?: (id: string) => void; onEdge?: (id: string) => void
  route?: Edge[]; lit?: number; overlay?: boolean; matches?: Set<string>; candidates?: Set<string>; selectedNote?: string; onNote?: (id: string) => void; viewport?: [number, number, number, number]; onFocusNode?: (id: string) => void
} & DrawingActions) {
  const marker = useId().replaceAll(':', '')
  const unit = drawingUnit(graph)
  const active = new Set(route.slice(0, lit).map(edge => edge.id))
  const currentNodes = new Set(route.slice(0, lit).flatMap(edge => [edge.source, edge.target]))
  const bounds = viewport ?? [0, 0, graph.width, graph.height]
  return (
    <svg className={'drawing' + (overlay ? ' overlay-drawing' : '') + (onPlace ? ' placing' : '')} viewBox={bounds.join(' ')} aria-label={overlay ? 'Detections on original image' : 'Interactive flowchart'} role={overlay ? undefined : "group"} aria-hidden={overlay || undefined}
      onClick={onPlace ? event => {
        const transform = event.currentTarget.getScreenCTM()
        if (!transform) return
        const point = new DOMPoint(event.clientX,event.clientY).matrixTransform(transform.inverse())
        onPlace([point.x,point.y])
      } : undefined}>
      <defs>
        {['normal', 'active', 'route'].map(name => <marker key={name} id={marker + name} viewBox="0 0 10 8" refX="10" refY="4" markerWidth="6" markerHeight="5" orient="auto"><path className={`arrow-${name}`} d="M0 0 10 4 0 8z"/></marker>)}
      </defs>
      {graph.edges.filter(edge => edge.geometry.length > 1).map(edge => {
        const color = edge.uncertain || edge.direction === 'unknown' ? 'warning' : active.has(edge.id) ? 'route'
          : selected === edge.source || selectedEdge === edge.id ? 'active' : 'normal'
        const geometry = overlay ? edge.geometry : displayPath(edge.geometry,unit)
        const points = geometry.map(point => point.join(',')).join(' ')
        const [x, y] = labelPosition(edge,geometry)
        const text = edge.label?.text
        const labelSize = Math.min(13*unit,edge.label?.box ? Math.max(7*unit,edge.label.box.height*1.12) : Infinity)
        const badgeWidth = Math.max(28*unit, (text?.length || 0) * labelSize*.59 + 14*unit)
        const caption = `${nodeById(graph,edge.source)?.text ?? 'Unknown source'} to ${nodeById(graph,edge.target)?.text ?? 'unknown destination'}`
        return <g key={edge.id} className={'svg-edge ' + color + (selectedEdge === edge.id ? ' edge-selected' : '')}
          role={onEdge && !overlay && !onPlace ? 'button' : undefined} tabIndex={onEdge && !overlay && !onPlace ? 0 : undefined}
          aria-label={onEdge && !overlay ? `Arrow from ${caption}${text ? ', ' + text : ''}${connected(edge) ? '' : ', needs review'}` : undefined}
          onClick={onEdge && !onPlace ? event => { event.stopPropagation(); onEdge(edge.id) } : undefined}
          onDoubleClick={onEditEdge && !onPlace ? event => { event.stopPropagation(); onEditEdge(edge.id) } : undefined}
          onKeyDown={onEdge && !onPlace ? event => {
            if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); (onEditEdge ?? onEdge)(edge.id) }
          } : undefined}>
          <title>{caption}</title>
          {onEdge && <polyline className="wire-hit" points={points} fill="none" strokeWidth="14" vectorEffect="non-scaling-stroke"/>}
          <polyline className="wire" points={points} fill="none" strokeWidth={(color === 'route' ? 2.5 : 1.7) * unit} markerEnd={!overlay && connected(edge) ? `url(#${marker + color})` : undefined}/>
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
        let lines = wrap(text,textWidth/size)
        if (lines.length>1) {
          const single = Math.min(size,textWidth/textUnits(text))
          if (single>=size*.82) {
            lines = [text]
            size = single
          } else if (lines.length*size*1.18>node.box.height*.82) {
            size = Math.min(size,node.box.height*.79/(lines.length*1.18))
            lines = wrap(text,textWidth/size)
          }
        }
        return <g key={node.id} className={`svg-node ${node.type} ${selected === node.id ? 'selected' : ''} ${currentNodes.has(node.id) ? 'on-route' : ''} ${candidates?.has(node.id) ? 'candidate' : ''}`}
          style={{ opacity: visible ? undefined : .27, '--shape-stroke': unit * 1.45 } as React.CSSProperties}
          data-step-id={!overlay ? node.id : undefined} role={onNode && !overlay && !onPlace ? 'button' : undefined} tabIndex={onNode && !overlay && !onPlace ? 0 : undefined}
          aria-label={onNode ? `${node.symbol ? symbolName[node.symbol] : typeName[node.type]}, ${node.text}` : undefined}
          aria-pressed={onNode ? selected === node.id : undefined}
          onFocus={onFocusNode ? event => { if (event.currentTarget.matches(':focus-visible')) onFocusNode(node.id) } : undefined}
          onClick={onNode && !onPlace ? event => { event.stopPropagation(); onNode(node.id) } : undefined}
          onDoubleClick={onEditNode && !onPlace ? event => { event.stopPropagation(); onEditNode(node.id) } : undefined}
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
      {onPlace && <rect className="placement-surface" x={bounds[0]} y={bounds[1]} width={bounds[2]} height={bounds[3]} fill="transparent"/>}
    </svg>
  )
}

function drawingBounds(graph: Graph, edges?: Edge[]) {
  const points: Point[] = []
  const ids = edges && new Set(edges.flatMap(edge => [edge.source,edge.target]))
  for (const node of graph.nodes) {
    if (ids && !ids.has(node.id)) continue
    const { x,y,width,height } = node.box
    points.push([x,y],[x+width,y+height])
  }
  for (const edge of edges ?? graph.edges) {
    for (const point of edge.geometry) points.push(point)
    const box = edge.label?.box
    if (box) points.push([box.x,box.y],[box.x+box.width,box.y+box.height])
  }
  if (!edges) for (const note of graph.annotations ?? []) {
    const { x,y,width,height } = note.box
    points.push([x,y],[x+width,y+height])
  }
  if (!points.length) return { x: 0,y: 0,width: graph.width,height: graph.height }
  let minX=Infinity, minY=Infinity, maxX=-Infinity, maxY=-Infinity
  for (const [x,y] of points) {
    minX=Math.min(x,minX); minY=Math.min(y,minY); maxX=Math.max(x,maxX); maxY=Math.max(y,maxY)
  }
  const padding = Math.max(10, drawingUnit(graph)*16)
  return { x: minX-padding,y: minY-padding,width: maxX-minX+padding*2,height: maxY-minY+padding*2 }
}

export function Canvas({ graph, selected, selectedEdge, onNode, onEdge, onEditNode, onEditEdge, onPlace, tools, route, lit, matches, candidates, selectedNote, onNote, visible }: {
  graph: Graph; selected?: string; selectedEdge?: string
  route: Edge[]; lit: number; matches?: Set<string>; candidates?: Set<string>; selectedNote?: string; onNote?: (id: string) => void; visible: boolean; tools: ReactNode
} & DrawingActions) {
  const [camera, setCamera] = useState<{ zoom: number; center?: Point }>({ zoom: 1 })
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [dragging, setDragging] = useState(false)
  const stage = useRef<HTMLDivElement>(null)
  const previous = useRef(selected)
  const previousRoute = useRef<Edge[] | undefined>(undefined)
  const drag = useRef<{ id: number; x: number; y: number; center: Point; scale: number } | null>(null)
  const bounds = useMemo(() => drawingBounds(graph),[graph])
  const full: Point = [bounds.x+bounds.width/2,bounds.y+bounds.height/2]
  const point = camera.center ?? full
  const fit = Math.min(size.width/bounds.width,size.height/bounds.height)
  const scale = fit*camera.zoom
  let viewport: [number, number, number, number] | undefined
  if (scale>0) {
    const width=size.width/scale
    const height=size.height/scale
    viewport=[point[0]-width/2,point[1]-height/2,width,height]
  }

  useLayoutEffect(() => {
    const element = stage.current
    if (!element) return
    let previousWidth = 0
    let previousHeight = 0
    const observer = new ResizeObserver(([entry]) => {
      const { width,height } = entry.contentRect
      if (width<=0 || height<=0 || (width === previousWidth && height === previousHeight)) return
      previousWidth = width
      previousHeight = height
      // Keep the SVG projection in step with CSS before the resized frame paints.
      flushSync(() => setSize({ width,height }))
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  function focusStep(id: string | undefined, force = true) {
    const node = nodeById(graph,id)
    if (!node || !fit) return
    const next = center(node)
    const offscreen = Math.abs((next[0]-point[0])*scale)>size.width*.43
      || Math.abs((next[1]-point[1])*scale)>size.height*.43
    const pixels = nodeFont(node,drawingUnit(graph))*fit
    if (!force && pixels*camera.zoom>=10 && !offscreen) return
    setCamera({ center: next, zoom: Math.min(20,Math.max(camera.zoom,15/pixels)) })
  }

  useLayoutEffect(() => {
    if (!visible || !fit || !stage.current?.clientWidth) return
    if (previousRoute.current !== route) {
      previousRoute.current = route
      if (route.length) {
        const target = drawingBounds(graph,route)
        setCamera({ center: [target.x+target.width/2,target.y+target.height/2],
          zoom: Math.min(3,Math.max(.45,Math.min(size.width/target.width,size.height/target.height)/fit)) })
      }
    }
    if (previous.current !== selected) {
      previous.current = selected
      if (!selectedEdge) focusStep(selected,false)
    }
  }, [fit,graph,route,selected,selectedEdge,visible])

  function start(event: ReactPointer<HTMLDivElement>) {
    if (onPlace || !scale || event.button !== 0 || !event.isPrimary || (event.target as Element).closest('.svg-node, .svg-edge, .svg-annotation, button')) return
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = { id: event.pointerId, x: event.clientX, y: event.clientY, center: point, scale }
    setDragging(true)
  }
  function move(event: ReactPointer<HTMLDivElement>) {
    const initial = drag.current
    if (!initial || initial.id !== event.pointerId) return
    setCamera(value => ({ ...value, center: [
      initial.center[0] - (event.clientX-initial.x)/initial.scale,
      initial.center[1] - (event.clientY-initial.y)/initial.scale,
    ] }))
  }
  function stop(event: ReactPointer<HTMLDivElement>) {
    if (drag.current?.id !== event.pointerId) return
    drag.current = null
    setDragging(false)
  }

  function zoom(by: number) {
    setCamera(value => ({ ...value, zoom: Math.max(.45,Math.min(20,Math.round((value.zoom+by*Math.max(1,value.zoom/1.6))*20)/20)) }))
  }

  return <div className={'graph-area' + (dragging ? ' dragging' : '')}>
    {tools}
    <div ref={stage} className="graph-stage" onPointerDown={start} onPointerMove={move} onPointerUp={stop} onPointerCancel={stop} onLostPointerCapture={stop}>
      <GraphDrawing {...{ graph, selected, selectedEdge, onNode, onEdge, onEditNode, onEditEdge, onPlace, route, lit, matches, candidates, selectedNote, onNote, viewport }}
        onFocusNode={id => focusStep(id,false)}/>
      {!graph.nodes.length && !onPlace && <div className="empty-canvas"><Network size={27}/><strong>No steps yet</strong><span>Select Add step to place the first step.</span></div>}
    </div>
    <div className="canvas-footer">
      <div className="graph-legend" aria-label="Canvas legend"><span><i/> Selected</span><span><i/> Needs review</span>{route.length>0 && <span><i/> Route</span>}</div>
      <div className="zoom-controls" aria-label="Canvas zoom">
        <button title="Zoom out" aria-label="Zoom out" onClick={() => zoom(-.15)} disabled={camera.zoom <= .45}><Minus size={16}/></button>
        <output aria-label="Zoom level">{Math.round(camera.zoom*100)}%</output>
        <button title="Zoom in" aria-label="Zoom in" onClick={() => zoom(.15)} disabled={camera.zoom >= 20}><Plus size={16}/></button>
        <button title="Focus selected step" aria-label="Focus selected step" onClick={() => focusStep(selected)} disabled={!selected}><Focus size={16}/></button>
        <button className="fit" title="Fit to canvas" aria-label="Fit to canvas" onClick={() => setCamera({ zoom: 1 })}><LocateFixed size={16}/></button>
      </div>
    </div>
  </div>
}
