# DiagramAlive

**Turn a flowchart image into an editable process you can explore.**

Upload a PNG, JPEG, WebP, or single-page PDF. DiagramAlive reads the steps and arrows, lines up the reconstruction with the original, and brings uncertain connections into a review queue. Once you have checked the result, you can trace paths, read the process as a keyboard-navigable outline, or share it as standalone HTML.

[Open the live demo](https://diagramalive.vercel.app) · [Try a sample](https://diagramalive.vercel.app/?sample=support-ticket-triage) · [Two-minute walkthrough](docs/demo.md)

![Support ticket triage workspace showing the original flowchart, editable reconstruction, and a branch marked for review](docs/screenshots/workspace.png)

[Edit a step with its source image](docs/screenshots/edit-step.png) · [Review an uncertain arrow](docs/screenshots/review.png) · [Dark fullscreen workspace](docs/screenshots/fullscreen.png) · [Mobile outline](docs/screenshots/mobile-outline.png)

## From upload to export

1. **Reconstruct.** Upload a flowchart or open a sample. The original stays alongside the graph so you can check labels, symbols, and arrow directions in context.
2. **Correct.** Select a step to edit its text or type, move it, or connect it to another step. Choose **Add step** and click its location on either canvas. Select an arrow and choose **Edit arrow** to change its endpoints, label, or direction. Edits support undo and redo.
3. **Explore.** Switch to **Outline** for a searchable reading order or use **Trace a path** to follow confirmed connections, including loops. Use fullscreen reconstruction, source zoom, and the annotation inspector for dense charts.
4. **Share.** Mark the process reviewed after checking its branches. Export an interactive offline HTML file, structured JSON, SVG, or plain text. For an uploaded chart, **Save project** keeps an editable guest link for 30 days.

Uploads support files up to 30 MB. Raster images are limited to 12,000 pixels per side and 48 megapixels. Recognition is tuned for printed and digital flowcharts with English text. Faint arrows, ambiguous crossings, and distorted photos can require correction. Use **Start with manual editing** to build a graph from the original when needed.

## How it works

```mermaid
flowchart LR
    A["Image or PDF"] --> B["Register the original"]
    B --> C["Read labels and detect symbols"]
    C --> D["Trace and score connections"]
    D --> E["Review and edit the graph"]
    E --> F["Explore, save, or export"]
```

| Layer | Implementation |
| --- | --- |
| Recognition | Python validates and deskews the image. Tesseract reads text, PyMuPDF can extract embedded PDF labels, and OpenCV detects symbols and traces connectors. [Recognition pipeline](backend/recognition.py) |
| Connector tracing | Zhang–Suen thinning reduces strokes to skeletons. The tracer follows shared lines and compares arrowhead ink with the nearby shaft. Edges with weak direction evidence stay in review. [Recognition evaluation](docs/evaluation.md) |
| Workspace | React and TypeScript render the SVG diagram and HTML outline from the same graph, with source overlays, edit history, and route traversal. [Workspace code](src/App.tsx) |
| Storage | Local projects use the filesystem. On Vercel, a Node function signs direct uploads to Private Blob and a Python function processes each job. [Vercel configuration](vercel.json) |

## Results

| Check | Result |
| --- | --- |
| Recognition on 20 held-out synthetic flowcharts | **91.2% edge precision**, **92.9% edge recall**, and **92.3% arrow direction accuracy** on matched edges |
| Extended layout regressions | Recovered **27/27 directed connections** on the wide chart and **38/38** on the tall chart |
| Local OpenCL correctness | **27/27 connector masks** matched the full-image NumPy reference byte for byte on an Apple M5 |
| CPU optimization used by Vercel | Median local recognition fell from **800 ms to 547 ms** against the earlier full-image NumPy path on the 20-case holdout |

The recognition scores come from generated flowcharts with ground truth. The speed comparison is a separate local benchmark. [Evaluation results](docs/evaluation.md) · [CPU and OpenCL benchmarks](docs/opencl.md)

## Start locally

Use Node.js 22.12+, Python 3.12, and Tesseract with English data on your PATH. Install Tesseract with `brew install tesseract` on macOS or `sudo apt install tesseract-ocr tesseract-ocr-eng` on Debian or Ubuntu.

```sh
npm ci
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm run dev
```

Open [localhost:5173](http://127.0.0.1:5173). This starts Vite and the local Python API. Press **Ctrl+C** to stop both. Set `DIAGRAMALIVE_PYTHON` to choose a different interpreter.

### Enable local OpenCL

The optional GPU path accelerates connector thinning. It was verified using the Apple OpenCL driver on an M5. Install PyOpenCL into the same virtual environment, then choose the GPU index reported by device discovery.

```sh
.venv/bin/python -m pip install -r requirements-opencl.txt
.venv/bin/python -m backend.benchmark_thinning --list-devices
DIAGRAMALIVE_OPENCL_URL= DIAGRAMALIVE_THIN_BACKEND=opencl DIAGRAMALIVE_OPENCL_DEVICE=0 npm run dev
```

Upload a chart and look for the GPU name in the API terminal. [Driver setup and parity checks](docs/opencl.md)

## Deploy on Vercel

1. Import the GitHub repository, choose the **Vite** preset, and leave the root directory at the repository root.
2. Create a **Private Blob** store in **Storage** and connect it to the project’s Production environment. Connect Preview too if your preview deployments need uploads. [Vercel Blob documentation](https://vercel.com/docs/vercel-blob)
3. Generate a secret with `openssl rand -hex 32` and set it as `CRON_SECRET` in Production for the scheduled cleanup job. [Vercel Cron authentication](https://vercel.com/docs/schedules/cron-jobs/manage-cron-jobs#securing-cron-jobs)
4. Deploy. Upload the [equipment inspection fixture](tests/fixtures/equipment-inspection.png), check that its four steps and three arrows were reconstructed, then save and reopen the project link.

The public deployment uses CPU recognition, including sparse NumPy thinning. Leave `DIAGRAMALIVE_THIN_BACKEND` unset or set it to `cpu`. Temporary guest projects expire after 24 hours. Anyone with an active guest link can open and edit the project.

## Verify the project

```sh
npm run build
npm run test:api
npx playwright install chromium
npm test
```

Run the saved recognition corpus with `npm run evaluate -- --corpus evaluation/corpus.zip --skip-archive --output /tmp/diagramalive-evaluation`. Browser tests launch local dev services automatically. Set `CHROME_PATH` to use an installed Chromium-compatible browser.

## Documentation

| Guide | What it covers |
| --- | --- |
| [Learn DiagramAlive](docs/LEARN_DIAGRAMALIVE.md) | Beginner walkthrough, architecture, debugging, and hands-on labs |
| [Demo script](docs/demo.md) | A short presentation that goes from arrow review to offline export |
| [Recognition evaluation](docs/evaluation.md) | Corpus, scoring, dense-diagram regressions, and reproducible results |
| [OpenCL implementation](docs/opencl.md) | Device discovery, kernel design, parity, and timing |
| [Accessibility test notes](docs/accessibility.md) | Keyboard workflows, automated checks, and a screen-reader walkthrough |
| [Screenshot gallery](docs/screenshots) | Homepage, review workspace, annotations, themes, and mobile views |

## Résumé highlights

- Built a React, TypeScript, and Python app that reconstructs flowchart images into editable graphs with keyboard navigation, branch tracing, and offline HTML export.
- Developed an OpenCV and Tesseract pipeline evaluated on 60 labeled synthetic diagrams, with 91.2% edge precision and 92.9% edge recall on a 20-diagram holdout.
- Implemented OpenCL C connector thinning and verified byte-for-byte NumPy parity on 27 masks. Improved the deployed CPU path by reducing median local recognition time by about 32% against the earlier implementation.
