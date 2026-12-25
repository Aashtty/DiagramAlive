"""Vercel project API. Blob objects keep each job independent of function instances."""
from __future__ import annotations

import hmac
import io
import json
import logging
import os
import re
import time
from urllib.parse import quote

from PIL import Image
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route
from vercel.blob import sync as blob
from vercel.blob.errors import BlobError, BlobNotFoundError
from vercel.blob.models import BlobPrefix

from backend.recognition import InputError, ThinningBackendError, analyze, decode, use_native_ocr
from backend.server import FILE_LIMIT, FORMATS, GRAPH_LIMIT, SAVED_LIFETIME, validate_graph

PREFIX = "diagramalive/jobs/"
ID = re.compile(r"[a-f0-9]{32}")
HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
NOT_FOUND = "This project could not be found or has expired."
INTERRUPTED = "Recognition was interrupted. Retry the diagram or start with manual editing."


def respond(data, status=200):
    return JSONResponse(data, status_code=status, headers=HEADERS)


def failure(message, status):
    return respond({"error": message}, status)


def location(path):
    # Bypass the Blob CDN cache for mutable project state so polls and reopened
    # projects see updates made by another function invocation immediately.
    token = os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip()
    token_store = token.removeprefix("vercel_blob_rw_").partition("_")[0]
    store = (os.environ.get("BLOB_STORE_ID", "").strip() or token_store).removeprefix("store_")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", store):
        raise RuntimeError("A private Vercel Blob store is required.")
    return f"https://{store.lower()}.private.blob.vercel-storage.com/{quote(path)}?cache=0"


def read_json(path):
    try:
        return json.loads(blob.get_blob(location(path), access="private").body)
    except BlobNotFoundError:
        return None


def write_json(path, value):
    payload = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    blob.put_blob(path, payload, access="private", content_type="application/json", allow_overwrite=True)


def project(root):
    meta = read_json(root + "job.json")
    if meta and meta["expires"] <= time.time():
        saved = read_json(root + "saved.json")
        if saved:
            meta.update(saved)
    return meta


def analyze_project(root, meta):
    status_path = root + "status.json"
    if read_json(status_path):
        return respond({"ok": True})

    progress = {"status": "running", "stage": 0, "started": time.time()}
    try:
        # Creation without overwrite atomically claims the job across instances.
        blob.put_blob(status_path, json.dumps(progress).encode(), access="private", content_type="application/json")
    except BlobError:
        if read_json(status_path):
            return respond({"ok": True})
        raise

    def update(**changes):
        progress.update(changes)
        write_json(status_path, progress)

    source = f'/api/jobs/{meta["id"]}/image'

    def register(prepared):
        preview = io.BytesIO()
        Image.fromarray(prepared.image).save(preview, format="PNG")
        blob.put_blob(root + "registered.png", preview.getvalue(), access="private", content_type="image/png", allow_overwrite=True)
        height, width = prepared.gray.shape
        update(source=source, width=width, height=height)

    def stage(value):
        if value != progress["stage"]:
            update(stage=value)

    engine = use_native_ocr.set(True)
    try:
        if os.environ.get("DIAGRAMALIVE_THIN_BACKEND") == "opencl":
            from backend.thinning_remote import worker_settings

            worker_settings(require_https=True)
        original = blob.get_blob(root + "original." + meta["extension"], access="private").body
        if len(original) != meta["size"] or not 0 < len(original) <= FILE_LIMIT:
            raise InputError("The uploaded file is incomplete. Upload it again to continue.")
        filename = meta["filename"]
        title = re.sub(r"[-_]+", " ", filename.rsplit(".", 1)[0]).strip() or "Untitled flowchart"
        graph = analyze(decode(original, filename), title, source, stage, register)
        write_json(root + "detected.json", graph)
        update(status="done", stage=4)
    except (InputError, ThinningBackendError) as error:
        update(status="error", error=str(error))
    except BlobNotFoundError:
        update(status="error", error="The upload could not be found. Upload the diagram again to continue.")
    except Exception:
        logging.exception("Vercel diagram analysis failed")
        update(status="error", error="Analysis stopped before it could build this diagram. Try another image or add steps manually.")
    finally:
        use_native_ocr.reset(engine)
    return respond({"ok": True})


def job_status(root, meta):
    progress = read_json(root + "status.json") or {}
    view = {**meta, **progress}
    for name in ("extension", "size", "started"):
        view.pop(name, None)
    if view["status"] == "running" and time.time() - progress["started"] >= 180:
        view.update(status="error", error=INTERRUPTED)
    if view["status"] in ("done", "error"):
        view["graph"] = read_json(root + "corrected.json") or read_json(root + "detected.json")
    payload = json.dumps(view, ensure_ascii=False, allow_nan=False).encode()
    if len(payload) <= 4_000_000:
        return Response(payload, media_type="application/json", headers=HEADERS)
    chunks = (payload[start:start + 65536] for start in range(0, len(payload), 65536))
    return StreamingResponse(chunks, media_type="application/json", headers=HEADERS)


async def project_file(request, path, kind, filename=None):
    headers = dict(HEADERS)
    if filename:
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    try:
        metadata = await run_in_threadpool(blob.head_blob, path)
    except BlobNotFoundError:
        return failure("This project file is unavailable.", 404)
    if request.method == "HEAD":
        return Response(media_type=kind, headers={**headers, "Content-Length": str(metadata.size)})

    def chunks():
        with blob.stream_blob(location(path), access="private") as download:
            yield from download

    return StreamingResponse(chunks(), media_type=kind, headers=headers)


def save_file(root, meta, action, format, payload, staged):
    path = root + "staged/" + staged if staged else None
    if path:
        try:
            payload = blob.get_blob(path, access="private").body
        except BlobNotFoundError as error:
            raise InputError("The uploaded changes could not be found. Try saving again.") from error
    if not 0 < len(payload) <= GRAPH_LIMIT:
        raise InputError("Choose a non-empty file up to 5 MB.")
    if action in ("graph", "save"):
        try:
            raw = json.loads(payload, parse_constant=lambda _: None)
        except (ValueError, UnicodeError) as error:
            raise InputError("The corrected graph could not be read.") from error
        graph = validate_graph(raw, read_json(root + "status.json") or meta, meta["id"])
        write_json(root + "corrected.json", graph)
        if action == "save":
            write_json(root + "saved.json", {"expires": time.time() + SAVED_LIFETIME, "saved": True})
    else:
        blob.put_blob(root + "export." + format, payload, access="private", content_type=FORMATS[format], allow_overwrite=True)
    if path:
        try:
            blob.delete_blob(path)
        except BlobError:
            logging.warning("A staged upload will be removed by scheduled cleanup")
    return respond({"url": f'/?project={meta["id"]}'} if action == "save" else {"ok": True})


def cleanup():
    now = time.time()
    removed = 0
    for entry in blob.query_blob_entries(prefix=PREFIX):
        if not isinstance(entry, BlobPrefix):
            continue
        root = entry.prefix
        if not ID.fullmatch(root.removeprefix(PREFIX).rstrip("/")):
            continue
        meta = project(root)
        if meta and meta["expires"] < now - 600:
            # The grace period lets in-flight writes finish after access expires.
            files = [item.pathname for item in blob.query_blobs(prefix=root)]
        else:
            files = [item.pathname for item in blob.query_blobs(prefix=root + "staged/")
                     if item.uploaded_at.timestamp() < now - 3600]
        for start in range(0, len(files), 1000):
            blob.delete_blob(files[start:start + 1000])
        removed += len(files)
    return respond({"removed": removed})


async def dispatch(request):
    action = request.query_params.get("action")
    if action == "cleanup" and request.method == "GET":
        secret = os.environ.get("CRON_SECRET")
        if not secret or not hmac.compare_digest(request.headers.get("Authorization", "").encode(), f"Bearer {secret}".encode()):
            return failure("This action is unavailable.", 404)
        return await run_in_threadpool(cleanup)

    job_id = request.query_params.get("job", "")
    if not ID.fullmatch(job_id):
        return failure(NOT_FOUND, 404)
    root = f"{PREFIX}{job_id}/"
    meta = await run_in_threadpool(project, root)
    if not meta or meta["expires"] <= time.time():
        return failure(NOT_FOUND, 404)
    method = request.method
    if action == "run" and method == "POST":
        return await run_in_threadpool(analyze_project, root, meta)
    if action == "status" and method == "GET":
        return await run_in_threadpool(job_status, root, meta)
    if action in ("image", "original") and method in ("GET", "HEAD"):
        if action == "image":
            return await project_file(request, root + "registered.png", "image/png")
        filename = "original." + meta["extension"]
        return await project_file(request, root + filename, "application/octet-stream", filename)
    format = request.query_params.get("format")
    if ((action, method) in (("graph", "PUT"), ("save", "POST"))
            or (action, method) == ("export", "PUT") and format in FORMATS):
        staged = request.headers.get("X-DiagramAlive-Upload")
        if staged is not None and not ID.fullmatch(staged):
            raise InputError("The upload reference is invalid.")
        payload = b"" if staged else await request.body()
        return await run_in_threadpool(save_file, root, meta, action, format, payload, staged)
    return failure("This action is unavailable.", 404)


async def handle(request):
    try:
        return await dispatch(request)
    except InputError as error:
        return failure(str(error), 400)
    except Exception:
        logging.exception("Vercel project request failed")
        return failure("The recognition service could not complete the request. Try again in a moment.", 503)


app = Starlette(routes=[Route(path, handle, methods=["GET", "HEAD", "POST", "PUT"]) for path in ("/api/service", "/api/jobs/{path:path}", "/")])
