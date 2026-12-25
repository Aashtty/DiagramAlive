import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle, ArrowDown, ArrowDownToLine, ArrowLeft, ArrowRight, ArrowUp, BookOpen, Check, CheckCircle2,
  ChevronDown, ChevronRight, CircleHelp, Code2, Diamond, FileImage, FileText, StickyNote, GitBranch, Image, Keyboard,
  Layers3, List, LocateFixed, Maximize2, Minimize2, Moon, Network, Pencil, Play, Plus, Route as RouteIcon, Redo2, RotateCcw, ScanLine,
  Search, Sparkles, Sun, Undo2, Upload, X,
} from 'lucide-react'
import { Canvas, GraphDrawing } from './GraphView'
import Landing from './Landing'
import { createJob, getJob, keepProject, saveGraph, stages, startJob, storeArtifact } from './api'
import type { Job } from './api'
import { download, formats } from './export'
import type { Format } from './export'
import {
  connected, incoming, nodeById, ordered, outgoing, plural, reroute, reviews, stats, symbolName, typeName,
} from './model'
import { exploreRoutes, routeEnding } from './routes'
import type { Route } from './routes'
import { useExpandedPanel } from './viewport'
import type { Annotation, BoundingBox, Edge, Graph, Node, NodeType, Point, Sample } from './model'
import sampleData from './samples.json'
import { AnnotationEditor, BranchButton, EdgeEditor, EmptyInspector, Modal, NodeEditor, OriginalViewer, Outline, Shortcuts, TypeIcon } from './ui'

const samples = sampleData as unknown as Sample[]
const first = samples[0]
const emptyGraph: Graph = {
  title: '', source: '', width: 1, height: 1, nodes: [], edges: [],
  observations: [], notices: [], confirmed: [], reviewed: false,
}
function sampleAt(search: string) {
  const id = new URLSearchParams(search).get('sample')
  return samples.find(sample => sample.id === id) ?? null
}
function projectSearch(sample: Sample | null, id?: string) {
  return sample ? '?sample=' + encodeURIComponent(sample.id) : id ? '?project=' + encodeURIComponent(id) : '?workspace=draft'
}
const noEdges: Edge[] = []
const certain = { score: 1, reason: 'Confirmed by a reviewer' }
const edited = { kind: 'edited', evidence: 'Updated in the review workspace' } as const
const fileTitle = (name: string) => name.replace(/\.[^.]+$/, '').replace(/[-_]+/g,' ').trim() || 'Untitled diagram'
const sampleIcon = { git: GitBranch, book: BookOpen, loop: RotateCcw, file: FileText, scan: ScanLine }
type Screen = 'samples' | 'upload' | 'export' | 'help' | 'source' | 'node' | 'edge' | 'annotations' | 'annotation' | 'connections' | 'reviewed' | 'routes' | 'save'
type History = { past: Graph[]; graph: Graph; future: Graph[] }
type CanvasAction = { kind: 'add' } | { kind: 'move' | 'connect'; id: string }
const editEntry = (field: string, before: string, after: string) => ({ at: new Date().toISOString(), field, before, after })

export default function App() {
  const [entry, setEntry] = useState(() => location.search)
  const [sample, setSample] = useState<Sample | null>(() => sampleAt(entry))
  const [workspaceSearch, setWorkspaceSearch] = useState(() => sample ? entry : '')
  const [failedEntry, setFailedEntry] = useState('')
  const [history, setHistory] = useState<History>(() => ({ past: [], graph: sample?.graph ?? emptyGraph, future: [] }))
  const { graph } = history
  const workspaceOpen = Boolean(entry && graph.source && entry === workspaceSearch)
  const openingProject = !workspaceOpen && entry !== failedEntry && /^[a-f0-9]{32}$/.test(new URLSearchParams(entry).get('project') ?? '')
  const [theme, setTheme] = useState(() => localStorage.getItem('diagramalive-theme') === 'dark' ? 'dark' : 'light')
  const [selected, setSelected] = useState<string | undefined>(() => sample?.graph.nodes.find(node => node.type === 'decision')?.id ?? sample?.graph.nodes[0]?.id)
  const [chosenEdge, setChosenEdge] = useState<string>()
  const [selectedNote, setSelectedNote] = useState<string>()
  const [view, setView] = useState<'diagram' | 'outline'>('diagram')
  const [inspector, setInspector] = useState<'step' | 'review'>('step')
  const [overlays, setOverlays] = useState(true)
  const [modal, setModal] = useState<Screen>()
  const [editorId, setEditorId] = useState<string>()
  const [canvasAction, setCanvasAction] = useState<CanvasAction>()
  const [editorBox, setEditorBox] = useState<BoundingBox>()
  const [editorTarget, setEditorTarget] = useState<string>()
  const [query, setQuery] = useState('')
  const [showSearch, setShowSearch] = useState(false)
  const [announcement, setAnnouncement] = useState('')
  const [toast, setToast] = useState('')
  const [reviewId, setReviewId] = useState<string>()
  const [playing, setPlaying] = useState<Route>()
  const [lit, setLit] = useState(0)
  const [file, setFile] = useState<File>()
  const [loadedFilename, setLoadedFilename] = useState('')
  const [job, setJob] = useState<Job>()
  const [jobId, setJobId] = useState<string>()
  const [uploadError, setUploadError] = useState('')
  const [processing, setProcessing] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const [savedUrl, setSavedUrl] = useState('')
  const [savePending, setSavePending] = useState(false)
  const [reviewAccepted, setReviewAccepted] = useState(false)
  const searchInput = useRef<HTMLInputElement>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const navTarget = useRef<HTMLDivElement>(null)
  const { panel: reconstruction, toggle: fullscreenButton, expanded, flip: toggleFullscreen } = useExpandedPanel()
  const abort = useRef<AbortController>(null)
  const serialSave = useRef(Promise.resolve<unknown>(null))
  const info = useMemo(() => stats(graph), [graph])
  const queue = useMemo(() => reviews(graph), [graph])
  const list = useMemo(() => ordered(graph), [graph])
  const current = nodeById(graph, selected)
  const availableRoutes = useMemo(() => exploreRoutes(graph,selected),[graph,selected])
  const route = playing?.edges ?? noEdges
  const routeLabel = (option: Route) => (nodeById(graph,option.from)?.text ?? 'First step') + ' → ' + (nodeById(graph,option.to)?.text ?? 'Last step')
  const routeMessage = playing
    ? routeLabel(playing) + ' · ' + routeEnding[playing.ending]
    : availableRoutes.preferred ? 'Trace verified connections through the diagram.' : graph.nodes.length ? 'Review or add a connection to trace a path.' : 'Add steps and connections to trace a path.'
  const themeLabel = theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'
  function toggleTheme() { setTheme(value => value === 'light' ? 'dark' : 'light') }
  const edge = graph.edges.find(item => item.id === chosenEdge)
  const placing = canvasAction?.kind === 'add' || canvasAction?.kind === 'move'
  const editInstruction = canvasAction?.kind === 'connect' ? 'Select the destination step.'
    : canvasAction?.kind === 'move' ? 'Click the new center of the step.' : 'Click where the new step belongs.'
  const notes = graph.annotations || []
  const annotation = notes.find(note => note.id === editorId)
  const review = queue.find(item => item.id === reviewId) || queue[0]
  const reviewEdge = review?.kind === 'edge' ? graph.edges.find(item => item.id === review.subject) : undefined
  const matches = query.trim() ? new Set(list.filter(node => node.text.toLowerCase().includes(query.trim().toLowerCase())).map(node => node.id)) : undefined
  const candidates = reviewEdge && (reviewEdge.uncertain || reviewEdge.candidates?.length) && inspector === 'review'
    ? new Set([...(reviewEdge.target ? [reviewEdge.target] : []), ...(reviewEdge.candidates || [])])
    : undefined
  const predecessors = current ? incoming(graph, current.id) : []
  const successors = current ? outgoing(graph, current.id) : []
  const sourceName = sample ? sample.graph.source.split('/').at(-1) || sample.title : loadedFilename || graph.title
  const filename = sourceName.length > 43 ? sourceName.slice(0,39) + '…' : sourceName

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('diagramalive-theme',theme)
    const color = getComputedStyle(document.documentElement).getPropertyValue('--page').trim()
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content',color)
  }, [theme])
  useEffect(() => {
    if (!toast) return
    const timer = window.setTimeout(() => setToast(''), 4000)
    return () => clearTimeout(timer)
  }, [toast])
  useEffect(() => {
    if (!jobId || !history.past.length && !history.future.length) return
    const timer = window.setTimeout(() => {
      serialSave.current = serialSave.current.catch(() => null).then(() => saveGraph(jobId, graph)).catch(() => {
        setAnnouncement('Project edits are in this tab. The server copy could not be updated.')
      })
    }, 350)
    return () => clearTimeout(timer)
  }, [graph, history.past.length, history.future.length, jobId])
  function go(search: string) {
    if (search !== location.search || location.hash) window.history.pushState(null,'',location.pathname + search)
    setEntry(search)
    window.scrollTo(0,0)
  }

  useEffect(() => {
    const backOrForward = () => {
      abort.current?.abort()
      setProcessing(false)
      setModal(undefined)
      setEntry(location.search)
    }
    window.addEventListener('popstate',backOrForward)
    return () => window.removeEventListener('popstate',backOrForward)
  }, [])

  useEffect(() => {
    if (!entry || entry === workspaceSearch) return
    const requested = sampleAt(entry)
    if (requested) {
      load(requested.graph, requested, undefined, undefined, entry)
      return
    }
    const id = new URLSearchParams(entry).get('project')
    if (!id || !/^[a-f0-9]{32}$/.test(id)) return
    const controller = new AbortController()
    getJob(id,controller.signal).then(result => {
      if (!result.graph) throw new Error()
      if (!controller.signal.aborted) load(result.graph, null, id, result.filename, entry)
    }).catch(() => {
      if (controller.signal.aborted) return
      setFailedEntry(entry)
      setToast('This project could not be opened. It may have expired.')
    })
    return () => controller.abort()
  }, [entry, workspaceSearch])

  useEffect(() => {
    document.title = workspaceOpen ? graph.title + ' — DiagramAlive' : 'DiagramAlive — Accessible flowcharts'
  }, [workspaceOpen,graph.title])

  useEffect(() => {
    if (!route.length || lit >= route.length) return
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) { setLit(route.length); return }
    const timer = window.setTimeout(() => setLit(value => value + 1), Math.min(190,3400/route.length))
    return () => clearTimeout(timer)
  }, [route, lit])

  function load(next: Graph, fromSample: Sample | null, id?: string, name?: string, entryFromUrl?: string) {
    const search = entryFromUrl ?? projectSearch(fromSample,id)
    setWorkspaceSearch(search)
    if (!entryFromUrl) {
      go(search)
      requestAnimationFrame(() => document.getElementById('workspace')?.focus({ preventScroll: true }))
    }
    if (graph.source.startsWith('blob:') && graph.source !== next.source) URL.revokeObjectURL(graph.source)
    setHistory({ past: [], graph: next, future: [] })
    setSelected(next.nodes.find(node => node.type === 'decision')?.id || ordered(next)[0]?.id)
    setChosenEdge(undefined); setSelectedNote(undefined); setReviewId(undefined); setSample(fromSample); setView('diagram')
    setInspector('step'); setQuery(''); setShowSearch(false); setPlaying(undefined); setLit(0); setJobId(id)
    setSavedUrl(''); setOverlays(true); setLoadedFilename(name || '')
    if (fromSample) { setFile(undefined); setJob(undefined) }
    setModal(undefined)
    setCanvasAction(undefined)
    setAnnouncement(next.title + ' opened. ' + plural(next.nodes.length, 'step') + '.')
  }
  function change(next: Graph, message: string, reviewed = false) {
    setHistory(previous => ({ past: [...previous.past, previous.graph], graph: { ...next, reviewed }, future: [] }))
    if (next.edges !== graph.edges || next.nodes !== graph.nodes) {
      setPlaying(undefined)
      setLit(0)
    }
    setAnnouncement(message)
    setToast(message)
  }
  function undo(redo = false) {
    const available = redo ? history.future : history.past
    const next = available.at(-1)
    if (!next) return
    setHistory(redo ? { past: [...history.past, graph], graph: next, future: history.future.slice(0, -1) }
      : { past: history.past.slice(0, -1), graph: next, future: [...history.future, graph] })
    setChosenEdge(undefined); setSelected(nodeById(next, selected)?.id || ordered(next)[0]?.id)
    setCanvasAction(undefined)
    setPlaying(undefined); setLit(0)
    setAnnouncement(redo ? 'Change redone.' : 'Change undone.')
    setToast(redo ? 'Change redone.' : 'Change undone.')
  }
  function select(id: string, moveFocus = false) {
    const node = nodeById(graph, id)
    if (!node) return
    setChosenEdge(undefined)
    setSelectedNote(undefined)
    setSelected(id)
    setInspector('step')
    setAnnouncement(typeName[node.type] + ', ' + node.text + '. ' + plural(outgoing(graph, id).length, 'outgoing connection') + '.')
    if (moveFocus) {
      if (matches && !matches.has(id)) { setQuery(''); setShowSearch(false) }
      requestAnimationFrame(() => {
        if (view === 'outline') document.getElementById('outline-' + id)?.focus()
        else if (expanded) reconstruction.current?.querySelector<SVGElement>(`[data-step-id="${CSS.escape(id)}"]`)?.focus({ preventScroll: true })
        else navTarget.current?.focus({ preventScroll: true })
      })
    }
  }
  function inspectEdge(id: string) {
    const target = graph.edges.find(item => item.id === id)
    if (!target) return
    setChosenEdge(id)
    setSelectedNote(undefined)
    setSelected(target.source || undefined)
    if (queue.some(item => item.subject === id && item.kind === 'edge')) { setInspector('review'); setReviewId('edge-' + id); if (!expanded) focusInspector() }
    else setInspector('step')
    setAnnouncement('Connection from ' + (nodeById(graph, target.source)?.text || 'unknown step') + ' to ' + (nodeById(graph, target.target)?.text || 'unknown step') + '.')
  }
  function focusInspector() {
    requestAnimationFrame(() => {
      const title = document.getElementById('inspector-title')
      const position = title?.getBoundingClientRect()
      title?.focus({ preventScroll: Boolean(position && position.top >= 0 && position.bottom <= window.innerHeight) })
    })
  }

  function showReview(id?: string) {
    const item = queue.find(issue => issue.id === id) || queue[0]
    setInspector('review')
    setReviewId(item?.id)
    focusReview(item)
    focusInspector()
  }
  function focusReview(item: typeof review) {
    if (!item) return
    if (item.kind === 'edge') {
      const connection = graph.edges.find(candidate => candidate.id === item.subject)
      setChosenEdge(item.subject)
      setSelected(connection?.source || undefined)
    } else if (item.kind === 'node') { setChosenEdge(undefined); setSelected(item.subject) }
    setAnnouncement(item.title + ' ' + item.detail)
  }
  function follow(item: Edge, direction: 'in' | 'out') {
    if (!connected(item)) { inspectEdge(item.id); if (!expanded) focusInspector(); return }
    const id = direction === 'in' ? item.source : item.target
    if (id) select(id, true)
  }
  function keyCommands(event: KeyboardEvent) {
    if (!workspaceOpen || modal || event.defaultPrevented) return
    if (canvasAction && event.key === 'Escape') {
      event.preventDefault(); setCanvasAction(undefined); return
    }
    if ((event.target as Element | null)?.closest('input, textarea, select, [contenteditable]')) return
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'z') {
      event.preventDefault(); undo(event.shiftKey); return
    }
    if (event.altKey || event.ctrlKey || event.metaKey) return
    if (event.key === '/') { event.preventDefault(); searchInput.current?.focus(); return }
    const index = list.findIndex(node => node.id === selected)
    if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
      const next = list[index < 0 ? 0 : index + (event.key === 'ArrowUp' ? -1 : 1)]
      if (next) { event.preventDefault(); select(next.id, true) }
    }
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      const direction = event.key === 'ArrowLeft' ? 'in' : 'out'
      const next = (direction === 'in' ? predecessors : successors).find(connected)
      if (next) { event.preventDefault(); follow(next, direction) }
    }
  }
  useEffect(() => {
    window.addEventListener('keydown', keyCommands)
    return () => window.removeEventListener('keydown', keyCommands)
  })

  function open(screen: Screen, id?: string) {
    setCanvasAction(undefined)
    setEditorBox(undefined)
    setEditorTarget(undefined)
    setEditorId(id)
    if (screen === 'reviewed') setReviewAccepted(false)
    if (screen === 'upload') { setUploadError(''); setJob(undefined); setFile(undefined) }
    setModal(screen)
  }
  function editOnCanvas(action: CanvasAction) {
    setView('diagram')
    setInspector('step')
    setCanvasAction(action)
    setChosenEdge(undefined)
    setPlaying(undefined)
    setLit(0)
  }
  function placeStep([x,y]: Point) {
    if (!canvasAction || canvasAction.kind === 'connect') return
    const previous = canvasAction.kind === 'move' ? nodeById(graph,canvasAction.id) : undefined
    const nearby = [...graph.nodes].sort((a,b) => {
      const distance = (node: Node) => Math.hypot(node.box.x+node.box.width/2-x,node.box.y+node.box.height/2-y)
      return distance(a)-distance(b)
    })[0]?.box
    const width = Math.min(graph.width, previous?.box.width ?? nearby?.width ?? graph.width*.23)
    const height = Math.min(graph.height, previous?.box.height ?? nearby?.height ?? graph.height*.075)
    open('node',previous?.id)
    setEditorBox({ x: Math.max(0,Math.min(x-width/2,graph.width-width)), y: Math.max(0,Math.min(y-height/2,graph.height-height)), width, height })
  }
  function activateCanvasNode(id: string) {
    if (canvasAction?.kind !== 'connect') { select(id); return }
    if (canvasAction.id === id) return
    const previous = graph.edges.find(item => item.source === canvasAction.id && item.target === id)
    open('edge',previous?.id)
    setSelected(canvasAction.id)
    setEditorTarget(id)
  }
  function close() {
    if (modal === 'upload' && processing) { abort.current?.abort(); setProcessing(false) }
    setModal(undefined)
  }
  function editNode(text: string, type: NodeType, box: BoundingBox) {
    const previous = nodeById(graph, editorId)
    const moved = Boolean(previous && JSON.stringify(previous.box) !== JSON.stringify(box))
    let node: Node
    if (previous) {
      const changes = [editEntry('text', previous.text, text), editEntry('type', previous.type, type), editEntry('box', JSON.stringify(previous.box), JSON.stringify(box))].filter(item => item.before !== item.after)
      node = { ...previous, ...(previous.type === type ? {} : { symbol: undefined, outline: undefined }), text, type, box, ocrConfidence: certain, confidence: certain, provenance: edited,
        history: [...previous.history, ...changes, ...(changes.length ? [] : [editEntry('confirmed', 'automatic', 'human')])] }
    } else {
      node = { id: crypto.randomUUID(), type, text, box,
        ocrConfidence: certain, confidence: certain, provenance: edited, history: [editEntry('node', '', text)] }
    }
    const nodes = previous ? graph.nodes.map(item => item.id === node.id ? node : item) : [...graph.nodes,node]
    const edges = moved ? graph.edges.map(item => {
      if (item.source !== node.id && item.target !== node.id) return item
      const from = nodes.find(candidate => candidate.id === item.source)
      const to = nodes.find(candidate => candidate.id === item.target)
      return from && to ? { ...item, geometry: reroute(from,to,nodes), provenance: edited,
        history: [...item.history, editEntry('geometry', 'Previous step position', 'Updated step position')] } : item
    }) : graph.edges
    change({ ...graph, nodes, edges,
      confirmed: graph.confirmed.filter(id => !id.endsWith('-' + node.id)) }, previous ? 'Step updated.' : 'Step added.')
    setSelected(node.id); setChosenEdge(undefined); setModal(undefined)
    if (inspector === 'review') requestAnimationFrame(() => document.getElementById('inspector-title')?.focus())
  }
  function editEdge(source: string, target: string, label: string, previous = graph.edges.find(item => item.id === editorId)) {
    const a = nodeById(graph, source)
    const b = nodeById(graph, target)
    if (!a || !b) return
    if (graph.edges.some(item => item.id !== previous?.id && item.source === source && item.target === target)) {
      setToast('These steps already have a connection. Edit that arrow to change it.'); return
    }
    const keepGeometry = previous?.source === source && previous?.target === target && previous.geometry.length > 1
    const reverseGeometry = previous?.source === target && previous?.target === source && previous.geometry.length > 1
    const currentLabel = label ? { text: label, confidence: certain, provenance: edited, box: keepGeometry ? previous.label?.box : undefined } : undefined
    const item: Edge = {
      id: previous?.id || crypto.randomUUID(), source, target, label: currentLabel, direction: 'forward',
      geometry: keepGeometry ? previous.geometry : reverseGeometry ? [...previous.geometry].reverse() : reroute(a,b,graph.nodes),
      confidence: certain, provenance: edited,
      history: [...(previous?.history || []), ...[
        editEntry('source', previous?.source || '', source), editEntry('target', previous?.target || '', target),
        editEntry('label', previous?.label?.text || '', label), editEntry('direction', previous?.direction || '', 'forward'),
      ].filter(entry => entry.before !== entry.after), ...(previous && !connected(previous) ? [editEntry('confirmed', 'suggested', 'human')] : [])],
    }
    const next = { ...graph, edges: previous ? graph.edges.map(candidate => candidate.id === item.id ? item : candidate) : [...graph.edges, item],
      confirmed: graph.confirmed.filter(id => ![item.id, source, target, previous?.source, previous?.target].some(part => part && id.endsWith('-' + part))) }
    change(next, previous ? 'Connection updated.' : 'Connection added.')
    setChosenEdge(item.id); setModal(undefined)
    if (inspector === 'review') {
      const remaining = reviews(next)[0]
      setReviewId(remaining?.id)
      if (remaining?.kind === 'edge') setChosenEdge(remaining.subject)
      if (remaining?.kind === 'node') setSelected(remaining.subject)
      requestAnimationFrame(() => document.getElementById('inspector-title')?.focus())
    }
  }
  function removeItem(kind: 'node' | 'edge', id: string) {
    const next = kind === 'node'
      ? { ...graph, nodes: graph.nodes.filter(item => item.id !== id), edges: graph.edges.filter(item => item.source !== id && item.target !== id), confirmed: [] }
      : { ...graph, edges: graph.edges.filter(item => item.id !== id), confirmed: [] }
    change(next, kind === 'node' ? 'Step and its connections removed.' : 'Connection removed.')
    setSelected(ordered(next)[0]?.id); setChosenEdge(undefined); setModal(undefined)
  }
  function trace(option = availableRoutes.preferred) {
    if (!option) { open('routes'); return }
    setView('diagram')
    setQuery('')
    setPlaying({ ...option, edges: [...option.edges] })
    setLit(0)
    setModal(undefined)
    setAnnouncement('Tracing ' + routeLabel(option) + ' through ' + plural(option.edges.length,'connection') + '. ' + routeEnding[option.ending] + '.')
  }

  async function reviewRoute(id: string) {
    close()
    if (expanded) await toggleFullscreen()
    const issue = 'edge-' + id
    if (queue.some(item => item.id === issue)) showReview(issue)
    else open('edge',id)
  }

  function openNote(id: string) {
    const note = notes.find(item => item.id === id)
    if (!note) return
    setSelectedNote(id)
    setOverlays(true)
    open('annotation',id)
    setAnnouncement(note.kind === 'lane' ? 'Section heading highlighted.' : 'Annotation highlighted on the original.')
  }

  function saveNote(text: string, kind: Annotation['kind']) {
    if (!annotation) return
    change({ ...graph, annotations: notes.map(note => note.id === annotation.id
      ? { ...note, text, kind, provenance: edited, confidence: certain } : note) },'Annotation updated.')
    setModal('annotations')
  }

  function chooseFile(next?: File) {
    if (!next) return
    if (!/\.(png|jpe?g|webp|pdf)$/i.test(next.name)) { setFile(undefined); setUploadError('Choose a PNG, JPG, WebP, or single-page PDF.'); return }
    if (next.size > 30 * 1024 * 1024) { setFile(undefined); setUploadError('This file exceeds the 30 MB limit.'); return }
    setUploadError(''); setJob(undefined); setFile(next)
  }
  async function analyze() {
    if (!file || processing) return
    const controller = new AbortController()
    abort.current = controller
    setProcessing(true); setUploadError(''); setJob(undefined)
    try {
      let result = await createJob(file, controller.signal)
      setJob(result)
      let runError: Error | undefined
      void startJob(result.id, controller.signal).catch(error => { runError = error })
      const deadline = Date.now() + 3 * 60_000
      while (result.status === 'pending' || result.status === 'running') {
        if (Date.now() >= deadline) throw new Error('Analysis timed out. You can retry or start with manual editing.')
        await new Promise(resolve => window.setTimeout(resolve, 425))
        result = await getJob(result.id, controller.signal)
        setJob(result)
        if (runError && (result.status === 'pending' || result.status === 'running')) throw runError
      }
      if (result.status === 'error' || !result.graph) throw new Error(result.error || 'The diagram could not be analyzed.')
      load(result.graph, null, result.id, file.name)
      setToast(result.graph.nodes.length ? 'Analysis complete.' : 'Original loaded. Add steps to build your flowchart.')
    } catch (error) {
      if (!controller.signal.aborted) setUploadError((error as Error).message)
    } finally {
      if (abort.current === controller) setProcessing(false)
    }
  }
  async function manual() {
    if (!file) return
    let source = job?.source
    let width = job?.width
    let height = job?.height
    if (!source && /\.(png|jpe?g|webp)$/i.test(file.name)) {
      source = URL.createObjectURL(file)
      const image = new window.Image()
      image.src = source
      try { await image.decode(); width = image.naturalWidth; height = image.naturalHeight }
      catch { URL.revokeObjectURL(source); setUploadError('This image could not be opened. Try a different file.'); return }
    }
    if (!source || !width || !height) { setUploadError('A supported PDF must render before it can be edited.'); return }
    const fresh = { title: fileTitle(file.name), source, width, height, nodes: [], edges: [], observations: [], notices: [], confirmed: [], reviewed: false }
    load(fresh, null, job?.id, file.name)
  }
  function exportFile(format: Format) {
    const blob = download(graph, format)
    if (jobId) void storeArtifact(jobId, format, blob).catch(() => setAnnouncement('File downloaded. The server copy could not be stored.'))
    setToast(formats[format].name + ' downloaded.')
    setAnnouncement(formats[format].name + ' downloaded.')
    setModal(undefined)
  }
  async function saveProject() {
    if (!jobId || savePending) return
    setSavePending(true)
    try {
      await serialSave.current
      const saved = await keepProject(jobId, graph)
      setSavedUrl(new URL(saved.url, location.origin).href)
      setAnnouncement('Project saved for 30 days.')
    } catch { setToast('The project could not be saved. Try again.') }
    finally { setSavePending(false) }
  }

  return <>
    {workspaceOpen ? <>
      <a className="skip-link" href="#workspace">Skip to workspace</a>
      <a className="skip-link secondary-skip" href="#reading-view" onClick={event => { event.preventDefault(); setView('outline'); requestAnimationFrame(() => document.getElementById('reading-view')?.focus()) }}>Skip to process outline</a>
    </> : <a className="skip-link" href="#home-content">Skip to content</a>}
    <header className={'app-header' + (workspaceOpen ? '' : ' home-header')}>
      <div className="header-inner">
        <a className="brand" href="/" aria-label="DiagramAlive home" onClick={event => {
          if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
          event.preventDefault()
          go('')
          if (workspaceOpen) requestAnimationFrame(() => document.getElementById('home-content')?.focus({ preventScroll: true }))
        }}><img src="/mark.svg" alt=""/><span>Diagram<span>Alive</span></span></a>
        <nav aria-label="Main navigation">
          {workspaceOpen ? <>
            <button className="nav-link active" aria-current="page" onClick={() => document.getElementById('workspace')?.focus()}><Layers3 size={16}/> Workspace</button>
            <button className="nav-link" onClick={() => open('samples')}><BookOpen size={16}/> Samples</button>
          </> : <>
            <a className="nav-link" href="#how-it-works">How it works</a>
            <a className="nav-link" href="#accessibility">Accessibility</a>
            {workspaceSearch && <button className="nav-link resume-workspace" onClick={() => {
              go(workspaceSearch)
              requestAnimationFrame(() => document.getElementById('workspace')?.focus({ preventScroll: true }))
            }}>Resume workspace</button>}
          </>}
        </nav>
        <div className="header-actions">
          {workspaceOpen && <button className="icon-button help-top" title="Keyboard help" aria-label="Keyboard help" onClick={() => open('help')}><CircleHelp size={19}/></button>}
          <button className="icon-button theme-button" title={themeLabel} aria-label={themeLabel} onClick={toggleTheme}>{theme === 'light' ? <Moon size={18}/> : <Sun size={19}/>}</button>
          <button className="button primary upload-button" onClick={() => open('upload')}><Upload size={16}/> <span>Upload diagram</span></button>
        </div>
      </div>
    </header>
    {!workspaceOpen && (openingProject
      ? <main id="home-content" className="workspace project-loading" tabIndex={-1}><h1>Opening your diagram…</h1><p role="status">Loading the original and its reconstruction.</p></main>
      : <Landing upload={() => open('upload')} demo={() => load(first.graph,first)}/>)}
    {workspaceOpen && <main id="workspace" className="workspace" tabIndex={-1}>
      <section className="project-overview" aria-label="Diagram overview">
      <div className="breadcrumbs"><a href="/" onClick={event => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
        event.preventDefault(); go('')
      }}>Home</a><ChevronRight size={13}/><span>{sample ? 'Sample project' : 'Uploaded diagram'}</span></div>
      <div className="workspace-title">
        <div><div className="title-line"><h1>{graph.title}</h1>{sample && <span className="sample-pill">Sample</span>}</div>
          <p>{graph.description || 'Inspect, correct, and explore the flowchart from your original file.'}</p>
        </div>
        <div className="project-actions">
          {jobId && <button className="button save-project" onClick={() => open('save')}>Save project</button>}
          <button className="button export-button" onClick={() => open('export')}><ArrowDownToLine size={17}/> Export <ChevronDown size={14}/></button>
        </div>
      </div>
      <div className="summary" aria-label="Analysis summary">
        <div className="summary-items">
          <span><SquareIcon/><b>{info.steps}</b> {info.steps === 1 ? 'step' : 'steps'}</span>
          <span><Diamond size={15}/><b>{info.decisions}</b> {info.decisions === 1 ? 'decision' : 'decisions'}</span>
          <span><GitBranch size={15}/><b>{info.branches}</b> {info.branches === 1 ? 'branch' : 'branches'}</span>
          {info.loops > 0 && <span><RotateCcw size={14}/><b>{info.loops}</b> {info.loops === 1 ? 'loop' : 'loops'}</span>}
          {notes.length > 0 && <button className="annotation-button" onClick={() => open('annotations')}><StickyNote size={15}/>{plural(notes.length,'annotation')}<ChevronRight size={13}/></button>}
          <button className={info.checks ? 'review-pill' : 'review-pill clear'} onClick={() => showReview()}>{info.checks ? <AlertTriangle size={14}/> : <CheckCircle2 size={14}/>} {info.checks ? plural(info.checks, 'item') + ' to review' : 'Review workspace'} <ChevronRight size={13}/></button>
        </div>
        <div className="analysis-state"><i/>{graph.reviewed ? 'Reviewed' : sample ? 'Sample analyzed' : 'Analysis complete'}</div>
      </div>
      </section>

      <div className="work-grid">
        <div className="graph-slot">
          <section ref={reconstruction} className="panel graph-panel" data-expanded={expanded} data-editing={canvasAction?.kind}
            aria-labelledby="graph-title" role={expanded === 'overlay' ? 'dialog' : undefined} aria-modal={expanded === 'overlay' || undefined}>
            <div className="panel-bar graph-bar">
              <h2 id="graph-title"><Network size={17}/> <span>Reconstruction</span></h2>
              <div className="graph-tools">
                <div className="view-switch" role="group" aria-label="Reconstruction view">
                  <button className={view === 'diagram' ? 'pressed' : ''} aria-pressed={view === 'diagram'} onClick={() => setView('diagram')}><Network size={14}/> Diagram</button>
                  <button className={view === 'outline' ? 'pressed' : ''} aria-pressed={view === 'outline'} onClick={() => { setCanvasAction(undefined); setView('outline') }}><List size={16}/> Outline</button>
                </div>
                {expanded && <button className="icon-button full-theme" aria-label={themeLabel} title={themeLabel} onClick={toggleTheme}>{theme === 'light' ? <Moon size={18}/> : <Sun size={18}/>}</button>}
                <button ref={fullscreenButton} className="icon-button fullscreen-toggle" aria-expanded={Boolean(expanded)}
                  aria-label={expanded ? 'Exit fullscreen' : 'Fullscreen reconstruction'} title={expanded ? 'Exit fullscreen' : 'Fullscreen reconstruction'}
                  onClick={() => void toggleFullscreen()}>{expanded ? <Minimize2 size={18}/> : <Maximize2 size={18}/>}</button>
              </div>
            </div>
            <div className="canvas-frame" id="reading-view" tabIndex={-1}>
              <div className="diagram-layer" hidden={view !== 'diagram'}>
                <Canvas key={graph.source} graph={graph} selected={selected} selectedEdge={chosenEdge} onNode={activateCanvasNode} onEdge={canvasAction ? undefined : inspectEdge}
                  onPlace={placing ? placeStep : undefined} onEditNode={id => { if (!canvasAction) open('node',id) }} onEditEdge={id => { if (!canvasAction) open('edge',id) }}
                  tools={<div className="canvas-edit-tools" role="group" aria-label="Edit diagram">
                    {canvasAction ? <>
                      <span role="status">{editInstruction}</span>
                      <button className="button" onClick={() => open(canvasAction.kind === 'connect' ? 'edge' : 'node', canvasAction.kind === 'move' ? canvasAction.id : undefined)}>Use form</button>
                      <button className="button" onClick={() => setCanvasAction(undefined)}>Cancel</button>
                    </> : <>
                      <button className="button primary" onClick={() => editOnCanvas({ kind: 'add' })}><Plus size={15}/> Add step</button>
                      {edge ? <button className="button" onClick={() => open('edge',edge.id)}><Pencil size={14}/> Edit arrow</button> : <>
                        <button className="button" aria-label="Edit selected step" disabled={!current} onClick={() => open('node',current?.id)}><Pencil size={14}/> Edit step</button>
                        <button className="button" disabled={!current} onClick={() => current && editOnCanvas({ kind: 'move', id: current.id })}>Move</button>
                        <button className="button" disabled={!current || graph.nodes.length < 2} onClick={() => current && editOnCanvas({ kind: 'connect', id: current.id })}><GitBranch size={14}/> Connect</button>
                      </>}
                    </>}
                  </div>}
                  route={route} lit={lit} matches={matches} candidates={candidates} selectedNote={selectedNote} onNote={canvasAction ? undefined : openNote} visible={view === 'diagram'}/>
              </div>
              {view === 'outline' && <Outline graph={graph} selected={selected} select={select} matches={matches} inspectEdge={inspectEdge} onNote={openNote}/>}
              <div className={'canvas-search ' + (view === 'outline' ? 'light-search' : '')}
                onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setShowSearch(false) }}
                onKeyDown={event => {
                  if (event.key === 'Escape' && showSearch) {
                    event.preventDefault(); searchInput.current?.focus(); setShowSearch(false)
                  }
                  if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
                  const results = [...event.currentTarget.querySelectorAll<HTMLButtonElement>('.search-results button')]
                  if (!results.length) return
                  const index = results.findIndex(button => button === event.target)
                  const next = index + (event.key === 'ArrowDown' ? 1 : -1)
                  if (index < 0 && event.key === 'ArrowUp') return
                  event.preventDefault()
                  if (next < 0) searchInput.current?.focus()
                  else results[Math.min(next,results.length-1)]?.focus()
                }}>
                <Search size={16}/>
                <input ref={searchInput} type="search" aria-label="Find a step" placeholder="Find a step…" value={query}
                  aria-controls={showSearch && matches ? 'step-search-results' : undefined}
                  onChange={event => { setQuery(event.target.value); setShowSearch(true) }} onFocus={() => setShowSearch(true)}
                  onKeyDown={event => {
                    if (event.key === 'Enter' && matches?.size) { select([...matches][0], true); setShowSearch(false) }
                  }}/>
                {query ? <button className="clear-search" aria-label="Clear search" title="Clear search" onClick={() => { setQuery(''); searchInput.current?.focus() }}><X size={14}/></button> : <kbd>/</kbd>}
                {showSearch && matches && <div className="search-results" id="step-search-results">
                  <div role="status">{matches.size ? plural(matches.size, 'match', 'matches') : 'No matching steps'}</div>
                  {list.filter(node => matches.has(node.id)).slice(0, 12).map(node => <button key={node.id} onClick={() => { select(node.id,true); setShowSearch(false) }}><TypeIcon type={node.type}/><span>{node.text}</span><ChevronRight size={13}/></button>)}
                </div>}
              </div>
            </div>
            {expanded && <div className="fullscreen-footer">
              <span>{playing ? routeMessage : edge ? (connected(edge) ? 'Selected connection' : 'Connection needs review') : current?.text || graph.title}</span>
              <div className="sr-only" role="status">{announcement}</div>
              <button className="button" onClick={() => trace()}><Play size={15}/> Trace a path</button>
              <button className="text-button" onClick={async () => {
                await toggleFullscreen()
                requestAnimationFrame(() => document.getElementById('inspector-title')?.focus())
              }}>Open details <ChevronRight size={15}/></button>
            </div>}
          </section>
        </div>

        <aside className="panel inspector-panel" aria-label="Step details and review">
          <div className="panel-bar inspector-bar">
            <h2 id="inspector-title" tabIndex={-1}><LocateFixed size={17}/> {inspector === 'step' ? 'Step details' : 'Review queue'}</h2>
            <div className="inspector-tools">
              <button className="icon-button small" title="Undo" aria-label="Undo" disabled={!history.past.length} onClick={() => undo()}><Undo2 size={16}/></button>
              <button className="icon-button small" title="Redo" aria-label="Redo" disabled={!history.future.length} onClick={() => undo(true)}><Redo2 size={16}/></button>
            </div>
          </div>
          <div className="inspector-content" ref={navTarget} tabIndex={-1}>
            {inspector === 'review' ? <>
              <button className="text-button inspector-back" onClick={() => { setInspector('step'); setChosenEdge(undefined) }}><ArrowLeft size={14}/> Step details</button>
              {review ? <>
                <div className="review-count"><AlertTriangle size={14}/> {plural(queue.length, 'item')} to review</div>
                <h3>{review.title}</h3>
                <p className="inspector-description">{review.detail}</p>
                {reviewEdge ? <>
                  <p className="field-caption">From {nodeById(graph,reviewEdge.source)?.text || 'an unknown step'}</p>
                  {!connected(reviewEdge) && reviewEdge.source && [...new Set([...(reviewEdge.target ? [reviewEdge.target] : []), ...(reviewEdge.candidates || [])])].map(id => <button className="review-option" key={id} onClick={() => editEdge(reviewEdge.source!, id, reviewEdge.label?.text || '', reviewEdge)}><Check size={15}/>{nodeById(graph,id)?.text || id}</button>)}
                  <button className="button review-edit" onClick={() => open('edge',reviewEdge.id)}><Pencil size={14}/> Edit connection</button>
                </> : review.kind === 'node' ? <>
                  <button className="button review-edit" onClick={() => open('node',review.subject)}><Pencil size={14}/> Edit step</button>
                  <button className="button review-edit" onClick={() => open('edge')}><Plus size={14}/> Add connection</button>
                  {outgoing(graph, review.subject || '').map(item => <button key={item.id} className="review-option" onClick={() => open('edge',item.id)}><Pencil size={14}/>{item.label?.text || nodeById(graph,item.target)?.text || 'Unlabeled connection'}</button>)}
                </> : <>
                  {review.id === 'isolated-text' && notes.length > 0 && <button className="button review-edit" onClick={() => open('annotations')}><StickyNote size={15}/> Review annotations</button>}
                  <button className="button review-edit" onClick={() => open('node')}><Plus size={14}/> Add step</button>
                  {graph.nodes.length > 0 && <button className="button review-edit" onClick={() => open('edge')}><Plus size={14}/> Add connection</button>}
                </>}
                <div className="review-pagination">
                  <button className="text-button" onClick={() => { change({ ...graph, confirmed: [...graph.confirmed,review.id] },'Review note acknowledged.'); setReviewId(undefined); requestAnimationFrame(() => document.getElementById('inspector-title')?.focus()) }}>Acknowledge</button>
                  {queue.length > 1 && <button className="text-button" onClick={() => { const next = queue[(queue.indexOf(review)+1)%queue.length]; setReviewId(next.id); focusReview(next) }}>Next item <ArrowRight size={14}/></button>}
                </div>
              </> : <>
                <div className="type-pill"><CheckCircle2 size={14}/> {graph.reviewed ? 'Reviewed' : 'Checks cleared'}</div>
                <h3>{graph.reviewed ? 'Process reviewed' : 'Review the reading order'}</h3>
                <p className="inspector-description">Check the outline and branch relationships against the original before sharing.</p>
                <button className="button review-edit" onClick={() => setView('outline')}><List size={15}/> Open outline</button>
                <button className="button review-edit" disabled={graph.reviewed || info.unresolved > 0 || !graph.nodes.length} onClick={() => open('reviewed')}><Check size={15}/> Mark reviewed</button>
                {info.unresolved > 0 && <p className="inspector-description">Resolve {plural(info.unresolved,'connection')} before marking this project reviewed.</p>}
              </>}
            </> : edge ? <>
              <div className="type-pill"><GitBranch size={14}/> Connection</div>
              <h3>{edge.label?.text || 'Unlabeled connection'}</h3>
              <p className="inspector-description">{nodeById(graph,edge.source)?.text || 'Unknown source'} → {nodeById(graph,edge.target)?.text || 'Unknown target'}</p>
              <p className="inspector-description">{edge.provenance.evidence}</p>
              <button className="button review-edit" onClick={() => open('edge',edge.id)}><Pencil size={14}/> Edit connection</button>
            </> : current ? <>
              <div className="step-heading">
                <div className={'type-pill ' + current.type}><TypeIcon type={current.type} size={13}/> {current.symbol ? symbolName[current.symbol] : typeName[current.type]}</div>
                <button className="button step-edit" onClick={() => open('node',current.id)}><Pencil size={14}/> Edit step</button>
              </div>
              <h3>{current.text}</h3>
              <p className="step-index">Step {list.indexOf(current)+1} of {info.steps}</p>
              <div className="relationships">
                <h4><ArrowRight size={14}/> {current.type === 'decision' ? 'Outgoing branches' : 'Outgoing connections'}</h4>
                {successors.length ? successors.map(item => <BranchButton key={item.id} graph={graph} edge={item} direction="out" onClick={() => follow(item,'out')}/>) : <p className="no-relations">No outgoing connections.</p>}
                <h4><ArrowLeft size={14}/> Incoming</h4>
                {predecessors.length ? predecessors.map(item => <BranchButton key={item.id} graph={graph} edge={item} direction="in" onClick={() => follow(item,'in')}/>) : <p className="no-relations">No incoming connections.</p>}
                {predecessors.length + successors.length > 0 && <button className="text-button relationship-edit" onClick={() => open('connections')}>Edit connections <ChevronRight size={13}/></button>}
              </div>
              {!sample && <details className="recognition-details"><summary>Recognition details</summary><dl>
                <div><dt>Text confidence</dt><dd>{Math.round(current.ocrConfidence.score*100)}%</dd></div>
                <div><dt>Shape confidence</dt><dd>{Math.round(current.confidence.score*100)}%</dd></div>
                <div><dt>Evidence</dt><dd>{current.provenance.evidence}</dd></div>
              </dl></details>}
            </> : <>
              <EmptyInspector add={() => open('node')}/>
              {graph.observations.length > 0 && <div className="observed-text"><h4>Text read from the image</h4><p>{graph.observations.slice(0,24).map(label => label.text).join(' ')}</p></div>}
            </>}
          </div>
          <div className="inspector-footer">
            <button className="text-button" aria-label="Add step from details" onClick={() => view === 'diagram' ? editOnCanvas({ kind: 'add' }) : open('node')}><Plus size={15}/> Add step</button>
            <button className="text-button" disabled={graph.nodes.length < 1} onClick={() => open('edge')}><Plus size={15}/> Connection</button>
          </div>
        </aside>
        <section className="panel source-panel" aria-labelledby="source-title">
          <div className="panel-bar">
            <h2 id="source-title"><Image size={17}/> Original source</h2>
            <button className="icon-button small" aria-label="Enlarge original" title="Enlarge original" onClick={() => open('source')}><Maximize2 size={16}/></button>
          </div>
          <div className="source-area">
            <div className="source-paper" style={{ '--source-ratio': graph.width / graph.height } as React.CSSProperties}>
              <div className="source-art" style={{ aspectRatio: `${graph.width} / ${graph.height}` }}>
                <img src={graph.source} alt={'Original image of ' + graph.title}/>
                {(overlays || canvasAction) && <GraphDrawing graph={graph} selected={selected} selectedEdge={chosenEdge} onNode={activateCanvasNode} onEdge={canvasAction ? undefined : inspectEdge}
                  onPlace={placing ? placeStep : undefined} onEditNode={id => { if (!canvasAction) open('node',id) }} onEditEdge={id => { if (!canvasAction) open('edge',id) }}
                  candidates={candidates} route={route} lit={lit} selectedNote={selectedNote} onNote={canvasAction ? undefined : openNote} overlay/>}
              </div>
            </div>
          </div>
          <div className="source-footer">
            <div className="file-name" title={sourceName}><FileImage size={15}/><span>{filename}</span></div>
            <button className="toggle-overlay" role="switch" aria-checked={overlays} onClick={() => setOverlays(!overlays)}><i/> Overlay</button>
          </div>
        </section>

      </div>

      <section className="explore-strip" aria-labelledby="explore-title" data-route-active={Boolean(playing)}>
        <div className="explore-about"><div className="play-icon"><RouteIcon size={22}/></div><div><h2 id="explore-title">Explore a route</h2><p>{routeMessage}</p></div></div>
        <div className="explore-actions">
          {playing?.reviewEdge && <button className="text-button" onClick={() => reviewRoute(playing.reviewEdge!)}>Review next connection <ChevronRight size={15}/></button>}
          <button className="button route-options" onClick={() => open('routes')}>View paths <ChevronRight size={15}/></button>
          <button className="button primary trace-button" onClick={() => trace(playing)}><Play size={15}/> {playing ? 'Replay trace' : 'Trace a path'}</button>
        </div>
      </section>
      <footer className="workspace-footer">
        <button className="keyboard-help" onClick={() => open('help')}><Keyboard size={17}/> Keyboard shortcuts</button>
        <div className="keyboard-hints"><span><kbd><ArrowUp size={12}/></kbd> <kbd><ArrowDown size={12}/></kbd> Navigate steps</span><span><kbd>←</kbd> <kbd>→</kbd> Follow connections</span><span><kbd>/</kbd> Search</span></div>
      </footer>
    </main>}
    {!expanded && <div className="sr-only" role="status" aria-live="polite">{announcement}</div>}
    {toast && <div className="toast"><span><Sparkles size={16}/></span>{toast}<button onClick={() => setToast('')} aria-label="Dismiss notification"><X size={16}/></button></div>}
    {modal === 'samples' && <Modal title="Sample library" close={close} wide>
      <p className="modal-intro">Open a fictional flowchart to explore a decision, trace a loop, or practice a correction.</p>
      <div className="sample-grid">{samples.map(item => {
        const Icon = sampleIcon[item.graphic as keyof typeof sampleIcon] || Network
        return <button key={item.id} className="sample-card" onClick={() => load(item.graph,item)}>
          <div className="sample-preview"><img src={item.graph.source} alt=""/><span><Icon size={17}/></span></div>
          <div className="sample-information"><small>{item.tag}</small><strong>{item.title}<ChevronRight size={16}/></strong><p>{item.description}</p></div>
        </button>
      })}</div>
    </Modal>}
    {modal === 'upload' && <Modal title="Upload a diagram" close={close}>
      <p className="modal-intro">Turn a diagram you can only see into a process you can actually explore.</p>
      <input ref={fileInput} className="sr-only" tabIndex={-1} type="file" aria-label="Choose diagram file" accept=".png,.jpg,.jpeg,.webp,.pdf" onChange={event => { chooseFile(event.target.files?.[0]); event.target.value = '' }}/>
      <button className={'drop-zone' + (dragOver ? ' drag-over' : '')} disabled={processing} onClick={() => fileInput.current?.click()}
        onDragOver={event => { event.preventDefault(); setDragOver(true) }} onDragLeave={() => setDragOver(false)}
        onDrop={event => { event.preventDefault(); setDragOver(false); if (!processing) chooseFile(event.dataTransfer.files[0]) }}>
        <span><Upload size={23}/></span><strong>{file ? file.name : 'Drop your flowchart here'}</strong>
        <small>{file ? 'Choose a different file' : 'or browse for a PNG, JPG, WebP, or single-page PDF'}</small>
      </button>
      {processing && <div className="stage-list" role="status" aria-live="polite">
        {stages.map((stage, index) => <span className={job && job.stage >= index ? 'in-progress' : ''} key={stage}>
          {job && job.stage > index ? <CheckCircle2 size={17}/> : <i className={job?.stage === index ? 'pulsing' : ''}/>}
          {stage}{job?.stage === index && <small>In progress</small>}</span>)}
      </div>}
      {uploadError && <p className="upload-error" role="alert"><AlertTriangle size={17}/>{uploadError}</p>}
      <p className="privacy-note">Printed and digital flowcharts up to 30 MB. Guest uploads expire after 24 hours unless saved.</p>
      <div className="modal-actions upload-actions">
        {file && !processing && <button className="text-button" onClick={() => void manual()}>Start with manual editing</button>}
        <button className="button primary" disabled={!file || processing} onClick={() => void analyze()}><ScanLine size={16}/>{processing ? 'Analyzing…' : uploadError ? 'Try analysis again' : 'Analyze diagram'}</button>
      </div>
    </Modal>}
    {modal === 'export' && <Modal title="Export diagram" close={close}>
      <p className="modal-intro">{graph.reviewed ? 'The reading order and connections have been marked reviewed.' : 'Review the reading order and branch relationships before sharing. Exports include the current review status.'}</p>
      <div className="format-list">{(Object.keys(formats) as Format[]).map(format => {
        const definition = formats[format]
        const FormatIcon = format === 'svg' ? Image : format === 'txt' ? FileText : format === 'json' ? Code2 : BookOpen
        return <button key={format} onClick={() => exportFile(format)}><span className="format-icon"><FormatIcon size={18}/></span><span><strong>{definition.name}</strong><small>{definition.detail}</small></span><span className="format-ext">.{format}</span><ArrowDownToLine size={17}/></button>
      })}</div>
    </Modal>}
    {modal === 'help' && <Modal title="Keyboard shortcuts" close={close}><Shortcuts/></Modal>}
    {modal === 'source' && <Modal title="Original source" close={close} wide>
      <OriginalViewer graph={graph} overlays={overlays} selected={selected} edge={chosenEdge} note={selectedNote}/>
      {jobId && <p className="privacy-note"><a href={'/api/jobs/' + jobId + '/original'} download={loadedFilename}>Download the original file</a></p>}
    </Modal>}
    {modal === 'annotations' && <Modal title="Diagram annotations" close={close}>
      <p className="modal-intro">Review detected notes and section headings alongside the original.</p>
      {notes.length ? <div className="format-list annotation-list">
        {notes.map(note => <button key={note.id} onClick={() => openNote(note.id)}><span className="format-icon"><StickyNote size={17}/></span>
          <span><strong>{note.text}</strong><small>{note.kind === 'lane' ? 'Section heading' : 'Note'}{note.confidence.score < .66 ? ' · Needs review' : ''}</small></span><Pencil size={16}/>
        </button>)}
      </div> : <p>No annotations remain.</p>}
    </Modal>}
    {modal === 'annotation' && annotation && <Modal title="Edit annotation" close={() => setModal(undefined)}>
      <AnnotationEditor key={annotation.id} graph={graph} note={annotation} save={saveNote} remove={() => {
        change({ ...graph, annotations: notes.filter(note => note.id !== annotation.id) },'Annotation removed.')
        setSelectedNote(undefined)
        setModal('annotations')
      }}/>
    </Modal>}
    {modal === 'node' && <Modal title={editorId ? 'Edit step' : 'Add step'} close={close}><NodeEditor graph={graph} node={nodeById(graph,editorId)} initialBox={editorBox} save={editNode} remove={editorId ? () => removeItem('node',editorId) : undefined}/></Modal>}
    {modal === 'edge' && <Modal title={editorId ? 'Edit connection' : 'Add connection'} close={close}>
      <EdgeEditor graph={graph} edge={graph.edges.find(item => item.id === editorId)} from={selected} to={editorTarget} save={editEdge} remove={editorId ? () => removeItem('edge',editorId) : undefined}/>
    </Modal>}
    {modal === 'connections' && <Modal title="Edit a connection" close={close}>
      <p className="modal-intro">Choose a connection to {current?.text || 'this step'}.</p>
      <div className="format-list">{[...new Map([...successors,...predecessors].map(item => [item.id,item])).values()].map(item => <button key={item.id} onClick={() => open('edge',item.id)}>
        <span className="format-icon"><GitBranch size={17}/></span><span>
          <strong>{nodeById(graph,item.source)?.text || 'Unknown source'} → {nodeById(graph,item.target)?.text || 'Unknown target'}</strong>
          <small>{item.label?.text || 'Unlabeled connection'}{connected(item) ? '' : ' · Needs review'}</small>
        </span><Pencil size={16}/>
      </button>)}</div>
    </Modal>}
    {modal === 'reviewed' && <Modal title="Mark this process reviewed" close={close}>
      <p className="modal-intro">This status will appear in your exports.</p>
      <label className="check-label"><input type="checkbox" checked={reviewAccepted} onChange={event => setReviewAccepted(event.target.checked)}/> I checked the reading order and branch relationships against the original.</label>
      <div className="modal-actions"><button className="button primary" disabled={!reviewAccepted} onClick={() => { change(graph,'Process marked reviewed.',true); setModal(undefined) }}><Check size={17}/> Mark reviewed</button></div>
    </Modal>}
    {modal === 'routes' && <Modal title="Explore routes" close={close}>
      <p className="modal-intro">Routes follow confirmed connections. A trace stops at an end step, a gap, or a point where the path repeats.</p>
      <div className="format-list route-list">
        {availableRoutes.options.map(([id,option]) => {
          const labels = option.edges.flatMap(edge => edge.label?.text ? [edge.label.text] : [])
          return <button key={id} onClick={() => trace(option)}><span className="format-icon"><RouteIcon size={18}/></span><span>
            <strong>{routeLabel(option)}</strong><small>{routeEnding[option.ending]} · {plural(option.edges.length,'connection')}{labels.length ? ' · ' + labels.join(' → ') : ''}</small>
          </span><ChevronRight size={17}/></button>
        })}
      </div>
      {!availableRoutes.options.length && <div className="route-empty"><RouteIcon size={24}/><strong>No confirmed paths yet</strong><p>Confirm the direction and destination of a connection to start tracing a route.</p></div>}
      <div className="modal-actions">
        {playing && <button className="text-button" onClick={() => { setPlaying(undefined); setLit(0); close(); setAnnouncement('Route highlight cleared.') }}>Clear route highlight</button>}
        {!availableRoutes.options.length && (availableRoutes.reviewEdge
          ? <button className="button primary" onClick={() => void reviewRoute(availableRoutes.reviewEdge!)}>Review connections <ArrowRight size={15}/></button>
          : graph.nodes.length > 1 && <button className="button primary" onClick={() => open('edge')}><Plus size={15}/> Add connection</button>)}
      </div>
    </Modal>}
    {modal === 'save' && <Modal title="Save guest project" close={close}>
      <p className="modal-intro">Save the original and corrected graph for 30 days. Anyone with the private project link can open and edit it.</p>
      {savedUrl && <label className="save-link">Project link<input readOnly value={savedUrl} onFocus={event => event.target.select()}/></label>}
      <div className="modal-actions">
        {savedUrl ? <button className="button primary" onClick={() => { void navigator.clipboard.writeText(savedUrl).then(() => setToast('Project link copied.')).catch(() => setToast('Select the link to copy it.')) }}>Copy link</button>
          : <button className="button primary" disabled={savePending} onClick={() => void saveProject()}>{savePending ? 'Saving…' : 'Save for 30 days'}</button>}
      </div>
    </Modal>}
  </>
}

function SquareIcon() { return <Layers3 size={15}/> }
