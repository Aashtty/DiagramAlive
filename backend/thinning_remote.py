"""Send only the binary connector mask to a configured OpenCL worker."""
from __future__ import annotations

import http.client
import logging
import os
import zlib
from urllib.parse import urlsplit

import numpy as np

from .recognition import ThinningBackendError

MASK_TYPE = "application/vnd.diagramalive.mask+zlib"
MASK_HEIGHT = "X-DiagramAlive-Mask-Height"
MASK_WIDTH = "X-DiagramAlive-Mask-Width"
# Deskew can expand a 6-megapixel working image beyond its initial bounds.
MAX_MASK_PIXELS = 18_000_000
MAX_PACKET_BYTES = MAX_MASK_PIXELS + 64 * 1024
logger = logging.getLogger(__name__)


def worker_token():
    token = os.environ.get("DIAGRAMALIVE_OPENCL_TOKEN", "")
    if not token or not all(33 <= ord(char) <= 126 for char in token):
        raise ThinningBackendError("Set DIAGRAMALIVE_OPENCL_TOKEN to the shared OpenCL worker token.")
    return token


def worker_settings(*, require_https=False):
    value = os.environ.get("DIAGRAMALIVE_OPENCL_URL", "")
    if not value:
        raise ThinningBackendError("OpenCL on Vercel requires DIAGRAMALIVE_OPENCL_URL pointing to an HTTPS GPU worker.")
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError as error:
        raise ThinningBackendError("DIAGRAMALIVE_OPENCL_URL is invalid.") from error
    local = url.scheme == "http" and url.hostname in ("127.0.0.1", "::1", "localhost") and not require_https
    if (not (url.scheme == "https" or local) or not url.hostname or url.username is not None
            or url.password is not None or url.query or url.fragment or port == 0):
        raise ThinningBackendError("Set DIAGRAMALIVE_OPENCL_URL to an HTTPS worker endpoint without credentials.")
    return url, worker_token()


def mask_shape(headers):
    height, width = int(headers.get(MASK_HEIGHT, "")), int(headers.get(MASK_WIDTH, ""))
    if not (0 <= height <= 16_000 and 0 <= width <= 16_000 and height * width <= MAX_MASK_PIXELS):
        raise ValueError("Mask dimensions exceed the worker bounds.")
    return height, width


def decode_mask(payload, shape):
    height, width = shape
    size = height * width
    decoder = zlib.decompressobj()
    raw = decoder.decompress(payload, size + 1)
    if len(raw) != size or not decoder.eof or decoder.unused_data:
        raise ValueError("Compressed mask length differs from the declared dimensions.")
    mask = np.frombuffer(raw, dtype=np.uint8).reshape(shape)
    if np.any((mask != 0) & (mask != 255)):
        raise ValueError("Connector masks must be binary.")
    return mask


def thin_remote(mask):
    url, token = worker_settings()
    height, width = mask.shape
    dimensions = {MASK_HEIGHT: str(height), MASK_WIDTH: str(width)}
    try:
        mask_shape(dimensions)
    except ValueError as error:
        raise ThinningBackendError("The connector mask exceeds the OpenCL worker's size limits.") from error
    binary = (mask > 0).astype(np.uint8) * 255
    connection = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    client = connection(url.hostname, url.port, timeout=20)
    try:
        client.request("POST", url.path or "/thin", zlib.compress(binary.tobytes(), level=1),
                       {**dimensions, "Authorization": f"Bearer {token}", "Content-Type": MASK_TYPE})
        with client.getresponse() as response:
            if response.status in (401, 403):
                raise ThinningBackendError("The OpenCL worker rejected the token. Check that both services use the same token.")
            if response.status != 200:
                raise ThinningBackendError(f"The OpenCL worker returned HTTP {response.status}. Check the worker logs.")
            if response.headers.get_content_type() != MASK_TYPE or mask_shape(response.headers) != binary.shape:
                raise ValueError("Unexpected OpenCL worker response metadata.")
            payload = response.read(MAX_PACKET_BYTES + 1)
            if len(payload) > MAX_PACKET_BYTES:
                raise ValueError("OpenCL worker response exceeded the byte limit.")
            # Connector tracing modifies the returned skeleton in place.
            result = decode_mask(payload, binary.shape).copy()
        logger.info("Remote OpenCL thinning completed")
        return result
    except (OSError, http.client.HTTPException) as error:
        raise ThinningBackendError("Could not reach the OpenCL worker. Check its HTTPS address and that it is running.") from error
    except (ValueError, zlib.error) as error:
        raise ThinningBackendError("The OpenCL worker returned an invalid mask. Check that both services use the same code version.") from error
    finally:
        client.close()
