import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { ArrowDown, ArrowRight, ArrowUp, ChevronRight, Circle, Diamond, GitBranch, Keyboard, Minus, Plus, Square, X } from 'lucide-react'
import { connected, incoming, loopEdges, nodeById, ordered, outgoing, overview, symbolName, typeName } from './model'
import type { Annotation, BoundingBox, Edge, Graph, Node, NodeType } from './model'
import { GraphDrawing } from './GraphView'

export function TypeIcon({ type, size = 15 }: { type: NodeType; size?: number }) {
  if (type === 'decision') return <Diamond size={size}/>
  if (type === 'start' || type === 'end') return <Circle size={size}/>
  return <Square size={size}/>
}

export function Modal({ title, children, close, wide = false }: { title: string; children: ReactNode; close: () => void; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const returnTo = document.activeElement
    const dialog = ref.current
    dialog?.showModal()
    return () => {
      dialog?.close()
      if ((returnTo instanceof HTMLElement || returnTo instanceof SVGElement) && returnTo.isConnected) returnTo.focus()
    }
  }, [])
  return <dialog ref={ref} className={wide ? 'modal wide' : 'modal'} aria-labelledby="modal-title" onCancel={event => { event.preventDefault(); close() }}
    onClick={event => { if (event.target === event.currentTarget) { const rect = event.currentTarget.getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) close() } }}>
    <div className="modal-heading"><h2 id="modal-title">{title}</h2><button className="icon-button" aria-label="Close dialog" onClick={close}><X size={20}/></button></div>
    {children}
  </dialog>
}

export function Shortcuts() {
  return <div className="shortcuts-list">
    <p>Use <kbd>Tab</kbd> to reach controls and <kbd>Enter</kbd> or <kbd>Space</kbd> to activate them.</p>
    <div><span>Previous or next step in reading order</span><span><kbd><ArrowUp size={13}/></kbd> <kbd><ArrowDown size={13}/></kbd></span></div>
    <div><span>Follow an incoming or outgoing connection</span><span><kbd>←</kbd> <kbd>→</kbd></span></div>
    <div><span>Find a step</span><kbd>/</kbd></div>
    <div><span>Undo / redo changes</span><span><kbd>Ctrl / ⌘</kbd> <kbd>Z</kbd> <kbd>Shift + Z</kbd></span></div>
    <p><Keyboard size={16}/> At a decision, Tab to the branch buttons under Step details, or follow the branch links in the Outline.</p>
  </div>
}

export function Outline({ graph, selected, select, matches, inspectEdge, onNote }: {
  graph: Graph; selected?: string; select: (id: string, focus?: boolean) => void; matches?: Set<string>; inspectEdge: (id: string) => void; onNote: (id: string) => void
}) {
  const list = ordered(graph).filter(node => matches?.has(node.id) ?? true)
  const loops = loopEdges(graph)
  function relationship(edge: Edge, forward: boolean) {
    const id = forward ? edge.target : edge.source
    const other = nodeById(graph, id)
    return <li key={edge.id}>
      {forward && edge.label?.text && <strong>{edge.label.text} · </strong>}
      {forward && loops.has(edge.id) && 'Returns to '}
      {connected(edge) && other ? <a href={'#outline-' + other.id} onClick={event => { event.preventDefault(); select(other.id, true) }}>{other.text}</a> :
        <button className="text-button uncertain-link" onClick={() => inspectEdge(edge.id)}>{other?.text || 'Unknown step'} · needs review</button>}
    </li>
  }
  return <section className="outline-area" aria-label="Process outline">
    <h3>Process outline</h3>
    <p>{overview(graph)}</p>
    {graph.description && <p>{graph.description}</p>}
    {!list.length && <p role="status">No matching steps.</p>}
    <ol className="outline-list">
      {list.map(node => <li key={node.id}>
        <article className={selected === node.id ? 'chosen' : ''} aria-current={selected === node.id ? 'step' : undefined}>
          <h4 id={'outline-' + node.id} tabIndex={-1}><button className="outline-step" onClick={() => select(node.id)}><TypeIcon type={node.type}/>{node.text}<small>{node.symbol ? symbolName[node.symbol] : typeName[node.type]}</small></button></h4>
          <div className="outline-relations">
            <div><b>Incoming</b>{incoming(graph,node.id).length ? <ul>{incoming(graph,node.id).map(edge => relationship(edge,false))}</ul> : <span>None</span>}</div>
            <div><b>{node.type === 'decision' ? 'Branch choices' : 'Outgoing'}</b>{outgoing(graph,node.id).length ? <ul>{outgoing(graph,node.id).map(edge => relationship(edge,true))}</ul> : <span>None</span>}</div>
          </div>
        </article>
      </li>)}
    </ol>
    {!!graph.annotations?.length && <section aria-label="Diagram annotations" className="outline-annotations">
      <h4>Diagram annotations</h4>
      <ul>{graph.annotations.map(note => <li key={note.id}><button className="text-button" onClick={() => onNote(note.id)}>{note.text}</button>{note.kind === 'lane' && <small>Section heading</small>}</li>)}</ul>
    </section>}
    {graph.edges.some(edge => !edge.source) && <><h4>Connections needing a source</h4><ul>{graph.edges.filter(edge => !edge.source).map(edge => relationship(edge,true))}</ul></>}
  </section>
}

export function OriginalViewer({ graph, overlays, selected, edge, note }: {
  graph: Graph; overlays: boolean; selected?: string; edge?: string; note?: string
}) {
  const [zoom,setZoom] = useState(1)
  const scroll = useRef<HTMLDivElement>(null)
  return <>
    <div className="source-view-tools" aria-label="Original image zoom">
      <button className="icon-button" aria-label="Zoom out original" disabled={zoom<=1} onClick={() => setZoom(value => Math.max(1,value/1.5))}><Minus size={17}/></button>
      <output aria-label="Original zoom level">{Math.round(zoom*100)}%</output>
      <button className="icon-button" aria-label="Zoom in original" disabled={zoom>=14} onClick={() => setZoom(value => Math.min(14,value*1.5))}><Plus size={17}/></button>
      <button className="text-button" onClick={() => { setZoom(1); scroll.current?.scrollTo(0,0) }}>Fit original</button>
    </div>
    <div ref={scroll} className="source-scroll" tabIndex={0} aria-label="Scrollable original image">
      <div className="source-fit" style={{ maxWidth: `${60*graph.width/graph.height}vh` }}>
        <div className="source-expanded" style={{ aspectRatio: `${graph.width} / ${graph.height}`, width: `${zoom*100}%` }}>
          <img src={graph.source} alt={'Original image of '+graph.title}/>
          {overlays && <GraphDrawing graph={graph} selected={selected} selectedEdge={edge} selectedNote={note} overlay/>}
        </div>
      </div>
    </div>
  </>
}

export function AnnotationEditor({ graph, note, save, remove }: {
  graph: Graph; note: Annotation; save: (text: string, kind: Annotation['kind']) => void; remove: () => void
}) {
  const [text,setText] = useState(note.text)
  const [kind,setKind] = useState(note.kind)
  const { x,y,width,height } = note.box
  const padding=Math.max(12,height*.52)
  return <form className="editor" onSubmit={event => { event.preventDefault(); if (text.trim()) save(text.trim(),kind) }}>
    <svg className="annotation-crop" viewBox={`${x-padding} ${y-padding} ${width+2*padding} ${height+2*padding}`} role="img" aria-label="Source image around this annotation">
      <image href={graph.source} width={graph.width} height={graph.height}/>
      <rect x={x} y={y} width={width} height={height} fill="none" stroke="#20618b" strokeDasharray="5 3" vectorEffect="non-scaling-stroke"/>
    </svg>
    <label>Annotation text<textarea rows={4} required maxLength={360} autoFocus value={text} onChange={event => setText(event.target.value)}/></label>
    <label>Annotation type<select value={kind} onChange={event => setKind(event.target.value as Annotation['kind'])}><option value="note">Note</option><option value="lane">Section heading</option></select></label>
    <div className="modal-actions"><button type="button" className="button danger" onClick={remove}>Remove annotation</button><button type="submit" className="button primary">Save annotation</button></div>
  </form>
}

export function NodeEditor({ graph, node, initialBox, save, remove }: {
  graph: Graph; node?: Node; initialBox?: BoundingBox; save: (text: string, type: NodeType, box: BoundingBox) => void; remove?: () => void
}) {
  const [text, setText] = useState(node?.text || '')
  const [type, setType] = useState<NodeType>(node?.type || 'process')
  const dimensions = { x: graph.width, y: graph.height, width: graph.width, height: graph.height }
  const coordinateNames = { x: 'Left', y: 'Top', width: 'Width', height: 'Height' }
  const index = graph.nodes.length
  const [box, setBox] = useState<BoundingBox>(initialBox || node?.box || {
    x: graph.width * (.12 + index % 3 * .27), y: graph.height * (.06 + (Math.floor(index / 3) % 10) * .085),
    width: graph.width * .23, height: graph.height * .075,
  })
  const keys = Object.keys(coordinateNames) as (keyof BoundingBox)[]
  const margin = Math.max(10,box.height*.45)
  return <form className="editor" onSubmit={event => {
    event.preventDefault()
    if (text.trim()) save(text.trim(), type, { ...box, width: Math.min(box.width,graph.width-box.x), height: Math.min(box.height,graph.height-box.y) })
  }}>
    <svg className="step-crop" viewBox={`${box.x-margin} ${box.y-margin} ${box.width+2*margin} ${box.height+2*margin}`} role="img" aria-label="Step position on the original image">
      <image href={graph.source} width={graph.width} height={graph.height}/>
      <rect {...box} fill="none" stroke="var(--accent)" strokeWidth="2" vectorEffect="non-scaling-stroke"/>
    </svg>
    <label>Step text<input required autoFocus maxLength={160} value={text} placeholder="Name this step" onChange={event => setText(event.target.value)}/></label>
    <label>Step type<select value={type} onChange={event => setType(event.target.value as NodeType)}>{Object.entries(typeName).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>
    <details className="position-editor">
      <summary>Image position and size</summary>
      <p>Change the overlay box using percentages of the original image.</p>
      <div>{keys.map(key => <label key={key}>{coordinateNames[key]} (%)
        <input type="number" min={key === 'x' || key === 'y' ? 0 : 1} max={key === 'x' || key === 'y' ? 99 : 100} step="0.1"
          value={Math.round(1000*box[key]/dimensions[key])/10}
          onChange={event => setBox({ ...box, [key]: Math.max(key === 'x' || key === 'y' ? 0 : 1, Math.min(key === 'x' || key === 'y' ? 99 : 100, Number(event.target.value))) * dimensions[key] / 100 })}/>
      </label>)}</div>
    </details>
    <div className="modal-actions">{remove && <button type="button" className="button danger" onClick={remove}>Remove step</button>}<button type="submit" className="button primary">{node ? 'Save step' : 'Add step'}</button></div>
  </form>
}

export function EdgeEditor({ graph, edge, from, to, save, remove }: {
  graph: Graph; edge?: Edge; from?: string; to?: string; save: (source: string, target: string, label: string) => void; remove?: () => void
}) {
  const [source, setSource] = useState(edge?.source || from || '')
  const [target, setTarget] = useState(edge?.target || to || '')
  const [label, setLabel] = useState(edge?.label?.text || '')
  const duplicate = graph.edges.some(item => item.id !== edge?.id && item.source === source && item.target === target)
  const options = ordered(graph).map(node => <option key={node.id} value={node.id}>{node.text}</option>)
  return <form className="editor" onSubmit={event => { event.preventDefault(); if (source && target && !duplicate) save(source,target,label.trim()) }}>
    <label>From step<select value={source} required onChange={event => setSource(event.target.value)}><option value="">Choose a step</option>{options}</select></label>
    <label>To step<select value={target} required onChange={event => setTarget(event.target.value)}><option value="">Choose a step</option>{options}</select></label>
    <button type="button" className="text-button" disabled={!source && !target} onClick={() => { setSource(target); setTarget(source) }}>Reverse direction</button>
    <label>Branch label<input maxLength={70} value={label} onChange={event => setLabel(event.target.value)} placeholder="Optional, e.g. Yes"/></label>
    {duplicate && <p className="modal-intro" role="status">An arrow already connects these steps in this direction.</p>}
    <div className="modal-actions">{remove && <button type="button" className="button danger" onClick={remove}>Remove connection</button>}<button type="submit" className="button primary" disabled={!source || !target || duplicate}>{edge ? 'Save connection' : 'Add connection'}</button></div>
  </form>
}

export function BranchButton({ graph, edge, onClick, direction }: {
  graph: Graph; edge: Edge; onClick: () => void; direction: 'in' | 'out'
}) {
  const other = nodeById(graph, direction === 'out' ? edge.target : edge.source)
  const uncertain = !connected(edge)
  const loop = direction === 'out' && loopEdges(graph).has(edge.id)
  return <button className={'branch-button'+(uncertain ? ' uncertain' : '')} onClick={onClick}>
    {direction === 'out' && edge.label?.text ? <span className={'branch-tag'+(uncertain ? ' amber' : '')}>{edge.label.text}</span> : direction === 'out' ? <ArrowRight size={14}/> : <GitBranch size={14}/>}
    <span>{loop ? 'Returns to ' : ''}{other?.text || 'Unknown step'}{uncertain && <small>Needs review</small>}</span><ChevronRight size={14}/>
  </button>
}

export function EmptyInspector({ add }: { add: () => void }) {
  return <div className="empty-inspector"><Square size={24}/><h3>No step selected</h3><p>Select a detected step or add one using the original as a reference.</p><button className="button" onClick={add}><Plus size={16}/> Add step</button></div>
}
