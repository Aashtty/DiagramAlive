# DiagramAlive

DiagramAlive turns flowchart images and single-page PDFs into editable process graphs. Compare the reconstruction with the original, review uncertain connections, and follow each branch in a keyboard-navigable diagram or searchable outline.

[Live demo on Vercel](https://diagramalive.vercel.app) · [Workspace screenshot](docs/screenshots/workspace.png) · [Beginner-to-advanced project guide](docs/LEARN_DIAGRAMALIVE.md)

## How it works

1. **Read the diagram.** Python validates the file, corrects rotation, and registers the preview. Tesseract reads labels, using overlapping tiles when needed. The PDF decoder can use embedded text.
2. **Reconstruct the graph.** OpenCV identifies symbols and connector pixels. Zhang–Suen thinning reduces the binary connector mask to one-pixel paths for tracing. The local Python backend can run that stage on a GPU with OpenCL. The rest of recognition runs on the CPU. [OpenCL kernel](backend/kernels/thinning.cl)
3. **Review and explore.** The React and TypeScript workspace highlights uncertain arrows beside the source, supports graph edits and branch tracing, and exports an offline HTML diagram and outline.

## Résumé highlights

- Built a React, TypeScript, and Python web app that reconstructs scanned flowcharts into editable graphs with keyboard navigation, interactive path tracing, and self-contained HTML export.
- Developed and evaluated an OpenCV and Tesseract pipeline on 60 labeled synthetic flowcharts, achieving **91.2% edge precision and 92.9% edge recall** on 20 held-out diagrams. [Evaluation results](docs/evaluation.md)
- Implemented local GPU connector thinning in OpenCL C through PyOpenCL and verified **byte-for-byte parity on 27 connector masks** against the NumPy reference on an Apple M5. [OpenCL benchmark](docs/opencl.md#earlier-opencl-measurements)
- Optimized the CPU path used by Vercel, cutting median local recognition from **800 ms to 547 ms** on the 20-case holdout compared with the earlier NumPy implementation. [CPU benchmark](docs/opencl.md#cpu-thinning-on-vercel)

## Start locally

Use Node.js 20.19+ or 22.12+, Python 3.10–3.15, and Tesseract with its English language data. Tesseract must be on your PATH. On macOS, install it with **brew install tesseract**. On Debian or Ubuntu, install **tesseract-ocr** and **tesseract-ocr-eng**.

~~~sh
npm ci
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm run dev
~~~

Open http://127.0.0.1:5173. The development command starts Vite and the Python service. Use DIAGRAMALIVE_PYTHON to select another Python executable.

You can also serve the compiled frontend from the Python service.

~~~sh
npm run build
.venv/bin/python -m backend.server
~~~

Open http://127.0.0.1:8000. The service uses loopback by default. Its settings include DIAGRAMALIVE_HOST, DIAGRAMALIVE_PORT, and DIAGRAMALIVE_DATA.

## Run with local OpenCL

After installing the regular project dependencies, install PyOpenCL and list the GPUs exposed by your system’s OpenCL runtime. The local path was verified on an Apple M5 using Apple’s OpenCL driver.

~~~sh
.venv/bin/python -m pip install -r requirements-opencl.txt
.venv/bin/python -m backend.benchmark_thinning --list-devices
DIAGRAMALIVE_OPENCL_URL= DIAGRAMALIVE_THIN_BACKEND=opencl DIAGRAMALIVE_OPENCL_DEVICE=0 npm run dev
~~~

Use the GPU index from the list. Open http://127.0.0.1:5173 and upload a flowchart. The Python terminal prints the GPU name when recognition first reaches connector thinning. [Driver setup, troubleshooting, and GPU verification](docs/opencl.md)

## Deploy on Vercel

1. Push the repository to GitHub and import it into Vercel. Use **Vite** as the framework preset and leave the root directory at the repository root. The build settings are in `vercel.json`.
2. In **Storage**, create a **Private Blob** store and connect it to the project. Enable a production connection and a preview connection if you plan to test preview deployments. The connection supplies the Blob credentials to the functions.
3. Add `CRON_SECRET` to the production environment. Generate a random value with `openssl rand -hex 32`. Vercel uses the secret to authenticate the daily cleanup of expired projects.
4. Deploy or redeploy. Upload a diagram, then save it and reopen the project link to verify the backend.

Vercel serves the frontend and runs the Python OCR and OpenCV pipeline. Files up to 30 MB upload directly to private Vercel Blob. The Vercel build includes the English Tesseract model, and Python uses the native Tesseract library. Temporary and saved projects become inaccessible after 24 hours and 30 days, respectively. The production cleanup job removes expired files daily.

The public deployment runs on the CPU. Leave `DIAGRAMALIVE_THIN_BACKEND` unset or set it to `cpu` to use sparse NumPy connector thinning. [CPU benchmark](docs/opencl.md#cpu-thinning-on-vercel)

## Use the workspace

1. Start on the homepage and choose **Upload a flowchart**. The timeline shows OCR, shape detection, arrow tracing, and graph validation. Choose **Try a sample** for a demonstration without uploading.
2. Open **Items to review** to inspect proposed connections against the highlighted source. In **Diagram**, select a step to edit it, move it, or connect it to another step. Choose **Add step** and click its position on either view. Select an arrow to edit its endpoints, reverse its direction, or change its label. Use Undo or Redo to revise an edit.
3. Use **Diagram** or **Outline** to find steps, follow predecessors and successors, and choose branches. **View paths** lists routes through confirmed connections. **Trace a path** follows a route to an explicit End or the last connected step. When an unresolved arrow blocks the route, open **Review next connection** from the trace. The outline identifies return connections. Use **Focus selected step** for dense charts, **Fullscreen reconstruction** for more canvas space, and **Enlarge original** to zoom and scroll through the source.
4. Open **Annotations** when notes or section headings are detected. Correct their text using the source detail and review how they read in the outline.
5. Verify the reading order and branch relationships, then select **Mark reviewed**. Export offline HTML, JSON, SVG, or plain text. Exported HTML contains its own visual graph, outline, search, and keyboard handling.

Use Tab to reach controls and Enter or Space to act. Up and Down navigate the reading order. Left and Right follow an incoming or outgoing connection. Press **/** to search. At a decision, Tab to a branch choice or use its link in the outline.

## Recognition and storage

- The Python service validates the file signature, page count, and dimensions. Uploads can be up to 30 MB. Raster images can be up to 12,000 pixels per side and 48 megapixels. It stores the original bytes and creates an uncropped preview with rotation correction.
- Recognition keeps more detail in very wide, tall, or high-resolution images and handles shared or dashed connectors. The graph retains text observations, detected geometry, inferred relationships, confidence, and human edits.
- Temporary guest projects expire after 24 hours. **Save project** extends access for 30 days via a private project link. The service stores original files, registered previews, detected graphs, corrected graphs, and exported artifacts separately. Anyone with a project link can open or edit it.
- Use the registered preview to inspect overlays and **Download the original file** in the source viewer to access the original bytes. If recognition cannot build a graph, the upload dialog offers a manual start and the workspace provides editing tools.
- Recognition targets printed and digital flowcharts with English OCR. It includes common swimlane headings, multiword branch labels, callout text, input/output shapes, documents, and data stores. Handwriting and specialized notation such as UML and circuits are outside this release. Ambiguous crossings, faint arrows, and distorted photos can still need correction.

## Verification and deliverables

~~~sh
.venv/bin/python -m unittest discover -s backend -p 'test_*.py'
npx playwright install chromium
npm test
.venv/bin/python -m backend.evaluate
~~~

Set CHROME_PATH to use an installed Chromium-compatible browser. The browser tests start both services automatically or use a running app specified by DIAGRAMALIVE_URL.

- [Seven sample diagrams and their ground truth](public/samples)
- [60 labeled evaluation diagrams](evaluation/corpus.zip), seven additional size and layout cases, and [machine-readable results](evaluation/results.json)
- [Evaluation report](docs/evaluation.md)
- [Accessibility test notes](docs/accessibility.md)
- [Two-minute demo script](docs/demo.md)
- [Homepage screenshot](docs/screenshots/home.png), [dark homepage screenshot](docs/screenshots/home-dark.png), and [mobile homepage screenshot](docs/screenshots/mobile-home.png)
- [Review screenshot](docs/screenshots/review.png), [dark reconstruction screenshot](docs/screenshots/dark-reconstruction.png), [fullscreen screenshot](docs/screenshots/fullscreen.png), [annotated diagram screenshot](docs/screenshots/annotations.png), and [mobile outline screenshot](docs/screenshots/mobile-outline.png)
