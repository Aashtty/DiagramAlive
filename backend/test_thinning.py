"""Production dispatch and byte-for-byte OpenCL parity tests."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from backend import recognition
from backend.complex_cases import CASES
from backend.thinning_opencl import OpenCLUnavailable, get_runner, gpu_devices, list_devices


def drawn_masks():
    rng = np.random.default_rng(2026)
    border = np.zeros((23, 37), np.uint8)
    border[:4, :] = 255
    border[:, :5] = 255
    border[-2:, 4:33] = 255
    cross = np.zeros((61, 51), np.uint8)
    cv2.line(cross, (25, 0), (25, 60), 255, 5)
    cv2.line(cross, (0, 29), (50, 29), 255, 7)
    loop = np.zeros((41, 67), np.uint8)
    cv2.ellipse(loop, (33, 20), (25, 14), 0, 0, 360, 255, 6)
    return {
        "empty axis": np.zeros((0, 5), np.uint8),
        "empty foreground": np.zeros((13, 18), np.uint8),
        "single pixel": np.full((1, 1), 255, np.uint8),
        "single row": np.full((1, 13), 255, np.uint8),
        "single column": np.full((17, 1), 255, np.uint8),
        "tiny solid": np.full((2, 3), 255, np.uint8),
        "border": border,
        "cross": cross,
        "loop": loop,
        "iteration cap": np.full((197, 207), 255, np.uint8),
        "strided random nonbinary": rng.integers(-1, 3, size=(71, 97), dtype=np.int8)[::2, ::-2],
    }


class ThinDispatchTests(unittest.TestCase):
    def test_default_uses_existing_cpu_selection(self):
        mask = drawn_masks()["cross"]
        contrib = SimpleNamespace(thinning=lambda value: value * 0)
        with patch.dict(os.environ, clear=True), patch.object(cv2, "ximgproc", contrib, create=True):
            np.testing.assert_array_equal(recognition.thin(mask), contrib.thinning(mask))
        with patch.dict(os.environ, {"DIAGRAMALIVE_THIN_BACKEND": "cpu"}), patch.object(cv2, "ximgproc", None, create=True):
            np.testing.assert_array_equal(recognition.thin(mask), recognition.thin_numpy(mask))

    def test_numpy_preserves_input_and_binary_output(self):
        for name, mask in drawn_masks().items():
            with self.subTest(mask=name):
                original = mask.copy()
                output = recognition.thin_numpy(mask)
                np.testing.assert_array_equal(mask, original)
                self.assertEqual(output.shape, mask.shape)
                self.assertEqual(output.dtype, np.uint8)
                self.assertTrue(np.isin(output, (0, 255)).all())

    def test_sparse_cpu_matches_reference_on_mask_edges_and_at_iteration_limit(self):
        masks = {name: np.pad(mask, 35) for name, mask in drawn_masks().items()}
        sparse_border = np.zeros((301, 451), dtype=np.uint8)
        sparse_border[:4, :240] = 255
        sparse_border[-3:, -90:] = 255
        sparse_border[40:230, 0:5] = 255
        masks.update({"sparse border": sparse_border, "sparse iteration cap": np.pad(drawn_masks()["iteration cap"], 215)})
        for name, mask in masks.items():
            with self.subTest(mask=name):
                before = mask.copy()
                result = recognition.thin_sparse(mask)
                np.testing.assert_array_equal(result, recognition.thin_numpy(mask))
                np.testing.assert_array_equal(mask, before)
                self.assertEqual(result.dtype, np.uint8)

    def test_no_gpu_diagnostic_and_no_fallback(self):
        platform = SimpleNamespace(get_devices=lambda *,device_type: [])
        cl = SimpleNamespace(get_platforms=lambda: [platform], device_type=SimpleNamespace(GPU=4), Error=RuntimeError)
        with self.assertRaisesRegex(OpenCLUnavailable, "No available OpenCL GPU"):
            gpu_devices(cl)
        message = "No available OpenCL GPU was found"
        with patch.dict(os.environ, {"DIAGRAMALIVE_THIN_BACKEND": "opencl", "DIAGRAMALIVE_OPENCL_URL": ""}), \
                patch("backend.thinning_opencl.get_runner", side_effect=OpenCLUnavailable(message)), \
                patch.object(recognition, "thin_cpu") as cpu:
            with self.assertRaisesRegex(OpenCLUnavailable, message):
                recognition.thin(drawn_masks()["cross"])
            cpu.assert_not_called()

    def test_invalid_backend_has_actionable_error(self):
        with patch.dict(os.environ, {"DIAGRAMALIVE_THIN_BACKEND": "other"}):
            with self.assertRaisesRegex(recognition.ThinningBackendError, "Choose cpu or opencl"):
                recognition.thin(drawn_masks()["cross"])


class OpenCLThinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            list_devices()
        except OpenCLUnavailable as error:
            if os.environ.get("DIAGRAMALIVE_REQUIRE_OPENCL") == "1" or os.environ.get("DIAGRAMALIVE_THIN_BACKEND") == "opencl":
                raise
            raise unittest.SkipTest(str(error)) from error
        cls.runner = get_runner()
        print(f"OpenCL parity device: {cls.runner.device['name']} ({cls.runner.device['driver_version']})", flush=True)

    def check_mask(self, mask):
        before = mask.copy()
        result, profile = self.runner.thin(mask, profile=True)
        np.testing.assert_array_equal(result, recognition.thin_numpy(mask))
        np.testing.assert_array_equal(mask, before)
        self.assertEqual(mask.shape, result.shape)
        self.assertEqual(result.dtype, np.uint8)
        return profile

    def test_generated_mask_parity(self):
        for name, mask in drawn_masks().items():
            with self.subTest(mask=name):
                profile = self.check_mask(mask)
                if name == "iteration cap":
                    self.assertEqual(profile["iterations"], recognition.THIN_MAX_ITERATIONS)

    def test_captured_connector_masks(self):
        masks = []

        def capture(mask):
            masks.append(mask.copy())
            return recognition.thin_numpy(mask)

        with patch.object(recognition, "thin", capture):
            for name in ("small", "swimlanes", "shared-trunk"):
                recognition.analyze(CASES[name]().image, name, "")
        self.assertEqual(len(masks), 3)
        for mask in masks:
            with self.subTest(shape=mask.shape):
                self.check_mask(mask)

    def test_concurrent_production_calls(self):
        masks = list(drawn_masks().values())
        settings = {"DIAGRAMALIVE_THIN_BACKEND": "opencl", "DIAGRAMALIVE_OPENCL_URL": ""}
        with patch.dict(os.environ, settings), ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(recognition.thin, masks))
        for mask, result in zip(masks, results, strict=True):
            np.testing.assert_array_equal(result, recognition.thin_numpy(mask))
