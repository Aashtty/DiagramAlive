"""Computer-vision stages for printed and digital flowcharts."""
from __future__ import annotations

import csv
import heapq
import io
import math
import os
import re
import statistics
import subprocess
from collections import defaultdict
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PIXELS = 48_000_000
MAX_SIDE = 12000
MAX_NODES = 480
THIN_MAX_ITERATIONS = 45
WORK_PIXELS = 6_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS
NEIGHBORS = ((1,0), (0,1), (-1,0), (0,-1), (1,1), (-1,1), (-1,-1), (1,-1))
TERMINAL_START = re.compile(r"\b(start|begin|entry|initiate|resume)\b", re.I)
TERMINAL_END = re.compile(r"\b(end|finish|complete|close|stop|exit|done|terminate)\b", re.I)
use_native_ocr = ContextVar("use_native_ocr", default=False)
TESSDATA = Path(__file__).resolve().parent / "tessdata"
TSV_HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


class InputError(ValueError):
    pass


class ThinningBackendError(RuntimeError):
    pass


@dataclass
class Prepared:
    image: np.ndarray
    gray: np.ndarray
    ink: np.ndarray
    angle: float
    scale: float = 1.0


@dataclass
class Shape:
    contour: np.ndarray
    box: tuple[int, int, int, int]
    type: str
    confidence: float
    symbol: str | None = None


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
                zoom = min(3, 6000 / max(rect.width, rect.height), math.sqrt(13_000_000 / (rect.width * rect.height)))
                matrix=pymupdf.Matrix(zoom,zoom)
                pixmap=page.get_pixmap(matrix=matrix,alpha=False)
                image=Image.frombytes("RGB",(pixmap.width,pixmap.height),pixmap.samples)
                words=[]
                for x0,y0,x1,y1,text,block,line,_ in page.get_text("words"):
                    if not text.strip() or "�" in text:
                        continue
                    bounds=pymupdf.Rect(x0,y0,x1,y1) * page.rotation_matrix * matrix
                    x=max(0,round(bounds.x0-pixmap.x))
                    y=max(0,round(bounds.y0-pixmap.y))
                    w=min(image.width,round(bounds.x1-pixmap.x))-x
                    h=min(image.height,round(bounds.y1-pixmap.y))-y
                    if w>0 and h>0:
                        words.append(dict(text=text,box=(x,y,w,h),score=.99,line=(block,0,line),native=True))
                image.info["flow_words"]=words
                return image
        except (ValueError, RuntimeError) as error:
            if isinstance(error, InputError):
                raise
            raise InputError("The PDF page could not be opened.") from error
    formats = {"png": "PNG", "jpg": "JPEG", "jpeg": "JPEG", "webp": "WEBP"}
    if ext not in formats:
        raise InputError("Choose a PNG, JPG, WebP, or single-page PDF.")
    try:
        with Image.open(io.BytesIO(contents), formats=list(set(formats.values()))) as image:
            if image.format != formats[ext]:
                raise InputError("The filename extension does not match the image format.")
            if getattr(image, "n_frames", 1) != 1:
                raise InputError("Choose a still image or a single-page PDF.")
            width, height = image.size
            if min(width, height) < 48 or max(width, height) > MAX_SIDE or width * height > MAX_PIXELS:
                raise InputError("Use an image of at least 48 pixels per side, up to 12,000 pixels per side and 48 megapixels.")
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
    ih,iw = ink.shape
    h,w = image.shape[:2]
    lines = cv2.HoughLinesP(ink, 1, np.pi/360, 45, minLineLength=max(44, min(ih,iw)//11), maxLineGap=10)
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


def working_scale(height, width, dense=False):
    longest = max(height,width)
    shortest = min(height,width)
    if dense or longest / shortest > 2.7:
        return min(max(1., 850 / shortest), 6800 / longest, math.sqrt(WORK_PIXELS / (height * width)))
    return min(2.4, (1150 if longest < 970 else 1450) / longest)


def prepare(image, quarter_turn=0, dense=False):
    image = np.asarray(image)
    if quarter_turn:
        image = np.rot90(image, quarter_turn).copy()
    height,width = image.shape[:2]
    scale = working_scale(height,width,dense)
    working = cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_CUBIC if scale>1 else cv2.INTER_AREA)
    gray = cv2.cvtColor(working,cv2.COLOR_RGB2GRAY)
    # Estimate the rotation on a reduced copy to keep the Hough transform bounded.
    probe_scale = min(1., 1450 / max(gray.shape))
    probe = cv2.resize(gray,None,fx=probe_scale,fy=probe_scale,interpolation=cv2.INTER_AREA) if probe_scale<1 else gray
    working,angle = straighten(working,binary(probe))
    gray = cv2.cvtColor(working,cv2.COLOR_RGB2GRAY)
    return Prepared(working,gray,binary(gray),angle + quarter_turn*90,scale)


def tesseract(image, psm=11):
    if np.median(image) < 100:
        image = cv2.bitwise_not(image)
    tsv = native_tsv(image, psm) if use_native_ocr.get() else cli_tsv(image, psm)
    words = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not row.get("text", "").strip():
            continue
        text = row["text"].strip()
        if text not in ("<", ">", "≤", "≥", "<=", ">=") and not any(char.isalnum() for char in text):
            continue
        try:
            box = tuple(int(row[key]) for key in ("left","top","width","height"))
            confidence = max(0, float(row["conf"])/100)
        except (ValueError, TypeError):
            continue
        words.append(dict(text=text, box=box, score=confidence, line=tuple(row[key] for key in ("block_num","par_num","line_num"))))
    return words


def native_tsv(image, psm):
    from tesserocr import PyTessBaseAPI

    height, width = image.shape
    with PyTessBaseAPI(path=str(TESSDATA), lang="eng", psm=psm) as engine:
        engine.SetImageBytes(image.tobytes(), width, height, 1, width)
        if not engine.Recognize(timeout=22000):
            raise RuntimeError("OCR could not finish. Try a clearer image or use manual editing.")
        tsv = engine.GetTSVText(0)
    return tsv if tsv.startswith("level\t") else TSV_HEADER + tsv


def cli_tsv(image, psm):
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
    return result.stdout.decode(errors="replace")


def read_words(prepared, tile_large=True):
    ink = prepared.ink
    short = min(ink.shape)
    horizontal = cv2.morphologyEx(ink,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,(max(27,short//23),1)))
    vertical = cv2.morphologyEx(ink,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,(1,max(22,short//29))))
    cleaned = cv2.subtract(ink,cv2.dilate(cv2.bitwise_or(horizontal,vertical),np.ones((2,2),np.uint8)))
    canvas = cv2.bitwise_not(cleaned)
    height,width = canvas.shape
    if tile_large and max(height,width)>2100:
        # Use overlapping tiles so words at a seam still have one complete reading.
        words = []
        stride, window = 1050, 1280
        for y in range(0,height, stride):
            for x in range(0,width, stride):
                left,top=max(0,x-115),max(0,y-115)
                tile=canvas[top:min(height,top+window),left:min(width,left+window)]
                if not np.any(tile<128):
                    continue
                for word in tesseract(tile):
                    wx,wy,w,h=word["box"]
                    cx,cy=left+wx+w/2,top+wy+h/2
                    if x<=cx<x+stride and y<=cy<y+stride:
                        word.update(box=(left+wx,top+wy,w,h),line=(x,y,*word["line"]))
                        words.append(word)
    else:
        words = tesseract(canvas)
    return [word for word in words
            if not (re.fullmatch(r"v{1,3}",word["text"],re.I) and word["box"][2]<word["box"][3]*1.7)]


def overlaps(box, other):
    x,y,w,h = box
    a,b,c,d = other
    return max(0,min(x+w,a+c)-max(x,a)) * max(0,min(y+h,b+d)-max(y,b))


def filled_shapes(prepared):
    """Segment colored interiors independently of the diagram's text and ink."""
    height, width = prepared.gray.shape
    saturation = cv2.cvtColor(prepared.image, cv2.COLOR_RGB2HSV)[:,:,1]
    shapes = []
    neutral = cv2.bitwise_and(cv2.inRange(prepared.gray, 165, 218),np.uint8(saturation<16)*255)
    neutral = cv2.morphologyEx(neutral,cv2.MORPH_OPEN,np.ones((5,5),np.uint8))
    for is_color,mask in ((True,np.uint8(saturation >= 24)*255),(False,neutral)):
        if not is_color and len(shapes)<2:
            break
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5,5), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x,y,w,h = box = cv2.boundingRect(contour)
            if w < 24 or h < 19 or w > width*.65 or h > height*.32:
                continue
            area = cv2.contourArea(contour)
            hull = cv2.convexHull(contour)
            coverage = cv2.contourArea(hull)/(w*h)
            if coverage < .43 or area < .78*cv2.contourArea(hull) or area < 450:
                continue
            if any(overlaps(box, old.box) > .70*min(w*h,old.box[2]*old.box[3]) for old in shapes):
                continue
            if is_color and np.count_nonzero(saturation[y:y+h,x:x+w]>=24) < .76*area:
                continue
            perimeter = cv2.arcLength(hull, True)
            corners = cv2.approxPolyDP(hull, .022*perimeter, True).reshape(-1,2)
            middle_x = (corners[:,0] > x+w*.23) & (corners[:,0] < x+w*.77)
            middle_y = (corners[:,1] > y+h*.23) & (corners[:,1] < y+h*.77)
            if len(corners) == 4 and np.count_nonzero(middle_x | middle_y) >= 3:
                kind, symbol = "decision", None
            elif len(corners) >= 5 and .69 < w/h < 1.41 and coverage < .88 and min(w,h) < 65:
                kind, symbol = "process", "reference"
            elif len(corners) >= 5 and coverage < .94:
                kind, symbol = "terminal", None
            else:
                kind, symbol = "process", None
            # Neutral interiors are useful for small branch badges on a colored
            # chart. Ignore similar gray patches on the rest of the page.
            if not is_color and symbol != "reference":
                continue
            shapes.append(Shape(hull, box, kind, .90, symbol))
    return shapes if len(shapes) >= 2 else []


def ordered_shapes(shapes):
    band = max(10,min(22,statistics.median(shape.box[3] for shape in shapes)*.28)) if shapes else 16
    return sorted(shapes,key=lambda shape:(round(center(shape.box)[1]/band),center(shape.box)[0]))[:MAX_NODES]


def combine_shapes(filled, outlined, words, lanes):
    """Retain outlined steps when the same canvas also uses filled ones."""
    shapes = list(filled)
    for shape in outlined:
        x,y,w,h = shape.box
        if shape.type in ("frame","lane") or any(point_near_box(center(shape.box),lane.box,0) for lane in lanes):
            continue
        if any(overlaps(shape.box,other.box)>.45*min(w*h,other.box[2]*other.box[3]) for other in shapes):
            continue
        text = [word for word in words if word["score"]>=.78 and word["box"][2]<w*.92 and word["box"][3]<h*.60
                and cv2.pointPolygonTest(shape.contour,center(word["box"]),False)>0]
        if len(text)>=2 or any(word["score"]>=.92 and len(word["text"])>=3 for word in text):
            shapes.append(shape)
    return ordered_shapes(shapes)


def detailed_symbol(contour, box, ink):
    x,y,w,h=box
    if w/h<1.25 or min(w,h)<32:
        return None
    body=np.zeros((h,w),np.uint8)
    local=contour-np.array((x,y),dtype=contour.dtype)
    cv2.drawContours(body,[local],-1,255,cv2.FILLED)
    samples=[np.flatnonzero(body[:,round(w*ratio)]) for ratio in (.15,.25,.38,.5,.63,.75,.85)]
    if not all(len(column) for column in samples):
        return None
    upper=np.array([column[0] for column in samples])
    lower=np.array([column[-1] for column in samples])
    if np.ptp(upper)<h*.075 and np.ptp(lower)>h*.085:
        return "document"
    if (np.ptp(upper)>h*.075 and np.ptp(lower)>h*.075 and upper[3]<min(upper[0],upper[-1])
            and lower[3]>max(lower[0],lower[-1]) and .94*np.mean(body>0)>.56):
        return "storage"
    if np.ptp(upper)<h*.07 and np.ptp(lower)<h*.07:
        interior=ink[y+round(h*.09):y+round(h*.90),x:x+w]
        strokes=np.mean(interior>0,axis=0)
        if np.max(strokes[round(w*.065):round(w*.19)])>.73 and np.max(strokes[round(w*.81):round(w*.935)])>.73:
            return "subroutine"
    return None


def hexagonal_decision(contour, box):
    x,y,w,h = box
    if w<2.8*h:
        return False
    vertices = cv2.approxPolyDP(contour,.009*cv2.arcLength(contour,True),True).reshape(-1,2)
    if len(vertices)!=6 or not cv2.isContourConvex(vertices):
        return False
    left,right=min(vertices,key=lambda p:p[0]),max(vertices,key=lambda p:p[0])
    return all(h*.34 < point[1]-y < h*.66 for point in (left,right))


def find_shapes(prepared, words=(), precise=False):
    ink = prepared.ink
    height,width = ink.shape
    dense = max(height,width)>2000 or max(height,width)>2.7*min(height,width)
    closed = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((3,3), np.uint8))
    contours,_ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    shapes = []
    for contour in sorted(contours,key=cv2.contourArea,reverse=True):
        x,y,w,h = cv2.boundingRect(contour)
        minimum_width = 23 if dense else max(32,min(51,width*.036))
        minimum_height = 16 if dense else max(19,min(34,height*.026))
        if w < (min(27,minimum_width) if precise else minimum_width) or h < minimum_height:
            continue
        if w > .97*width or h > .94*height or cv2.contourArea(contour) > width*height*.76:
            continue
        coverage = cv2.contourArea(contour)/(w*h)
        if coverage < .39:
            continue
        perimeter = cv2.arcLength(contour,True)
        polygon = cv2.approxPolyDP(contour,.019*perimeter,True)
        corners = polygon.reshape(-1,2)
        convex = cv2.isContourConvex(polygon)
        middle_x = ((corners[:,0]-x)/w>.23) & ((corners[:,0]-x)/w<.77)
        middle_y = ((corners[:,1]-y)/h>.24) & ((corners[:,1]-y)/h<.76)
        midpoints = np.count_nonzero(middle_x | middle_y)
        symbol = None
        if coverage>.80 and (w>width*.56 and h>height*.16 or h>height*.53 and w>width*.18):
            kind,confidence="frame",.86
        elif .39 <= coverage < .66 and len(corners)==4 and convex and midpoints>=3:
            kind,confidence = "decision",.93
        elif precise and hexagonal_decision(contour,(x,y,w,h)):
            kind,confidence = "decision",.86
        elif .77 <= coverage < .98 and len(corners)==4 and convex and w/h>1.2:
            top,bottom = sorted(corners,key=lambda point:point[1])[:2],sorted(corners,key=lambda point:point[1])[2:]
            shift = (min(point[0] for point in top)-min(point[0] for point in bottom))/w
            aligned = all(abs(int(pair[0][1])-int(pair[1][1]))<h*.15 for pair in (top,bottom))
            kind, confidence = "process", .89
            if aligned and abs(shift)>.07:
                symbol="data"
        elif coverage > .65 and 4 <= len(corners) <= 15 and convex:
            if .68 < w/h < 1.35 and len(corners)>=6 and coverage<.87:
                kind,confidence,symbol = ("terminal" if precise else "process"),.78,"reference"
            else:
                ellipse = len(corners)>=6 and coverage<.96 and w/h>1.20
                kind,confidence = ("terminal", .86) if ellipse else ("process",.92 if coverage>.88 else .76)
        elif coverage>.71 and 5 <= len(corners) <= 16 and not convex:
            top=(corners[:,1] - y) < h * .13
            lower=(corners[:,1] - y) > h * .64
            if np.count_nonzero(top)==2 and np.count_nonzero(lower)>=3 and w/h>1.35:
                kind,confidence,symbol="process",.80,"document"
            else:
                continue
        else:
            continue
        box=(x,y,w,h)
        if not symbol and kind=="process" and w*h<width*height*.16:
            symbol=detailed_symbol(contour,box,ink)
            if symbol:
                kind,confidence="process",.84
        if not (.38 < w/h < 19 or kind=="frame"):
            continue
        duplicate=any(overlaps(box, old.box)>=.90*max(w*h,old.box[2]*old.box[3]) for old in shapes)
        if duplicate:
            continue
        # Narrow symbols can be smaller than neighboring rectangles, but avoid
        # turning a single OCR glyph into a step.
        small=min(w,h)<26 or (w<54 and h<42)
        if small and words and not (precise and symbol=="reference"):
            contains_word=any(point_near_box(center(word["box"]),box,0) and word["score"]>=.47
                              and word["box"][2]<w*.95 and word["box"][3]<h*.82 for word in words)
            if not contains_word:
                continue
        shapes.append(Shape(contour,box,kind,confidence,symbol))
        if len(shapes)>=MAX_NODES*2:
            break
    # A cylinder's top ellipse and body are separate enclosed contours.
    # Combine only matching, overlapping rims with closely aligned sides.
    rims=set()
    for body in shapes:
        x,y,w,h=body.box
        if body.type!="process" or body.symbol is not None or w/h<1.35:
            continue
        for rim in shapes:
            a,b,c,d=rim.box
            if (rim is body or not .13 < d/h < .42 or min(w,c)/max(w,c)<.92
                    or abs(x-a)>w*.07 or not .10*d < y-b < .82*d):
                continue
            local=rim.contour.reshape(-1,2)
            if cv2.contourArea(rim.contour)/(c*d)>.90 or len(local)<8:
                continue
            joined=cv2.convexHull(np.concatenate((body.contour,rim.contour)))
            body.contour=joined
            body.box=cv2.boundingRect(joined)
            body.symbol="storage"
            body.confidence=.86
            rims.add(id(rim))
            break
    shapes=[shape for shape in shapes if id(shape) not in rims]
    # A frame enclosing flowchart nodes is a backdrop, regardless of vertical
    # or horizontal layout. Keep probable lanes for their title text.
    for shape in shapes:
        x,y,w,h=shape.box
        if shape.type not in ("process","frame") or shape.symbol is not None:
            continue
        inside=sum(shape is not other and other.box[2]>=w*.12 and other.box[3]>=h*.085 and other.symbol!="reference" and other.type!="frame" and w*h>other.box[2]*other.box[3]*2.6
                   and overlaps(shape.box,other.box)>=.96*other.box[2]*other.box[3] for other in shapes)
        if inside>=2:
            shape.type="lane"
    shapes=[shape for shape in shapes if shape.type!="frame" and not any(other.type not in ("lane","frame") and other is not shape
            and overlaps(other.box,shape.box)>=.96*shape.box[2]*shape.box[3]
            and other.box[2]*other.box[3]>2.4*shape.box[2]*shape.box[3] for other in shapes)]
    return ordered_shapes(shapes)


def recover_outline_boxes(ink, strokes, shapes, words):
    """Find text-bearing rectangles whose interior contour was distorted or touches the frame."""
    result = []
    for shape in sorted(shapes, key=lambda item: item.box[2]*item.box[3]):
        area = shape.box[2]*shape.box[3]
        if any(overlaps(shape.box,item.box) >= .80*area and distance(center(shape.box),center(item.box)) < 6
               for item in result):
            continue
        result.append(shape)
    if not result:
        return result
    max_height = 2.25*statistics.median(shape.box[3] for shape in result)
    for mask in (ink, strokes):
        contours,_ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True):
            x,y,w,h = box = cv2.boundingRect(contour)
            if w < 45 or not 23 <= h <= max_height or not 1.12 < w/h < 15 or cv2.contourArea(contour) < .86*w*h:
                continue
            if any(overlaps(box, item.box) >= .55*min(w*h,item.box[2]*item.box[3]) for item in result):
                continue
            hull = cv2.convexHull(contour)
            corners = cv2.approxPolyDP(hull, .018*cv2.arcLength(hull,True), True).reshape(-1,2)
            if len(corners) != 4 or cv2.contourArea(hull) < .88*w*h:
                continue
            if any(min(abs(a[0]-b[0]),abs(a[1]-b[1])) > max(5,distance(a,b)*.03)
                   for a,b in zip(corners,np.roll(corners,1,axis=0))):
                continue
            if not any(word["score"] >= .20 and len(word["text"]) >= 4
                       and point_near_box(center(word["box"]),box,0) for word in words):
                continue
            result.append(Shape(hull, box, "process", .79))
    return ordered_shapes(result)


def read_shape_text(gray, shape, refine=False):
    x,y,w,h = shape.box
    local = shape.contour - np.array((x,y), dtype=shape.contour.dtype)
    interior = np.zeros((h,w), np.uint8)
    cv2.drawContours(interior, [local], -1, 255, cv2.FILLED)
    inset = max(4, round(min(w,h)*.045))
    interior = cv2.erode(interior, np.ones((2*inset+1,)*2,np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0)
    crop = gray[y:y+h,x:x+w]
    pixels = crop[interior>0]
    if not pixels.size:
        return [], 0
    low,background,high = np.quantile(pixels,(.03,.50,.97))
    direction = 1 if background-low >= (high-background)*1.04 else -1
    contrast = (background-crop.astype(np.float32))*direction
    significant = contrast[(contrast>12) & (interior>0)]
    if len(significant) < 9:
        return [], 0
    ceiling = max(40, np.quantile(significant,.82))
    letters = 255-np.uint8(np.clip(contrast*230/ceiling,0,255))
    contrast[interior==0] = 0
    letters[interior==0] = 255

    def read(source, top, zoom, mode, interpolation):
        scaled = cv2.resize(source,None,fx=zoom,fy=zoom,interpolation=interpolation)
        padded = cv2.copyMakeBorder(scaled,18,18,18,18,cv2.BORDER_CONSTANT,value=255)
        words = tesseract(padded,mode)
        for word in words:
            a,b,c,d = word["box"]
            word["box"] = (round(x+(a-18)/zoom),round(y+top+(b-18)/zoom),max(1,round(c/zoom)),max(1,round(d/zoom)))
        return words

    def score(words):
        return statistics.mean(word["score"] for word in words) if words else 0

    words = read(letters,0,3,7 if shape.symbol=="reference" else 6,cv2.INTER_CUBIC)
    confidence = score(words)
    if not refine or confidence>=.79:
        return words,confidence
    # Short letter strokes in compressed images can need different scaling
    # from the rest of the same step. Retry each visible row independently.
    peak = float(np.max(contrast))
    counts = np.count_nonzero(contrast>max(16,peak*.27),axis=1)
    bands = np.flatnonzero(np.diff(np.r_[False,counts>=max(2,counts.max()*.12),False])).reshape(-1,2)
    spans = [(a,b) for a,b in bands if b-a>=4]
    if not spans or len(spans)>5 or max(b-a for a,b in spans)>10:
        return words,confidence
    clearer = []
    for a,b in spans:
        top,bottom = max(0,a-1),min(h,b+1)
        original = [word for word in words if y+a-1<=center(word["box"])[1]<=y+b+1]
        patch = contrast[top:bottom]
        cutoff = max(15,float(np.max(patch))*.14)
        stronger = 255-np.uint8(np.clip((patch-cutoff)*240/max(32,ceiling-cutoff),0,255))
        options = (original,read(letters[top:bottom],top,3,7,cv2.INTER_CUBIC),
                   read(stronger,top,4,7,cv2.INTER_LANCZOS4))
        best = max(options,key=score)
        if score(best)>=.53:
            clearer.extend(best)
        elif original:
            clearer.extend(original)
    if clearer and score(clearer)>confidence:
        return clearer,min(.74,score(clearer)) if len(text_rows(clearer))==len(spans) else min(.60,score(clearer))
    return words,confidence


def read_inset_text(gray, box):
    x,y,w,h = box
    inset = 4
    crop = cv2.resize(gray[y+inset:y+h-inset,x+inset:x+w-inset], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    words = tesseract(cv2.copyMakeBorder(crop,20,20,20,20,cv2.BORDER_CONSTANT,value=255),6)
    for word in words:
        a,b,c,d = word["box"]
        word["box"] = (round(x+inset+(a-20)/3),round(y+inset+(b-20)/3),max(1,round(c/3)),max(1,round(d/3)))
    return words


def attach_words(prepared, words, shapes, precise=False, recovered=None, crop_fallback=False):
    used = set()
    nodes = []
    attempts = 0
    dark = np.median(prepared.gray)<105
    for index,shape in enumerate(shapes):
        x,y,w,h = shape.box
        inside = []
        for word_index,word in enumerate(words):
            if word_index not in used and cv2.pointPolygonTest(shape.contour,center(word["box"]),False) >= 0:
                if not precise or (word["box"][2]<=w and word["box"][3]<=h*.70):
                    inside.append(word)
                used.add(word_index)
        if any(word["score"]>=.76 for word in inside):
            inside=[word for word in inside if word["score"]>=.48 or
                    abs(center(word["box"])[1]-(y+h/2)) < h*.20]
        inside = text_rows(inside)
        if inside:
            text = " ".join(join_words(row) for row in inside)
            score = statistics.mean(word["score"] for row in inside for word in row)
        else:
            text,score = "Unreadable step",0
        kind = shape.type
        suspect = any(word["box"][3]>h*.57 or word["box"][2]>w*.86 or re.search(r"[^\s]<|>[^\s]",word["text"]) for row in inside for word in row)
        if precise and attempts<150 and not any(word.get("native") for row in inside for word in row):
            attempts+=1
            alternative,alternative_score = read_shape_text(prepared.gray,shape,refine=attempts<=24)
            if crop_fallback and kind in ("process","terminal") and not shape.symbol and (alternative_score<.73 or
                    re.search(r"\b(?:and|or|of|the)$",join_words(alternative),re.I)):
                inset_words = read_inset_text(prepared.gray,shape.box)
                inset_score = statistics.mean(word["score"] for word in inset_words) if inset_words else 0
                if inset_score>=.73 and (inset_score>alternative_score or len(inset_words)>len(alternative)):
                    alternative,alternative_score = inset_words,inset_score
            if alternative and (alternative_score >= .48 or score < .48):
                text, score = " ".join(join_words(row) for row in text_rows(alternative)), alternative_score
                if recovered is not None:
                    recovered.extend(alternative)
            if score<.28:
                text="Unreadable step"
        elif (kind=="terminal" or score<(.81 if shape.symbol else .71) or suspect or shape.type=="decision" and any(len(word["text"])==1 for row in inside for word in row)) and not any(word.get("native") for row in inside for word in row) and attempts<min(48,max(18,len(shapes)//2)):
            attempts+=1
            interior=np.zeros((h,w),np.uint8)
            local=shape.contour-np.array((x,y),dtype=shape.contour.dtype)
            cv2.drawContours(interior,[local],-1,255,cv2.FILLED)
            erosion=max(4,round(min(h,w)*.055))
            interior=cv2.erode(interior,np.ones((erosion*2+1,)*2,np.uint8),borderType=cv2.BORDER_CONSTANT,borderValue=0)
            crop=prepared.gray[y:y+h,x:x+w]
            if dark:
                crop=cv2.bitwise_not(crop)
            sharpened=cv2.addWeighted(crop,1.75,cv2.GaussianBlur(crop,(0,0),2.1),-.75,0)
            letters=np.where(interior>0,sharpened,255).astype(np.uint8)
            if h<55:
                letters=cv2.resize(letters,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
            padded=cv2.copyMakeBorder(letters,12,12,12,12,cv2.BORDER_CONSTANT,value=255)
            alternative=tesseract(padded,6)
            if alternative:
                alternative_score=statistics.mean(word["score"] for word in alternative)
                if (alternative_score > score or suspect and alternative_score >= score-.04
                        or re.search(r"[A-Za-z]<[A-Za-z]",text) and alternative_score>=.72 and all("<" not in word["text"] for word in alternative)):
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
        symbol_fields = {}
        if precise or shape.symbol:
            outline=cv2.approxPolyDP(shape.contour,max(1.,min(w,h)*.023),True).reshape(-1,2)
            symbol_fields["outline"]=[[round((float(px)-x)/w,4),round((float(py)-y)/h,4)] for px,py in outline]
            if shape.symbol:
                symbol_fields["symbol"]=shape.symbol
        nodes.append(dict(id=f"n{index+1}", type=kind, text=text, box=box_record(shape.box),
                          confidence=certainty(shape.confidence if kind != "unknown" else .56,"Enclosed contour geometry"),
                          ocrConfidence=certainty(score,"Tesseract word confidence"), history=[],
                          provenance=provenance("detected","OpenCV contour and text inside it"), **symbol_fields))
    leftover = [word for i,word in enumerate(words) if i not in used]
    return nodes,leftover


def thin(mask):
    """Thin a connector mask with the backend selected for this process."""
    backend = os.environ.get("DIAGRAMALIVE_THIN_BACKEND", "cpu")
    if backend == "cpu":
        return thin_cpu(mask)
    if backend == "opencl":
        if os.environ.get("DIAGRAMALIVE_OPENCL_URL"):
            from .thinning_remote import thin_remote

            return thin_remote(mask)
        from .thinning_opencl import get_runner

        return get_runner().thin(mask)[0]
    raise ThinningBackendError(f"Invalid DIAGRAMALIVE_THIN_BACKEND={backend!r}. Choose cpu or opencl.")


def thin_cpu(mask):
    """Use OpenCV-contrib when available, otherwise thin sparse masks in NumPy."""
    ximgproc = getattr(cv2, "ximgproc", None)
    if ximgproc is not None and hasattr(ximgproc,"thinning"):
        return ximgproc.thinning(mask)
    return thin_sparse(mask)


def thinning_rules():
    """Compute each subiteration's deletion rule for all 256 neighbor patterns."""
    patterns = np.arange(256, dtype=np.uint8)[:, None]
    neighbors = ((patterns >> np.arange(8, dtype=np.uint8)) & 1).astype(bool)
    count = neighbors.sum(axis=1)
    transitions = (~neighbors & np.roll(neighbors, -1, axis=1)).sum(axis=1)
    can_delete = (count >= 2) & (count <= 6) & (transitions == 1)
    north, east, south, west = neighbors[:, ::2].T
    return (
        can_delete & ~(north & east & south) & ~(east & south & west),
        can_delete & ~(north & east & west) & ~(north & south & west),
    )


THINNING_RULES = thinning_rules()


def thin_sparse(mask):
    """Apply the reference rules to foreground pixels that can still be deleted."""
    foreground = mask > 0
    # On dense masks the full-image reference avoids large index arrays.
    if np.count_nonzero(foreground) > foreground.size // 8:
        return thin_numpy(mask)

    data = np.zeros((mask.shape[0] + 2, mask.shape[1] + 2), dtype=np.uint8)
    data[1:-1, 1:-1] = foreground
    flat = data.ravel()
    active = np.flatnonzero(flat)
    stride = data.shape[1]
    offsets = (-stride, -stride + 1, 1, stride + 1, stride, stride - 1, -1, -stride - 1)

    for _ in range(THIN_MAX_ITERATIONS):
        start_count = active.size
        for rules in THINNING_RULES:
            patterns = np.zeros(active.size, dtype=np.uint8)
            for bit, offset in enumerate(offsets):
                patterns |= flat[active + offset] << bit

            # Evaluate the whole subiteration before deleting any pixels.
            removed = rules[patterns]
            flat[active[removed]] = 0
            active = active[~removed]
        if active.size == start_count:
            break
    return data[1:-1, 1:-1] * 255


def thin_numpy(mask):
    """Reference Zhang–Suen thinning with zeros outside the image."""
    data = np.pad((mask>0).astype(np.uint8),1)
    for _ in range(THIN_MAX_ITERATIONS):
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


def local_strokes(gray):
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (11,11))
    operation = cv2.MORPH_TOPHAT if np.median(gray)<105 else cv2.MORPH_BLACKHAT
    return cv2.morphologyEx(gray, operation, kernel)


def continuous_strokes(strokes):
    output = strokes.copy()
    for horizontal in (True,False):
        gap = (1,9) if horizontal else (9,1)
        length = (1,21) if horizontal else (21,1)
        closed = cv2.morphologyEx(strokes,cv2.MORPH_CLOSE,np.ones(gap,np.uint8))
        straight = cv2.morphologyEx(closed,cv2.MORPH_OPEN,np.ones(length,np.uint8))
        output = cv2.bitwise_or(output,straight)
    return output


def align_crossings(skeleton, mask):
    horizontal = cv2.erode(mask,np.ones((1,15),np.uint8))
    vertical = cv2.erode(mask,np.ones((15,1),np.uint8))
    crossings = cv2.bitwise_and(horizontal,vertical)
    contours = cv2.findContours(crossings,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]
    for contour in contours:
        x,y,w,h = cv2.boundingRect(contour)
        if max(w,h)>8:
            continue
        cx,cy = x+w//2,y+h//2
        if not (6<=cx<skeleton.shape[1]-6 and 6<=cy<skeleton.shape[0]-6):
            continue
        arms = ((skeleton[cy-6,cx-3:cx+4],(0,-1)), (skeleton[cy+6,cx-3:cx+4],(0,1)),
                (skeleton[cy-3:cy+4,cx-6],(-1,0)), (skeleton[cy-3:cy+4,cx+6],(1,0)))
        offsets = [np.flatnonzero(pixels) for pixels,_ in arms]
        if not all(len(offset) for offset in offsets):
            continue
        skeleton[cy-5:cy+6,cx-5:cx+6] = 0
        for offset,(_,direction) in zip(offsets,arms):
            dx,dy = direction
            shift = min(offset,key=lambda value:abs(value-3))-3
            joint = (cx+dx*4,cy+dy*4)
            tip = (cx+dx*6+abs(dy)*shift,cy+dy*6+abs(dx)*shift)
            cv2.line(skeleton,(cx,cy),joint,255,1)
            cv2.line(skeleton,joint,tip,255,1)


def ruled_lanes(prepared, strokes):
    height,width = strokes.shape
    rows = cv2.morphologyEx(strokes,cv2.MORPH_OPEN,np.ones((1,round(width*.72)),np.uint8))
    columns = cv2.morphologyEx(strokes,cv2.MORPH_OPEN,np.ones((round(height*.78),1),np.uint8))

    def lines(mask, horizontal):
        components = cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]
        boxes = [cv2.boundingRect(contour) for contour in components]
        if horizontal:
            return sorted((y+h//2,x,x+w-1) for x,y,w,h in boxes if w>width*.72 and h<9)
        return sorted((x+w//2,y,y+h-1) for x,y,w,h in boxes if h>height*.78 and w<9)

    horizontal,vertical = lines(rows,True),lines(columns,False)
    top = [row for row in horizontal if row[0]<height*.22]
    if len(top) < 2 or len(vertical) < 3:
        return [], []
    upper,lower = top[0][0],top[1][0]
    if not 17 < lower-upper < height*.13:
        return [], []
    boundaries = [x for x,y,end in vertical if y<=upper+8 and end>height*.78]
    if len(boundaries)<3:
        return [], []
    frames = []
    for left,right in zip(boundaries,boundaries[1:]):
        box = (left,upper,right-left,lower-upper)
        contour = np.array([[[left,upper]],[[right,upper]],[[right,lower]],[[left,lower]]],dtype=np.int32)
        frames.append(Shape(contour,box,"lane",.93))
    rules = [((left,y),(right,y)) for y,left,right in horizontal]
    rules.extend(((x,top),(x,bottom)) for x,top,bottom in vertical)
    return frames, rules


def colored_headings(prepared, words):
    height,width = prepared.gray.shape
    saturation = cv2.cvtColor(prepared.image[:round(height*.17)],cv2.COLOR_RGB2HSV)[:,:,1]
    covered = np.count_nonzero(saturation>=24,axis=1)>width*.68
    bands = np.flatnonzero(np.diff(np.r_[False,covered,False])).reshape(-1,2)
    for top,bottom in bands:
        if bottom-top<14:
            continue
        phrases = text_groups([word for word in words if word["score"]>=.70 and top<=center(word["box"])[1]<=bottom])
        if len(phrases)<2:
            continue
        frames = []
        for phrase in phrases:
            x,y,w,h = box = tight_box(phrase)
            contour = np.array([[[x,y]],[[x+w,y]],[[x+w,y+h]],[[x,y+h]]],dtype=np.int32)
            frames.append(Shape(contour,box,"lane",.86))
        return frames
    return []


def exterior_labels(contrast, shapes, words):
    """Recover small branch labels that sparse OCR confuses with nearby arrows."""
    blocked = np.zeros_like(contrast)
    for shape in shapes:
        cv2.drawContours(blocked,[shape.contour],-1,255,cv2.FILLED)
    blocked = cv2.dilate(blocked,np.ones((7,7),np.uint8))
    zoom = min(2., 2700/max(contrast.shape))
    recovered = list(words)
    for threshold in (80,100):
        ink = np.uint8(contrast>threshold)*255
        continuous = continuous_strokes(ink)
        rows = cv2.morphologyEx(continuous,cv2.MORPH_OPEN,np.ones((1,38),np.uint8))
        columns = cv2.morphologyEx(continuous,cv2.MORPH_OPEN,np.ones((35,1),np.uint8))
        lines = cv2.dilate(rows|columns,np.ones((3,3),np.uint8))
        ink = cv2.subtract(ink,lines)
        ink[blocked>0] = 0
        canvas = cv2.resize(255-ink,None,fx=zoom,fy=zoom,interpolation=cv2.INTER_CUBIC)
        for word in tesseract(canvas):
            text = word["text"].strip(".,:;!?‘’'\"")
            if word["score"]<.58 or not (BRANCH_WORD.fullmatch(text) or text.lower()=="return"):
                continue
            word.update(text=text,box=tuple(round(value/zoom) for value in word["box"]))
            point = center(word["box"])
            replacing = [old for old in recovered if point_near_box(point,old["box"],3)]
            if any(BRANCH_WORD.fullmatch(old["text"]) and old["score"]>=word["score"] for old in replacing):
                continue
            recovered = [old for old in recovered if old not in replacing]
            recovered.append(word)
    return recovered


def connector_mask(prepared, shapes, leftovers, frames=(), for_heads=False, strokes=None, rules=(), filled=False):
    precise = strokes is not None
    mask=(strokes if precise else prepared.ink).copy()
    stencil=np.zeros_like(mask)
    typical_height=statistics.median(shape.box[3] for shape in shapes) if shapes else 60
    scale=max(.59,min(min(mask.shape)/1050,typical_height/68,2.15))
    for shape in shapes:
        cv2.drawContours(stencil,[shape.contour],-1,255,cv2.FILLED)
    if precise:
        size=1 if for_heads else (5 if filled else 9)
    else:
        size=max(5,round(12*scale)|1) if for_heads else max(9,round(15*scale)|1)
    stencil=cv2.dilate(stencil,np.ones((size,size),np.uint8))
    mask[stencil>0]=0
    if precise:
        for a,b in rules:
            cv2.line(mask,a,b,0,5)
    else:
        for frame in frames:
            x,y,w,h=frame.box
            cv2.rectangle(mask,(x,y),(x+w-1,y+h-1),0,max(7,round(11*scale)))
    for line in text_groups(leftovers):
        if statistics.mean(word["score"] for word in line)<.43 or arrow_glyph(join_words(line)):
            continue
        if len(line)==1 and len(line[0]["text"])==1 and line[0]["text"].upper() not in ("Y","N"):
            continue
        box=tight_box(line)
        x,y,w,h=box
        if any(point_near_box(center(box),shape.box,15*scale)
               and abs(cv2.pointPolygonTest(shape.contour,center(box),True))<12*scale for shape in shapes):
            continue
        mask[max(0,y-3):y+h+3,max(0,x-3):x+w+3]=0
    return mask,scale


def bridge_gaps(mask, network, shapes, words, scale):
    endpoints=[point for point in network if sum(1 for _ in adjacent(point,network))==1]
    cell=max(12,round(130*scale))
    grid=defaultdict(list)
    tips=[(point,tip_direction(point,network,max(4,round(10*scale)))) for point in sorted(endpoints)]
    possible=[]

    def leads_to_boundary(tip):
        return any(point_near_box(tip,shape.box,25*scale)
                   and -25*scale<cv2.pointPolygonTest(shape.contour,tip,True)<0 for shape in shapes)

    for a,u in tips:
        gx,gy=a[0]//cell,a[1]//cell
        for dx in (-1,0,1):
            for dy in (-1,0,1):
                for b,v in grid[(gx+dx,gy+dy)]:
                    gap=distance(a,b)
                    if not 2*scale < gap < cell:
                        continue
                    ab=vector(a,b)
                    facing_a,facing_b=dot(u,ab),-dot(v,ab)
                    midpoint=((a[0]+b[0])/2,(a[1]+b[1])/2)
                    if any(point_near_box(midpoint,shape.box,0) and cv2.pointPolygonTest(shape.contour,midpoint,False)>=0 for shape in shapes):
                        continue
                    candidate=(a,b)
                    penalty=0.
                    almost_straight=gap<12*scale and min(abs(a[0]-b[0]),abs(a[1]-b[1]))<2.1*scale and min(facing_a,facing_b)>.73
                    reaches_head = (gap<17*scale and
                                    (facing_a>.85 and leads_to_boundary(b) or facing_b>.85 and leads_to_boundary(a)))
                    if min(facing_a,facing_b)>.87 or almost_straight or reaches_head:
                        if gap > 28*scale and not any(point_near_box(midpoint,word["box"],15*scale) for word in words):
                            continue
                    else:
                        determinant=u[0]*v[1]-u[1]*v[0]
                        if gap>17*scale or abs(determinant)<.78:
                            continue
                        dx,dy=b[0]-a[0],b[1]-a[1]
                        leg_a=(dx*v[1]-dy*v[0])/determinant
                        leg_b=(dx*u[1]-dy*u[0])/determinant
                        if not (-.5<leg_a<17*scale and -.5<leg_b<17*scale):
                            continue
                        elbow=(round(a[0]+u[0]*leg_a),round(a[1]+u[1]*leg_a))
                        candidate=(a,elbow,b)
                        penalty=9*scale
                    possible.append((gap+penalty,a,b,candidate))
        grid[(gx,gy)].append((a,u))
    used=set()
    links=[]
    for _,a,b,points in sorted(possible):
        if a in used or b in used:
            continue
        used.update((a,b))
        links.append((a,b))
        cv2.polylines(mask,[np.array(points,dtype=np.int32)],False,255,1)
    return links


def components(network, minimum=11):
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
        if len(component)>=minimum:
            yield component


def ports_for(component, shapes, padding, endpoints_only=False, include_junctions=False):
    ports=[]
    probes = [point for point in component if sum(1 for _ in adjacent(point,component))==1] if endpoints_only else component
    left=min(x for x,y in component)
    right=max(x for x,y in component)
    top=min(y for x,y in component)
    bottom=max(y for x,y in component)
    for index,shape in enumerate(shapes):
        x,y,w,h=shape.box
        if x-padding>right or x+w+padding<left or y-padding>bottom or y+h+padding<top:
            continue
        near={point:abs(cv2.pointPolygonTest(shape.contour,point,True)) for point in probes
              if point_near_box(point,shape.box,padding)}
        pool={point for point,error in near.items() if error < padding}
        while pool:
            initial=min(pool,key=lambda point:(near[point],point)) if endpoints_only else next(iter(pool))
            pool.remove(initial)
            cluster=[initial]
            for point in cluster:
                for next_point in adjacent(point,component):
                    if next_point in pool:
                        pool.remove(next_point)
                        cluster.append(next_point)
            if not endpoints_only and len(cluster)<2 and near[initial]>padding*.54:
                continue
            best=min(cluster,key=lambda point:(near[point], point))
            if any(other[0]==index and distance(other[1],best)<padding*2 for other in ports):
                continue
            ports.append((index,best,near[best]))
        if include_junctions and not any(port[0]==index for port in ports):
            # A fork emerging immediately from a box can lose its short stem
            # when the border is removed, leaving its joint as the only contact.
            near_joints = [(abs(cv2.pointPolygonTest(shape.contour,point,True)),point) for point in component
                           if point_near_box(point,shape.box,11)]
            if near_joints:
                error,point = min(near_joints)
                if error<=11:
                    ports.append((index,point,error))
    return ports


def paths(component, point, goals, straight_crossings=False):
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
        if straight_crossings and previous is not None and len(options)>=4:
            incoming = vector(previous,current)
            straight = max(options, key=lambda p:dot(incoming,vector(current,p)))
            if dot(incoming,vector(current,straight))>.84:
                options=[straight]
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
    extent=round(max(15,29*scale))
    votes=[0,0]
    h,w=raw_mask.shape

    def ink(along, sideways):
        qx=round(x-along*ux-sideways*uy)
        qy=round(y-along*uy+sideways*ux)
        return 0<=qx<w and 0<=qy<h and raw_mask[qy,qx]

    for index,sign in enumerate((-1,1)):
        samples=[]
        for along in (33*scale,38*scale,43*scale):
            width=0
            if ink(along,0):
                for width_px in range(1,round(8*scale)+2):
                    if not ink(along,sign*width_px):
                        break
                    width=width_px
            samples.append(width)
        baseline=statistics.median(samples)
        for along in np.arange(1.5*scale,extent,max(1.,1.5*scale)):
            flare=max(2.6*scale,baseline+1.1,along*.26)
            if any(ink(along,sign*offset) for offset in (flare,flare+scale,flare+2*scale)):
                votes[index]+=1
    return min(votes)


def compact_head(mask, point, interior, shape, shifts=(0,4,8)):
    """Measure a tiny arrow's shoulders relative to the nearby shaft."""
    ux,uy = vector(interior,point)
    if not (ux or uy):
        return 0
    x,y = point
    if abs(ux)>.94:
        ux,uy,y = math.copysign(1,ux),0,interior[1]
    elif abs(uy)>.94:
        ux,uy,x = 0,math.copysign(1,uy),interior[0]
    origin = next(((x+k*ux,y+k*uy) for k in range(18)
                   if cv2.pointPolygonTest(shape.contour,(x+k*ux,y+k*uy),False)>=0),None)
    if origin is None:
        origin=closest_boundary(point,shape)
    if distance(origin,point)>18:
        return 0
    h,w = mask.shape

    def ink(along,side):
        x = round(origin[0]-along*ux-side*uy)
        y = round(origin[1]-along*uy+side*ux)
        return 0<=x<w and 0<=y<h and mask[y,x]>0

    scores = []
    for shift in shifts:
        if shift and (shift>distance(origin,point)+2 or sum(ink(shift+k,0) for k in (4,6,8))<2):
            continue
        shoulders = []
        for direction in (-1,1):
            baseline = sum(ink(shift+along,direction*2) for along in (14,17,20))
            offset = 3 if baseline>=2 else 2
            shoulders.append(sum(ink(shift+along,direction*offset) and
                                 (ink(shift+along,0) or ink(shift+along,direction*(offset+1)))
                                 for along in range(3,10)))
        scores.append(max(min(shoulders),2 if min(shoulders)==1 and max(shoulders)>=3 else 0))
    return max(scores,default=0)


def compact_port_score(ink, point, interior, shape):
    """Compare the width close to the box with the width of the approaching shaft."""
    x,y = closest_boundary(point,shape)
    l,t,w,h = shape.box
    normal = min(((abs(x-l),(1,0)),(abs(x-(l+w-1)),(-1,0)),
                  (abs(y-t),(0,1)),(abs(y-(t+h-1)),(0,-1))))[1]
    directions = {normal, vector(interior,point)}
    height,width = ink.shape

    def at(a,b):
        a,b = round(a),round(b)
        return 0<=a<width and 0<=b<height and ink[b,a]>0

    best = 0
    for ux,uy in directions:
        for shift in range(-5,6):
            def width_at(along):
                a,b = x-along*ux-shift*uy,y-along*uy+shift*ux
                if not at(a,b):
                    return 0,0,False
                sides = [next((step-1 for step in range(1,9) if not at(a-sign*step*uy,b+sign*step*ux)),8)
                         for sign in (-1,1)]
                return *sides,True

            shaft = [width_at(along) for along in (11,13,15)]
            if sum(row[2] for row in shaft)<2:
                continue
            baseline = [statistics.median(values) for values in zip(*[row[:2] for row in shaft if row[2]])]
            shoulders = [width_at(along) for along in range(4,10)]
            votes = sum(bool(center and left>=baseline[0]+1 and right>=baseline[1]+1) for left,right,center in shoulders)
            best = max(best,votes)
    return best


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


def recover_compact_heads(pairings, head_ink, shapes, joint_contacts):
    """Use a wider head probe where the narrow probe found no direction."""
    heads = defaultdict(int)
    rescored = []
    for _,_,cost,a,b,path in pairings:
        position = min(18,len(path)-1)
        head = compact_head(head_ink,path[-1],path[-1-position],shapes[b],shifts=(0,4))
        if head>=3:
            heads[path[-1]]=max(head,heads[path[-1]])
        rescored.append((head if head>=3 else 0,cost,a,b,path))
    # An arrowhead at a common joint belongs to the shared exit. The two
    # approach angles can overlap at the same pixel when the image is small.
    return [(max(head,heads[path[-1]]) if path[-1] in joint_contacts else head,
             heads[path[0]],cost,a,b,path) for head,cost,a,b,path in rescored]


def connectors(prepared,shapes,nodes,words,frames=(),warnings=None,strokes=None,rules=(),filled=False,compact_outline=False):
    if not shapes:
        return [],words
    precise = strokes is not None
    tracing=continuous_strokes(strokes) if precise and (filled or compact_outline) else strokes
    erase_words = words
    if compact_outline:
        # OCR occasionally reads a diagonal merge as a single large word.
        max_glyph_height = statistics.median(shape.box[3] for shape in shapes)*.78
        erase_words = [word for word in words if word["box"][3]<=max_glyph_height]
    mask,scale=connector_mask(prepared,shapes,erase_words,frames,strokes=tracing,rules=rules,filled=filled)
    head_ink=connector_mask(prepared,shapes,[],frames,for_heads=True,strokes=strokes,rules=rules)[0]
    if compact_outline:
        raw_heads = connector_mask(prepared,shapes,[],frames,for_heads=True,strokes=prepared.ink,rules=rules)[0]
        head_ink = cv2.bitwise_or(head_ink,raw_heads)
    skeleton=thin(cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8)))
    if precise:
        align_crossings(skeleton,mask)
    network=pixels(skeleton)
    bridges=bridge_gaps(skeleton,network,shapes,erase_words,scale)
    if bridges:
        network=pixels(skeleton)
    edges=[]
    seen=set()
    padding=max(15,round(19*scale)) if precise else max(13,round(21*scale))
    for component in sorted(components(network,5 if precise else 11),key=lambda points:min(points)):
        ports=ports_for(component,shapes,padding,precise,include_junctions=compact_outline)
        if not ports:
            continue
        if len(ports)>56 or len(component)>75_000:
            if warnings is not None and not warnings:
                warnings.append(notice("connector-limit","Check a dense group of connections",
                                       "A group of crossing or shared lines exceeded the tracing limit. Review this region in the original and add missing connections."))
            continue
        points={point:index for index,point,_ in ports}
        pairings=[]
        straight_pairs=set()
        head_scores={}

        def score_at(index, point, interior):
            key=(index,point,interior)
            if key not in head_scores:
                head_scores[key]=compact_port_score(head_ink,point,interior,shapes[index])
            return head_scores[key]

        for index,a,_ in ports:
            goals=set(points)-{a}
            candidates=paths(component,a,goals,precise)
            if compact_outline:
                straight_pairs.update((a,b) for b in candidates)
                if goals-candidates.keys() and len(ports)>2:
                    for b,result in paths(component,a,goals).items():
                        candidates.setdefault(b,result)
            for b,(cost,path) in candidates.items():
                other=points[b]
                if len(path)<(5 if precise else max(10,14*scale)) or (index==other and (precise or len(path)<60*scale)):
                    continue
                k=min(len(path)-1,max(6,round(20*scale)))
                if compact_outline:
                    neck=min(18,len(path)-1)
                    strength=score_at(other,b,path[-1-neck])
                    back=score_at(index,a,path[neck])
                elif precise:
                    strength=compact_head(head_ink,b,path[-1-k],shapes[other])
                    back=compact_head(head_ink,a,path[k],shapes[index])
                else:
                    strength=head_strength(head_ink,b,path[-1-k],scale)
                    back=head_strength(head_ink,a,path[k],scale)
                score=cost*.3 + max(0,cost-distance(a,b))*.42 + route_penalty(path,scale)*1.9
                pairings.append((strength,back,score,index,other,path))
        def has_direction(item):
            head,back = item[:2]
            return head>=2 and head>=back+(2 if back>=2 else 1)

        headed=[item for item in pairings if has_direction(item)]
        if compact_outline and not headed:
            joints={point for point in points if sum(1 for _ in adjacent(point,component))>1}
            fallback=recover_compact_heads(pairings,head_ink,shapes,joints)
            headed=[item for item in fallback if has_direction(item)]
            if headed:
                pairings=fallback
        if compact_outline and len(ports)>2:
            heads={path[-1] for strength,_,_,_,_,path in pairings if strength>=2}
            headed=[item for item in headed if item[5][0] not in heads]
            direct_origins={item[5][0] for item in headed if (item[5][0],item[5][-1]) in straight_pairs}
            direct_targets={item[5][-1] for item in headed if (item[5][0],item[5][-1]) in straight_pairs}
            headed=[item for item in headed if (item[5][0],item[5][-1]) in straight_pairs
                    or item[5][0] not in direct_origins or item[5][-1] not in direct_targets]
        elif precise and len(ports)>2:
            headed=[item for item in headed if item[1]<4]
        employed=set()
        strongest=defaultdict(int)
        for strength,_,_,_,_,path in headed:
            strongest[path[0]]=max(strongest[path[0]],strength)
        headed=[item for item in headed if strongest[item[5][-1]] < item[0]+3]
        origins={item[5][0] for item in headed}
        destinations={item[5][-1] for item in headed}
        for i,port,_ in ports:
            choices=sorted((item for item in headed if item[3]==i and item[5][0]==port),
                           key=lambda item:(item[2]-12*item[0],item[4]))
            if not choices:
                continue
            # With one upstream port, a shared trunk is evidence for every
            # arrowheaded branch. At crossings with several origins, keep
            # similar alternatives as review candidates.
            shared_fork=len(origins-destinations)==1 and port in origins-destinations and len(destinations)>1
            routes = choices if shared_fork else choices[:1]
            if compact_outline and len(choices)>1:
                # A merge can feed the same downstream fork from several inputs.
                # Require the competing destinations to share an initial stroke.
                first=choices[0][5]
                shared=min(9,len(first)//3)
                routes += [item for item in choices if item not in routes and item[5][:shared]==first[:shared]]
                shared_fork=len(routes)>1
            if precise and not shared_fork and choices[0][1]<=1:
                first=choices[0][5]
                trunk=min(18,len(first)//3)
                routes += [option for option in choices[1:] if option[0]>=3 and option[1]<=1 and
                           option[4]!=choices[0][4] and option[5][:trunk]==first[:trunk]]
                shared_fork=len(routes)>1
            for strength,back,cost,a,b,path in routes:
                if (a,b) in seen:
                    continue
                if precise and (b,a) in seen and any(edge["source"]==nodes[b]["id"] and edge["target"]==nodes[a]["id"]
                        and distance(path[0],edge["geometry"][-1])<padding*1.6
                        and distance(path[-1],edge["geometry"][0])<padding*1.6 for edge in edges):
                    continue
                ambiguous=(not shared_fork and len(choices)>1
                           and (choices[1][2]-12*choices[1][0])-(cost-12*strength)<max(16,cost*.14))
                uncertain="Several arrowheads could belong to this stroke. Check the target at the crossing." if ambiguous else None
                item=make_connector(f"e{len(edges)+1}",a,b,path,strength,True,nodes,shapes,scale,uncertain)
                if uncertain:
                    item["candidates"]=list(dict.fromkeys(nodes[choice[4]]["id"] for choice in choices if choice[4]!=b))[:3]
                edges.append(item)
                seen.add((a,b))
                employed.update((path[0],path[-1]) if precise else (a,b))
        if not headed or precise:
            for _,_,_,a,b,path in sorted(pairings,key=lambda item:(item[2],item[3],item[4])):
                endpoints=(path[0],path[-1]) if precise else (a,b)
                if (a,b) in seen or (b,a) in seen or any(endpoint in employed for endpoint in endpoints):
                    continue
                if nodes[a]["type"]==nodes[b]["type"] and nodes[a]["type"] in ("start","end"):
                    continue
                if nodes[b]["type"]=="start" or nodes[a]["type"]=="end" or a>b and nodes[b]["type"]!="end" and nodes[a]["type"]!="start":
                    a,b,path=b,a,path[::-1]
                edges.append(make_connector(f"e{len(edges)+1}",a,b,path,0,False,nodes,shapes,scale))
                seen.add((a,b))
                employed.update(endpoints)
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
    return label_edges(edges,nodes,words,scale,precise)


NOTE_PREFIX = re.compile(r"^(?:note|notes|legend|owner|sla|\*|⚠)(?:\s*[:.-]|$)",re.I)
def arrow_glyph(text):
    return len(text)<=3 and text.upper() not in ("Y","N") and bool(re.fullmatch(r"(?:[VWYJLI]{1,3}|[NW][.,])",text,re.I))


BRANCH_WORD = re.compile(r"^(?:yes|no|y|n|true|false|approved|denied|pass|fail|accept|reject)$",re.I)


def text_rows(words):
    rows=[]
    for word in sorted(words,key=lambda word:(center(word["box"])[1],word["box"][0])):
        _,y,_,h=word["box"]
        for row in reversed(rows[-3:]):
            _,other_y,_,other_h=row[0]["box"]
            if min(y+h,other_y+other_h)-max(y,other_y)>=min(h,other_h)*.47:
                row.append(word)
                break
        else:
            rows.append([word])
    return [sorted(row,key=lambda word:word["box"][0]) for row in rows]


def join_words(words):
    text=" ".join(word["text"] for word in words)
    return re.sub(r" +([,.:;!?])",r"\1",text)


def text_groups(words):
    groups=[]
    for row in text_rows(words):
        phrase=[]
        for word in row:
            if phrase:
                x,_,w,h=phrase[-1]["box"]
                if word["box"][0]-(x+w)>max(9,min(word["box"][3],h)*1.25):
                    groups.append(phrase)
                    phrase=[]
            phrase.append(word)
        if phrase:
            groups.append(phrase)
    return groups


def tight_box(words):
    x=min(word["box"][0] for word in words)
    y=min(word["box"][1] for word in words)
    right=max(word["box"][0]+word["box"][2] for word in words)
    bottom=max(word["box"][1]+word["box"][3] for word in words)
    return (x,y,right-x,bottom-y)


def label_edges(edges,nodes,words,scale,precise=False):
    node_kinds={node["id"]:node["type"] for node in nodes}
    assignments=[]
    groups=text_groups([word for word in words if word["score"]>=.43] if precise else words)
    for index,phrase in enumerate(groups):
        text=join_words(phrase)
        if precise and BRANCH_WORD.fullmatch(text) and not (text.islower() or text.isupper()):
            text=text.title()
        confidence=statistics.mean(word["score"] for word in phrase)
        if confidence<.40 or not re.search(r"[A-Za-z0-9]",text) or NOTE_PREFIX.match(text) or arrow_glyph(text):
            continue
        if len(text)==1 and text.upper() not in ("Y","N") and (precise or not text.isdigit()):
            continue
        box=tight_box(phrase)
        known=bool(BRANCH_WORD.fullmatch(text))
        for edge in edges:
            decision=node_kinds.get(edge["source"])=="decision"
            if precise and not known and confidence<.74 and text.lower()!="return":
                continue
            separation=point_distance(edge["geometry"],box)
            if separation>max(box[3]*(2.1 if decision else 1.0),(76 if decision else 27)*scale if known else 25*scale):
                continue
            if not decision and (len(text)>22 or len(phrase)>3):
                continue
            if len(phrase)>7 or len(text)>78:
                continue
            assignments.append((separation/max(1,box[3])-confidence*.23-(.26 if decision else 0)-(.3 if known else 0),
                                index,edge["id"],text,confidence,box))
    used=set()
    by_id={edge["id"]:edge for edge in edges}
    for _,index,id,text,confidence,box in sorted(assignments):
        if index in used or "label" in by_id[id]:
            continue
        by_id[id]["label"]=dict(text=text,box=box_record(box),
                               confidence=certainty(confidence,"Nearby OCR text"),
                               provenance=provenance("inferred","Text grouped on the same line near the connector"))
        used.add(index)
    return edges,[word for index,phrase in enumerate(groups) if index not in used for word in phrase]


def collapse_branch_badges(nodes, edges):
    """Turn a labeled circle on a decision route into its connector label."""
    by_id = {node["id"]:node for node in nodes}
    removed = set()
    for node in nodes:
        if node.get("symbol")!="reference" or not BRANCH_WORD.fullmatch(node["text"]):
            continue
        badge = node["id"]
        contacts = [edge for edge in edges if badge in (edge["source"],edge["target"])]
        if len(contacts)!=2 or any(not edge["source"] or not edge["target"] for edge in contacts):
            continue
        incoming = next((edge for edge in contacts if edge["target"]==badge and
                         by_id[edge["source"]]["type"]=="decision"),None)
        if incoming is None:
            continue
        outgoing = contacts[1] if contacts[0] is incoming else contacts[0]
        if outgoing["source"]!=badge or incoming["source"]==outgoing["target"]:
            continue
        label = dict(text=node["text"],box=node["box"],confidence=node["ocrConfidence"],
                     provenance=provenance("detected","Branch text inside a connector marker"))
        incoming.update(target=outgoing["target"],geometry=incoming["geometry"]+outgoing["geometry"],label=label)
        if outgoing["uncertain"]:
            incoming.update(direction="unknown",uncertain=True,
                            confidence=certainty(.52,"Review the direction of the line after the branch marker."))
        edges.remove(outgoing)
        removed.add(badge)
    for edge in edges:
        if "candidates" in edge:
            edge["candidates"] = [candidate for candidate in edge["candidates"] if candidate not in removed]
    return [node for node in nodes if node["id"] not in removed], edges


def extract_annotations(words, frames):
    rows=[]
    for phrase in text_groups(words):
        text=join_words(phrase)
        confidence=statistics.mean(word["score"] for word in phrase)
        if confidence<.46 or len(text)<3 or arrow_glyph(text) or not re.search(r"[A-Za-z0-9]{2}",text):
            continue
        box=tight_box(phrase)
        lanes=[frame for frame in frames if frame.type=="lane" and point_near_box(center(box),frame.box,0)]
        frame=min(lanes,key=lambda item:item.box[2]*item.box[3]) if lanes else None
        at_heading=frame is not None and (box[1]-frame.box[1]<max(box[3]*2.4,frame.box[3]*.12)
                                          or box[0]-frame.box[0]<max(15,frame.box[2]*.085))
        kind="lane" if at_heading and not NOTE_PREFIX.match(text) else "note"
        rows.append(dict(text=text,box=box,confidence=confidence,kind=kind))
    notes=[]
    for row in rows:
        x,y,w,h=row["box"]
        preceding=notes[-1] if notes else None
        if preceding and row["kind"]==preceding["kind"]=="note":
            a,b,c,d=preceding["box"]
            if abs(x-a)<max(10,h*.72) and 0<y-(b+d)<max(9,h*.80) and not NOTE_PREFIX.match(row["text"]):
                preceding["text"]+="\n"+row["text"]
                preceding["box"]=(min(x,a),b,max(x+w,a+c)-min(x,a),y+h-b)
                preceding["confidence"]=min(preceding["confidence"],row["confidence"])
                continue
        notes.append(row)
    return [dict(id=f"a{index+1}",text=note["text"],kind=note["kind"],box=box_record(note["box"]),
                 confidence=certainty(note["confidence"],"OCR confidence"),
                 provenance=provenance("detected","Separate text on the registered source image"))
            for index,note in enumerate(notes[:180])]


def build_graph(title,source,prepared,nodes,edges,words,isolated,frames=(),warnings=()):
    h,w=prepared.gray.shape
    observations=[dict(text=word["text"],box=box_record(word["box"]),confidence=certainty(word["score"],"Embedded PDF text" if word.get("native") else "Tesseract OCR"),
                       provenance=provenance("observed","Embedded PDF text registered to the source image") if word.get("native")
                       else provenance("detected","Word bounding box on the registered source image")) for word in words]
    notices=list(warnings)
    if not nodes:
        notices.append(notice("unsupported","No supported flowchart shapes found",
                              "Text may still have been read. Use the original as a reference and add steps and connections manually. This release supports printed or digital flowcharts."))
    annotations=extract_annotations(isolated,frames)
    if any(item["confidence"]["score"]<.66 for item in annotations):
        notices.append(notice("isolated-text","Check text outside the flowchart",
                              "Some annotations have low OCR confidence. Compare them with the highlighted text on the original."))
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
                annotations=annotations,notices=notices,confirmed=[],reviewed=False,
                preparation=dict(rotationDegrees=round(prepared.angle,2),scale=prepared.scale,preservesFullImage=True))


def registered_document_words(image, prepared):
    source_words=image.info.get("flow_words",[])
    if not source_words:
        return []
    h,w=prepared.gray.shape
    angle=math.radians(prepared.angle)
    cosine,sine=math.cos(angle),math.sin(angle)
    result=[]
    for word in source_words:
        x,y,width,height=word["box"]
        xs,ys=[],[]
        for px,py in ((x,y),(x+width,y),(x,y+height),(x+width,y+height)):
            a=(px-image.width/2)*prepared.scale
            b=(py-image.height/2)*prepared.scale
            xs.append(w/2+a*cosine+b*sine)
            ys.append(h/2-a*sine+b*cosine)
        left,top=max(0,round(min(xs))),max(0,round(min(ys)))
        right,bottom=min(w,round(max(xs))),min(h,round(max(ys)))
        if right>left and bottom>top:
            result.append({**word,"box":(left,top,right-left,bottom-top)})
    return result


def analyze(image,title,source,stage=lambda _stage:None,source_ready=lambda _prep:None):
    stage(0)
    dense=max(image.size)>2450
    prepared=prepare(image,dense=dense)
    source_ready(prepared)
    filled = filled_shapes(prepared)
    native=registered_document_words(image,prepared)
    words=read_words(prepared)
    if native:
        words=native+[word for word in words if not any(
            overlaps(word["box"], item["box"]) >= .40 * min(word["box"][2]*word["box"][3], item["box"][2]*item["box"][3])
            for item in native)]
    good=lambda values:sum(word["score"]>.68 for word in values)
    if not filled and not native and (len(words)<2 or good(words)<max(2,len(words)*.38)):
        def orientation_evidence(preview, tokens):
            shapes=find_shapes(preview)
            readable=sum(word["score"]>.72 and any(cv2.pointPolygonTest(shape.contour,center(word["box"]),False)>=0
                                                  for shape in shapes) for word in tokens)
            return len(shapes),readable

        base_shapes,base_readable=orientation_evidence(prepared,words)
        alternatives=[]
        for turn in (1,3,2):
            alternative=prepare(image,turn,dense=dense)
            alternative_words=read_words(alternative,tile_large=False)
            shape_count,readable=orientation_evidence(alternative,alternative_words)
            if shape_count>=max(2,base_shapes*.85) and readable>=max(4,base_readable*1.75+1):
                alternatives.append((readable,alternative,alternative_words))
        if alternatives:
            _,prepared,words=max(alternatives,key=lambda result:result[0])
            source_ready(prepared)
    stage(1)
    outlined=find_shapes(prepared,words)
    hexagons = any(hexagonal_decision(shape.contour,shape.box) for shape in outlined)
    compact_outline = not filled and not hexagons and len(outlined)>=12 and statistics.median(shape.box[3] for shape in outlined)<=52
    fine_lines = bool(filled) or compact_outline or hexagons
    contrast = local_strokes(prepared.gray) if fine_lines else None
    strokes = cv2.threshold(contrast,21,255,cv2.THRESH_BINARY)[1] if fine_lines else None
    lanes,rules = ruled_lanes(prepared, strokes) if filled else ([],[])
    if filled and not lanes:
        lanes=colored_headings(prepared,words)
    detected = combine_shapes(filled,outlined,words,lanes) if filled else outlined
    if fine_lines and not filled:
        detected = find_shapes(prepared,words,precise=True)
        if compact_outline:
            detected = recover_outline_boxes(prepared.ink,strokes,detected,words)
    frames=lanes+[shape for shape in detected if shape.type=="lane"]
    for shape in detected:
        if shape.type!="process" or shape.symbol:
            continue
        first=next((row[0] for row in text_rows([word for word in words if point_near_box(center(word["box"]),shape.box,0)]) if row),None)
        if first and NOTE_PREFIX.match(first["text"]):
            shape.type="note"
            frames.append(shape)
    shapes=[shape for shape in detected if shape.type not in ("lane","note")]
    recovered=[]
    nodes,leftovers=attach_words(prepared,words,shapes,fine_lines,recovered,crop_fallback=compact_outline)
    if fine_lines and not filled:
        keep = [(shape,node) for shape,node in zip(shapes,nodes) if not (
            shape.symbol=="document" and node["ocrConfidence"]["score"]<.44)]
        shapes,nodes = map(list, zip(*keep)) if keep else ([],[])
    if fine_lines:
        leftovers=exterior_labels(contrast,shapes,leftovers)
    headings = [word for word in leftovers if any(point_near_box(center(word["box"]),lane.box,0) for lane in lanes)]
    leftovers = [word for word in leftovers if word not in headings]
    stage(2)
    warnings=[]
    edges,isolated=connectors(prepared,shapes,nodes,leftovers,frames,warnings,strokes,rules,bool(filled),compact_outline)
    isolated += headings
    if len(detected)>=MAX_NODES:
        warnings.append(notice("step-limit","Check a large flowchart",
                               "The detector reached its step limit for one image. Review the original for any omitted steps."))
    stage(3)
    for node,shape in zip(nodes,shapes):
        ins=any(edge["target"]==node["id"] and not edge["uncertain"] for edge in edges)
        outs=any(edge["source"]==node["id"] and not edge["uncertain"] for edge in edges)
        if shape.type=="terminal" and node["type"] in ("start","unknown") and ins and not outs and not re.fullmatch(r"start|begin",node["text"],re.I):
            node.update(type="end",confidence=certainty(.76,"Rounded terminal with incoming connections and no confirmed exit"),
                        provenance=provenance("inferred","Terminal shape, OCR text, and confirmed connector direction"))
        if fine_lines and node["text"]=="Unreadable step" and node["type"] in ("start","end"):
            node["text"] = node["type"].title()
            node["provenance"] = provenance("inferred","Unlabeled terminal shape and its position in the flow")
        if fine_lines and node["text"]=="Unreadable step" and shape.type=="decision" and sum(
                edge["target"]==node["id"] for edge in edges)>1:
            node.update(text="Merge",type="process")
            node["provenance"] = provenance("inferred","Unlabeled diamond where incoming lines converge")
    if filled:
        nodes,edges=collapse_branch_badges(nodes,edges)
    observations = leftovers + headings + recovered if fine_lines else words
    return build_graph(title,source,prepared,nodes,edges,observations,isolated,frames,warnings)
