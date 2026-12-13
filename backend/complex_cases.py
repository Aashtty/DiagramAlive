"""Synthetic regression diagrams for unusual dimensions, symbols, and annotations."""
from __future__ import annotations

import math
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont


class Case(NamedTuple):
    image: Image.Image
    steps: dict[str, tuple[int, int]]
    edges: set[tuple[str, str]]
    phrases: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


class Chart:
    def __init__(self, size, line=4, letters=23):
        self.image = Image.new("RGB", size, "#ffffff")
        self.draw = ImageDraw.Draw(self.image)
        self.line = line
        self.font = ImageFont.load_default(size=letters)
        self.small = ImageFont.load_default(size=round(letters*.78))
        self.edge_ink = "#25384b"
        self.steps = {}
        self.edges = set()

    def step(self, text, x, y, w=160, h=66, kind="process", fill="#ffffff"):
        self.steps[text]=(x,y)
        a,b,c,d=x-w//2,y-h//2,x+w//2,y+h//2
        q=min(24,w//9)
        bounds=(a,b,c,d)
        if kind=="decision":
            points=[(x,b),(c,y),(x,d),(a,y)]
            self.draw.polygon(points,fill=fill,outline=self.edge_ink,width=self.line)
        elif kind in ("terminal","reference"):
            self.draw.rounded_rectangle(bounds,radius=h//2,fill=fill,outline=self.edge_ink,width=self.line)
        elif kind=="data":
            points=[(a+q,b),(c,b),(c-q,d),(a,d)]
            self.draw.polygon(points,fill=fill,outline=self.edge_ink,width=self.line)
        elif kind=="document":
            points=[(a,b),(c,b),(c,d-12),(c-w//5,d-16),(x,d-12),(a+w//5,d),(a,d-1)]
            self.draw.polygon(points,fill=fill,outline=self.edge_ink,width=self.line)
        elif kind=="storage":
            rim=15
            self.draw.ellipse((a,d-2*rim,c,d),fill=fill,outline=self.edge_ink,width=self.line)
            self.draw.rectangle((a,b+rim,c,d-rim),fill=fill)
            self.draw.line([(a,b+rim),(a,d-rim)],fill=self.edge_ink,width=self.line)
            self.draw.line([(c,b+rim),(c,d-rim)],fill=self.edge_ink,width=self.line)
            self.draw.ellipse((a,b,c,b+2*rim),fill=fill,outline=self.edge_ink,width=self.line)
            y+=6
        else:
            self.draw.rectangle(bounds,fill=fill,outline=self.edge_ink,width=self.line)
        self.draw.text((x,y),text,font=self.font,fill="#17293c",anchor="mm")

    def arrow(self, source, target, points, dashed=False, head=True):
        self.edges.add((source,target))
        if dashed:
            for a,b in zip(points,points[1:]):
                length=math.dist(a,b)
                if not length:
                    continue
                for start in range(0,int(length),15):
                    stop=min(start+10,length)
                    left=tuple(k+(l-k)*start/length for k,l in zip(a,b))
                    right=tuple(k+(l-k)*stop/length for k,l in zip(a,b))
                    self.draw.line([left,right],fill=self.edge_ink,width=self.line)
        else:
            self.draw.line(points,fill=self.edge_ink,width=self.line,joint="curve")
        if head:
            before,tip=points[-2:]
            angle=math.atan2(tip[1]-before[1],tip[0]-before[0])
            length=max(12, self.line*4)
            wings=[(tip[0]-length*math.cos(angle+q),tip[1]-length*math.sin(angle+q)) for q in (-.45,.45)]
            self.draw.polygon([tip,*wings],fill=self.edge_ink)

    def label(self, text, xy):
        bounds=self.draw.textbbox(xy,text,font=self.small,anchor="mm")
        x,y,w,h=bounds
        self.draw.rectangle((x-4,y-4,w+5,h+4),fill="#ffffff")
        self.draw.text(xy,text,font=self.small,fill="#263549",anchor="mm")

    def case(self, phrases=(), notes=()):
        return Case(self.image,self.steps,self.edges,phrases,notes)


def wide():
    chart=Chart((5940,520),letters=25)
    labels=["Start",*[f"Work item {n:02}" for n in range(1,27)],"End"]
    for index,label in enumerate(labels):
        x=150+index*208
        chart.step(label,x,250,164,66,"terminal" if index in (0,len(labels)-1) else "process")
        if index:
            chart.arrow(labels[index-1],label,[(x-208+82,250),(x-82,250)])
    chart.draw.text((70,420),"Note: Archive the batch summary.",font=chart.font,fill="#1c354d")
    return chart.case(notes=("Note: Archive the batch summary.",))


def tall():
    chart=Chart((505,6120),letters=25)
    labels=["Start",*[f"Station {n:02}" for n in range(1,38)],"End"]
    for index,label in enumerate(labels):
        y=100+index*154
        chart.step(label,250,y,210,68,"terminal" if index in (0,len(labels)-1) else "process")
        if index:
            chart.arrow(labels[index-1],label,[(250,y-154+34),(250,y-34)])
    return chart.case()


def annotations():
    chart=Chart((1380,1150),line=5,letters=31)
    chart.step("Start",688,95,210,77,"terminal")
    chart.step("Check request",688,250,260,92,"process","#e9f3fe")
    chart.step("Ready to file?",688,440,330,145,"decision","#f0f6ff")
    chart.step("Read input",357,719,302,100,"data","#dfeffc")
    chart.step("Issue summary",985,719,302,104,"document","#f6f1e1")
    chart.step("End",688,1010,210,78,"terminal")
    chart.arrow("Start","Check request",[(688,133),(688,204)])
    chart.arrow("Check request","Ready to file?",[(688,296),(688,368)])
    chart.arrow("Ready to file?","Read input",[(523,440),(357,440),(357,670)])
    chart.arrow("Ready to file?","Issue summary",[(853,440),(985,440),(985,668)],dashed=True)
    chart.arrow("Read input","End",[(357,769),(357,906),(688,906),(688,971)])
    chart.arrow("Issue summary","End",[(985,761),(985,906),(688,906),(688,971)])
    chart.label("Needs more info",(357,555))
    chart.label("Ready to publish",(985,555))
    chart.draw.rectangle((840,142,1340,295),outline="#728093",width=4)
    chart.draw.text((854,160),"Note: Save copies to the archive.",font=chart.font,fill="#203043")
    chart.draw.text((854,208),"Retain records for two years.",font=chart.font,fill="#203043")
    return chart.case(phrases=("Needs more info","Ready to publish"),
                      notes=("Note: Save copies to the archive.","Retain records for two years."))


def lanes():
    chart=Chart((1380,1160),line=5,letters=28)
    chart.draw.rectangle((37,55,1345,560),outline="#536479",width=5)
    chart.draw.rectangle((37,560,1345,1120),outline="#536479",width=5)
    chart.draw.text((69,79),"Intake desk",font=chart.font,fill="#26374b")
    chart.draw.text((69,596),"Dispatch team",font=chart.font,fill="#26374b")
    chart.step("Start",390,275,214,86,"terminal")
    chart.step("Log case",935,275,247,92,fill="#ddecfb")
    chart.step("Assign team",935,800,247,92,fill="#faf1da")
    chart.step("End",390,800,214,86,"terminal")
    chart.arrow("Start","Log case",[(497,275),(812,275)])
    chart.arrow("Log case","Assign team",[(935,321),(935,754)])
    chart.arrow("Assign team","End",[(812,800),(497,800)])
    return chart.case(notes=("Intake desk","Dispatch team"))


def fork():
    chart=Chart((1050,970),line=6,letters=29)
    chart.step("Start",525,95,235,89,"terminal")
    chart.step("Route request",525,320,315,151,"decision")
    chart.step("Desk A",270,640,255,89)
    chart.step("Desk B",785,640,255,89)
    chart.step("End",525,865,235,89,"terminal")
    chart.arrow("Start","Route request",[(525,139),(525,245)])
    chart.arrow("Route request","Desk A",[(525,395),(525,480),(270,480),(270,596)])
    chart.arrow("Route request","Desk B",[(525,395),(525,480),(785,480),(785,596)])
    chart.arrow("Desk A","End",[(270,684),(270,744),(525,744),(525,821)])
    chart.arrow("Desk B","End",[(785,684),(785,744),(525,744),(525,821)])
    chart.label("Team available",(270,535))
    chart.label("Send to backup",(785,535))
    return chart.case(phrases=("Team available","Send to backup"))


def small():
    chart=Chart((610,710),line=4,letters=30)
    chart.step("Start",305,110,260,68,"terminal")
    chart.step("Log case",305,338,328,79)
    chart.step("End",305,590,231,72,"terminal")
    chart.arrow("Start","Log case",[(305,144),(305,299)])
    chart.arrow("Log case","End",[(305,377),(305,554)])
    chart.image=chart.image.resize((244,284),Image.Resampling.LANCZOS)
    chart.steps={label:(round(x*.4),round(y*.4)) for label,(x,y) in chart.steps.items()}
    return chart.case()


def symbols():
    chart=Chart((1480,780),line=5,letters=24)
    chart.step("Start",130,385,182,88,"terminal")
    chart.step("Input values",392,385,220,102,"data","#e2f3fb")
    chart.step("Create document",690,385,254,106,"document","#fff7de")
    chart.step("Store record",1030,385,240,120,"storage","#edf3fd")
    chart.step("End",1330,385,180,86,"terminal")
    chart.arrow("Start","Input values",[(221,385),(291,385)])
    chart.arrow("Input values","Create document",[(490,385),(563,385)])
    chart.arrow("Create document","Store record",[(817,385),(910,385)])
    chart.arrow("Store record","End",[(1150,385),(1240,385)])
    return chart.case()


CASES = {"wide": wide, "tall": tall, "annotations": annotations, "swimlanes": lanes, "shared-trunk": fork, "small": small, "symbols": symbols}
