# OpenCL connector thinning

DiagramAlive thins the binary connector mask after morphological closing and before tracing the skeleton. The CPU dispatch uses OpenCV-contrib’s `ximgproc.thinning` when available and sparse NumPy thinning otherwise. The sparse and OpenCL implementations follow the NumPy reference’s zero border, two subiterations, and 45-iteration cap. OpenCV-contrib can handle border pixels and convergence differently.

## CPU thinning on Vercel

The standard Vercel installation uses OpenCV headless and runs the sparse NumPy implementation in the existing Python function. It applies the Zhang–Suen rules to foreground pixels and drops each deleted pixel from later passes. Dense masks use the full-image NumPy implementation to bound memory. Leave `DIAGRAMALIVE_THIN_BACKEND` unset or set it to `cpu`. This configuration works without a GPU worker.

```sh
.venv/bin/python -m backend.benchmark_thinning --backend cpu --compare-numpy \
  --threads 1 --warmups 3 --repeats 7 --output /tmp/diagramalive-online-cpu/timings.json
```

The command uses the saved holdout corpus and the extended diagrams. It reports both full recognition runs and replays each captured mask against the full-image reference.

On a local Apple M5 run, the median of 27 per-mask thinning times fell from 212.0 ms to 4.3 ms. Median full recognition on the 20 held-out diagrams fell from 800 ms to 547 ms, about 32%. All 27 captured masks and reconstructed graphs matched the full-image NumPy reference exactly. These timings measure recognition locally, apart from upload and cloud startup time.

## Setup and device selection

Start with the normal project setup. Install a vendor OpenCL driver that exposes your GPU and supports OpenCL 1.2 or later. PyOpenCL is the Python wrapper for that runtime.

```sh
.venv/bin/python -m pip install -r requirements-opencl.txt
.venv/bin/python -m backend.benchmark_thinning --list-devices
```

The list includes the GPU index, model, platform, and driver. Set `DIAGRAMALIVE_OPENCL_DEVICE` to select an index. The first available GPU is index 0. The benchmark also accepts `--device`.

```sh
DIAGRAMALIVE_THIN_BACKEND=opencl DIAGRAMALIVE_OPENCL_DEVICE=0 npm run dev:api
```

Use `npm run dev` in place of `npm run dev:api` to start the browser app too. The API logs the selected GPU when it initializes the runner. An explicit OpenCL request fails with a diagnostic if the dependency, device, initialization, or execution fails. CPU OpenCL devices are excluded from device selection. With the setting unset or `DIAGRAMALIVE_THIN_BACKEND=cpu`, the app uses the existing CPU dispatch and PyOpenCL is absent from the standard deployment dependencies. [PyOpenCL installation](https://documen.tician.de/pyopencl/misc.html) · [OpenCL queues and profiling events](https://documen.tician.de/pyopencl/runtime_queue.html)

## Use OpenCL from Vercel

Vercel’s Python Functions provide CPU and memory. To use a GPU, run the worker from this repository on a separate GPU machine with a working OpenCL driver and a publicly reachable HTTPS endpoint. Vercel runs the UI, OCR, graph reconstruction, and Private Blob access. The worker receives the compressed binary connector mask and returns the thinned mask. [Vercel Function compute settings](https://vercel.com/docs/functions/configuring-functions/memory)

1. On the GPU host, check out this repository and install the Python dependencies. The worker can use your own GPU machine or a hosted GPU machine that exposes OpenCL.

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt -r requirements-opencl.txt
   .venv/bin/python -m backend.benchmark_thinning --list-devices
   ```

2. Generate a shared token with `openssl rand -hex 32`. Set `DIAGRAMALIVE_OPENCL_TOKEN` to that value on the worker host and start the worker. Choose the GPU index shown by the list command.

   ```sh
   export DIAGRAMALIVE_OPENCL_TOKEN='paste-the-generated-token-here'
   .venv/bin/python -m backend.opencl_worker --device 0
   ```

3. Route HTTPS requests to the worker at `127.0.0.1:8010`. For example, if DNS for `gpu.example.com` resolves to the GPU host and its HTTP and HTTPS ports are reachable, Caddy can serve the following. Use your own hostname. Keep the worker and proxy running for as long as Vercel uses them. [Caddy reverse proxy setup](https://caddyserver.com/docs/quick-starts/reverse-proxy)

   ```caddyfile
   gpu.example.com {
       reverse_proxy 127.0.0.1:8010
   }
   ```

   Save this as `Caddyfile` and run `caddy run --config Caddyfile` on the GPU host.

   Check the endpoint with the token set in your shell. A successful response includes the GPU device and driver.

   ```sh
   curl --fail --header "Authorization: Bearer $DIAGRAMALIVE_OPENCL_TOKEN" https://gpu.example.com/health
   ```

4. In the existing Vercel project, open **Settings → Environment Variables**. Add these server-side variables to Production and to Preview if you want GPU acceleration there too. [Vercel environment variables](https://vercel.com/docs/environment-variables/managing-environment-variables)

   | Variable | Value |
   | --- | --- |
   | `DIAGRAMALIVE_THIN_BACKEND` | `opencl` |
   | `DIAGRAMALIVE_OPENCL_URL` | `https://gpu.example.com/thin` with your worker hostname |
   | `DIAGRAMALIVE_OPENCL_TOKEN` | The same token used on the GPU host |

5. Redeploy and upload a real flowchart. Check the resulting graph, reopen its saved link, and look for `Remote OpenCL thinning completed` in the Vercel Python Function logs. If the worker is unavailable or rejects the token, an explicitly selected OpenCL job reports the problem. Set `DIAGRAMALIVE_THIN_BACKEND=cpu` and redeploy when you want the standalone Vercel configuration.

The timings below measure an attached GPU. With a remote worker, include the network round trip and mask compression when measuring the deployed upload. The worker endpoint uses HTTPS and the shared token, so you can rotate the token by updating both services and redeploying Vercel.

## Correctness checks

```sh
npm run test:api
DIAGRAMALIVE_REQUIRE_OPENCL=1 DIAGRAMALIVE_OPENCL_DEVICE=0 \
  .venv/bin/python -m unittest backend.test_thinning -v
```

The ordinary suite can skip GPU tests if discovery fails. The dedicated command requires a GPU. It checks exact bytes against NumPy on empty, tiny, rectangular, noncontiguous, border-touching, crossed, looped, and thick masks, including an input that reaches the iteration cap. It also covers masks captured from actual recognition, input immutability, and concurrent calls.

## Reproduce the measurements

Use the saved corpus so the recognition input pixels stay identical across backends. The benchmark also generates the seven extended fixtures with the same generator as the evaluator. Thread settings, package versions, the Git base commit, source hashes, GPU and driver, and the executed command appear in the JSON metadata.

```sh
PYOPENCL_NO_CACHE=1 .venv/bin/python -m backend.benchmark_thinning \
  --backend opencl --device 0 --threads 1 --seed 2026 --warmups 5 --repeats 30 \
  --output evaluation/opencl/my-run.json
```

Use `--backend cpu` for CPU baselines or `--profile-only` to collect full recognition and per-stage timings without replay. The GPU command requires successful GPU execution. Run it in an environment with OpenCV-contrib to add that CPU comparison. Install only one OpenCV wheel per Python environment because the wheels share the `cv2` namespace. The checked-in comparison used a separate temporary contrib package directory ahead of the standard environment on `PYTHONPATH`. The standard environment used NumPy.

To run the evaluator directly against the saved corpus, use separate output directories for each backend.

```sh
OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OPENCV_FOR_THREADS_NUM=1 \
  DIAGRAMALIVE_THIN_BACKEND=cpu .venv/bin/python -m backend.evaluate \
  --corpus evaluation/corpus.zip --split holdout --skip-archive \
  --output evaluation/opencl/my-evaluator-cpu

OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OPENCV_FOR_THREADS_NUM=1 \
  DIAGRAMALIVE_THIN_BACKEND=opencl DIAGRAMALIVE_OPENCL_DEVICE=0 \
  .venv/bin/python -m backend.evaluate \
  --corpus evaluation/corpus.zip --split holdout --skip-archive \
  --output evaluation/opencl/my-evaluator-opencl
```

The benchmark uses the evaluator’s scoring functions and records the effective OpenCV thread count. It also times and alternates backends on each image. Use the benchmark for controlled timing comparisons and the evaluator for a standalone accuracy check.

## Timing boundaries

| Measurement | Included |
| --- | --- |
| OpenCL setup | Device discovery and runner initialization, with context and queue creation and program build shown separately. The first dispatch is recorded on the first holdout’s actual mask |
| Device commands | OpenCL profiling event start-to-end durations for the two kernels, host-to-device upload, convergence flag clears and reads, and result download. Sum the categories to get the logged device command time |
| Warm thinning wall time | Input normalization, buffer allocation when capacity grows, enqueue and wait overhead, transfers, all thinning work, and the completed binary result. Reading profiling statistics happens after the wall-clock endpoint |
| Full recognition | The evaluator’s `analyze()` invocation, including OCR, shape detection, thinning, and graph construction. The reported thinning fraction uses the actual timed call. Loading files, upload, and UI rendering are outside this timing |

Replay uses identical masks, five warmups, and 30 measurements for each implementation. It rotates backend order and records raw samples, median and nearest-rank p95 by mask. A median within 5% of the CPU baseline is grouped as a small difference. The report stores mask shape, foreground density, and input digest, along with output parity against NumPy. Full recognition stores graph and mask digests, changed relationships, and inputs where the OpenCL run took longer.

The runner reuses its context, compiled program, queue, and allocated buffers. One lock serializes calls to that runner. Each work-item handles one pixel and reads only the previous subiteration’s image. The buffers swap between passes, and a one-word device flag tells the host when to stop. Synchronizing the flag once per full iteration limits transfers but still has a cost, especially on small masks or on masks that require many iterations.

## Earlier OpenCL measurements

These measurements compare OpenCL with the earlier full-image NumPy CPU path and with OpenCV-contrib. The optimized CPU comparison is under [CPU thinning on Vercel](#cpu-thinning-on-vercel).

The pre-change profile used the saved 20-case holdout and all seven existing extended cases. Thinning took a median 236.2 ms and a median 29.9% of recognition time on the holdout. The high-density examples were holdout case 08 and the extended shared-trunk diagram. Density is the proportion of foreground pixels at the actual thinning call. [Raw pre-change profile](../evaluation/opencl/pre-change.json)

| Pre-change input | Mask width × height | Density | Thinning | Full recognition | Thinning share |
| --- | ---: | ---: | ---: | ---: | ---: |
| Holdout case 08 | 1,374 × 1,450 | 1.469% | 332.8 ms | 2,408.1 ms | 13.8% |
| Wide | 6,800 × 595 | 0.213% | 320.3 ms | 2,821.1 ms | 11.4% |
| Tall | 561 × 6,800 | 0.466% | 347.1 ms | 1,656.2 ms | 21.0% |
| Shared trunk | 1,450 × 1,340 | 0.998% | 318.4 ms | 909.8 ms | 35.0% |
| Small | 586 × 682 | 0.461% | 30.6 ms | 311.6 ms | 9.8% |

The runs used a 10-core Apple M5 CPU, an 8-core integrated Apple M5 GPU, 16 GB of unified memory, and macOS 27.2.1 (26B131). The Apple platform reported OpenCL 1.2 and driver `1.2 1.0`. The environment used Python 3.15.2, PyOpenCL 2026.1.5, NumPy 2.5.5, OpenCV 5.1.0, and Tesseract 5.5.5. The benchmark set the same one-thread configuration across backends. OpenCV’s GCD implementation reports the system pool size of 10 even with a one-thread request. OpenCV’s own OpenCL path was disabled during benchmarking. [OpenCV 5 threading implementation](https://raw.githubusercontent.com/opencv/opencv/5.x/modules/core/src/parallel.cpp)

### Full recognition with the standard dependencies

| Corpus | CPU with NumPy | OpenCL GPU | Edge precision | Edge recall | Direction accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| Holdout, 20 diagrams | 795.5 ms | 583.5 ms | 91.2% | 92.9% | 92.3% |
| Extended, seven diagrams | 817.0 ms | 637.8 ms | 100.0% | 100.0% | 100.0% |

Times are medians across diagrams. Both backends produced identical full graph hashes for all 27 inputs, so the accuracy columns apply to both. Median holdout latency fell 26.7% on this machine. [Standard profile metadata](../evaluation/opencl/default-profile.json) · [CPU case results](../evaluation/opencl/default-profile/cpu/results.json) · [GPU case results](../evaluation/opencl/default-profile/opencl/results.json)

### Warm thinning replay with OpenCV-contrib available

| Backend | Median of the 27 mask medians | Median of the 27 mask p95s | Exact NumPy matches |
| --- | ---: | ---: | ---: |
| NumPy | 221.0 ms | 262.9 ms | 27/27 |
| OpenCV-contrib | 77.8 ms | 88.1 ms | 27/27 |
| OpenCL GPU | 22.3 ms | 26.9 ms | 27/27 |

On the smallest mask at 586 × 682, OpenCV-contrib took 11.3 ms and the GPU took 13.7 ms. The GPU was faster on the other 26 masks against OpenCV-contrib and all 27 against NumPy. No mask fell within the 5% band. Full graph hashes matched across all 27 cases against OpenCV-contrib. Full recognition was slower on the GPU on the small fixture in that comparison. [Raw replay and per-input comparisons](../evaluation/opencl/replay.json) · [OpenCV-contrib case results](../evaluation/opencl/replay/cpu/results.json) · [GPU case results](../evaluation/opencl/replay/opencl/results.json)

The measured initialization took 119.0 ms, including 0.85 ms for the context and queue and 2.02 ms in program build. The first dispatch took 28.7 ms. The medians across masks of the per-mask device medians were 118.4 µs for kernels, 1.7 µs for upload, 1.2 µs for flag clears, 1.1 µs for flag reads, and 1.0 µs for download. The replay wall time includes the gaps and host overhead between those device events. [Raw device timings](../evaluation/opencl/replay.json)

The standalone evaluator also produced matching holdout quality scores in explicit CPU and GPU modes. [Standalone CPU evaluator](../evaluation/opencl/evaluator-cpu/results.json) · [Standalone GPU evaluator](../evaluation/opencl/evaluator-opencl/results.json)

### Reproduce the pre-change profile

To reproduce the exact pre-change profiler, extract the embedded script from that report and run it in a checkout of the recorded base commit with the same dependencies. It writes its JSON to `/tmp/diagramalive-thinning-profile`.

```sh
mkdir -p /tmp/diagramalive-thinning-profile
python3 - <<'PY'
import json
from pathlib import Path
out = Path("/tmp/diagramalive-thinning-profile/profile_before.py")
report = json.loads(Path("evaluation/opencl/pre-change.json").read_text())
out.write_text(report["metadata"]["script"])
PY
# Run the next line from the recorded baseline checkout.
PYTHONPATH=. .venv/bin/python /tmp/diagramalive-thinning-profile/profile_before.py
```
