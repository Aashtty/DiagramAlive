import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { ArrowDown, ArrowRight, ArrowUp, ChevronRight, Circle, Diamond, GitBranch, Keyboard, Plus, Square, X } from 'lucide-react'
import { connected, incoming, loopEdges, nodeById, ordered, outgoing, overview, typeName } from './model'
import type { BoundingBox, Edge, Graph, Node, NodeType } from './model'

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
      if (returnTo instanceof HTMLElement && returnTo.isConnected) returnTo.focus()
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

export function Outline({ graph, selected, select, matches, inspectEdge }: {
  graph: Graph; selected?: string; select: (id: string, focus?: boolean) => void; matches?: Set<string>; inspectEdge: (id: string) => void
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
          <h4 id={'outline-' + node.id} tabIndex={-1}><button className="outline-step" onClick={() => select(node.id)}><TypeIcon type={node.type}/>{node.text}<small>{typeName[node.type]}</small></button></h4>
          <div className="outline-relations">
            <div><b>Incoming</b>{incoming(graph,node.id).length ? <ul>{incoming(graph,node.id).map(edge => relationship(edge,false))}</ul> : <span>None</span>}</div>
            <div><b>{node.type === 'decision' ? 'Branch choices' : 'Outgoing'}</b>{outgoing(graph,node.id).length ? <ul>{outgoing(graph,node.id).map(edge => relationship(edge,true))}</ul> : <span>None</span>}</div>
          </div>
        </article>
      </li>)}
    </ol>
    {graph.edges.some(edge => !edge.source) && <><h4>Connections needing a source</h4><ul>{graph.edges.filter(edge => !edge.source).map(edge => relationship(edge,true))}</ul></>}
  </section>
}

export function NodeEditor({ graph, node, save, remove }: {
  graph: Graph; node?: Node; save: (text: string, type: NodeType, box: BoundingBox) => void; remove?: () => void
}) {
  const [text, setText] = useState(node?.text || '')
  const [type, setType] = useState<NodeType>(node?.type || 'process')
  const dimensions = { x: graph.width, y: graph.height, width: graph.width, height: graph.height }
  const coordinateNames = { x: 'Left', y: 'Top', width: 'Width', height: 'Height' }
  const index = graph.nodes.length
  const [box, setBox] = useState<BoundingBox>(node?.box || {
    x: graph.width * (.12 + index % 3 * .27), y: graph.height * (.06 + (Math.floor(index / 3) % 10) * .085),
    width: graph.width * .23, height: graph.height * .075,
  })
  const keys = Object.keys(coordinateNames) as (keyof BoundingBox)[]
  return <form className="editor" onSubmit={event => {
    event.preventDefault()
    if (text.trim()) save(text.trim(), type, { ...box, width: Math.min(box.width,graph.width-box.x), height: Math.min(box.height,graph.height-box.y) })
  }}>
    <label>Step text<input required autoFocus maxLength={160} value={text} onChange={event => setText(event.target.value)}/></label>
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

export function EdgeEditor({ graph, edge, from, save, remove }: {
  graph: Graph; edge?: Edge; from?: string; save: (source: string, target: string, label: string) => void; remove?: () => void
}) {
  const [source, setSource] = useState(edge?.source || from || '')
  const [target, setTarget] = useState(edge?.target || '')
  const [label, setLabel] = useState(edge?.label?.text || '')
  const options = ordered(graph).map(node => <option key={node.id} value={node.id}>{node.text}</option>)
  return <form className="editor" onSubmit={event => { event.preventDefault(); if (source && target) save(source,target,label.trim()) }}>
    <label>From step<select value={source} required onChange={event => setSource(event.target.value)}><option value="">Choose a step</option>{options}</select></label>
    <label>To step<select value={target} required onChange={event => setTarget(event.target.value)}><option value="">Choose a step</option>{options}</select></label>
    <button type="button" className="text-button" disabled={!source && !target} onClick={() => { setSource(target); setTarget(source) }}>Reverse direction</button>
    <label>Branch label<input maxLength={70} value={label} onChange={event => setLabel(event.target.value)} placeholder="Optional, e.g. Yes"/></label>
    <div className="modal-actions">{remove && <button type="button" className="button danger" onClick={remove}>Remove connection</button>}<button type="submit" className="button primary">{edge ? 'Save connection' : 'Add connection'}</button></div>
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
