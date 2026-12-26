# Learn DiagramAlive from beginner to advanced

DiagramAlive turns an image or PDF of a flowchart into an interactive process. You can inspect the source, correct the reconstruction, search for a step, follow branches, and export the result. This guide starts with a hands-on walkthrough and ends with enough detail to trace a bug or improve the recognizer yourself.

| If you want to… | Start here |
| --- | --- |
| Use the app and understand its purpose | [1. Use the workspace](#1-use-the-workspace) |
| Run or explore the code on your computer | [2. Run it locally](#2-run-it-locally) and [3. Learn the architecture](#3-learn-the-architecture) |
| Understand OCR and how arrows become routes | [5. Follow the recognition pipeline](#5-follow-the-recognition-pipeline) and [7. Understand route exploration](#7-understand-route-exploration) |
| Learn storage and deploy to Vercel | [8. Follow an upload through the backend](#8-follow-an-upload-through-the-backend) and [9. Deploy on Vercel](#9-deploy-on-vercel) |
| Test, debug, or contribute | [10. Test and measure changes](#10-test-and-measure-changes), [11. Debug a bad result](#11-debug-a-bad-result), and [12. Practice from beginner to advanced](#12-practice-from-beginner-to-advanced) |

## 1. Use the workspace

Imagine a flowchart for equipment inspection. It has a **Start**, a step called **Inspect equipment**, a step called **Record inspection**, and an **End**. The source image contains colored pixels. DiagramAlive tries to recover the four steps, their names, and the three arrows between them. Once the app has those relationships, you can follow the process with a keyboard or read it as an outline.

[View the workspace screenshot](screenshots/workspace.png)

### Try an example

1. Open the homepage and choose **Try a sample**. **Payment and retry** is a good example for seeing a loop. **Support ticket triage** is a good example for reviewing a decision with an uncertain arrow.
2. In **Diagram**, select a step. Find the same step on the original, then look at its incoming and outgoing connections.
3. Switch to **Outline**. Read the steps and try following a named branch. The outline also shows when a step returns to a part of the process you have already seen.
4. Open **Items to review**. Compare each uncertain connection or low-confidence label with the highlighted source. Correct the label, choose an endpoint, or confirm a suggestion when the image supports it.
5. Choose **View paths**, then trace a route. If the trace stops at an unresolved arrow, open **Review next connection**, correct it, and trace again.
6. Try **Annotations**, **Fullscreen reconstruction**, and **Enlarge original**. These help with lane headings, notes, and dense diagrams.
7. Mark the graph reviewed after checking the reading order and relationships. Export **HTML** to open an interactive copy offline, **JSON** to inspect or reuse the graph data, **SVG** for vector artwork, or **plain text** for a compact process description.

### Correct the diagram by clicking

Select a step, then use **Edit step** to change its label or type, **Move** to choose a new position, or **Connect** to choose its destination. Choose **Add step**, then click in the original or the reconstruction to place the new box. The editor includes a crop of the original around the box. **Use form** is available when you prefer to enter the position or endpoints by keyboard. Select an arrow and choose **Edit arrow** to reverse it or change its endpoints or label. [Step editor screenshot](screenshots/edit-step.png)

### Try a real upload

Choose **Upload a flowchart** and select [equipment-inspection.png](../tests/fixtures/equipment-inspection.png). The expected result is four named steps and three directed arrows. Use **Save project** to get an editable link that lasts 30 days. Treat that link like a password. Anyone who has it can open and edit the saved project while it is active.

Use **Tab** and **Shift+Tab** to move between controls, and **Enter** or **Space** to activate them. Press **/** to search. When focus is in the relevant workspace controls, the up and down arrows move through reading order, and left and right follow connections. The skip link to the process outline is useful if you want to start with text. [Accessibility walkthrough](accessibility.md)

## 2. Run it locally

Open Terminal in the repository folder. Use `pwd` to check where you are and `ls` to list the files. You should see `package.json` and `requirements.txt`.

For macOS, a practical setup is Node.js 22.12 or newer, Python 3.12, and Tesseract with English language data. The README lists the supported local versions and Linux installation notes. If you use Homebrew, install Tesseract with `brew install tesseract`. Then verify the tools.

```sh
node --version
npm --version
python3 --version
tesseract --version
tesseract --list-langs
```

The last command should list `eng`. If you have several Python versions, check which one `python3` runs. You can substitute `python3.12` for `python3` in the next block if it is installed. [Repository setup instructions](../README.md#start-locally)

```sh
npm ci
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm run dev
```

- `npm ci` installs the JavaScript dependencies recorded in the lockfile.
- `venv` creates a project-local Python environment. Calling its Python directly keeps package installation in that environment.
- `npm run dev` starts Vite and the Python API together. Vite serves the web app on [http://127.0.0.1:5173](http://127.0.0.1:5173). Python listens on port 8000 by default. Press **Ctrl+C** in the terminal to stop both.

During development, Vite refreshes the frontend as you edit it. Restart the dev command after changing Python recognition code, since the local Python server does not run an automatic reloader. To serve a compiled copy from Python, run `npm run build` and then `.venv/bin/python -m backend.server`. Open [http://127.0.0.1:8000](http://127.0.0.1:8000). [Development launcher](../scripts/dev.mjs) · [Vite configuration](../vite.config.js)

## 3. Learn the architecture

The **frontend** is what runs in the browser. React organizes the interface into components. TypeScript describes the shapes of values in the frontend, such as a node or an API response. CSS controls the layout, typography, and themes. Vite runs the frontend during development and builds the files served in production.

The **backend** accepts requests from the browser. Python does the image work and returns the result as data. An **API** defines how the browser and backend communicate. For example, the browser asks for a project's current status with `GET /api/jobs/<id>`. It receives **JSON**, a text format for objects, arrays, strings, and other data.

```mermaid
flowchart LR
    U["Browser workspace"] -->|"Upload a diagram"| J["Create a recognition job"]
    J --> P["Python recognition"]
    P --> G["Graph and registered preview"]
    G --> R["Review, edit, and explore"]
    R --> X["Export or save a project link"]
```

The sequence is the same from the user's perspective on a laptop and on Vercel. The storage and job execution differ. Locally, Vite forwards requests beginning with `/api` to the Python service. In production, Vercel serves Vite's compiled files and routes API requests to its functions.

### Find your way around the repository

| File or folder | What to look for |
| --- | --- |
| [`index.html`](../index.html) and [`src/main.tsx`](../src/main.tsx) | The HTML entry point and where React mounts the app |
| [`src/Landing.tsx`](../src/Landing.tsx) and [`src/App.tsx`](../src/App.tsx) | The homepage, upload workflow, editor, view selection, and project state |
| [`src/model.ts`](../src/model.ts) and [`src/routes.ts`](../src/routes.ts) | Graph types, review rules, reading order, and route traversal |
| [`src/GraphView.tsx`](../src/GraphView.tsx), [`src/ui.tsx`](../src/ui.tsx), and [`src/viewport.ts`](../src/viewport.ts) | SVG reconstruction, source view, text outline, dialogs, zoom, and fullscreen |
| [`src/style.css`](../src/style.css) and [`src/landing.css`](../src/landing.css) | Workspace and homepage styling |
| [`src/api.ts`](../src/api.ts) and [`src/export.ts`](../src/export.ts) | HTTP calls and browser-generated exports |
| [`backend/recognition.py`](../backend/recognition.py) | The computer-vision pipeline. Start at `analyze()` near the bottom |
| [`backend/server.py`](../backend/server.py) | Local HTTP requests, job progress, graph validation, and storage |
| [`api/upload.js`](../api/upload.js), [`api/service.py`](../api/service.py), and [`vercel.json`](../vercel.json) | Vercel uploads, recognition calls, private storage, and routing |
| [`src/samples.json`](../src/samples.json) and [`public/samples/`](../public/samples) | Prebuilt demo graphs and their images |

The prebuilt samples are useful for learning the editor. Upload a fixture through the upload dialog when you want to test what the recognizer discovers from pixels.

## 4. Understand the graph and coordinates

In computer science, a **graph** is a collection of **nodes** and **edges**. In this app, a node is a step and an edge is a connection. A **directed** edge has a source and a target. A decision can have several outgoing edges, and a retry can lead back to an earlier node.

```text
Start -> Inspect equipment -> Record inspection -> End
```

In the real data, the arrows connect IDs such as `n2` and `n3`. The labels can change independently. The same label can also appear in more than one place, so code should use IDs when finding a destination.

| Record | What it contains |
| --- | --- |
| Graph | Title, registered image reference, dimensions, nodes, edges, observations, annotations, notices, and review state |
| Node | ID, text, step type, bounding box, shape confidence, OCR confidence, provenance, and edit history |
| Edge | ID, source and target IDs or `null`, direction, polyline geometry, optional branch label, and uncertainty |
| Observation | Text the recognizer read, together with its image box, confidence, and origin |
| Annotation | A note or swimlane heading that can be shown and edited alongside the process |
| Provenance | How the app got a value, such as embedded PDF text, detected geometry, an inferred connection, or a manual edit |

A **bounding box** is a rectangle written as `{ x, y, width, height }`. Image coordinates begin at the top left. Increasing `x` goes right and increasing `y` goes down. The box `{ x: 100, y: 40, width: 80, height: 20 }` has center `[140, 50]`. An arrow's `geometry` is an ordered list of points, which lets the drawing show each bend.

In Python, NumPy indexes an image as `image[y, x]`, meaning row then column. Graph points are written as `[x, y]`. Graph boxes and arrow points use the pixels of the **registered preview**, the copy the recognizer has scaled and possibly rotated. A shape's optional `outline` uses a different coordinate space. Its points are normalized to the node's bounding box, so `[0.5, 0]` is the middle of its top edge. The SVG renderer converts those relative points back into graph coordinates.

Confidence records contain a score and a reason. A high OCR score describes the text reading. An arrow can still be unresolved because its direction or endpoint is ambiguous. The scores come from rules and OCR signals. Use them to prioritize what to check against the source. [Graph types and helpers](../src/model.ts) · [SVG renderer](../src/GraphView.tsx)

## 5. Follow the recognition pipeline

Start with `decode(contents, filename)` followed by `analyze(image, title, source)`. `decode` accepts the bytes and returns a usable image. `analyze` returns the graph. The optional `stage` and `source_ready` callbacks let the service report progress and store the registered preview while processing continues. [Recognition source](../backend/recognition.py)

### 5.1 Decode and prepare the image

1. **Validate the input.** The app accepts PNG, JPEG, WebP, and unlocked single-page PDFs. The upload limit is 30 MiB. Raster dimensions must be at least 48 pixels per side, at most 12,000 pixels on either side, and at most 48 million pixels in total. The server checks the actual format because changing a filename extension leaves the bytes unchanged.
2. **Convert to a usable image.** Pillow handles raster decoding, photo orientation metadata, and transparent backgrounds. PyMuPDF rasterizes a PDF page and can also return its embedded words. A scan inside a PDF may have to go through OCR even when the file extension is `.pdf`.
3. **Create a working image.** NumPy represents the pixels as arrays. OpenCV resizes the image with aspect ratio intact, converts it to grayscale, and estimates small rotations from long lines. Rotation pads the canvas when needed so the source can stay uncropped.
4. **Create an ink mask.** A mask is an image of yes-or-no pixel values. Here it helps distinguish ink from background. The recognizer can use a global threshold or a threshold based on nearby pixels. That flexibility helps when page contrast varies.

The working scale matters. Reducing a large image saves time and memory, while text that occupies only a few pixels may need extra detail. The scale rules account for wide, tall, and dense diagrams. If the recognizer has weak orientation evidence on some inputs, it can test quarter turns and compare how much readable text lies within plausible shapes.

### 5.2 Read text with OCR

**OCR**, short for optical character recognition, converts pictures of letters into text. DiagramAlive sends image regions to Tesseract with the English language model. Tesseract's tab-separated output includes each word, its box, and a confidence score. Locally the code calls the Tesseract executable. On Vercel it calls the native library through `tesserocr` and uses the bundled English language data.

`read_words()` suppresses some long strokes before OCR so lines interfere less with text. Larger images can be read in overlapping tiles, with rules for keeping words from the appropriate tile. For PDFs, the recognizer maps embedded text into the registered image coordinates and checks for overlapping OCR readings. `read_shape_text()` can retry a crop after masking the boundary, adjusting contrast for light or dark lettering, and enlarging small text. With compressed text, it can also retry individual short lines.

A word box by itself gives you the position of the letters. The next stage decides whether those letters belong to a step, a connector, or an annotation.

### 5.3 Find steps, decision shapes, and lanes

A **contour** is a boundary traced around a region of pixels. `find_shapes()` examines outlines and uses properties such as corner count, convexity, and how much area the contour fills. `filled_shapes()` looks at colored interiors and some neutral branch markers. `combine_shapes()` can keep suitable outlined steps on a page that also has filled ones.

The recognizer looks for common rectangles, diamonds, rounded terminals, and several specialized symbols such as documents and data stores. Some diagrams use an elongated hexagon to represent a decision. Many swimlanes use ruled divider lines or a colored header strip. The detector can recover those headers as annotations and avoid tracing the lane boundaries as connectors.

`attach_words()` associates words with a step using their position inside its contour. It groups words into rows and can retry a crop if the original OCR looks weak. This distinction makes a useful debugging rule. If a whole box is absent, inspect shape detection. If the box is present but its text is wrong, inspect the crop and OCR.

### 5.4 Trace lines and decide which way they point

1. **Separate the connector strokes.** `connector_mask()` removes detected step interiors, some nearby text, and eligible lane rules. An alternate local-contrast mask helps reveal faint strokes.
2. **Thin the strokes.** `thin()` reduces thick strokes to a roughly one-pixel-wide skeleton. The recognizer can reconnect short gaps when the neighboring stroke directions support a link.
3. **Find contacts.** A connected component is a group of touching skeleton pixels. `ports_for()` looks for points where that component approaches detected shapes.
4. **Trace candidate paths.** The path search favors shorter routes and penalizes turns at junctions. Thin orthogonal crossings can be aligned so a path continues straight. A shared trunk can feed several destinations when the geometry supports a split.
5. **Look for arrowheads.** The recognizer compares endpoint ink with the nearby shaft, looking for the wider shoulders of a head. It can retain a plausible connection with direction `unknown` when the evidence is weak. Ranking candidates and keeping uncertainty are important because choosing the wrong arrow can change the meaning of a process.
6. **Add labels and special structure.** Nearby text may label a branch. A small Yes or No badge with suitable incoming and outgoing links can become the label for the combined edge. Leftover text can become an annotation. An unlabeled diamond where incoming lines converge can be represented as a merge.

You can run step 2 on a local GPU with OpenCL. PyOpenCL sends the binary mask to the device, and each kernel work-item evaluates one pixel during a thinning pass. The service reads the resulting skeleton back and continues tracing on the CPU. The public Vercel deployment uses the sparse NumPy implementation of the same thinning rules. [Local setup and parity checks](opencl.md)

There are two distinct meanings of **path** in this project. Here, a path is a route through pixels between two shapes. In the browser, a path is a sequence of steps through edges that have already been reconstructed. The same source image can look clear to a person and still have a faint arrowhead, a broken line, or two plausible interpretations at a crossing.

### 5.5 Assemble the result

`build_graph()` packages the steps and links with their evidence, annotations, and notices. The service stores this as the detected graph. Browser review rules then surface unresolved connections, weak text, isolated steps, suspicious branches, and other items to check. An image can still open for manual editing if recognition produces a registered source but fails to make a useful graph.

## 6. Read the frontend like a developer

A **component** is a function that renders part of the interface. A **prop** is a value passed into it, such as a graph passed to `GraphDrawing`. **State** is data the component owns or manages while the app runs, such as the selected step or the current search query.

Read `App.tsx` in this order.

1. Find `load()` to see how a sample or finished upload enters the workspace. The URL query distinguishes a sample from a guest project. The bare homepage opens without selecting a sample.
2. Find the upload handler `analyze()`. It asks `api.ts` to create a job, polls for status, and loads the result when the job reaches `done`. An `AbortController` lets some navigation cancel the browser's requests.
3. Find `change()` and the undo and redo functions. The editor keeps past graphs, the current graph, and future graphs. A new edit clears the redo branch. Edited fields can have history entries and updated provenance.
4. Find the calculations for `reviews(graph)`, `ordered(graph)`, and `exploreRoutes(graph, selected)`. These derive different views from the same current graph. Editing the graph can change the outline, warnings, route options, and export together.
5. Find the save effect. For guest projects, the app briefly waits after edits and queues graph writes in order in that browser tab. **Save project** saves the current graph and extends its retention. Two people editing the same guest link should coordinate because guest links do not provide a collaborative merge editor.

### Drawing, resizing, and accessible controls

The reconstruction uses **SVG**, a vector format that can draw boxes and lines from coordinates. The canvas changes how much of its world fits on screen by adjusting the viewport. The source viewer shows the registered raster with overlays in matching coordinates. `GraphView.tsx` handles canvas size, focus, pan, and zoom. `useExpandedPanel()` manages fullscreen and the in-page expanded mode when browser fullscreen is unavailable.

When you place or move a step, the SVG converts the click from screen pixels into registered image coordinates. This keeps the two views aligned as you zoom or resize the window. Moving a step recalculates its connections in the same graph edit, so Undo can restore both the old position and the old arrows.

The HTML outline exposes headings, buttons, and branch controls with names. Focus management helps after jump actions. Announcements communicate outcomes such as a completed save. Reduced motion changes route animation without removing its text equivalent. Light and dark themes use CSS variables, with the selected theme stored in the browser. When you change a view, test the keyboard, the two themes, and a narrow screen as well as the mouse. [Workspace state](../src/App.tsx) · [UI components](../src/ui.tsx) · [Viewport hook](../src/viewport.ts) · [Accessibility test notes](accessibility.md)

### Export behavior

The browser generates and downloads the export from the current graph. HTML includes its own outline, SVG reconstruction, search, and navigation, so you can use the exported reconstruction offline. JSON carries structured records. SVG is useful for vector output. Plain text is useful when layout is secondary. For an uploaded project, the app also attempts to store a server copy of the export after the download starts. [Export code](../src/export.ts)

## 7. Understand route exploration

Suppose a decision called **Valid details?** has a **Yes** branch to **Send confirmation** and a **No** branch to **Ask for details**. **Ask for details** can lead back to the decision. A route explorer has to follow branches without running forever on the loop.

```mermaid
flowchart LR
    A["Start"] --> B{"Valid details?"}
    B -->|"Yes"| C["Send confirmation"]
    C --> D["End"]
    B -->|"No"| E["Ask for details"]
    E --> B
```

1. `connected()` checks whether both endpoints exist on the edge record, the direction is forward, and the edge is clear of uncertainty. `exploreRoutes()` also verifies that those IDs refer to real nodes.
2. The explorer builds an **adjacency map** that lists the outgoing links for each node ID. It keeps pending connections separately for review.
3. It looks for explicit Start nodes and roots with no confirmed incoming link. Its reachability pass also finds disconnected or cyclic groups that have no obvious entry.
4. **Breadth-first search** visits nearby steps first using a queue. It records a parent edge when it first reaches a node. Following those parent edges in reverse reconstructs the path to that destination.
5. A separate bounded traversal looks for alternative branches and records a loop when it reaches a node already on that particular path. Stops can be an explicit End, a last connected step, an unresolved connection, or a return to an earlier step.

The explorer prefers an End when one is reachable, offers a limited list of alternatives, and can start from the selected step. The outline's `ordered()` and `loopEdges()` serve reading order and loop hints, while `exploreRoutes()` builds the routes that can be traced. A crossing can be drawn with two lines that touch in the image and still correspond to two independent process routes. That is why a tracing error in Python can affect what the browser is able to explore. [Route traversal](../src/routes.ts) · [Graph and review rules](../src/model.ts)

## 8. Follow an upload through the backend

A **job** is a record of work in progress. Creating a job gives the browser an ID it can use to request updates. The lifecycle is `pending` to `running` to `done` or `error`. The browser polls while the backend processes the job. **Polling** means repeatedly asking for the current state.

| Request | What it does |
| --- | --- |
| `POST /api/jobs?name=diagram.png` | Creates a local job from the uploaded file bytes |
| `POST /api/upload` | Prepares a private Blob upload in the Vercel build |
| `POST /api/jobs/<id>/run` | Starts recognition after the direct upload on Vercel |
| `GET /api/jobs/<id>` | Reads status and the available graph. The API prefers the corrected graph when one exists |
| `GET /api/jobs/<id>/image` | Fetches the registered preview used by the overlays |
| `GET /api/jobs/<id>/original` | Downloads the original file bytes |
| `PUT /api/jobs/<id>/graph` | Validates and stores an edited graph |
| `POST /api/jobs/<id>/save` | Validates and saves the graph, extends retention, and returns a project URL |
| `PUT /api/jobs/<id>/exports/<format>` | Stores a copy of a supported export |

### Local service

`backend/server.py` serves HTTP requests and uses a small thread pool to process recognition jobs. It stores projects in a temporary directory by default, which you can override with `DIAGRAMALIVE_DATA`. Each job has a directory with separate records for the original bytes, registered PNG, detected graph, corrected graph, and optional exports. The local server writes through a temporary file and replaces the destination so a reader sees a complete file. Its cleanup loop deletes expired jobs.

### Vercel services

1. The Vite build enables the Blob upload flow with `VITE_BLOB_UPLOADS=1`. The browser sends the file name and size to `api/upload.js`.
2. The Node function creates a job record and signs a short-lived **upload URL** scoped to a private object, file type, and size. The browser can send the file bytes directly to that Blob object without carrying the store's credentials.
3. After upload, the browser starts recognition. The Python function checks and claims the job, reads the original from Blob, updates its status, and writes the registered image and graph. The same `decode()` and `analyze()` logic is used locally and on Vercel.
4. The browser polls the Python API. The function can read project state from Blob regardless of which instance processed the job. Mutable status and graph reads bypass stale caching.
5. Vercel storage keeps original files, status, previews, graphs, and artifacts across function invocations. Reads can stream large files. The client can stage large graph or export writes directly in Blob before asking the API to finalize them.

Direct upload matters because the app accepts diagrams larger than an ordinary Vercel Function request body. The two services have different roles. The Node endpoint grants an upload, and the Python endpoint validates and reconstructs the content. [Browser API](../src/api.ts) · [Upload function](../api/upload.js) · [Python function](../api/service.py) · [Vercel client uploads](https://vercel.com/docs/vercel-blob/client-upload)

### Privacy and validation

Temporary links expire after 24 hours. **Save project** extends access for 30 days. Access ends at expiry, while physical deletion follows the cleanup schedule. Vercel uses a Private Blob store, and the guest project ID is the capability that lets a holder access the project through the app. Keep guest URLs and storage secrets out of public posts and example files.

The backend verifies inputs even though the browser performs its own checks. It validates the uploaded bytes, bounds image sizes, checks graph dimensions and IDs, and verifies that connection endpoints refer to existing nodes. It also keeps a corrected graph separate from the machine-detected version. Those choices make failures easier to handle and help preserve the user's work. [Local validation and retention](../backend/server.py) · [Private Blob storage](https://vercel.com/docs/vercel-blob/private-storage)

## 9. Deploy on Vercel

1. Push the repository to GitHub. In Vercel, **import the repository** with the **Vite** preset and keep the root directory at the repository root.
2. Under **Storage**, create a **Private Blob** store and connect it to the project for Production. Enable Preview access too if you want to test preview deployments. The connection supplies the Blob configuration for the functions.
3. Generate a random secret with `openssl rand -hex 32`. Set it as the production environment variable `CRON_SECRET` so Vercel's daily cleanup request can authenticate. Keep the secret in the Vercel dashboard.
4. Deploy. Test a real upload before relying on the service. A sample can work even when the upload or recognition backend is misconfigured.

`vercel.json` defines the frontend build command, runtime settings, and the rewrites that map `/api/jobs/…` to the Python function. `.python-version` selects Python 3.12 for this deployment. The function package includes the English model used by native OCR. The scheduled cleanup runs in production. Cold function startup and file transfers can add time on top of the recognition work you measure locally. [Repository deployment settings](../vercel.json) · [Deployment walkthrough](../README.md#deploy-on-vercel) · [Vercel Python runtime](https://vercel.com/docs/functions/runtimes/python) · [Vercel cron authentication](https://vercel.com/docs/cron-jobs/manage-cron-jobs)

After deploying, try a small upload, an image larger than the normal function body limit, a graph edit, a saved link in a fresh tab, and an offline HTML export. If samples work but upload fails, check the upload function logs and Blob connection. If upload succeeds but recognition fails, check the Python function logs and the file format. Keep any shared screenshots of logs free of project IDs and signed upload URLs.

## 10. Test and measure changes

Run these commands from the repository root.

```sh
npm run test:api
npx playwright install chromium
npm test
npm run build
```

- The **Python tests** cover file decoding, OCR, shapes, annotations, arrows, and selection of the correct links.
- The **Playwright tests** use a real browser to exercise uploads, editing, sharing, routes, viewport behavior, and offline exports. If it needs an installed browser, set `CHROME_PATH` to your Chromium-compatible executable. Playwright normally starts and stops the local services itself.
- The **build** runs TypeScript checks and generates the production frontend bundle. A successful build is one check. The behavior tests check actual interactions and recognition.
- For accessibility changes, rerun the automated checks and try the native screen-reader walkthrough. Browser accessibility-tree and axe checks cover the tested states. A hands-on screen-reader session can reveal issues the automated checks miss. [Python tests](../backend/test_recognition.py) · [Browser tests](../tests/workspace.spec.ts) · [Accessibility walkthrough](accessibility.md)

### Measure recognition separately

**Ground truth** is the set of steps, links, and labels you expect for a known diagram. The evaluation corpus contains 60 generated diagrams with labeled answers. Development cases are for refining the recognizer. Holdout cases help check how well a change generalizes. Additional regression cases target specific layouts and annotation types. To run a holdout comparison without replacing the checked-in report, choose a temporary output directory.

```sh
diagram_eval_dir=$(mktemp -d)
npm run evaluate -- --split holdout --skip-archive --output "$diagram_eval_dir"
cat "$diagram_eval_dir/results.json"
```

| Metric | What to ask |
| --- | --- |
| Precision | Of the steps or links the app predicted, how many match the expected ones? |
| Recall | Of the steps or links that should be there, how many did the app find? |
| Direction accuracy | Of the expected matching links, how many have the correct arrow direction? Check unresolved links too |
| OCR word error rate | How many word substitutions, insertions, or deletions are needed to match each expected label? |
| Branch-label accuracy | Did the right label attach to the right branch? |
| Time | How long does recognition take? The local evaluation times the recognition pipeline. Measure uploads and cloud startup separately |
| Review rate | How many diagrams have something to review, and how many errors does the app actually flag? |

For example, if a diagram has 10 real links and the detector proposes 12 links with 9 correct, precision is 9/12 or 75 percent, and recall is 9/10 or 90 percent. A change that finds one extra correct edge and adds several false ones can raise recall and lower precision. Look at both and inspect the actual errors. Synthetic data gives repeatable comparisons. Include examples from real documents when checking whether the improvement is useful. [Evaluation method and results](evaluation.md) · [Evaluation runner](../backend/evaluate.py)

## 11. Debug a bad result

Start with one failing example and write down what you expect. For a complex chart, count the steps and list a few important connections before changing parameters.

| What you see | What to check first |
| --- | --- |
| Homepage opens but upload fails locally | Look at both terminal processes, confirm `eng` is installed, and inspect the failed request in the browser's Network tab |
| Upload fails on Vercel before processing starts | Check the upload function, Blob connection, file size, and filename extension |
| Recognition succeeds but a colored box disappears | Inspect the filled and outlined shape candidates, and whether a neighboring contour or lane swallowed it |
| A box is correct but its text is wrong | Compare the pixels inside the shape with the OCR crop. Check contrast, compression, and whether text was grouped into the right rows |
| A line connects the wrong steps | Inspect the skeleton, shape contacts, crossings, and nearby branch badges before changing the browser's route algorithm |
| A visible line still asks for review | Check the arrowhead and endpoint evidence. A line can be present without a clear direction |
| The outline has the right steps but tracing stops | Check that the edge has both endpoints and is forward without uncertainty. Also inspect the selected start and any End step |
| The source highlight drifts when zooming | Confirm the graph and source preview share registered dimensions. Check the viewport and coordinate transform before changing OCR |
| A guest link fails to reopen | Check the actual deployment origin, job status, expiry, Blob configuration, and whether the graph was saved |
| Tiny text is consistently wrong across versions | Try the original PDF or a sharper export. The recognizer can enhance available pixels, while missing detail still needs human review |

The latest real-image fixes in this repository target filled shapes, pale or very thin connectors, crossings, shared trunks, and branch badges. A useful benchmark includes both those cases and simple diagrams. The smallest text, ambiguous arrows, handwriting, and unfamiliar notation can still require manual correction.

## 12. Practice from beginner to advanced

### Lab A. Read and correct a route

Use **Support ticket triage**. Find a decision, read its branch labels, and follow each possible destination in the outline. Review the unresolved connection while looking at the source. Export HTML, then open the downloaded file with networking disabled. You should still be able to search the export and follow its branches.

**Check your understanding.** What is the difference between a line drawn in the source and a confirmed edge in the graph? A confirmed edge has a known source, a known target, and a usable direction. The image can show a line even when one of those is uncertain.

### Lab B. Run recognition without a web server

This exercise uses the same Python pipeline as the app. Start from the repository root after completing setup.

```sh
.venv/bin/python - <<'PY'
from pathlib import Path
from backend.recognition import analyze, decode

path = Path("tests/fixtures/equipment-inspection.png")
image = decode(path.read_bytes(), path.name)
graph = analyze(image, "Equipment inspection", path.as_posix())

names = {node["id"]: node["text"] for node in graph["nodes"]}
for node in graph["nodes"]:
    print(f'{node["id"]}: {node["text"]}')
for edge in graph["edges"]:
    source = names.get(edge["source"], "unresolved")
    target = names.get(edge["target"], "unresolved")
    print(f'{source} -> {target} ({edge["direction"]})')
PY
```

You should see **Start**, **Inspect equipment**, **Record inspection**, and **End**, with three forward links. Change the example to `public/samples/annotated-request.webp` and print `graph["annotations"]`. Notice that you can access the computer-vision output independently of React, Vite, and Blob storage.

### Lab C. Watch the browser and backend talk

Start the app and open the browser's developer tools. Select the **Network** tab and filter for `/api/`. Upload the same fixture. Inspect the initial POST, one status request while it is running if you catch it, and the response containing the finished graph. Edit a step and watch for a graph PUT. Save a project and find the separate save POST. Press **Ctrl+C** when finished.

**Check your understanding.** The first request creates a job quickly, and the status requests tell the browser what has happened since then. The finished graph travels as JSON. The preview travels as image bytes from a separate endpoint.

### Lab D. Make a small change across one layer

Choose a change with one expected outcome. To improve a button label, find it in `App.tsx` or `ui.tsx`, edit it, and confirm that keyboard users can still find it by its accessible name. To investigate a route, start with `connected()` and inspect whether the edge is eligible before reading `exploreRoutes()`. Add a focused regression test when existing tests cannot catch the behavior you are changing.

### Lab E. Investigate one computer-vision failure

Use a permitted example with one clear problem, such as a pale arrow crossing a dark lane rule.

1. Sketch the expected nodes and directed edges and label the crossing you want to inspect.
2. Use `prepare()` to inspect the registered RGB, grayscale, and ink images. Inspect the shape box and text crop separately.
3. Inside `connectors()`, compare the mask, its skeleton, the ports for each component, and the final edges.
4. Change one rule at a time. Check the expected and predicted node and edge IDs by location when two steps share the same label.
5. Add a small generated regression case. Vary line thickness, compression, and size. Run the browser workflow as well when the change affects the displayed graph.
6. Compare precision, recall, direction accuracy, and time on the holdout set. Keep a record of the specific failure the change fixes.

**Hypotheses to try.** If removing a background stripe breaks a genuine arrow, the removed region may be too wide. If every direction flips on one layout, compare the head and shaft evidence near each node. If the line looks correct in the skeleton but arrives at the wrong box, inspect how ports were assigned before changing the skeleton.

### Lab F. Think about operating the project

Separate total upload time from image processing time, storage time, and display time. Compare a first and second upload to see whether one slow result might involve a cold function. Try a wide chart and a file with tiny text. Observe how much data the functions handle. When changing limits, ask how the change affects memory, execution time, false detections, and the user's ability to correct the result.

For a deeper project, try one of these.

- **Recognition.** Improve a class of faint arrowheads and test that an arrowless stroke stays uncertain.
- **Graph algorithms.** Build a small retry loop on paper. Trace what a queue, its visited set, and the parent-edge map contain after each step.
- **Storage.** Trace an upload retry through the cloud API. Locate the job record, the first claim of processing status, and the final write. Explain which state a browser sees if recognition ends early.
- **Accessibility.** Complete upload, review, search, tracing, and export using the keyboard. Compare the semantic outline and SVG interaction. Check how focus is restored after a dialog closes.

You understand the project at a practical level when you can take one uploaded diagram, explain how its pixels became steps, point to the evidence behind an arrow, and predict what editing it will change in the outline, routes, and export.
