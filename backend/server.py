"""Guest analysis jobs, temporary project storage, and an optional static web server."""
from __future__ import annotations

import io
import json
import logging
import mimetypes
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from PIL import Image

from .recognition import InputError, ThinningBackendError, analyze, decode

ROOT = Path(os.environ.get("DIAGRAMALIVE_DATA", Path(tempfile.gettempdir()) / "diagramalive-projects")).resolve()
STATIC = Path(__file__).resolve().parents[1] / "dist"
FILE_LIMIT = 30 * 1024 * 1024
GRAPH_LIMIT = 5 * 1024 * 1024
MAX_PENDING = 12
GUEST_LIFETIME = 24 * 3600
SAVED_LIFETIME = 30 * GUEST_LIFETIME
JOB_PATTERN = re.compile(r"^/api/jobs/([a-f0-9]{32})(?:/(.*))?$")
FORMATS = {"html": "text/html", "json": "application/json", "svg": "image/svg+xml", "txt": "text/plain"}
lock = threading.RLock()
pool = ThreadPoolExecutor(max_workers=max(1, min(2, os.cpu_count() or 1)))
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def atomically(path, payload):
    temp = path.with_name("." + path.name + "." + uuid.uuid4().hex)
    try:
        temp.write_bytes(payload)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def read_json(path):
    return json.loads(path.read_text()) if path.is_file() else None


def write_json(path, value):
    atomically(path, json.dumps(value, ensure_ascii=False, allow_nan=False).encode())


def update(project, **changes):
    with lock:
        meta = read_json(project / "job.json")
        meta.update(changes)
        write_json(project / "job.json", meta)
        return meta


def expire():
    now = time.time()
    with lock:
        for project in ROOT.iterdir():
            if not project.is_dir() or not re.fullmatch(r"[a-f0-9]{32}",project.name):
                continue
            meta = read_json(project / "job.json")
            if meta and meta["expires"] <= now:
                shutil.rmtree(project)


def cleanup_loop():
    while True:
        time.sleep(300)
        try:
            expire()
        except (OSError,ValueError):
            logging.exception("Guest cleanup failed")


def analyze_project(project, title, filename, extension):
    source = f"/api/jobs/{project.name}/image"

    def register(prepared):
        png = io.BytesIO()
        Image.fromarray(prepared.image).save(png, format="PNG")
        atomically(project / "registered.png", png.getvalue())
        height, width = prepared.gray.shape
        update(project, source=source,width=width,height=height)

    try:
        image=decode((project/("original."+extension)).read_bytes(),filename)
        graph = analyze(image,title,source,lambda value:update(project,status="running",stage=value),register)
        with lock:
            write_json(project / "detected.json",graph)
            update(project,status="done",stage=4)
    except (InputError, ThinningBackendError) as error:
        update(project,status="error",error=str(error))
    except Exception as error:
        logging.exception("Diagram analysis failed")
        message = str(error) if type(error) is RuntimeError else "Analysis stopped before it could build this diagram. Try another image or add steps manually."
        update(project,status="error",error=message)


def numeric(value):
    return type(value) in (int,float) and -100_000 <= value <= 100_000


def validate_graph(value, meta, project_id):
    if not isinstance(value,dict) or not isinstance(value.get("title"),str) or len(value["title"])>240:
        raise InputError("The corrected graph title is invalid.")
    if not (numeric(value.get("width")) and numeric(value.get("height")) and value["width"]>0 and value["height"]>0):
        raise InputError("The corrected graph dimensions are invalid.")
    if meta.get("width") and (value["width"],value["height"]) != (meta["width"],meta["height"]):
        raise InputError("The graph dimensions must match the registered original.")
    if not all(isinstance(value.get(key),list) for key in ("nodes","edges","observations","notices","confirmed")):
        raise InputError("The corrected graph is missing a required list.")
    if len(value["nodes"])>500 or len(value["edges"])>2000:
        raise InputError("The corrected graph exceeds the supported size.")
    ids=set()
    for node in value["nodes"]:
        if not isinstance(node,dict) or not isinstance(node.get("id"),str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",node["id"]) or node["id"] in ids:
            raise InputError("A step has an invalid identifier.")
        if not isinstance(node.get("text"),str) or node.get("type") not in ("start","process","decision","end","unknown"):
            raise InputError("A step has an invalid label or type.")
        box=node.get("box")
        if not isinstance(box,dict) or not all(numeric(box.get(key)) for key in ("x","y","width","height")):
            raise InputError("A step is missing valid image coordinates.")
        ids.add(node["id"])
    annotations=value.get("annotations",[])
    if not isinstance(annotations,list) or len(annotations)>500:
        raise InputError("The annotation list is invalid.")
    for annotation in annotations:
        if not isinstance(annotation,dict) or not isinstance(annotation.get("id"),str) or not isinstance(annotation.get("text"),str) or annotation.get("kind") not in ("note","lane"):
            raise InputError("An annotation is missing its text or type.")
        box=annotation.get("box")
        if not isinstance(box,dict) or not all(numeric(box.get(key)) for key in ("x","y","width","height")):
            raise InputError("An annotation needs valid source coordinates.")
    edge_ids=set()
    for edge in value["edges"]:
        if not isinstance(edge,dict) or not isinstance(edge.get("id"),str) or edge["id"] in edge_ids or edge.get("direction") not in ("unknown","forward"):
            raise InputError("A connection has an invalid identifier or direction.")
        for endpoint in ("source","target"):
            identifier=edge.get(endpoint)
            if identifier is not None and (not isinstance(identifier,str) or identifier not in ids):
                raise InputError("A connection refers to an unknown step.")
        geometry=edge.get("geometry")
        if not isinstance(geometry,list) or any(not isinstance(point,list) or len(point)!=2 or not all(map(numeric,point)) for point in geometry):
            raise InputError("A connection is missing valid coordinates.")
        edge_ids.add(edge["id"])
    value["source"] = meta.get("source",f"/api/jobs/{project_id}/image")
    value["reviewed"] = value.get("reviewed") is True
    return value


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def get_request(self):
        socket,address = super().get_request()
        socket.settimeout(20)
        return socket,address


class Handler(BaseHTTPRequestHandler):
    server_version = "DiagramAlive"

    def log_message(self, _pattern, *_args):
        # Capability URLs are bearer credentials. Keep them out of access logs.
        return

    def reply(self,status,payload,kind="application/json",headers=None):
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(payload)))
        self.send_header("X-Content-Type-Options","nosniff")
        if self.path.startswith("/api/"):
            self.send_header("Cache-Control","no-store")
        for name,value in (headers or {}).items():
            self.send_header(name,value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def json(self,status,value):
        self.reply(status,json.dumps(value,ensure_ascii=False,allow_nan=False).encode())

    def error(self,status,message):
        self.json(status,{"error":message})

    def body(self,limit):
        try:
            length=int(self.headers.get("Content-Length","0"))
        except ValueError as error:
            raise InputError("The request length is invalid.") from error
        if length < 1 or length > limit:
            raise InputError(f"Choose a non-empty file below {limit // (1024 * 1024)} MB.")
        payload=self.rfile.read(length)
        if len(payload)!=length:
            raise InputError("The upload ended before the entire file was received.")
        return payload

    def graph_body(self, meta, project):
        try:
            raw = json.loads(self.body(GRAPH_LIMIT),parse_constant=lambda _value:None)
        except (ValueError,UnicodeError) as error:
            raise InputError("The corrected graph could not be read.") from error
        return validate_graph(raw,meta,project.name)

    def project(self, path):
        match=JOB_PATTERN.fullmatch(path)
        if not match:
            return None,None,None
        project=ROOT / match[1]
        meta=read_json(project/"job.json")
        if not meta or meta["expires"]<=time.time():
            return None,None,None
        return project,meta,match[2]

    def do_GET(self):
        path=urlsplit(self.path).path
        if not path.startswith("/api/"):
            self.static(path)
            return
        with lock:
            project,meta,action=self.project(path)
            if not project:
                self.error(404,"This project could not be found or has expired.")
                return
            if not action:
                view={key:value for key,value in meta.items() if key not in ("extension",)}
                if meta["status"] in ("done","error"):
                    view["graph"]=read_json(project/"corrected.json") or read_json(project/"detected.json")
                self.json(200,view)
                return
            if action=="image":
                file=project/"registered.png"
                if file.is_file():
                    self.reply(200,file.read_bytes(),"image/png")
                    return
            if action=="original":
                ext=meta["extension"]
                file=project/("original."+ext)
                if file.is_file():
                    self.reply(200,file.read_bytes(),"application/octet-stream",{"Content-Disposition":f'attachment; filename="original.{ext}"'})
                    return
            self.error(404,"This project file is unavailable.")

    do_HEAD=do_GET

    def do_POST(self):
        self.mutate()

    def do_PUT(self):
        self.mutate()

    def mutate(self):
        parts=urlsplit(self.path)
        try:
            if parts.path=="/api/jobs" and self.command=="POST":
                self.create(parts)
                return
            with lock:
                project,meta,action=self.project(parts.path)
            if not project:
                self.error(404,"This project could not be found or has expired.")
                return
            if action in ("graph","save") and self.command==("PUT" if action=="graph" else "POST"):
                graph=self.graph_body(meta,project)
                with lock:
                    if not project.is_dir():
                        self.error(404,"This project has expired.")
                        return
                    write_json(project/"corrected.json",graph)
                    if action=="save":
                        update(project,expires=time.time()+SAVED_LIFETIME,saved=True)
                self.json(200,{"url":f"/?project={project.name}"} if action=="save" else {"ok":True})
                return
            if action and action.startswith("exports/") and self.command=="PUT":
                extension=action.split("/",1)[1]
                if extension in FORMATS:
                    payload=self.body(GRAPH_LIMIT)
                    with lock:
                        if not project.is_dir():
                            self.error(404,"This project has expired.")
                            return
                        atomically(project/("export."+extension),payload)
                    self.json(200,{"ok":True})
                    return
            self.error(404,"This action is unavailable.")
        except InputError as error:
            self.error(400,str(error))
        except (OSError,ValueError):
            logging.exception("Guest project request failed")
            self.error(500,"The recognition service could not complete the request.")

    def create(self,parts):
        name=parse_qs(parts.query).get("name",[""])[0][:240]
        if "." not in name:
            raise InputError("The diagram needs a PNG, JPG, WebP, or PDF filename.")
        contents=self.body(FILE_LIMIT)
        extension=name.lower().rsplit(".",1)[-1]
        if extension not in ("png","jpg","jpeg","webp","pdf"):
            raise InputError("Choose a PNG, JPG, WebP, or single-page PDF.")
        filename="".join(char for char in name if char.isprintable()).replace("\\","/").rsplit("/",1)[-1]
        title=re.sub(r"[-_]+"," ",filename.rsplit(".",1)[0]).strip() or "Untitled flowchart"
        with lock:
            pending=sum(1 for path in ROOT.glob("*/job.json")
                        if (read_json(path) or {}).get("status") in ("pending","running"))
            if pending>=MAX_PENDING:
                self.error(503,"The recognition queue is full. Try again in a moment.")
                return
            id=uuid.uuid4().hex
            project=ROOT/id
            project.mkdir(mode=0o700)
            atomically(project/("original."+extension),contents)
            meta=dict(id=id,status="pending",stage=0,expires=time.time()+GUEST_LIFETIME,saved=False,
                      extension=extension,filename=filename)
            write_json(project/"job.json",meta)
        pool.submit(analyze_project,project,title,filename,extension)
        self.json(202,{key:value for key,value in meta.items() if key!="extension"})

    def static(self,path):
        file=(STATIC / unquote(path).lstrip("/")).resolve()
        if not file.is_relative_to(STATIC.resolve()):
            self.error(404,"This page could not be found.")
            return
        if path=="/":
            file=STATIC/"index.html"
        if file.is_file():
            self.reply(200,file.read_bytes(),mimetypes.guess_type(file)[0] or "application/octet-stream")
        else:
            self.error(404,"This page could not be found. Build the web app or use the Vite development server.")


def main():
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    expire()
    with lock:
        for path in ROOT.glob("*/job.json"):
            meta=read_json(path)
            if meta and meta.get("status") in ("pending","running"):
                update(path.parent,status="error",error="Recognition was interrupted. Retry the diagram to continue.")
    threading.Thread(target=cleanup_loop,daemon=True).start()
    port=int(os.environ.get("DIAGRAMALIVE_PORT","8000"))
    with Server((os.environ.get("DIAGRAMALIVE_HOST","127.0.0.1"),port),Handler) as server:
        logging.info("DiagramAlive service is listening on port %d",port)
        server.serve_forever()


if __name__=="__main__":
    main()
