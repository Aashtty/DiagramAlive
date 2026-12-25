import os
import unittest
import zlib
from email.message import Message
from unittest.mock import MagicMock, patch

import numpy as np

from backend.recognition import ThinningBackendError, thin, thin_numpy
from backend.thinning_remote import MASK_HEIGHT, MASK_TYPE, MASK_WIDTH, decode_mask, worker_settings


class RemoteThinningTests(unittest.TestCase):
    settings = {"DIAGRAMALIVE_THIN_BACKEND": "opencl", "DIAGRAMALIVE_OPENCL_TOKEN": "test-token",
                "DIAGRAMALIVE_OPENCL_URL": "https://worker.example.test/thin"}

    def test_deployed_opencl_requires_an_https_worker(self):
        with patch.dict(os.environ, {"DIAGRAMALIVE_OPENCL_URL": ""}):
            with self.assertRaisesRegex(ThinningBackendError, "OpenCL on Vercel requires"):
                worker_settings(require_https=True)
        with patch.dict(os.environ, {**self.settings, "DIAGRAMALIVE_OPENCL_URL": "http://127.0.0.1:8010/thin"}):
            self.assertEqual(worker_settings()[0].hostname, "127.0.0.1")
            with self.assertRaisesRegex(ThinningBackendError, "HTTPS worker endpoint"):
                worker_settings(require_https=True)

    def test_client_sends_a_binary_mask_and_returns_a_writable_skeleton(self):
        mask = np.zeros((15, 20), np.uint8)
        mask[2:13, 7:12] = 200
        expected = thin_numpy(mask)
        response = MagicMock(status=200, headers=Message())
        response.headers[MASK_HEIGHT] = "15"
        response.headers[MASK_WIDTH] = "20"
        response.headers["Content-Type"] = MASK_TYPE
        response.read.return_value = zlib.compress(expected.tobytes())
        response.__enter__.return_value = response
        with patch.dict(os.environ, self.settings), patch("http.client.HTTPSConnection") as connect:
            client = connect.return_value
            client.getresponse.return_value = response
            result = thin(mask)
            method, path, payload, headers = client.request.call_args.args
            self.assertEqual((method, path), ("POST", "/thin"))
            self.assertEqual(headers["Authorization"], "Bearer test-token")
            np.testing.assert_array_equal(decode_mask(payload, mask.shape), np.where(mask > 0, 255, 0))
            client.close.assert_called_once()
        np.testing.assert_array_equal(result, expected)
        self.assertTrue(result.flags.writeable)

    def test_failed_explicit_gpu_request_keeps_its_error(self):
        response = MagicMock(status=401)
        response.__enter__.return_value = response
        with patch.dict(os.environ, self.settings), patch("http.client.HTTPSConnection") as connect, \
                patch("backend.recognition.thin_cpu") as cpu:
            connect.return_value.getresponse.return_value = response
            with self.assertRaisesRegex(ThinningBackendError, "worker rejected the token"):
                thin(np.zeros((3, 3), np.uint8))
            cpu.assert_not_called()

    def test_decoder_rejects_oversized_trailing_and_nonbinary_data(self):
        for compressed in (zlib.compress(bytes(5)), zlib.compress(bytes(4)) + b"extra", zlib.compress(b"\x00\x01\x00\xff")):
            with self.subTest(compressed=compressed), self.assertRaises(ValueError):
                decode_mask(compressed, (2, 2))


if __name__ == "__main__":
    unittest.main()
