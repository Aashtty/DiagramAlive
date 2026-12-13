import io
import unittest
from pathlib import Path

import pymupdf
from PIL import Image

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
        with self.assertRaisesRegex(InputError, "80 pixels"):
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


if __name__ == "__main__":
    unittest.main()
