"""Optional OpenCL implementation of the NumPy Zhang–Suen reference."""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from time import perf_counter_ns

import numpy as np

from .recognition import THIN_MAX_ITERATIONS, ThinningBackendError

KERNEL = Path(__file__).with_name("kernels") / "thinning.cl"
LOGGER = logging.getLogger(__name__)
_runners = {}
_runner_lock = threading.Lock()


class OpenCLUnavailable(ThinningBackendError):
    """The optional runtime or a usable GPU could not be found."""


def _pyopencl():
    try:
        import pyopencl
    except (ImportError, OSError) as error:
        raise OpenCLUnavailable("OpenCL thinning requires PyOpenCL and a GPU driver. "
                                "Install requirements-opencl.txt and check the OpenCL runtime.") from error
    return pyopencl


def gpu_devices(cl):
    """Enumerate GPU devices only, with stable indices within this enumeration."""
    try:
        platforms = cl.get_platforms()
        devices = [device for platform in platforms for device in platform.get_devices(device_type=cl.device_type.GPU)
                   if device.type & cl.device_type.GPU and device.available]
    except cl.Error as error:
        raise OpenCLUnavailable(f"Could not enumerate OpenCL GPUs. Check the OpenCL driver: {error}") from error
    if not devices:
        raise OpenCLUnavailable("No available OpenCL GPU was found. OpenCL CPU devices are excluded.")
    return devices


def device_info(index, device):
    return {
        "index": index,
        "type": "GPU",
        "name": device.name.strip(),
        "vendor": device.vendor.strip(),
        "platform": device.platform.name.strip(),
        "platform_version": device.platform.version.strip(),
        "device_version": device.version.strip(),
        "opencl_c_version": device.opencl_c_version.strip(),
        "driver_version": device.driver_version.strip(),
    }


def list_devices():
    return [device_info(index, device) for index, device in enumerate(gpu_devices(_pyopencl()))]


def get_runner(device_index=None):
    if device_index is None:
        choice = os.environ.get("DIAGRAMALIVE_OPENCL_DEVICE", "0")
        try:
            device_index = int(choice)
        except ValueError as error:
            raise OpenCLUnavailable(f"Invalid DIAGRAMALIVE_OPENCL_DEVICE={choice!r}. Choose a GPU index.") from error
    with _runner_lock:
        if device_index not in _runners:
            begin = perf_counter_ns()
            cl = _pyopencl()
            devices = gpu_devices(cl)
            if not 0 <= device_index < len(devices):
                available = ", ".join(f"{index}={device.name.strip()}" for index, device in enumerate(devices))
                raise OpenCLUnavailable(f"OpenCL GPU index {device_index} is unavailable. Available GPUs: {available}.")
            runner = OpenCLThinner(cl, devices[device_index], device_index)
            runner.setup["initialization_ns"] = perf_counter_ns() - begin
            _runners[device_index] = runner
        return _runners[device_index]


class OpenCLThinner:
    def __init__(self, cl, device, index):
        self.cl = cl
        self.device = device_info(index, device)
        self._lock = threading.Lock()
        self._capacity = 0
        self._changed = np.empty(1, dtype=np.uint32)
        self._zero = np.uint32(0)
        try:
            begin = perf_counter_ns()
            self.context = cl.Context([device])
            self.queue = cl.CommandQueue(self.context, device=device,
                                         properties=cl.command_queue_properties.PROFILING_ENABLE)
            context_ns = perf_counter_ns() - begin
            source = KERNEL.read_text(encoding="utf-8")
            begin = perf_counter_ns()
            self.program = cl.Program(self.context, source).build(options=["-cl-std=CL1.2"])
            build_ns = perf_counter_ns() - begin
            self.kernel = cl.Kernel(self.program, "thin_step")
            self._flag = cl.Buffer(self.context, cl.mem_flags.READ_WRITE, self._changed.nbytes)
        except (cl.Error, OSError) as error:
            raise ThinningBackendError(f"Could not initialize OpenCL thinning on {self.device['name']}: {error}") from error
        self.setup = {"context_and_queue_ns": context_ns, "program_build_ns": build_ns}
        LOGGER.info("OpenCL thinning GPU %d: %s, driver %s", index, self.device["name"], self.device["driver_version"])

    def thin(self, mask, *, profile=False):
        """Return a completed uint8 mask and optional per-command device timings."""
        host = np.ascontiguousarray(mask > 0, dtype=np.uint8)
        result = np.empty_like(host)
        height, width = host.shape
        events = {} if profile else None

        def record(category, event):
            if events is not None:
                events.setdefault(category, []).append(event)

        iterations = 0
        if host.size:
            cl = self.cl
            with self._lock:
                try:
                    if host.nbytes > self._capacity:
                        self._images = [cl.Buffer(self.context, cl.mem_flags.READ_WRITE, host.nbytes) for _ in range(2)]
                        self._capacity = host.nbytes
                    source, target = self._images
                    # Blocking copies guarantee the host buffers stay alive and
                    # make the result available before this call returns.
                    record("upload_ns", cl.enqueue_copy(self.queue, source, host, is_blocking=True))
                    for iterations in range(1, THIN_MAX_ITERATIONS + 1):
                        record("flag_clear_ns", cl.enqueue_fill_buffer(self.queue, self._flag, self._zero, 0, 4))
                        for step in (0, 1):
                            record("kernel_ns", self.kernel(self.queue, (width, height), None, source, target,
                                                            self._flag, np.int32(width), np.int32(height), np.int32(step)))
                            source, target = target, source
                        record("flag_read_ns", cl.enqueue_copy(self.queue, self._changed, self._flag, is_blocking=True))
                        if not self._changed[0]:
                            break
                    record("download_ns", cl.enqueue_copy(self.queue, result, source, is_blocking=True))
                except cl.Error as error:
                    raise ThinningBackendError(f"OpenCL thinning failed on {self.device['name']}: {error}") from error

        result *= 255
        if events is None:
            return result, None
        completed_ns = perf_counter_ns()
        timings = {name: sum(event.profile.end - event.profile.start for event in events.get(name, ()))
                   for name in ("upload_ns", "flag_clear_ns", "kernel_ns", "flag_read_ns", "download_ns")}
        return result, {**timings, "iterations": iterations, "completed_ns": completed_ns}
