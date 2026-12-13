"""Computer-vision stages for printed and digital flowcharts."""
from __future__ import annotations

import csv
import heapq
import io
import math
import re
import statistics
import subprocess

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PIXELS = 24_000_000
MAX_SIDE = 8000
MAX_NODES = 110
Image.MAX_IMAGE_PIXELS = MAX_PIXELS
NEIGHBORS = ((1,0), (0,1), (-1,0), (0,-1), (1,1), (-1,1), (-1,-1), (1,-1))
TERMINAL_START = re.compile(r"\b(start|begin|entry|initiate|resume)\b", re.I)
TERMINAL_END = re.compile(r"\b(end|finish|complete|close|stop|exit|done|terminate)\b", re.I)


class InputError(ValueError):
    pass


@dataclass
class Prepared:
    image: np.ndarray
    gray: np.ndarray
    ink: np.ndarray
    angle: float


@dataclass
class Shape:
    contour: np.ndarray
    box: tuple[int, int, int, int]
    type: str
    confidence: float


def certainty(score, reason):
    return {"score": round(float(score), 2), "reason": reason}


def provenance(kind, evidence):
    return {"kind": kind, "evidence": evidence}


def box_record(box):
    return dict(zip(("x", "y", "width", "height"), map(int, box)))


def xywh(box):
    return tuple(box[key] for key in ("x", "y", "width", "height"))


def center(box):
    x, y, w, h = box
    return x+w/2, y+h/2


def notice(id, title, detail):
    return dict(id=id, kind="notice", title=title, detail=detail)


def decode(contents: bytes, filename: str) -> Image.Image:
    """Validate the encoded format and return one uncropped RGB page."""
    ext = filename.lower().rsplit(".", 1)[-1]
    if ext == "pdf" and contents.startswith(b"%PDF-"):
        import pymupdf
        try:
            with pymupdf.open(stream=contents, filetype="pdf") as pdf:
                if pdf.needs_pass or len(pdf) != 1:
                    raise InputError("Choose an unlocked, single-page PDF.")
                page = pdf[0]
                rect = page.rect
                if min(rect.width, rect.height) < 8 or max(rect.width, rect.height) > 15_000:
                    raise InputError("The PDF page dimensions are outside the supported range.")
                zoom = min(2.35, 2600 / max(rect.width, rect.height))
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        except (ValueError, RuntimeError) as error:
            if isinstance(error, InputError):
                raise
            raise InputError("The PDF page could not be opened.") from error
    if ext not in ("png", "jpg", "jpeg"):
        raise InputError("Choose a PNG, JPG, or single-page PDF.")
    try:
        with Image.open(io.BytesIO(contents), formats=["PNG", "JPEG"]) as image:
            if image.format != ("PNG" if ext == "png" else "JPEG"):
                raise InputError("The filename extension does not match the image format.")
            width, height = image.size
            if min(width, height) < 80 or max(width, height) > MAX_SIDE or width * height > MAX_PIXELS:
                raise InputError("Use an image of at least 80 pixels per side, up to 8,000 pixels per side and 24 megapixels.")
            oriented = ImageOps.exif_transpose(image)
            rgba = oriented.convert("RGBA")
            base = Image.new("RGBA", rgba.size, "white")
            base.alpha_composite(rgba)
            return base.convert("RGB")
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError) as error:
        raise InputError("The image is invalid or exceeds the supported dimensions.") from error


def binary(gray):
    smoothed = cv2.GaussianBlur(gray, (3,3), .62)
    if np.median(smoothed) < 105:
        smoothed = cv2.bitwise_not(smoothed)
    _, ink = cv2.threshold(smoothed, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    if np.mean(ink > 0) > .20:
        return cv2.adaptiveThreshold(smoothed, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                     cv2.THRESH_BINARY_INV, 39, 13)
    return ink


def straighten(image, ink):
    h,w = ink.shape
    lines = cv2.HoughLinesP(ink, 1, np.pi/360, 45, minLineLength=max(44, min(h,w)//11), maxLineGap=10)
    estimates = []
    for line in lines.reshape(-1,4) if lines is not None else []:
        x1,y1,x2,y2 = line
        angle = math.degrees(math.atan2(y2-y1,x2-x1))
        residual = (angle+45)%90-45
        if abs(residual) < 14:
            estimates.extend([residual] * max(1, round(math.hypot(x2-x1,y2-y1)/35)))
    angle = statistics.median(estimates) if estimates else 0
    if abs(angle) < .60 or sum(abs(item-angle)<1.8 for item in estimates)/len(estimates) < .57:
        return image, 0
    transform = cv2.getRotationMatrix2D((w/2,h/2), angle, 1)
    cosine,sine = abs(transform[0,0]),abs(transform[0,1])
    nw,nh = math.ceil(w*cosine+h*sine),math.ceil(w*sine+h*cosine)
    transform[0,2] += (nw-w)/2
    transform[1,2] += (nh-h)/2
    pad = 255 if np.median(image) > 105 else 0
    return cv2.warpAffine(image,transform,(nw,nh),flags=cv2.INTER_CUBIC,borderValue=(pad,pad,pad)), angle


def prepare(image, quarter_turn=0):
    image = np.asarray(image)
    if quarter_turn:
        image = np.rot90(image, quarter_turn).copy()
    height,width = image.shape[:2]
    scale = min(2.4, 1450/max(height,width))
    if max(height,width) < 970:
        scale = min(2.4, 1150 / max(height,width))
    working = cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_CUBIC if scale>1 else cv2.INTER_AREA)
    gray = cv2.cvtColor(working,cv2.COLOR_RGB2GRAY)
    working,angle = straighten(working,binary(gray))
    gray = cv2.cvtColor(working,cv2.COLOR_RGB2GRAY)
    return Prepared(working,gray,binary(gray),angle + quarter_turn*90)


def tesseract(image, psm=11):
    if np.median(image) < 100:
        image = cv2.bitwise_not(image)
    ok, payload = cv2.imencode(".png", image)
    if not ok:
        raise RuntimeError("The prepared image could not be read.")
    try:
        result = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng", "--psm", str(psm), "tsv"],
                                input=payload.tobytes(), capture_output=True, timeout=22, check=True)
    except FileNotFoundError as error:
        raise RuntimeError("Tesseract is missing. Install Tesseract with its English language data.") from error
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
        raise RuntimeError("OCR could not finish. Try a clearer image or use manual editing.") from error
    words = []
    for row in csv.DictReader(io.StringIO(result.stdout.decode(errors="replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not row.get("text", "").strip():
            continue
        text = row["text"].strip()
        if not any(char.isalnum() for char in text):
            continue
        try:
            box = tuple(int(row[key]) for key in ("left","top","width","height"))
            confidence = max(0, float(row["conf"])/100)
        except (ValueError, TypeError):
            continue
        words.append(dict(text=text, box=box, score=confidence, line=tuple(row[key] for key in ("block_num","par_num","line_num"))))
    return words


def read_words(prepared):
    ink = prepared.ink
    short = min(ink.shape)
    horizontal = cv2.morphologyEx(ink,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,(max(27,short//23),1)))
    vertical = cv2.morphologyEx(ink,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,(1,max(22,short//29))))
    cleaned = cv2.subtract(ink,cv2.dilate(cv2.bitwise_or(horizontal,vertical),np.ones((2,2),np.uint8)))
    return [word for word in tesseract(cv2.bitwise_not(cleaned))
            if not (re.fullmatch(r"v{1,3}",word["text"],re.I) and word["box"][2]<word["box"][3]*1.7)]


def find_shapes(prepared):
    ink = prepared.ink
    height,width = ink.shape
    closed = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((3,3), np.uint8))
    contours,_ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    shapes = []
    for contour in sorted(contours,key=cv2.contourArea,reverse=True):
        x,y,w,h = cv2.boundingRect(contour)
        if w < max(36,width*.036) or h < max(21,height*.026) or w/h > 11 or w/h < .53:
            continue
        if w > .87*width or h > .55*height or cv2.contourArea(contour) > width*height*.29:
            continue
        coverage = cv2.contourArea(contour)/(w*h)
        if coverage < .40:
            continue
        perimeter = cv2.arcLength(contour,True)
        polygon = cv2.approxPolyDP(contour,.019*perimeter,True)
        if not cv2.isContourConvex(polygon):
            continue
        midpoints = sum(.24 < (int(point[0])-x)/w < .76 or .25 < (int(point[1])-y)/h < .75 for point in polygon.reshape(-1,2))
        if .40 <= coverage < .65 and len(polygon) == 4 and midpoints >= 3:
            kind, confidence = "decision", .93
        elif coverage > .65 and 4 <= len(polygon) <= 12:
            ellipse = len(polygon) >= 6 and coverage < .96
            kind, confidence = ("terminal", .86) if ellipse else ("process", .92 if coverage > .88 else .76)
        else:
            continue
        box = (x,y,w,h)
        cx,cy = center(box)
        if any(cv2.pointPolygonTest(old.contour, (cx,cy), False) >= 0 for old in shapes):
            continue
        shapes.append(Shape(contour,box,kind,confidence))
        if len(shapes) >= MAX_NODES:
            break
    return sorted(shapes,key=lambda shape:(round(center(shape.box)[1]/22),center(shape.box)[0]))


def attach_words(prepared, words, shapes):
    used = set()
    nodes = []
    attempts = 0
    for index,shape in enumerate(shapes):
        x,y,w,h = shape.box
        inside = []
        for word_index,word in enumerate(words):
            if word_index not in used and cv2.pointPolygonTest(shape.contour,center(word["box"]),False) >= 0:
                inside.append(word)
                used.add(word_index)
        inside.sort(key=lambda word:(tuple(map(int,word["line"])),word["box"][0]))
        if inside:
            text = " ".join(word["text"] for word in inside)
            score = statistics.mean(word["score"] for word in inside)
        else:
            text,score = "Unreadable step",0
        kind = shape.type
        if (kind=="terminal" or score<.69) and attempts<18:
            attempts+=1
            interior=np.zeros((h,w),np.uint8)
            local=shape.contour-np.array((x,y),dtype=shape.contour.dtype)
            cv2.drawContours(interior,[local],-1,255,cv2.FILLED)
            erosion=max(4,round(min(h,w)*.055))
            interior=cv2.erode(interior,np.ones((erosion*2+1,)*2,np.uint8),borderType=cv2.BORDER_CONSTANT,borderValue=0)
            crop=prepared.gray[y:y+h,x:x+w]
            if np.median(prepared.gray)<105:
                crop=cv2.bitwise_not(crop)
            sharpened=cv2.addWeighted(crop,1.75,cv2.GaussianBlur(crop,(0,0),2.1),-.75,0)
            letters=np.where(interior>0,sharpened,255).astype(np.uint8)
            padded=cv2.copyMakeBorder(letters,12,12,12,12,cv2.BORDER_CONSTANT,value=255)
            alternative=tesseract(padded,6)
            if alternative:
                alternative_score=statistics.mean(word["score"] for word in alternative)
                if alternative_score > score:
                    text=" ".join(word["text"] for word in alternative)
                    score=alternative_score
        if kind == "terminal":
            if TERMINAL_END.search(text):
                kind = "end"
            elif TERMINAL_START.search(text) or index == 0:
                kind = "start"
            elif index == len(shapes)-1:
                kind = "end"
            else:
                kind = "unknown"
        elif kind == "process":
            if re.fullmatch(r"start|begin",text,re.I):
                kind = "start"
            elif re.fullmatch(r"end|finish|stop|done",text,re.I):
                kind = "end"
        nodes.append(dict(id=f"n{index+1}", type=kind, text=text, box=box_record(shape.box),
                          confidence=certainty(shape.confidence if kind != "unknown" else .56,"Enclosed contour geometry"),
                          ocrConfidence=certainty(score,"Tesseract word confidence"), history=[],
                          provenance=provenance("detected","OpenCV contour and text inside it")))
    leftover = [word for i,word in enumerate(words) if i not in used]
    return nodes,leftover


def thin(mask):
    """Zhang–Suen thinning. Endpoints and connected crossings survive thinning."""
    ximgproc = getattr(cv2, "ximgproc", None)
    if ximgproc is not None and hasattr(ximgproc,"thinning"):
        return ximgproc.thinning(mask)
    data = np.pad((mask>0).astype(np.uint8),1)
    for _ in range(45):
        changed = False
        for step in (0,1):
            p = [data[:-2,1:-1],data[:-2,2:],data[1:-1,2:],data[2:,2:],
                 data[2:,1:-1],data[2:,:-2],data[1:-1,:-2],data[:-2,:-2]]
            transitions = sum((a==0)&(b==1) for a,b in zip(p,p[1:]+p[:1]))
            count = sum(p)
            a,b,c = (p[0],p[2],p[4]) if not step else (p[0],p[2],p[6])
            d,e,f = (p[2],p[4],p[6]) if not step else (p[0],p[4],p[6])
            interior = data[1:-1,1:-1]
            kill = (interior>0)&(transitions==1)&(count>=2)&(count<=6)&((a*b*c)==0)&((d*e*f)==0)
            if np.any(kill):
                interior[kill] = 0
                changed = True
        if not changed:
            break
    return data[1:-1,1:-1] * 255


def pixels(mask):
    return set(zip(*[array.tolist() for array in np.where(mask>0)[::-1]]))


def adjacent(point, population):
    x,y = point
    for dx,dy in NEIGHBORS:
        neighbor=x+dx,y+dy
        if neighbor not in population:
            continue
        if dx and dy and ((x+dx,y) in population or (x,y+dy) in population):
            continue
        yield neighbor


def distance(a,b):
    return math.hypot(a[0]-b[0],a[1]-b[1])


def dot(a,b):
    return a[0]*b[0]+a[1]*b[1]


def vector(a,b):
    size = distance(a,b)
    return ((b[0]-a[0])/size,(b[1]-a[1])/size) if size else (0,0)


def tip_direction(point, population, length):
    current, last = point, None
    for _ in range(length):
        next_steps = [item for item in adjacent(current,population) if item != last]
        if len(next_steps) != 1:
            break
        last,current = current,next_steps[0]
    return vector(current,point)


def point_near_box(point, box, padding):
    x,y,w,h = box
    return x-padding <= point[0] <= x+w+padding and y-padding <= point[1] <= y+h+padding


def connector_mask(prepared, shapes, leftovers):
    mask=prepared.ink.copy()
    stencil=np.zeros_like(mask)
    for shape in shapes:
        cv2.drawContours(stencil,[shape.contour],-1,255,cv2.FILLED)
    scale=max(.6,min(mask.shape)/1050)
    stencil=cv2.dilate(stencil,np.ones((max(7,round(12*scale)|1),)*2,np.uint8))
    mask[stencil>0]=0
    for word in leftovers:
        x,y,w,h=word["box"]
        if word["score"]<.44 or (len(word["text"])==1 and word["text"].upper() not in ("Y","N")):
            continue
        if any(point_near_box(center(word["box"]),shape.box,15*scale)
               and abs(cv2.pointPolygonTest(shape.contour,center(word["box"]),True))<14*scale for shape in shapes):
            continue
        mask[max(0,y-2):y+h+2,max(0,x-2):x+w+2]=0
    return mask,scale


def bridge_gaps(mask, network, shapes, words, scale):
    endpoints=[point for point in network if sum(1 for _ in adjacent(point,network)) == 1]
    tips=[(point,tip_direction(point,network,max(4,round(10*scale)))) for point in endpoints]
    if len(tips)>800:
        return []
    possible=[]
    for i,(a,u) in enumerate(tips):
        for b,v in tips[i+1:]:
            gap=distance(a,b)
            if not 2*scale < gap < 90*scale:
                continue
            ab=vector(a,b)
            if dot(u,ab)<.92 or dot(v,ab)>-.92:
                continue
            middle = ((a[0]+b[0])/2,(a[1]+b[1])/2)
            label_gap = any(point_near_box(middle,word["box"],9*scale) for word in words)
            if gap > (90 if label_gap else 15)*scale:
                continue
            if any(point_near_box(middle, shape.box,0) and cv2.pointPolygonTest(shape.contour,middle,False)>=0 for shape in shapes):
                continue
            possible.append((gap,a,b))
    used=set()
    links=[]
    for _,a,b in sorted(possible):
        if a in used or b in used:
            continue
        used.update((a,b))
        links.append((a,b))
        cv2.line(mask,a,b,255,1)
    return links


def components(network):
    todo=set(network)
    while todo:
        origin=todo.pop()
        component={origin}
        queue=[origin]
        for point in queue:
            for neighbor in adjacent(point,network):
                if neighbor in todo:
                    todo.remove(neighbor)
                    component.add(neighbor)
                    queue.append(neighbor)
        if len(component)>=11:
            yield component


def ports_for(component, shapes, padding):
    ports=[]
    for index,shape in enumerate(shapes):
        near={point:abs(cv2.pointPolygonTest(shape.contour,point,True)) for point in component
              if point_near_box(point,shape.box,padding)}
        pool={point for point,error in near.items() if error < padding}
        while pool:
            initial=pool.pop()
            cluster=[initial]
            for point in cluster:
                for next_point in adjacent(point,component):
                    if next_point in pool:
                        pool.remove(next_point)
                        cluster.append(next_point)
            if len(cluster)<2 and near[initial]>padding*.54:
                continue
            best=min(cluster,key=lambda point:(near[point], point))
            if any(other[0]==index and distance(other[1],best)<padding*2 for other in ports):
                continue
            ports.append((index,best,near[best]))
    return ports


def paths(component, point, goals):
    """Shortest skeleton paths with a turn penalty at junctions."""
    costs={(point,None):0.}
    trail={}
    found={}
    heap=[(0.,point,(-9,-9))]
    while heap and len(found)<len(goals):
        cost,current,previous=heapq.heappop(heap)
        previous=None if previous==(-9,-9) else previous
        state=(current,previous)
        if cost > costs[state]:
            continue
        if current in goals and current not in found:
            reverse=[current]
            cursor=state
            while cursor in trail:
                cursor=trail[cursor]
                reverse.append(cursor[0])
            found[current]=(cost,reverse[::-1])
            continue
        options=list(adjacent(current,component))
        for following in options:
            if following==previous:
                continue
            extra=distance(current,following)
            if previous is not None and len(options)>2:
                turn=(1-dot(vector(previous,current),vector(current,following)))
                extra += 18*turn
            visit=(following,current)
            if cost+extra<costs.get(visit,math.inf):
                costs[visit]=cost+extra
                trail[visit]=state
                heapq.heappush(heap,(cost+extra,following,current))
    return found


def head_strength(raw_mask, point, interior, scale):
    """Look for ink flaring to both sides behind a connector endpoint."""
    ux,uy=vector(interior,point)
    if not (ux or uy):
        return 0
    x,y=point
    extent=round(max(12,26*scale))
    votes=[0,0]
    h,w=raw_mask.shape
    for along in np.arange(1.5*scale,extent,max(1.,1.5*scale)):
        flare=max(2.6*scale,along*.27)
        if flare>10*scale:
            break
        for index,sign in enumerate((-1,1)):
            for sideways in (flare,flare+scale,flare+2*scale):
                qx=round(x-along*ux-sign*sideways*uy)
                qy=round(y-along*uy+sign*sideways*ux)
                if 0<=qx<w and 0<=qy<h and raw_mask[qy,qx]:
                    votes[index]+=1
                    break
    return min(votes)


def on_segment(point, a, b):
    ab = (b[0]-a[0],b[1]-a[1])
    length = dot(ab,ab)
    ratio = min(1,max(0,dot((point[0]-a[0],point[1]-a[1]),ab)/length)) if length else 0
    return a[0]+ratio*ab[0],a[1]+ratio*ab[1]


def point_distance(points, box):
    point=center(box)
    return min((distance(point,on_segment(point,a,b)) for a,b in zip(points,points[1:])),default=math.inf)


def simplify(points,scale):
    if len(points)<3:
        return [list(p) for p in points]
    output=cv2.approxPolyDP(np.array(points,dtype=np.int32),max(1.6,2.6*scale),False)
    return [[int(x),int(y)] for [x,y] in output.reshape(-1,2)]


def closest_boundary(point,shape):
    coordinates=[tuple(map(int,p)) for p in shape.contour.reshape(-1,2)]
    candidates=(on_segment(point,a,b) for a,b in zip(coordinates,coordinates[1:]+coordinates[:1]))
    closest=min(candidates,key=lambda p:distance(point,p))
    return [round(value) for value in closest]


def make_connector(edge_id,a,b,path,strength,directional,nodes,shapes,scale,uncertain_reason=None):
    source=nodes[a]["id"] if a is not None else None
    target=nodes[b]["id"] if b is not None else None
    geometry=simplify(path,scale)
    if a is not None:
        geometry[0]=closest_boundary(geometry[0],shapes[a])
    if b is not None:
        geometry[-1]=closest_boundary(geometry[-1],shapes[b])
    good=directional and a is not None and b is not None and uncertain_reason is None
    reason=uncertain_reason or ("Arrowhead and node contacts agree" if good else "A line connects these areas, but its arrowhead does not clearly establish a direction.")
    return dict(id=edge_id,source=source,target=target,direction="forward" if good else "unknown",
                geometry=geometry,confidence=certainty(min(.95,.77+strength*.021) if good else .52,reason),
                provenance=provenance("inferred","Skeleton path between detected boundaries; direction based on endpoint ink."),
                history=[],uncertain=not good)


def route_penalty(path,scale):
    reduced=simplify(path,scale)
    corners=sum(1-max(-1,min(1,dot(vector(a,b),vector(b,c)))) for a,b,c in zip(reduced,reduced[1:],reduced[2:]))
    return corners * 32*scale


def connectors(prepared,shapes,nodes,words):
    if not shapes:
        return [],words
    mask,scale=connector_mask(prepared,shapes,words)
    head_ink=connector_mask(prepared,shapes,[])[0]
    skeleton=thin(cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8)))
    network=pixels(skeleton)
    bridges=bridge_gaps(skeleton,network,shapes,words,scale)
    if bridges:
        network=pixels(skeleton)
    edges=[]
    seen=set()
    padding=max(7,round(15*scale))
    for component in sorted(components(network),key=lambda points:min(points)):
        ports=ports_for(component,shapes,padding)
        if not ports or len(ports)>25 or len(component)>20_000:
            continue
        points={point:index for index,point,_ in ports}
        pairings=[]
        for index,a,_ in ports:
            for b,(cost,path) in paths(component,a,set(points)-{a}).items():
                other=points[b]
                if len(path)<max(10,14*scale) or (index==other and len(path)<60*scale):
                    continue
                k=min(len(path)-1,max(6,round(20*scale)))
                strength=head_strength(head_ink,b,path[-1-k],scale)
                back=head_strength(head_ink,a,path[k],scale)
                score=cost*.3 + max(0,cost-distance(a,b))*.42 + route_penalty(path,scale)*1.9
                pairings.append((strength,back,score,index,other,path))
        headed=[item for item in pairings if item[0]>=2 and item[0]>item[1]]
        employed=set()
        for i,_,_ in ports:
            choices=sorted((item for item in headed if item[3]==i),key=lambda item:(item[2]-12*item[0],item[4]))
            if not choices:
                continue
            strength,_,cost,a,b,path=choices[0]
            uncertain = "Several arrowheads could belong to this stroke. Check the target at the crossing." if len(choices)>1 and choices[1][2]-cost<max(19,cost*.15) else None
            if (a,b) not in seen:
                item=make_connector(f"e{len(edges)+1}",a,b,path,strength,True,nodes,shapes,scale,uncertain)
                if uncertain:
                    item["candidates"]=list(dict.fromkeys(nodes[choice[4]]["id"] for choice in choices if choice[4]!=b))[:3]
                edges.append(item)
                seen.add((a,b))
                employed.update((a,b))
        if not headed:
            for _,_,_,a,b,path in sorted(pairings,key=lambda item:(item[2],item[3],item[4])):
                if (a,b) in seen or (b,a) in seen or a in employed or b in employed:
                    continue
                if nodes[a]["type"]==nodes[b]["type"] and nodes[a]["type"] in ("start","end"):
                    continue
                if nodes[b]["type"]=="start" or nodes[a]["type"]=="end" or a>b and nodes[b]["type"]!="end" and nodes[a]["type"]!="start":
                    a,b,path=b,a,path[::-1]
                edges.append(make_connector(f"e{len(edges)+1}",a,b,path,0,False,nodes,shapes,scale))
                seen.add((a,b))
                employed.update((a,b))
        if len(ports)==1:
            a,point,_=ports[0]
            tips=[tip for tip in component if sum(1 for _ in adjacent(tip,component))==1 and distance(tip,point)>32*scale
                  and cv2.pointPolygonTest(shapes[a].contour,tip,True)<-27*scale]
            if tips:
                tip=max(tips,key=lambda p:distance(p,point))
                result=paths(component,point,{tip}).get(tip)
                if result and (a,None) not in seen:
                    _,path=result
                    item=make_connector(f"e{len(edges)+1}",a,None,path,0,False,nodes,shapes,scale,
                                         "This stroke ends away from a detected step. Choose its target or remove it.")
                    near=sorted((distance(tip,center(shape.box)),i) for i,shape in enumerate(shapes) if i!=a)
                    item["candidates"]=[nodes[i]["id"] for d,i in near[:2] if d<max(100,250*scale)]
                    edges.append(item)
                    seen.add((a,None))
    remaining=[]
    for word in words:
        if (len(word["text"])==1 and word["text"].upper() not in ("Y","N")) or word["score"]<.38:
            remaining.append(word)
            continue
        candidates=[(point_distance(edge["geometry"],word["box"]),edge) for edge in edges if not edge.get("label")]
        if not candidates:
            remaining.append(word)
            continue
        separation,edge=min(candidates,key=lambda item:item[0])
        shape_type=next((node["type"] for node in nodes if node["id"]==edge["source"]),None)
        if separation < (86 if shape_type=="decision" else 24)*scale and (len(word["text"])<16 or shape_type=="decision"):
            edge["label"]=dict(text=word["text"],box=box_record(word["box"]),
                               confidence=certainty(word["score"],"Nearby OCR text"),
                               provenance=provenance("inferred","Text positioned along detected connector"))
        else:
            remaining.append(word)
    return edges,remaining


def build_graph(title,source,prepared,nodes,edges,words,isolated):
    h,w=prepared.gray.shape
    observations=[dict(text=word["text"],box=box_record(word["box"]),confidence=certainty(word["score"],"Tesseract OCR"),
                       provenance=provenance("detected","Word bounding box on the registered source image")) for word in words]
    notices=[]
    if not nodes:
        notices.append(notice("unsupported","No supported flowchart shapes found",
                              "Text may still have been read. Use the original as a reference and add steps and connections manually. This release supports printed or digital flowcharts."))
    if isolated:
        examples=", ".join(f'“{word["text"]}”' for word in isolated[:5])
        notices.append(notice("isolated-text","Check unattached text",
                              f"{examples} could not be assigned to a step or connection. Inspect the original and attach it where appropriate."))
    parents={node["id"]:node["id"] for node in nodes}

    def root(value):
        while parents[value]!=value:
            value=parents[value]
        return value

    for edge in edges:
        if edge["source"] in parents and edge["target"] in parents and not edge["uncertain"]:
            parents[root(edge["source"])]=root(edge["target"])
    groups={root(id) for id in parents}
    if len(groups)>1:
        notices.append(notice("components","Check disconnected parts",
                              f"The confirmed connections form {len(groups)} separate groups. Look for a missing connection or confirm they are separate processes."))
    return dict(title=title,source=source,width=w,height=h,nodes=nodes,edges=edges,observations=observations,
                notices=notices,confirmed=[],reviewed=False,
                preparation=dict(rotationDegrees=round(prepared.angle,2),preservesFullImage=True))


def analyze(image,title,source,stage=lambda _stage:None,source_ready=lambda _prep:None):
    stage(0)
    prepared=prepare(image)
    source_ready(prepared)
    words=read_words(prepared)
    good=lambda values:sum(word["score"]>.68 for word in values)
    if len(words)<2 or good(words)<max(2,len(words)*.38):
        def orientation_evidence(preview, tokens):
            shapes=find_shapes(preview)
            readable=sum(word["score"]>.72 and any(cv2.pointPolygonTest(shape.contour,center(word["box"]),False)>=0
                                                  for shape in shapes) for word in tokens)
            return len(shapes),readable

        base_shapes,base_readable=orientation_evidence(prepared,words)
        alternatives=[]
        for turn in (1,3,2):
            alternative=prepare(image,turn)
            alternative_words=read_words(alternative)
            shape_count,readable=orientation_evidence(alternative,alternative_words)
            if shape_count>=max(2,base_shapes*.85) and readable>=max(4,base_readable*1.75+1):
                alternatives.append((readable,alternative,alternative_words))
        if alternatives:
            _,prepared,words=max(alternatives,key=lambda result:result[0])
            source_ready(prepared)
    stage(1)
    shapes=find_shapes(prepared)
    nodes,leftovers=attach_words(prepared,words,shapes)
    stage(2)
    edges,isolated=connectors(prepared,shapes,nodes,leftovers)
    stage(3)
    for node,shape in zip(nodes,shapes):
        ins=any(edge["target"]==node["id"] and not edge["uncertain"] for edge in edges)
        outs=any(edge["source"]==node["id"] and not edge["uncertain"] for edge in edges)
        if shape.type=="terminal" and node["type"] in ("start","unknown") and ins and not outs and not re.fullmatch(r"start|begin",node["text"],re.I):
            node.update(type="end",confidence=certainty(.76,"Rounded terminal with incoming connections and no confirmed exit"),
                        provenance=provenance("inferred","Terminal shape, OCR text, and confirmed connector direction"))
    return build_graph(title,source,prepared,nodes,edges,words,isolated)
