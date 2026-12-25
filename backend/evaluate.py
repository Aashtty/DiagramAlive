"""Generate and score an auditable synthetic flowchart recognition corpus."""
from __future__ import annotations

import argparse
import copy
import io
import json
import math
import random
import re
import time
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageFont

from .complex_cases import CASES
from .recognition import analyze, center, xywh
from .sample_data import HEIGHT, WIDTH, edge, node, other_samples, render, triage

TASKS = [
    ("Receive expense claim", "Requires approval?", "Request approval", "Check receipts", "Record decision", "Close claim"),
    ("Check application", "Is it complete?", "Verify details", "Request details", "Send update", "Finish intake"),
    ("Read equipment alert", "Is it critical?", "Notify technician", "Open work order", "Record outcome", "Close case"),
    ("Scan returned item", "Is it damaged?", "Inspect item", "Restock item", "Update inventory", "End"),
    ("Open access request", "Manager approved?", "Grant access", "Request approval", "Log decision", "Close request"),
    ("Review maintenance task", "Inspection passed?", "Send report", "Repeat inspection", "Update records", "Complete task"),
]
DIFFICULTIES = ("digital", "thin lines", "rotated", "simulated scan", "blurred", "missing heads")
FONTS = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationMono-Regular.ttf",
]
TOPOLOGIES = ("linear", "split", "retry", "crossing", "merge")


def graph_for(index):
    task = TASKS[(index * 5 + index // 7) % len(TASKS)]
    variant = TOPOLOGIES[index % len(TOPOLOGIES)]
    examples = {record[0]: record for record in other_samples()}
    if variant == "linear":
        nodes = [
            node("start","Start","start",235,50,96),node("one",task[0],"process",235,143,218),
            node("two",task[2],"process",235,236,190),node("three",task[4],"process",235,329,198),
            node("end",task[5],"end",235,422,171),
        ]
        edges = [edge(f"e{i}",a["id"],b["id"],[[235,a["box"]["y"]+a["box"]["height"]],[235,b["box"]["y"]]])
                 for i,(a,b) in enumerate(zip(nodes,nodes[1:]))]
    else:
        record = triage() if variant=="merge" else examples[{"split":"library-return","retry":"payment-retry","crossing":"incident-routing"}[variant]]
        nodes,edges=copy.deepcopy(record[-2:])
        replacements=[task[0],task[1],task[2],task[3],task[4],task[5]]
        if variant=="split":
            replacements[3],replacements[4]=task[5],"Complete return"
        elif variant=="retry":
            replacements[2],replacements[3]=task[3],task[2]
            replacements[4]=task[5]
        elif variant=="crossing":
            replacements[4],replacements[5]="End monitoring",task[5]
        for item,text in zip(nodes[1:],replacements):
            item["text"]=text
        for item in edges:
            item.update(direction="forward",uncertain=False)
            item.pop("candidates",None)
    rng=random.Random(7810+index)
    dx,dy=rng.randrange(-8,9),rng.randrange(-7,8)
    for item in nodes:
        item["box"]["x"]+=dx
        item["box"]["y"]+=dy
    for item in edges:
        item["geometry"]=[[x+dx,y+dy] for x,y in item["geometry"]]
        if item.get("label",{}).get("box"):
            item["label"]["box"]["x"]+=dx
            item["label"]["box"]["y"]+=dy
    return nodes,edges,variant


def make_case(index):
    rng=random.Random(19732+index)
    nodes,edges,topology=graph_for(index)
    difficulty=DIFFICULTIES[(index//5+index%5)%len(DIFFICULTIES)]
    font_index=rng.randrange(3)
    family=next((candidate for candidate in FONTS[font_index::3] if Path(candidate).is_file()),None)
    font=ImageFont.truetype(family,39) if family else None
    drawn=copy.deepcopy(edges)
    missing=[]
    if difficulty=="missing heads":
        for item in rng.sample(drawn,k=min(2,len(drawn))):
            item["uncertain"]=True
            missing.append(item["id"])
    image=render(nodes,drawn,font_override=font,stroke=3 if difficulty=="thin lines" else 5)
    angle=0
    if difficulty=="rotated" or difficulty=="simulated scan" and index%3==0:
        angle=rng.choice([-8,-5,4,7])
        image=image.rotate(angle,Image.Resampling.BICUBIC,expand=True,fillcolor="#fffefa")
    if difficulty=="blurred":
        image=image.filter(ImageFilter.GaussianBlur(rng.uniform(2.1,4.3)))
    if difficulty=="simulated scan":
        pixels=np.array(image).astype("float32")
        noise=np.random.default_rng(index+490).normal(0,6,pixels.shape[:2])
        gradient=np.linspace(-18,0,pixels.shape[1])
        pixels=np.clip(pixels+noise[:,:,None]+gradient[None,:,None],0,255)
        image=Image.fromarray(pixels.astype("uint8")).filter(ImageFilter.GaussianBlur(.75))
        jpeg=io.BytesIO()
        image.save(jpeg,"JPEG",quality=48)
        image=Image.open(jpeg).convert("RGB")
    return image,dict(id=f"case-{index:02d}",split="holdout" if index%3==2 else "development",topology=topology,
                      difficulty=difficulty,rotation=angle,font=Path(family).name if family else "Pillow default",
                      missingArrowheads=missing,width=WIDTH,height=HEIGHT,nodes=nodes,edges=edges)


def nodes_match(truth,graph,image):
    w,h=image.size
    scale=graph["preparation"]["scale"]
    angle=math.radians(truth["rotation"]+graph["preparation"]["rotationDegrees"])
    cosine,sine=math.cos(angle),math.sin(angle)
    pairs=[]
    for node in truth["nodes"]:
        x,y=center(xywh(node["box"]))
        x,y=(x-WIDTH/2)*3*scale,(y-HEIGHT/2)*3*scale
        a,b=graph["width"]/2+cosine*x+sine*y, graph["height"]/2-sine*x+cosine*y
        for predicted in graph["nodes"]:
            px,py=center(xywh(predicted["box"]))
            d=math.hypot(a-px,b-py)
            if d<39*3*scale:
                pairs.append((d,node["id"],predicted["id"]))
    mapping={}
    used=set()
    for _,actual,predicted in sorted(pairs):
        if actual not in mapping and predicted not in used:
            mapping[actual]=predicted
            used.add(predicted)
    return mapping


def distance(a,b):
    row=list(range(len(b)+1))
    for i,first in enumerate(a,1):
        updated=[i]
        for j,second in enumerate(b,1):
            updated.append(min(updated[-1]+1,row[j]+1,row[j-1]+(first!=second)))
        row=updated
    return row[-1]


def normalized(text):
    return re.findall(r"\b[\w]+\b",text.casefold())


def score(image,truth,graph,seconds):
    matches=nodes_match(truth,graph,image)
    predicted_nodes={item["id"]:item for item in graph["nodes"]}
    actual_edges=set()
    directed=[]
    labels=[]
    for item in truth["edges"]:
        a,b=matches.get(item["source"]),matches.get(item["target"])
        if a and b:
            actual_edges.add(frozenset((a,b)))
            directed.append((a,b))
            if item.get("label"):
                labels.append((a,b,item["label"]["text"]))
    predictions={(item["source"],item["target"]):item for item in graph["edges"] if item.get("source") and item.get("target")}
    predicted_pairs={frozenset(pair) for pair in predictions}
    detected=actual_edges & predicted_pairs
    direction=sum((a,b) in predictions and predictions[(a,b)]["direction"]=="forward" and not predictions[(a,b)]["uncertain"] for a,b in directed)
    label_count=0
    for a,b,label in labels:
        candidate=predictions.get((a,b)) or predictions.get((b,a))
        label_count+=bool(candidate and normalized(candidate.get("label",{}).get("text",""))==normalized(label))
    word_errors,words=0,0
    type_correct=0
    for node in truth["nodes"]:
        correct=normalized(node["text"])
        comparison=predicted_nodes.get(matches.get(node["id"]),{})
        word_errors+=distance(correct,normalized(comparison.get("text","")))
        words+=len(correct)
        type_correct+=comparison.get("type")==node["type"]
    flagged=bool(graph["notices"] or any(e["uncertain"] or e.get("label",{}).get("confidence",{}).get("score",1)<.66 for e in graph["edges"]) or
                 any(n["ocrConfidence"]["score"]<.66 or n["type"]=="unknown" for n in graph["nodes"]))
    needs_review=flagged or word_errors>0 or len(matches)<len(truth["nodes"]) or len(detected)<len(truth["edges"]) or len(predictions)!=len(truth["edges"]) or direction<len(truth["edges"])
    direction_wrong=sum((b,a) in predictions and predictions[(b,a)]["direction"]=="forward" and not predictions[(b,a)]["uncertain"]
                        for a,b in directed if a!=b)
    return dict(nodeHits=len(matches),nodesExpected=len(truth["nodes"]),nodesPredicted=len(graph["nodes"]),typeHits=type_correct,
                edgeHits=len(detected),edgesExpected=len(truth["edges"]),edgesPredicted=len(graph["edges"]),
                directionHits=direction,directionErrors=direction_wrong,labelHits=label_count,
                labelsExpected=sum(bool(item.get("label")) for item in truth["edges"]),words=words,wordErrors=word_errors,
                needsReview=int(needs_review),flagged=int(flagged),seconds=seconds)


def metrics(rows):
    count=len(rows)
    values={key:sum(row["metrics"][key] for row in rows) for key in rows[0]["metrics"]}
    def ratio(a,b):
        return round(values[a]/values[b]*100,1) if values[b] else None
    return dict(diagrams=count,nodePrecision=ratio("nodeHits","nodesPredicted"),nodeRecall=ratio("nodeHits","nodesExpected"),
                nodeTypeAccuracy=ratio("typeHits","nodeHits"),ocrWordErrorRate=ratio("wordErrors","words"),
                edgePrecision=ratio("edgeHits","edgesPredicted"),edgeRecall=ratio("edgeHits","edgesExpected"),
                directionAccuracy=ratio("directionHits","edgeHits"),directionAccuracyWhenResolved=round(
                    values["directionHits"]/(values["directionHits"]+values["directionErrors"])*100,1)
                    if values["directionHits"]+values["directionErrors"] else None,
                branchLabelAccuracy=ratio("labelHits","labelsExpected"),correctionRate=round(100*values["needsReview"]/count,1),
                flaggedRate=round(100*values["flagged"]/count,1),
                medianRecognitionSeconds=round(float(np.median([row["metrics"]["seconds"] for row in rows])),3))


def match_complex_nodes(case, graph):
    sx=graph["width"]/case.image.width
    sy=graph["height"]/case.image.height
    pairs=[]
    for label,(x,y) in case.steps.items():
        for node in graph["nodes"]:
            px,py=center(xywh(node["box"]))
            error=math.hypot(x-px/sx,y-py/sy)
            if error<34:
                pairs.append((error,label,node["id"]))
    mapping={}
    occupied=set()
    for _, label, id in sorted(pairs):
        if label not in mapping and id not in occupied:
            mapping[label]=id
            occupied.add(id)
    return mapping


def score_complex(name, case, graph, seconds):
    mapping=match_complex_nodes(case, graph)
    predicted=graph["nodes"]
    nodes_by_id={node["id"]:node for node in predicted}
    confirmed={(edge["source"],edge["target"]) for edge in graph["edges"] if edge["direction"]=="forward"}
    correct_edges=sum((mapping.get(source),mapping.get(target)) in confirmed for source,target in case.edges)
    detected_notes=" ".join(note["text"] for note in graph.get("annotations",[]))
    labels={edge.get("label",{}).get("text") for edge in graph["edges"]}
    return dict(case=name,size=list(case.image.size),stepsExpected=len(case.steps),stepsPredicted=len(predicted),
                stepsMatched=len(mapping),labelsMatched=sum(normalized(label)==normalized(nodes_by_id[id]["text"]) for label,id in mapping.items()),
                connectionsExpected=len(case.edges),connectionsConfirmed=len(confirmed),connectionsMatched=correct_edges,
                annotationsExpected=len(case.notes),annotationsMatched=sum(text in detected_notes for text in case.notes),
                branchPhrasesExpected=len(case.phrases),branchPhrasesMatched=sum(text in labels for text in case.phrases),
                recognitionSeconds=round(seconds,3))


def complex_results():
    results=[]
    for name,make in CASES.items():
        case=make()
        start=time.perf_counter()
        graph=analyze(case.image,name,"")
        results.append(score_complex(name,case,graph,time.perf_counter()-start))
    return results


def corpus_cases(split, corpus=None):
    """Read the archived pixels and truth, or generate the original cases."""
    if corpus is None:
        for index in range(60):
            group = "holdout" if index%3==2 else "development"
            if split in ("all", group):
                yield make_case(index)
        return
    with zipfile.ZipFile(corpus) as archive:
        for member in sorted(archive.namelist()):
            if not member.endswith(".png") or split!="all" and not member.startswith(split+"/"):
                continue
            truth = json.loads(archive.read(member.removesuffix(".png")+".json"))
            with Image.open(io.BytesIO(archive.read(member))) as image:
                yield image.convert("RGB"), truth


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=Path("evaluation"))
    parser.add_argument("--split",choices=("development","holdout","all"),default="all")
    parser.add_argument("--skip-archive",action="store_true")
    parser.add_argument("--corpus",type=Path,help="Read the same pixels and labels from an existing corpus archive.")
    args=parser.parse_args()
    if args.corpus and not args.skip_archive and args.corpus.resolve()==(args.output/"corpus.zip").resolve():
        parser.error("Use --skip-archive or a separate --output directory to preserve the input corpus.")
    args.output.mkdir(parents=True,exist_ok=True)
    archive=None if args.skip_archive else zipfile.ZipFile(args.output/"corpus.zip","w",zipfile.ZIP_DEFLATED)
    rows=[]
    try:
        for image,truth in corpus_cases(args.split,args.corpus):
            split=truth["split"]
            if archive:
                encoded=io.BytesIO()
                image.save(encoded,"PNG",optimize=True)
                archive.writestr(f"{split}/{truth['id']}.png",encoded.getvalue())
                archive.writestr(f"{split}/{truth['id']}.json",json.dumps(truth,indent=2))
            then=time.perf_counter()
            result=analyze(image,truth["id"],"")
            elapsed=time.perf_counter()-then
            rows.append({key:value for key,value in truth.items() if key not in ("nodes","edges")} | {"metrics":score(image,truth,result,elapsed)})
    finally:
        if archive:
            archive.close()
    groups=defaultdict(list)
    for row in rows:
        groups[row["split"]].append(row)
        groups[row["split"]+"/"+row["difficulty"]].append(row)
    aggregated={name:metrics(group) for name,group in sorted(groups.items())}
    report={"metrics":aggregated,"byDiagram":rows,"complexCases":complex_results()}
    (args.output/"results.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({name:values for name,values in aggregated.items() if "/" not in name},indent=2))


if __name__=="__main__":
    main()
