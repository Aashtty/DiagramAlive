"""Authored sample projects and raster originals shipped with the workspace."""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "public" / "samples"
WIDTH, HEIGHT = 470, 496
CERTAIN = {"score": 1, "reason": "Authored sample"}
AUTHORED = {"kind": "authored", "evidence": "Known sample graph"}


def node(id, text, kind, x, y, w=160, h=40):
    return dict(id=id, type=kind, text=text, box=dict(x=x-w/2, y=y-h/2, width=w, height=h),
                ocrConfidence=CERTAIN, confidence=CERTAIN, provenance=AUTHORED, history=[])


def edge(id, source, target, points, label=None, uncertain=False, box=None):
    item = dict(id=id, source=source, target=target, direction="forward",
                geometry=points, confidence=CERTAIN, provenance=AUTHORED, history=[])
    if label:
        item["label"] = dict(text=label, confidence=CERTAIN, provenance=AUTHORED)
        if box:
            x, y = box
            item["label"]["box"] = dict(x=x-16, y=y-8, width=32, height=16)
    if uncertain:
        item.update(uncertain=True, direction="unknown", candidates=["queue", "escalate"],
                    confidence=dict(score=.58, reason="The arrowhead is faint on the No branch. Compare the line with both possible destinations."),
                    provenance=dict(kind="inferred", evidence="Line leaves the decision. Arrowhead is too faint to confirm its destination."))
    return item


def triage():
    nodes = [
        node("start", "Start", "start", 235, 42, 100, 34),
        node("receive", "Receive support ticket", "process", 235, 116, 188),
        node("urgent", "Is it urgent?", "decision", 235, 201, 216, 84),
        node("escalate", "Escalate to on-call", "process", 113, 308, 169),
        node("queue", "Add to standard queue", "process", 357, 308, 180),
        node("resolve", "Resolve ticket", "process", 235, 393, 153),
        node("close", "Close ticket", "end", 235, 462, 115, 34),
    ]
    edges = [
        edge("e1", "start", "receive", [[235, 59], [235, 96]]),
        edge("e2", "receive", "urgent", [[235, 136], [235, 159]]),
        edge("e3", "urgent", "escalate", [[127, 201], [113, 201], [113, 288]], "Yes", box=(113, 253)),
        edge("e4", "urgent", "queue", [[343, 201], [357, 201], [357, 288]], "No", box=(357, 253), uncertain=True),
        edge("e5", "escalate", "resolve", [[113, 328], [113, 352], [235, 352], [235, 373]]),
        edge("e6", "queue", "resolve", [[357, 328], [357, 352], [235, 352], [235, 373]]),
        edge("e7", "resolve", "close", [[235, 413], [235, 445]]),
    ]
    return "support-ticket-triage", "Support ticket triage", "Follow a support ticket from intake to resolution.", "Decision · 2 branches", "git", nodes, edges


def other_samples():
    yield (
        "library-return", "Library book return", "A simple return with a choice between two outcomes.", "Two endings", "book",
        [node("start","Start","start",235,50,100), node("scan","Scan returned book","process",235,128,185),
         node("late","Is it overdue?","decision",235,220,190,80), node("fee","Record late fee","process",115,337),
         node("clear","Clear loan","end",355,337,140), node("end","Notify borrower","end",115,432,145)],
        [edge("a","start","scan",[[235,70],[235,108]]), edge("b","scan","late",[[235,148],[235,180]]),
         edge("c","late","fee",[[140,220],[115,220],[115,317]],"Yes",box=(115,281)),
         edge("d","late","clear",[[330,220],[355,220],[355,317]],"No",box=(355,281)),
         edge("e","fee","end",[[115,357],[115,412]])],
    )
    yield (
        "payment-retry", "Payment and retry", "Explore a retry loop without repeating steps forever.", "Retry loop", "loop",
        [node("start","Start","start",235,50,95), node("pay","Check payment","process",235,135),
         node("ok","Payment accepted?","decision",235,236,235,84), node("retry","Retry payment","process",120,349),
         node("receipt","Send receipt","process",350,349), node("end","Complete","end",350,441,105)],
        [edge("a","start","pay",[[235,70],[235,115]]),edge("b","pay","ok",[[235,155],[235,194]]),
         edge("c","ok","retry",[[117.5,236],[120,329]],"No",box=(120,289)),
         edge("d","ok","receipt",[[352.5,236],[350,329]],"Yes",box=(350,289)),
         edge("e","retry","pay",[[40,349],[26,349],[26,135],[155,135]]),edge("f","receipt","end",[[350,369],[350,421]])],
    )
    yield (
        "publishing-check", "Publishing checklist", "Repair a missed arrowhead before sharing a handout.", "Missing arrowhead", "file",
        [node("start","Start","start",235,42,95),node("draft","Review handout","process",235,125),
         node("ready","Ready to share?","decision",235,220,210,80),node("escalate","Share handout","process",115,335),
         node("queue","Revise draft","process",355,335),node("end","Finish","end",115,429,95)],
        [edge("a","start","draft",[[235,62],[235,105]]),edge("b","draft","ready",[[235,145],[235,180]]),
         edge("c","ready","escalate",[[130,220],[115,220],[115,315]],"Yes",box=(115,278)),
         edge("d","ready","queue",[[340,220],[355,220],[355,315]],"No",box=(355,278),uncertain=True),
         edge("e","escalate","end",[[115,355],[115,409]]),edge("f","queue","draft",[[435,335],[449,335],[449,125],[315,125]])],
    )
    yield (
        "incident-routing", "Incident routing", "Find a step amid crossing lines and parallel outcomes.", "Crossing lines", "git",
        [node("start","Start","start",235,35,95),node("incident","Log incident","process",235,108),
         node("kind","Service outage?","decision",235,198,213,81),node("tech","Notify engineer","process",117,302),
         node("ops","Notify operations","process",353,302),node("watch","Start monitoring","end",117,439),
         node("page","Page service owner","end",353,439,170)],
        [edge("a","start","incident",[[235,55],[235,88]]),edge("b","incident","kind",[[235,128],[235,158]]),
         edge("c","kind","tech",[[129,198],[117,198],[117,282]],"Yes",box=(117,250)),
         edge("d","kind","ops",[[341,198],[353,198],[353,282]],"No",box=(353,250)),
         edge("e","tech","page",[[117,322],[353,419]]),edge("f","ops","watch",[[353,322],[117,419]])],
    )
    base = list(triage())
    base[:5] = ["blurry-intake", "Blurry intake scan", "Compare uncertain text and a faint connection with the source.", "Low-quality scan", "scan"]
    base[5][1] = dict(base[5][1], text="Receive supp0rt ticket", ocrConfidence=dict(score=.52, reason="Blurred print"))
    yield tuple(base)


def render(nodes, edges, blurry=False, font_override=None, stroke=4):
    if blurry:
        nodes = [dict(n, text="Receive support ticket" if n["id"] == "receive" else n["text"]) for n in nodes]
    scale = 3
    image = Image.new("RGB", (WIDTH*scale, HEIGHT*scale), "#fffefa")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("DejaVuSans.ttf", 13*scale) if Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf").exists() else ImageFont.load_default(size=13*scale)
    font = font_override or font
    small = ImageFont.load_default(size=11*scale)

    def p(point):
        return tuple(round(n*scale) for n in point)

    import math
    ink = "#414a46"
    for item in edges:
        points = item["geometry"]
        draw.line([p(point) for point in points], fill=ink, width=stroke, joint="curve")
        a, b = points[-2:]
        angle = math.atan2(b[1]-a[1], b[0]-a[0])
        if not item.get("uncertain"):
            wings = [(b[0]-8*math.cos(angle+n), b[1]-8*math.sin(angle+n)) for n in [-.46,.46]]
            draw.polygon([p(b), *[p(w) for w in wings]], fill=ink)
        label = item.get("label", {})
        if "box" in label:
            box = label["box"]
            x, y = box["x"]+16, box["y"]+8
            draw.rectangle([p((x-13,y-9)),p((x+13,y+9))],fill="#fffefa")
            draw.text(p((x,y)), label["text"], font=small, anchor="mm", fill=ink)
    for item in nodes:
        box = item["box"]
        x, y, w, h = [box[key] for key in ("x","y","width","height")]
        fill = "#fffefa"
        bounds = [p((x,y)),p((x+w,y+h))]
        if item["type"] == "decision":
            points = [p((x+w/2,y)), p((x+w,y+h/2)),p((x+w/2,y+h)),p((x,y+h/2))]
            draw.polygon(points, fill=fill, outline=ink, width=stroke)
        elif item["type"] in ("start", "end"):
            draw.rounded_rectangle(bounds, radius=h*scale/2, fill=fill, outline=ink, width=stroke)
        else:
            draw.rounded_rectangle(bounds, radius=2*scale, fill=fill, outline=ink, width=stroke)
        draw.text(p((x+w/2,y+h/2)),item["text"],font=font,anchor="mm",fill="#293330")
    return image.filter(ImageFilter.GaussianBlur(3.1)) if blurry else image


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    samples = []
    for id,title,description,tag,graphic,nodes,edges in [triage(), *other_samples()]:
        source = "/samples/" + id + ".png"
        graph = dict(title=title,description=description,width=WIDTH,height=HEIGHT,source=source,
                     nodes=nodes,edges=edges,observations=[],notices=[],confirmed=[],reviewed=False)
        samples.append(dict(id=id,title=title,description=description,tag=tag,graphic=graphic,graph=graph))
        render(nodes, edges, id == "blurry-intake").save(OUT / (id + ".png"), optimize=True)
        truth = json.loads(json.dumps(graph))
        for item in truth["edges"]:
            item.update(direction="forward", uncertain=False, confidence=CERTAIN, provenance=AUTHORED)
            item.pop("candidates", None)
        if id == "blurry-intake":
            truth["nodes"][1].update(text="Receive support ticket",ocrConfidence=CERTAIN)
        (OUT / (id + ".json")).write_text(json.dumps(truth, indent=2) + "\n")
    from .complex_cases import annotations
    from .recognition import analyze

    annotated=annotations()
    name="annotated-request"
    title="Annotated request routing"
    description="Follow a shared process with a dashed branch, a document, and a two-line note."
    source="/samples/"+name+".webp"
    annotated.image.save(OUT/(name+".webp"),lossless=True)
    reconstructed=analyze(annotated.image,title,source)
    reconstructed["description"]=description
    samples.append(dict(id=name,title=title,description=description,tag="Notes and symbols",graphic="file",graph=reconstructed))
    truth=dict(steps=annotated.steps,connections=sorted(annotated.edges),branchLabels=annotated.phrases,annotations=annotated.notes)
    (OUT/(name+".json")).write_text(json.dumps(truth,indent=2)+"\n")
    (ROOT / "src" / "samples.json").write_text(json.dumps(samples, indent=2) + "\n")


if __name__ == "__main__":
    main()
