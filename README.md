# DiagramAlive

Turn a diagram you can only see into a process you can actually explore.

DiagramAlive reconstructs printed and digital flowcharts from PNG, JPG, WebP, and single-page PDF files. It pairs the original with an interactive blueprint and a searchable HTML outline. Review extracted labels, step types, and connections before exporting.

## Start locally

Use Node.js 20.19+ or 22.12+, Python 3.10–3.15, and Tesseract with its English language data. Tesseract must be on your PATH. On macOS, install it with **brew install tesseract**. On Debian or Ubuntu, install **tesseract-ocr** and **tesseract-ocr-eng**.

~~~sh
npm ci
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm run dev
~~~

Open http://127.0.0.1:5173. The development command starts Vite and the Python service. Use DIAGRAMALIVE_PYTHON to select another Python executable.

To serve the compiled frontend from the Python service:

~~~sh
npm run build
.venv/bin/python -m backend.server
~~~

Open http://127.0.0.1:8000. The service uses loopback by default. Its settings include DIAGRAMALIVE_HOST, DIAGRAMALIVE_PORT, and DIAGRAMALIVE_DATA.

## Deploy on Vercel

1. Push the repository to GitHub and import it into Vercel. Use **Vite** as the framework preset and leave the root directory at the repository root. The build settings are in `vercel.json`.
2. In **Storage**, create a **Private Blob** store and connect it to the project. Enable a production connection and a preview connection if you plan to test preview deployments. The connection supplies the Blob credentials to the functions.
3. Add `CRON_SECRET` to the production environment. Generate a random value with `openssl rand -hex 32`. Vercel uses the secret to authenticate the daily cleanup of expired projects.
4. Deploy or redeploy. Upload a diagram, then save it and reopen the project link to verify the backend.

Vercel serves the frontend and runs the Python OCR and OpenCV pipeline. Files up to 30 MB upload directly to private Vercel Blob. The Vercel build includes the English Tesseract model, and Python uses the native Tesseract library. Temporary and saved projects become inaccessible after 24 hours and 30 days, respectively. The production cleanup job removes expired files daily.

The standard Vercel deployment uses sparse CPU thinning to process connector pixels on the existing Python function. Leave `DIAGRAMALIVE_THIN_BACKEND` unset or set it to `cpu` to use it. The optional OpenCL mode uses a separate HTTPS GPU worker. [CPU optimization and optional OpenCL setup](docs/opencl.md)

## Use the workspace

1. Start on the homepage and choose **Upload a flowchart**. The timeline shows OCR, shape detection, arrow tracing, and graph validation. Choose **Try a sample** for a demonstration without uploading.
2. Open **Items to review** to inspect proposed connections against the highlighted source. You can confirm, change, or acknowledge issues. You can also edit steps and connections directly, position an overlay on the image, and undo or redo.
3. Use **Diagram** or **Outline** to find steps, follow predecessors and successors, and choose branches. **View paths** lists routes through confirmed connections. **Trace a path** follows a route to an explicit End or the last connected step. When an unresolved arrow blocks the route, open **Review next connection** from the trace. The outline identifies return connections. Use **Focus selected step** for dense charts, **Fullscreen reconstruction** for more canvas space, and **Enlarge original** to zoom and scroll through the source.
4. Open **Annotations** when notes or section headings are detected. Correct their text using the source detail and review how they read in the outline.
5. Verify the reading order and branch relationships, then select **Mark reviewed**. Export offline HTML, JSON, SVG, or plain text. Exported HTML contains its own visual graph, outline, search, and keyboard handling.

Use Tab to reach controls and Enter or Space to act. Up and Down navigate the reading order. Left and Right follow an incoming or outgoing connection. Press **/** to search. At a decision, Tab to a branch choice or use its link in the outline.

## Recognition and storage

- The Python service validates the file signature, page count, and dimensions. Uploads can be up to 30 MB. Raster images can be up to 12,000 pixels per side and 48 megapixels. It stores the original bytes and creates an uncropped preview with rotation correction.
- Recognition keeps more detail in very wide, tall, or high-resolution images. Tesseract reads overlapping tiles when needed and the PDF decoder uses embedded text when present. OpenCV identifies symbol contours, traces shared and dashed connectors, and checks arrowheads. The graph retains text observations, detected geometry, inferred relationships, confidence, and human edits. There is no paid API dependency.
- Temporary guest projects expire after 24 hours. **Save project** extends access for 30 days via a private project link. The service stores original files, registered previews, detected graphs, corrected graphs, and exported artifacts separately. Anyone with a project link can open or edit it.
- Use the registered preview to inspect overlays and **Download the original file** in the source viewer to access the original bytes. If recognition cannot build a graph, the upload dialog offers a manual start and the workspace provides editing tools.
- Recognition targets printed and digital flowcharts with English OCR. It includes common swimlane headings, multiword branch labels, callout text, input/output shapes, documents, and data stores. Handwriting and specialized notation such as UML and circuits are outside this release. Ambiguous crossings, faint arrows, and distorted photos can still need correction.
- An optional OpenCL backend runs connector thinning on supported GPUs. The CPU remains the default. [OpenCL setup, correctness tests, and benchmark results](docs/opencl.md)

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
- [Workspace screenshot](docs/screenshots/workspace.png), [review screenshot](docs/screenshots/review.png), [dark reconstruction screenshot](docs/screenshots/dark-reconstruction.png), [fullscreen screenshot](docs/screenshots/fullscreen.png), [annotated diagram screenshot](docs/screenshots/annotations.png), and [mobile outline screenshot](docs/screenshots/mobile-outline.png)
