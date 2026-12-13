import { useState } from 'react'
import {
  ArrowDown, ArrowRight, ArrowUpRight, Check, ChevronDown, ChevronRight, CircleCheck, FileImage,
  GitBranch, Keyboard, List, Network, ScanLine, SlidersHorizontal, Upload,
} from 'lucide-react'
import { GraphDrawing } from './GraphView'
import type { Edge, Graph, Node, Point } from './model'

const confidence = { score: 1, reason: 'Illustrative flowchart' }
const authored = { kind: 'authored', evidence: 'Illustration for the homepage' } as const
function step(id: string, text: string, type: Node['type'], x: number, y: number, width: number, height: number): Node {
  return { id, text, type, box: { x, y, width, height }, confidence, ocrConfidence: confidence, provenance: authored, history: [] }
}
function connection(id: string, source: string, target: string, geometry: Point[], text?: string, badge?: Point): Edge {
  return { id, source, target, geometry, direction: 'forward', confidence, provenance: authored, history: [],
    label: text && badge ? { text, box: { x: badge[0], y: badge[1], width: 0, height: 0 }, confidence, provenance: authored } : undefined }
}

const illustration: Graph = {
  title: 'Request review',
  width: 356,
  height: 288,
  source: '',
  reviewed: true,
  confirmed: [],
  notices: [],
  observations: [],
  nodes: [
    step('start','Start','start',138,16,80,34),
    step('review','Review request','process',110,78,136,38),
    step('decision','Approved?','decision',95,147,166,63),
    step('edit','Request changes','process',14,243,132,34),
    step('send','Send approval','end',211,243,132,34),
  ],
  edges: [
    connection('start-review','start','review',[[178,50],[178,78]]),
    connection('review-decision','review','decision',[[178,116],[178,147]]),
    connection('no','decision','edit',[[95,178.5],[80,178.5],[80,243]],'No',[80,215]),
    connection('yes','decision','send',[[261,178.5],[277,178.5],[277,243]],'Yes',[277,215]),
  ],
}

function ProductPreview() {
  const [view,setView] = useState<'diagram' | 'outline'>('diagram')
  return <figure className="home-preview" aria-label="Preview of a flowchart reconstructed from an image">
    <div className="preview-top" aria-hidden="true"><span><ScanLine size={15}/> Image to flowchart</span><span><i/> Reconstruction ready</span></div>
    <div className="preview-composition">
      <div className="preview-source" aria-hidden="true">
        <div className="preview-source-title"><FileImage size={13}/> Source image</div>
        <div className="preview-paper"><GraphDrawing graph={illustration}/></div>
      </div>
      <div className="preview-bridge" aria-hidden="true"><ArrowRight size={17}/></div>
      <div className="preview-work">
        <div className="preview-work-title"><Network size={15}/> Reconstruction</div>
        <div className="preview-output" aria-live="polite">
          {view === 'diagram'
            ? <div className="preview-chart" aria-hidden="true"><GraphDrawing graph={illustration} selected="decision"/></div>
            : <div className="preview-outline" role="region" aria-label="Example process outline">
              <ol>
                <li><strong>Start</strong></li>
                <li><strong>Review request</strong></li>
                <li><strong>Approved?</strong><ul><li><b>Yes</b> Send approval</li><li><b>No</b> Request changes</li></ul></li>
              </ol>
            </div>}
        </div>
        <div className="preview-tabs" role="group" aria-label="Preview view">
          <button aria-pressed={view === 'diagram'} onClick={() => setView('diagram')}><Network size={13}/> Diagram</button>
          <button aria-pressed={view === 'outline'} onClick={() => setView('outline')}><List size={15}/> Outline</button>
        </div>
      </div>
    </div>
  </figure>
}

const workflow = [
  { icon: Upload, title: 'Upload a flowchart', detail: 'Start with a screenshot, a photo of a printed diagram, or a single-page PDF. DiagramAlive reads the labels and traces the arrows to rebuild the flow.' },
  { icon: SlidersHorizontal, title: 'Review the reconstruction', detail: 'Compare the reconstruction with the original side by side. Review flagged connections and correct step labels or arrow directions where needed.' },
  { icon: GitBranch, title: 'Explore and share', detail: 'Search for a step, trace a confirmed route, or follow branches in the outline. Export a standalone HTML file to share the process offline.' },
]

const practicalQuestions = [
  {
    question: 'Which flowcharts work best?',
    answer: 'Clear printed and digital flowcharts with readable labels and visible arrowheads give the best results. Faint arrows and crowded layouts are more likely to need review.',
  },
  {
    question: 'What can I export?',
    answer: 'Use HTML for an offline diagram and searchable outline, SVG for a scalable graphic, JSON for the structured graph, or plain text for the steps and branches.',
  },
  {
    question: 'How long is my upload kept?',
    answer: 'Guest uploads expire after 24 hours. Use Save project to keep your original and corrections for 30 days and reopen them from a private project link.',
  },
]

export default function Landing({ upload, demo }: { upload: () => void; demo: () => void }) {
  return <main id="home-content" className="landing" tabIndex={-1}>
    <section className="home-hero home-shell" aria-labelledby="home-title">
      <div className="home-hero-copy">
        <p className="home-kicker"><GitBranch size={16}/> Flowchart accessibility</p>
        <h1 id="home-title">Every flowchart,<br/><span>easier to follow.</span></h1>
        <p className="home-lead">Turn a diagram image into an interactive flowchart you can search, navigate with a keyboard, and share as an accessible outline.</p>
        <div className="home-actions">
          <button className="button primary home-upload" onClick={upload}><Upload size={19}/> Upload a flowchart <ArrowRight size={17}/></button>
          <button className="button home-demo" onClick={demo}>Try a sample <ArrowUpRight size={16}/></button>
        </div>
        <div className="home-upload-info"><FileImage size={16}/> <span>PNG, JPG, WebP, or single-page PDF <span className="info-dot" aria-hidden="true"/> Up to 30 MB</span></div>
      </div>
      <ProductPreview/>
    </section>

    <section className="home-workflow" id="how-it-works" aria-labelledby="workflow-title">
      <div className="home-shell">
        <div className="home-section-heading">
          <div>
            <p className="home-kicker">How it works</p>
            <h2 id="workflow-title">From image to interactive.</h2>
          </div>
          <p>Keep the original in view while you check the reconstruction and decide what to share.</p>
        </div>
        <div className="home-workflow-grid">
          {workflow.map(({ icon: Icon, title, detail }) => <article key={title}>
            <span className="home-workflow-icon"><Icon size={24}/></span>
            <h3>{title}</h3><p>{detail}</p>
          </article>)}
        </div>
      </div>
    </section>

    <section className="home-accessibility home-shell" id="accessibility" aria-labelledby="accessibility-title">
      <div className="home-access-copy">
        <div className="home-workflow-icon"><Keyboard size={25}/></div>
        <h2 id="accessibility-title">Read the process in your own way.</h2>
        <p>The outline lists each step and its connections in reading order. Choose a branch, jump to a step, or follow a route without using the canvas.</p>
        <ul>
          <li><Check size={17}/> Keyboard navigation and a searchable outline</li>
          <li><Check size={17}/> Uncertain connections marked for review</li>
          <li><Check size={17}/> HTML export that works offline</li>
        </ul>
      </div>
      <div className="home-start">
        <CircleCheck size={26}/>
        <h3>Have a flowchart ready?</h3>
        <p>Start with your own diagram. No account is needed.</p>
        <button className="button primary" onClick={upload}>Upload your diagram <ChevronRight size={17}/></button>
      </div>
    </section>

    <section className="home-practical" aria-labelledby="practical-title">
      <div className="home-shell">
        <div className="home-practical-heading">
          <p className="home-kicker">Files and sharing</p>
          <h2 id="practical-title">Before you upload.</h2>
        </div>
        <div className="home-practical-list">
          {practicalQuestions.map(({ question, answer }, index) => <details key={question} open={index === 0}>
            <summary>{question}<ChevronDown size={17} aria-hidden="true"/></summary>
            <p>{answer}</p>
          </details>)}
        </div>
      </div>
    </section>

    <footer className="home-footer">
      <div className="home-shell">
        <a href="#home-content" className="footer-brand"><img src="/mark.svg" alt=""/>DiagramAlive</a>
        <a href="#home-content">Back to top <ArrowDown className="footer-arrow" size={14}/></a>
      </div>
    </footer>
  </main>
}
