"""Capture real connector masks and compare thinning and recognition backends."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import random
import shlex
import statistics
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

THREAD_ENV = ("OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS", "OPENCV_FOR_THREADS_NUM")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_report(path, report, *, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=None if compact else 2) + "\n", encoding="utf-8")


def command_output(*command):
    try:
        return subprocess.check_output(command, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def metadata(args, cv2, runner):
    hardware = {}
    if platform.system() == "Darwin":
        mac = json.loads(command_output("system_profiler", "SPHardwareDataType", "-json") or "{}")
        details = next(iter(mac.get("SPHardwareDataType", [])), {})
        hardware = {"cpu": details.get("chip_type"), "cores": details.get("number_processors"),
                    "memory": details.get("physical_memory"), "os_build": command_output("sw_vers", "-buildVersion")}
    elif Path("/proc/cpuinfo").is_file():
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith(("model name", "Hardware")):
                hardware["cpu"] = line.partition(":")[2].strip()
                break
    hardware["cpu"] = hardware.get("cpu") or platform.processor() or platform.machine()
    versions = {}
    for package in ("numpy", "Pillow", "PyMuPDF", "opencv-python-headless", "opencv-contrib-python-headless",
                    "opencv-python", "opencv-contrib-python", "pyopencl", "pytools"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            continue
    return {
        "command": shlex.join([sys.executable, *sys.orig_argv[1:]]),
        "environment": {key: os.environ.get(key) for key in
                        (*THREAD_ENV, "PYTHONPATH", "PYOPENCL_NO_CACHE", "DIAGRAMALIVE_OPENCL_DEVICE")},
        "commit": command_output("git", "rev-parse", "HEAD"),
        "working_tree": command_output("git", "status", "--short"),
        "source_sha256": {path: digest(Path(path).read_bytes()) for path in
                          ("backend/recognition.py", "backend/thinning_opencl.py", "backend/kernels/thinning.cl",
                           "backend/benchmark_thinning.py", "backend/evaluate.py", "backend/complex_cases.py")},
        "corpus": str(args.corpus),
        "corpus_sha256": digest(args.corpus.read_bytes()),
        "hardware": hardware,
        "os": platform.platform(),
        "python": platform.python_version(),
        "dependencies": versions,
        "opencv_version": cv2.__version__,
        "opencv_file": cv2.__file__,
        "opencv_parallel_framework": next((line.partition(":")[2].strip() for line in
                                           cv2.getBuildInformation().splitlines() if "Parallel framework:" in line), None),
        "opencv_threads_requested": args.threads,
        "opencv_threads_reported": cv2.getNumThreads(),
        "opencv_opencl_enabled": cv2.ocl.useOpenCL(),
        "tesseract": command_output("tesseract", "--version"),
        "ocr": "English Tesseract CLI",
        "warmups": args.warmups,
        "repeats": args.repeats,
        "profile_only": args.profile_only,
        "seed": args.seed,
        "opencl_device": runner.device if runner else None,
        "opencl_setup": runner.setup if runner else None,
    }


def time_recognition(recognition, image, title, backend):
    """Time analyze and its actual thin calls without copying or hashing inside the timed region."""
    calls = []
    original = recognition.thin_numpy if backend == "numpy" else recognition.thin
    configured_backend = "cpu" if backend == "numpy" else backend

    def wrapped(mask):
        start = perf_counter_ns()
        result = original(mask)
        calls.append((mask, result, perf_counter_ns() - start))
        return result

    with patch.dict(os.environ, {"DIAGRAMALIVE_THIN_BACKEND": configured_backend, "DIAGRAMALIVE_OPENCL_URL": ""}), \
            patch.object(recognition, "thin", wrapped):
        start = perf_counter_ns()
        graph = recognition.analyze(image, title, "")
        elapsed = perf_counter_ns() - start
    return graph, elapsed, calls


def describe_graph(graph):
    relationships = sorted((edge["source"] or "", edge["target"] or "", edge["direction"],
                            bool(edge.get("uncertain")), edge.get("label", {}).get("text", ""),
                            tuple(sorted(edge.get("candidates", ())))) for edge in graph["edges"])
    return {"sha256": digest(json.dumps(graph, sort_keys=True).encode()), "relationships": relationships}


def mask_metadata(np, mask):
    height, width = mask.shape
    return {"height": height, "width": width, "pixels": mask.size,
            "foreground_density": float(np.count_nonzero(mask) / mask.size),
            "input_sha256": digest(mask.tobytes())}


def extended_edges(evaluate, case, graph):
    mapping = evaluate.match_complex_nodes(case, graph)
    expected = {(mapping[a], mapping[b]) for a, b in case.edges if a in mapping and b in mapping}
    predicted = {(edge["source"], edge["target"]):edge for edge in graph["edges"] if edge["source"] and edge["target"]}
    matching = {frozenset(pair) for pair in expected} & {frozenset(pair) for pair in predicted}
    directed = sum(edge["direction"] == "forward" and not edge.get("uncertain")
                   for pair, edge in predicted.items() if pair in expected)
    return {"edgeHits": len(matching), "edgesExpected": len(case.edges), "edgesPredicted": len(predicted),
            "directionHits": directed}


def capture(args, backends, rng, recognition, evaluate, np):
    masks = {}
    modes = {name: {"holdout": [], "extended": [], "diagrams": []} for name in backends}
    held_out = [(f'holdout/{truth["id"]}', image, truth, None)
                for image, truth in evaluate.corpus_cases("holdout", args.corpus)]
    cases = held_out
    for name, make in evaluate.CASES.items():
        case = make()
        cases.append((f"extended/{name}", case.image, None, case))
    # Use the same in-memory image for both backends. Alternate which one runs first.
    order = list(backends)
    rng.shuffle(order)
    for index, (name, image, truth, case) in enumerate(cases):
        for backend in order if index % 2 == 0 else order[::-1]:
            graph, elapsed, calls = time_recognition(recognition, image, name, backend)
            stage_ns = sum(call[2] for call in calls)
            row = {"name": name, "image_dimensions": list(image.size), "recognition_ns": elapsed,
                   "thin_ns": stage_ns, "thin_fraction": stage_ns / elapsed,
                   "graph": describe_graph(graph), "masks": []}
            for number, (mask, result, duration) in enumerate(calls):
                info = mask_metadata(np, mask)
                # Connector tracing can edit the returned skeleton in place.
                row["masks"].append({**info, "thin_ns": duration,
                                     "postprocessed_skeleton_sha256": digest(result.tobytes())})
                if backend == "cpu":
                    masks[f"{name}/{number}"] = mask
            modes[backend]["diagrams"].append(row)
            seconds = elapsed / 1e9
            if case is None:
                modes[backend]["holdout"].append({"id": truth["id"], "metrics": evaluate.score(image, truth, graph, seconds)})
            else:
                modes[backend]["extended"].append(evaluate.score_complex(name, case, graph, seconds)
                                                  | {"edgeMetrics": extended_edges(evaluate, case, graph)})
        print(f"Captured {name}", flush=True)
    return masks, modes


def make_replayers(recognition, cv2, runner):
    implementations = {"cpu": recognition.thin_cpu, "numpy": recognition.thin_numpy}
    contrib = hasattr(getattr(cv2, "ximgproc", None), "thinning")
    aliases = {"opencv-contrib" if contrib else "sparse-numpy": "cpu"}
    if runner:
        implementations["opencl"] = runner.thin
    return implementations, aliases


def one_run(name, function, mask, measure_device=True):
    start = perf_counter_ns()
    if name == "opencl":
        result, device = function(mask, profile=measure_device)
        if device is not None:
            return result, {"wall_ns": device.pop("completed_ns") - start, "device": device}
    else:
        result = function(mask)
    return result, {"wall_ns": perf_counter_ns() - start}


def percentile95(values):
    # Nearest-rank p95 works even when a smoke run uses only one repetition.
    return sorted(values)[(95 * len(values) + 99) // 100 - 1]


def replay(masks, implementations, args, rng, recognition, np):
    rows = []
    for name, mask in masks.items():
        methods = list(implementations)
        rng.shuffle(methods)
        timings = {method: [] for method in methods}
        observed = {}
        for iteration in range(args.warmups + args.repeats):
            # Rotate the randomized order so every backend takes each position.
            first = iteration % len(methods)
            for method in methods[first:] + methods[:first]:
                result, sample = one_run(method, implementations[method], mask, iteration >= args.warmups)
                if iteration >= args.warmups:
                    timings[method].append(sample)
                    if method not in observed:
                        observed[method] = result
        reference = observed.get("numpy")
        if reference is None:
            reference = recognition.thin_numpy(mask)
        row = {"name": name, **mask_metadata(np, mask), "timings": timings,
               "equals_numpy": {method: bool(np.array_equal(result, reference)) for method, result in observed.items()},
               "summary": {}}
        for method, samples in timings.items():
            wall = [sample["wall_ns"] for sample in samples]
            row["summary"][method] = {"median_wall_ns": statistics.median(wall), "p95_wall_ns": percentile95(wall)}
            if method == "opencl":
                row["summary"][method]["median_device"] = {
                    key: statistics.median(sample["device"][key] for sample in samples) for key in samples[0]["device"]
                }
        rows.append(row)
        print(f"Replayed {name}", flush=True)
    return rows


def finish_evaluation(args, modes, evaluate):
    for backend, mode in modes.items():
        counts = {key: sum(row["edgeMetrics"][key] for row in mode["extended"])
                  for key in ("edgeHits", "edgesExpected", "edgesPredicted", "directionHits")}
        mode["summary"] = {
            "holdout": evaluate.metrics(mode["holdout"]),
            "extended": {
                "edgePrecision": round(100 * counts["edgeHits"] / counts["edgesPredicted"], 1) if counts["edgesPredicted"] else None,
                "edgeRecall": round(100 * counts["edgeHits"] / counts["edgesExpected"], 1),
                "directionAccuracy": round(100 * counts["directionHits"] / counts["edgeHits"], 1) if counts["edgeHits"] else None,
                "medianRecognitionSeconds": statistics.median(row["recognition_ns"] for row in mode["diagrams"]
                                                              if row["name"].startswith("extended/")) / 1e9,
            },
        }
        write_report(args.output.with_suffix("") / backend / "results.json", mode, compact=True)


def compare(modes, replay_rows, aliases):
    if "opencl" not in modes:
        return None
    cpu = modes["cpu"]["diagrams"]
    gpu = modes["opencl"]["diagrams"]
    graphs = []
    for baseline, tested in zip(cpu, gpu, strict=True):
        before, after = baseline["graph"], tested["graph"]
        if before["relationships"] != after["relationships"] or before["sha256"] != after["sha256"]:
            graphs.append({"name": baseline["name"], "cpu": before, "opencl": after})
    by_baseline = {}
    for baseline in ("cpu", "numpy"):
        outcomes = {"faster": [], "slower": [], "within_five_percent": []}
        for row in replay_rows:
            ratio = row["summary"]["opencl"]["median_wall_ns"] / row["summary"][aliases.get(baseline, baseline)]["median_wall_ns"]
            outcome = "faster" if ratio < .95 else "slower" if ratio > 1.05 else "within_five_percent"
            outcomes[outcome].append(row["name"])
        by_baseline[baseline] = outcomes
    return {"graph_differences": graphs,
            "full_recognition_slower_on_gpu": [c["name"] for c, g in zip(cpu, gpu, strict=True)
                                                if g["recognition_ns"] > c["recognition_ns"]],
            "thinning_wall_by_baseline": by_baseline if replay_rows else None,
            "mask_input_differences": [c["name"] for c, g in zip(cpu, gpu, strict=True)
                                       if [m["input_sha256"] for m in c["masks"]] != [m["input_sha256"] for m in g["masks"]]],
            "gpu_numpy_mismatches": ([row["name"] for row in replay_rows if not row["equals_numpy"]["opencl"]]
                                     if replay_rows else None)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("cpu", "opencl"), default="cpu",
                        help="Use cpu for CPU baselines, or opencl to add an explicit GPU comparison.")
    parser.add_argument("--device", type=int, help="GPU index, also settable with DIAGRAMALIVE_OPENCL_DEVICE.")
    parser.add_argument("--list-devices", action="store_true")
    parser.add_argument("--repeats", type=int, default=30)
    parser.add_argument("--warmups", type=int, default=5)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--profile-only", action="store_true", help="Capture and evaluate without replaying the masks.")
    parser.add_argument("--compare-numpy", action="store_true", help="Also time full recognition with the NumPy reference.")
    parser.add_argument("--corpus", type=Path, default=Path("evaluation/corpus.zip"))
    parser.add_argument("--output", type=Path, default=Path("evaluation/opencl/timings.json"))
    args = parser.parse_args()
    if min(args.repeats, args.threads) < 1 or args.warmups < 0:
        parser.error("Use positive repeats and threads, and a nonnegative warmup count.")

    for key in THREAD_ENV:
        os.environ[key] = str(args.threads)
    if args.device is not None:
        os.environ["DIAGRAMALIVE_OPENCL_DEVICE"] = str(args.device)
    import cv2
    import numpy as np
    from . import evaluate, recognition

    cv2.setNumThreads(args.threads)
    cv2.ocl.setUseOpenCL(False)
    runner = None
    if args.list_devices or args.backend == "opencl":
        from .thinning_opencl import get_runner, list_devices

        try:
            if args.list_devices:
                print(json.dumps(list_devices(), indent=2))
                return
            runner = get_runner(args.device)
        except recognition.ThinningBackendError as error:
            parser.exit(2, f"{error}\n")

    info = metadata(args, cv2, runner)
    implementations, aliases = make_replayers(recognition, cv2, runner)
    info["implementation_aliases"] = aliases
    first_gpu = None
    backends = ["cpu", "opencl"] if runner else ["cpu"]
    if args.compare_numpy:
        backends.append("numpy")
    rng = random.Random(args.seed)
    if runner:
        # Record first dispatch on one real mask after separate context / program setup.
        image, truth = next(evaluate.corpus_cases("holdout", args.corpus))
        _, _, calls = time_recognition(recognition, image, truth["id"], "cpu")
        mask = calls[0][0]
        _, timing = one_run("opencl", runner.thin, mask)
        first_gpu = {"name": f'holdout/{truth["id"]}/0', **mask_metadata(np, mask), **timing}

    masks, modes = capture(args, backends, rng, recognition, evaluate, np)
    replay_rows = [] if args.profile_only else replay(masks, implementations, args, rng, recognition, np)
    finish_evaluation(args, modes, evaluate)
    comparison = compare(modes, replay_rows, aliases)
    write_report(args.output, {"metadata": info, "first_opencl_dispatch": first_gpu, "replay": replay_rows,
                               "recognition_summaries": {name: mode["summary"] for name, mode in modes.items()},
                               "comparison": comparison}, compact=True)
    print(f"Wrote {args.output}")
    if comparison and comparison["gpu_numpy_mismatches"]:
        parser.exit(1, "OpenCL parity failed. See gpu_numpy_mismatches in the report.\n")


if __name__ == "__main__":
    main()
