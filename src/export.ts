import { connected, displayPath, incoming, loopEdges, nodeById, ordered, outgoing, overview, symbolName, typeName } from './model'
import type { Graph } from './model'

const escape = (value: string) => value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;')

function makeSvg(graph: Graph) {
  const unit = Math.max(.65, Math.min(graph.width, graph.height) / 470)
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${graph.width} ${graph.height}" role="img" aria-labelledby="visual-title visual-description">
<title id="visual-title">${escape(graph.title)}</title><desc id="visual-description">${escape(overview(graph))} Uncertain connections use dashed lines.</desc>
<defs><marker id="tip" markerWidth="6" markerHeight="5" refX="10" refY="4" viewBox="0 0 10 8" orient="auto"><path fill="#536984" d="M0 0 10 4 0 8Z"/></marker></defs>
<rect width="100%" height="100%" fill="#f8f7f3"/>
${graph.edges.filter(edge => edge.geometry.length > 1).map(edge => {
  const uncertain = !connected(edge)
  const [x, y] = edge.geometry[Math.floor(edge.geometry.length / 2)]
  const box = edge.label?.box
  const label = edge.label?.text
  return `<g><title>${escape((nodeById(graph, edge.source)?.text || 'Unknown source') + ' to ' + (nodeById(graph, edge.target)?.text || 'Unknown target') + (label ? ', ' + label : '') + (uncertain ? ', needs review' : ''))}</title><polyline points="${displayPath(edge.geometry,unit).map(point => point.join(',')).join(' ')}" fill="none" stroke="${uncertain ? '#82501a' : '#536984'}" stroke-width="${1.7*unit}" stroke-linejoin="round" ${uncertain ? 'stroke-dasharray="5 4"' : 'marker-end="url(#tip)"'}/>${label ? `<text x="${box ? box.x + box.width / 2 : x + 7*unit}" y="${box ? box.y + box.height / 2 : y - 6*unit}" text-anchor="middle" dominant-baseline="central" fill="#534022" stroke="#f8f7f3" stroke-width="${4*unit}" paint-order="stroke" font-family="sans-serif" font-size="${11*unit}">${escape(label)}</text>` : ''}</g>`
}).join('')}
${graph.nodes.map(node => {
  const { x, y, width: w, height: h } = node.box
  const label = escape(node.text)
  const geometry = node.outline?.length
    ? `<polygon points="${node.outline.map(([px,py]) => `${x+px*w},${y+py*h}`).join(' ')}"/>`
    : node.type === 'decision'
    ? `<polygon points="${x+w/2},${y} ${x+w},${y+h/2} ${x+w/2},${y+h} ${x},${y+h/2}"/>`
    : `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${node.type === 'start' || node.type === 'end' ? h/2 : 5*unit}"/>`
  const content = `<g fill="${node.type === 'decision' ? '#e2ebf7' : '#fff'}" stroke="#607b9b" stroke-width="${1.4*unit}"><title>${escape(node.symbol ? symbolName[node.symbol] : typeName[node.type])}: ${label}</title>${geometry}<text x="${x+w/2}" y="${y+h/2}" text-anchor="middle" dominant-baseline="central" fill="#202c3a" stroke="none" font-family="sans-serif" font-size="${Math.min(13*unit, h*.36, w*.78/Math.max(1,node.text.length*.54))}">${label}</text></g>`
  return content
}).join('')}
${(graph.annotations || []).map(note => {
  const { x,y,width,height }=note.box
  const lines=note.text.split('\n')
  const size=Math.max(4,Math.min(13*unit,height/Math.max(1.45,lines.length*1.35),width/Math.max(1,...lines.map(line=>line.length*.6))))
  return `<g><title>${escape(note.text)}</title><rect x="${x}" y="${y}" width="${width}" height="${height}" rx="${3*unit}" fill="#e7f3fa" stroke="#3c688a" stroke-dasharray="4 3"/><text x="${x+4*unit}" y="${y+size}" fill="#20354a" font-family="sans-serif" font-size="${size}">${lines.map((line,index) => `<tspan x="${x+4*unit}" y="${y+size*(index*1.25+1)}">${escape(line)}</tspan>`).join('')}</text></g>`
}).join('')}
</svg>`
}

export function plainText(graph: Graph) {
  const loops = loopEdges(graph)
  const steps = ordered(graph)
  const lines = [graph.title, graph.reviewed ? 'Reviewed' : 'Automatically reconstructed · review pending', overview(graph)]
  if (graph.description) lines.push(graph.description)
  for (const [index, node] of steps.entries()) {
    lines.push('', `${index+1}. ${node.text} (${node.symbol ? symbolName[node.symbol] : typeName[node.type]})`)
    for (const edge of incoming(graph,node.id)) lines.push(`   From ${nodeById(graph,edge.source)?.text || 'unknown source'}${edge.label ? ' (' + edge.label.text + ')' : ''}${connected(edge) ? '' : ' [unresolved]'}`)
    for (const edge of outgoing(graph, node.id)) {
      const target = nodeById(graph, edge.target)?.text || 'unknown target'
      lines.push(`   ${edge.label?.text ? edge.label.text + ' — ' : ''}${loops.has(edge.id) ? 'Returns to' : 'Go to'} ${target}${connected(edge) ? '' : ' [unresolved suggestion]'}`)
    }
  }
  if (graph.annotations?.length) {
    lines.push('', 'Diagram annotations')
    for (const note of graph.annotations) lines.push((note.kind === 'lane' ? 'Section heading — ' : 'Note — ') + note.text)
  }
  for (const edge of graph.edges.filter(edge => !edge.source)) lines.push(`Unresolved connection from an unknown source to ${nodeById(graph,edge.target)?.text || 'an unknown target'}.`)
  return lines.join('\n') + '\n'
}

export function htmlExport(graph: Graph) {
  const steps = ordered(graph)
  const loops = loopEdges(graph)
  const link = (id: string | null) => {
    const index = steps.findIndex(node => node.id === id)
    return index < 0 ? 'Unknown step' : `<a href="#step-${index}">${escape(steps[index].text)}</a>`
  }
  const relationship = (id: string, direction: 'incoming' | 'outgoing') => {
    const matches = direction === 'incoming' ? incoming(graph,id) : outgoing(graph,id)
    return matches.length ? `<ul>${matches.map(edge => `<li>${edge.label?.text ? escape(edge.label.text) + ' — ' : ''}${!connected(edge) ? 'Needs review: ' : ''}${loops.has(edge.id) && direction === 'outgoing' ? 'Returns to ' : ''}${link(direction === 'outgoing' ? edge.target : edge.source)}</li>`).join('')}</ul>` : '<p>None</p>'
  }
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escape(graph.title)} — DiagramAlive</title>
<style>
:root{color-scheme:light dark;font:100%/1.55 system-ui,sans-serif}body{margin:auto;max-width:74rem;padding:2rem;color:#243348;background:#f8f7f3}a{color:#365778;text-underline-offset:.19em} :focus-visible{outline:3px solid #a26015;outline-offset:4px}main{display:grid;grid-template-columns:minmax(15rem,.85fr) minmax(19rem,1fr);gap:2rem}svg{width:100%;max-height:75vh}article{padding:.5rem 1rem 1rem;border:1px solid #8295ad;border-radius:.6rem;margin:.65rem 0}article:target{border:3px solid #4c719b}input{font:inherit;padding:.45rem;max-width:100%}h2,h3,h4{line-height:1.2}ol{padding-left:1.5rem}.skip{position:absolute;left:-9999px}.skip:focus{left:1rem;top:1rem;background:Canvas;padding:.5rem}@media(prefers-color-scheme:dark){body{background:#1a2738;color:#eef3fb}a{color:#b6ceed}}@media(max-width:670px){body{padding:1rem}main{display:block}}
</style></head><body><a class="skip" href="#outline">Skip to process outline</a><header><h1>${escape(graph.title)}</h1>
<p>${graph.reviewed ? 'Reviewed' : 'Automatically reconstructed. Reading order and branch relationships await review.'}</p>
<p>${escape(overview(graph))}</p>${graph.description ? '<p>' + escape(graph.description) + '</p>' : ''}</header>
<main><section aria-labelledby="chart"><h2 id="chart">Flowchart</h2>${makeSvg(graph)}</section>
<section aria-labelledby="outline"><h2 id="outline" tabindex="-1">Process outline</h2><label for="search">Find a step</label> <input type="search" id="search" placeholder="Search steps"><p id="search-status" role="status"></p>
<p>Use Tab to reach links and Enter to follow a connection. With a step heading focused, use Up or Down to move through the outline.</p>
<ol>${steps.map((node, index) => `<li><article id="step-${index}"><h3 tabindex="-1">${escape(node.text)}</h3><p>${node.symbol ? symbolName[node.symbol] : typeName[node.type]}</p><h4>Incoming</h4>${relationship(node.id,'incoming')}<h4>${node.type === 'decision' ? 'Branch choices' : 'Outgoing'}</h4>${relationship(node.id,'outgoing')}</article></li>`).join('')}</ol>
${graph.annotations?.length ? `<h3>Diagram annotations</h3><ul>${graph.annotations.map(note => `<li><strong>${note.kind === 'lane' ? 'Section heading' : 'Note'}</strong> — ${escape(note.text).replaceAll('\n','<br>')}</li>`).join('')}</ul>` : ''}
${graph.edges.some(edge => !edge.source) ? `<h3>Connections needing a source</h3><ul>${graph.edges.filter(edge => !edge.source).map(edge => `<li>Unknown source to ${link(edge.target)}</li>`).join('')}</ul>` : ''}</section></main>
<script>
const search=document.getElementById('search'), items=[...document.querySelectorAll('article')], status=document.getElementById('search-status');
search.addEventListener('input',()=>{let count=0;for(const item of items){const match=item.querySelector('h3').textContent.toLowerCase().includes(search.value.trim().toLowerCase());item.parentElement.hidden=!match;if(match)count++} status.textContent=count+' matching '+(count===1?'step':'steps')});
function focusTarget(){const id=location.hash.slice(1);const item=items.find(element=>element.id===id);if(!item)return;if(item.parentElement.hidden){search.value='';search.dispatchEvent(new Event('input'))}item.querySelector('h3').focus()}
window.addEventListener('hashchange',focusTarget);focusTarget();
document.addEventListener('click',event=>{if(event.target.closest('a')?.getAttribute('href')===location.hash)focusTarget()});
document.addEventListener('keydown',event=>{if(!['ArrowUp','ArrowDown'].includes(event.key)||!event.target.matches('article h3'))return;const visible=items.filter(item=>!item.parentElement.hidden);const index=visible.indexOf(event.target.closest('article'));const next=visible[index+(event.key==='ArrowDown'?1:-1)];if(next){event.preventDefault();next.querySelector('h3').focus()}});
</script></body></html>`
}

export const formats = {
  html: { name: 'Accessible HTML', detail: 'Offline graph and searchable outline', mime: 'text/html;charset=utf-8', content: htmlExport },
  json: { name: 'Graph data', detail: 'Nodes, connections, and edit history', mime: 'application/json', content: (graph: Graph) => JSON.stringify({ ...graph, source: "" }, null, 2) },
  svg: { name: 'Vector image', detail: 'Scalable flowchart with labels', mime: 'image/svg+xml', content: makeSvg },
  txt: { name: 'Plain text', detail: 'Readable overview, branches, and loops', mime: 'text/plain;charset=utf-8', content: plainText },
}
export type Format = keyof typeof formats

export function download(graph: Graph, format: Format) {
  const { mime, content } = formats[format]
  const filename = graph.title.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'') || 'diagram'
  const blob = new Blob([content(graph)], { type: mime })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename + '.' + format
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 5000)
  return blob
}
