import io
import unittest
from pathlib import Path

import pymupdf
from PIL import Image

from backend.complex_cases import CASES, Chart
from backend.recognition import InputError, analyze, attach_words, decode, find_shapes, prepare, read_words
from backend.sample_data import OUT

ROOT = Path(__file__).resolve().parents[1]


class DecodeTests(unittest.TestCase):
    def test_format_is_checked_in_addition_to_the_extension(self):
        with self.assertRaisesRegex(InputError, "extension"):
            decode((OUT / "support-ticket-triage.png").read_bytes(), "diagram.jpg")

    def test_empty_and_tiny_files_are_rejected(self):
        with self.assertRaises(InputError):
            decode(b"", "diagram.png")
        payload = io.BytesIO()
        Image.new("RGB", (10, 10)).save(payload, format="PNG")
        with self.assertRaisesRegex(InputError, "48 pixels"):
            decode(payload.getvalue(), "tiny.png")

    def test_pdf_is_rendered_and_extra_pages_are_rejected(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page(width=370, height=460)
            page.insert_text((50,60), "Check equipment")
            raster = decode(pdf.tobytes(), "diagram.pdf")
            self.assertGreater(raster.width, 370)
            self.assertGreater(raster.height, 460)
            pdf.new_page()
            with self.assertRaisesRegex(InputError, "single-page"):
                decode(pdf.tobytes(), "diagram.pdf")

    def test_jpeg_exif_orientation_is_applied(self):
        source = Image.new("RGB", (190, 110), "white")
        exif = source.getexif()
        exif[274] = 6
        payload = io.BytesIO()
        source.save(payload, format="JPEG", exif=exif)
        self.assertEqual(decode(payload.getvalue(), "photo.jpg").size, (110, 190))


class RecognitionTests(unittest.TestCase):
    def test_crop_free_deskew_and_shape_detection(self):
        with Image.open(OUT / "support-ticket-triage.png") as image:
            tilted = image.rotate(5, expand=True, fillcolor="white")
            work = prepare(tilted)
        self.assertLess(abs(work.angle + 5), 1.2)
        nodes, _ = attach_words(work, read_words(work), find_shapes(work))
        self.assertEqual(len(nodes), 7)
        self.assertEqual(sum(node["type"] == "decision" for node in nodes), 1)

    def test_ambiguous_head_is_never_a_confirmed_connection(self):
        stage = []
        with Image.open(OUT / "support-ticket-triage.png") as image:
            graph = analyze(image, "Triage", "image.png", stage.append)
        self.assertEqual(stage, [0, 1, 2, 3])
        self.assertEqual(len(graph["nodes"]), 7)
        edges = {edge.get("label", {}).get("text"): edge for edge in graph["edges"]}
        self.assertEqual(edges["Yes"]["direction"], "forward")
        self.assertEqual(edges["No"]["direction"], "unknown")
        self.assertTrue(edges["No"]["uncertain"])
        self.assertTrue(graph["preparation"]["preservesFullImage"])
        self.assertFalse(graph["reviewed"])

    def test_same_printed_flowchart_reconstructs_from_jpeg_and_pdf(self):
        fixture = ROOT / "tests" / "fixtures" / "equipment-inspection.png"
        with Image.open(fixture) as image:
            for name, kind in (("inspection.jpg","JPEG"), ("inspection.pdf","PDF")):
                with self.subTest(format=kind):
                    file = io.BytesIO()
                    image.save(file,format=kind)
                    graph = analyze(decode(file.getvalue(), name),"Inspection","source")
                    self.assertEqual(len(graph["nodes"]),4)
                    self.assertEqual([item["text"] for item in graph["nodes"]][1:3],
                                     ["Inspect equipment","Record inspection"])

    def test_recognition_keeps_the_return_edge(self):
        with Image.open(OUT / "payment-retry.png") as image:
            graph = analyze(image, "Payment and retry", "image.png")
        by_text = {item["text"]: item["id"] for item in graph["nodes"]}
        edge = next(edge for edge in graph["edges"] if edge["source"] == by_text["Retry payment"] and edge["target"] == by_text["Check payment"])
        self.assertEqual(edge["direction"], "forward")

    def test_unseen_fixture_reconstructs_the_full_process(self):
        with Image.open(ROOT / "tests" / "fixtures" / "equipment-inspection.png") as image:
            graph = analyze(image, "Equipment inspection", "image.png")
        self.assertEqual([node["text"] for node in graph["nodes"]], ["Start","Inspect equipment","Record inspection","End"])
        self.assertEqual({(edge["source"],edge["target"],edge["direction"]) for edge in graph["edges"]},
                         {("n1","n2","forward"),("n2","n3","forward"),("n3","n4","forward")})


class ComplexRecognitionTests(unittest.TestCase):
    def test_compact_merge_and_fork_connects_feeds_to_both_outlets(self):
        chart=Chart((1150,1450),line=3,letters=19)
        for name,x,y in (("Feed A",255,170),("Feed B",895,170),("Outlet A",310,530),("Outlet B",840,530)):
            chart.step(name,x,y,158,42)
        for index in range(8):
            chart.step(f"Batch {index+1}",195+(index%3)*370,820+(index//3)*155,158,42)
        for source,x in (("Feed A",255),("Feed B",895)):
            for target,end_x in (("Outlet A",310),("Outlet B",840)):
                chart.arrow(source,target,[(x,191),(x,270),(575,270),(575,365),(end_x,365),(end_x,509)])

        graph=analyze(chart.image,"Shared manifold","")
        self.assertEqual(len(graph["nodes"]),len(chart.steps))
        by_id={}
        for node in graph["nodes"]:
            box=node["box"]
            x=box["x"]+box["width"]/2
            y=box["y"]+box["height"]/2
            by_id[node["id"]]=min(chart.steps,key=lambda label:(chart.steps[label][0]-x)**2+(chart.steps[label][1]-y)**2)
        self.assertEqual({(by_id[edge["source"]],by_id[edge["target"]],edge["direction"]) for edge in graph["edges"]},
                         {(source,target,"forward") for source,target in chart.edges})

    def test_very_wide_and_tall_charts_keep_small_steps(self):
        for name in ("wide", "tall"):
            with self.subTest(case=name):
                case=CASES[name]()
                graph=analyze(case.image,name,"")
                self.assertEqual(set(node["text"] for node in graph["nodes"]),set(case.steps))
                by_id={node["id"]:node["text"] for node in graph["nodes"]}
                links={(by_id[edge["source"]],by_id[edge["target"]]) for edge in graph["edges"] if edge["direction"]=="forward"}
                self.assertEqual(links,case.edges)

    def test_dashed_branch_and_shared_trunk_keep_all_destinations(self):
        for name in ("annotations","shared-trunk","small"):
            with self.subTest(case=name):
                case=CASES[name]()
                graph=analyze(case.image,name,"")
                by_id={node["id"]:node["text"] for node in graph["nodes"]}
                links={(by_id[edge["source"]],by_id[edge["target"]]) for edge in graph["edges"] if edge["direction"]=="forward"}
                self.assertEqual(links,case.edges)
                self.assertEqual({edge["label"]["text"] for edge in graph["edges"] if edge.get("label")},set(case.phrases))
                for text in case.notes:
                    self.assertTrue(any(text in entry["text"] for entry in graph["annotations"]))

    def test_swimlane_headings_do_not_replace_steps(self):
        case=CASES["swimlanes"]()
        graph=analyze(case.image,"Lanes","")
        self.assertEqual({node["text"] for node in graph["nodes"]},set(case.steps))
        self.assertEqual({note["text"] for note in graph["annotations"] if note["kind"]=="lane"},set(case.notes))
        by_id={node["id"]:node["text"] for node in graph["nodes"]}
        self.assertEqual({(by_id[edge["source"]],by_id[edge["target"]]) for edge in graph["edges"] if edge["direction"]=="forward"},case.edges)

    def test_common_symbols_preserve_semantics_and_geometry(self):
        graph=analyze(CASES["symbols"]().image,"Symbols","")
        symbols={node["text"]:node["symbol"] for node in graph["nodes"] if node.get("outline")}
        self.assertEqual(symbols,{"Input values":"data","Create document":"document","Store record":"storage"})

    def test_embedded_pdf_text_is_registered_alongside_ocr(self):
        with pymupdf.open() as pdf:
            page=pdf.new_page(width=590,height=420)
            page.draw_rect((35,75,235,155),color=(0.17,0.24,0.30),width=2)
            page.insert_text((60,117),"Archive SC-094",fontsize=17)
            page.draw_rect((320,75,550,155),color=(0.17,0.24,0.30),width=2)
            page.insert_text((349,117),"Start review",fontsize=16)
            page.insert_text((42,260),"Note: retain binder alpha",fontsize=15)
            image=decode(pdf.tobytes(),"source.pdf")
        graph=analyze(image,"PDF","")
        self.assertIn("Archive SC-094",{node["text"] for node in graph["nodes"]})
        self.assertTrue(any(word["text"]=="SC-094" and word["provenance"]["kind"]=="observed" for word in graph["observations"]))
        self.assertTrue(any("retain binder alpha" in entry["text"] for entry in graph["annotations"]))


class StyledRecognitionTests(unittest.TestCase):
    @staticmethod
    def links(graph):
        text = {node["id"]: node["text"] for node in graph["nodes"]}
        return {(text[edge["source"]],text[edge["target"]]):edge.get("label",{}).get("text","")
                for edge in graph["edges"] if edge["direction"]=="forward"}

    def test_filled_and_outlined_steps_keep_lane_headers_and_branch_badges(self):
        chart = Chart((900,600),line=1,letters=20)
        chart.draw.rectangle((20,24,880,578),outline="#878787")
        chart.draw.line((20,59,880,59),fill="#878787")
        chart.draw.line((450,24,450,578),fill="#878787")
        for x,heading in ((235,"Operations"),(665,"Quality")):
            chart.draw.text((x,42),heading,font=chart.font,fill="#222222",anchor="mm")
        chart.edge_ink = "#777777"
        chart.arrow("Start","Ready?",[(235,125),(235,172)])
        chart.arrow("Ready?","YES",[(305,205),(393,205)])
        chart.arrow("YES","Release batch",[(437,205),(569,205)])
        chart.arrow("Ready?","NO",[(235,238),(235,293)])
        chart.arrow("NO","Inspect batch",[(235,337),(235,381)])
        chart.step("Start",235,105,120,40,"terminal","#fac6a7")
        chart.step("Ready?",235,205,140,66,"decision","#d3ec9a")
        chart.step("YES",415,205,44,44,"reference","#d6ebaa")
        chart.step("NO",235,315,44,44,"reference","#c9c9c9")
        chart.draw.rectangle((569,178,761,232),fill="#268450")
        chart.draw.text((665,205),"Release batch",font=chart.font,fill="#ffffff",anchor="mm")
        chart.step("Inspect batch",235,410,190,58)
        payload = io.BytesIO()
        chart.image.save(payload,"WEBP",quality=78)
        graph = analyze(decode(payload.getvalue(),"production.webp"),"Production lanes","")
        self.assertEqual({node["text"] for node in graph["nodes"]},
                         {"Start","Ready?","Release batch","Inspect batch"})
        self.assertEqual({note["text"] for note in graph["annotations"] if note["kind"]=="lane"},
                         {"Operations","Quality"})
        self.assertEqual(self.links(graph),{
            ("Start","Ready?"):"", ("Ready?","Release batch"):"YES", ("Ready?","Inspect batch"):"NO",
        })

    def test_hairline_crossing_does_not_attach_unrelated_arrows(self):
        chart = Chart((960,640),line=1,letters=19)
        chart.edge_ink = "#626262"
        chart.arrow("Parts ready?","Send parts",[(240,315),(728,315)])
        chart.arrow("Plan work","Log shifts",[(478,120),(478,490)])
        hexagon = [(54,315),(85,289),(209,289),(240,315),(209,341),(85,341)]
        chart.draw.polygon(hexagon,fill="#ffffff",outline="#222222",width=2)
        chart.draw.text((147,315),"Parts ready?",font=chart.font,fill="#222222",anchor="mm")
        chart.step("Send parts",810,315,164,52)
        chart.step("Plan work",478,94,164,52)
        chart.step("Log shifts",478,516,164,52)
        graph = analyze(chart.image,"Crossing","")
        self.assertEqual(self.links(graph),{("Parts ready?","Send parts"):"", ("Plan work","Log shifts"):""})


if __name__ == "__main__":
    unittest.main()
