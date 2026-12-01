"""Connect a Windows PC to the QEMU guest over USART1 and QMP."""

from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import json
import msvcrt
from pathlib import Path
from queue import Empty, Queue
import subprocess
from threading import Lock, Thread
from time import monotonic, sleep
from uuid import uuid4


PEEK_PIPE = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
PEEK_PIPE.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                      ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p)
PEEK_PIPE.restype = wintypes.BOOL


@dataclass(frozen=True)
class Sample:
    sequence: int
    tick: int
    raw: tuple[int, int, int]
    filtered: tuple[int, int, int]
    label: int
    requested: int
    active: int
    level: int

    @classmethod
    def decode(cls, line):
        prefix, *fields = line.split(",")
        if prefix != "R" or len(fields) != 12:
            raise ValueError(f"Invalid result: {line}")
        values = tuple(map(int, fields))
        return cls(*values[:2], values[2:5], values[5:8], *values[8:])


@dataclass(frozen=True)
class Health:
    tick: int
    received: int
    rejected: int
    completed: int
    active: int
    stale: int
    stack_words: int

    @classmethod
    def decode(cls, line):
        return cls(*map(int, line.split(",")[1:]))


class Guest:
    def __init__(self, qemu, firmware, log_path, display="none"):
        self.acks = Queue()
        self.lines = Queue()
        self.log_lock = Lock()
        self.log_path = log_path
        self.firmware_dir = Path(firmware).resolve().parent
        self.qmp_file = None
        self.qmp_buffer = bytearray()
        self.process = None
        self.reader = None
        self.log = None
        try:
            self.log = log_path.open("w", encoding="utf-8")
            name = f"envmonitor-{uuid4().hex}"
            self.process = subprocess.Popen(
                [qemu, "-M", "b-l475e-iot01a", "-display", display, "-monitor", "none", "-serial", "stdio",
                 "-chardev", f"pipe,id=control,path={name}", "-qmp", "chardev:control", "-kernel", Path(firmware).name],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
                creationflags=subprocess.CREATE_NO_WINDOW, cwd=self.firmware_dir,
            )
            self.reader = Thread(target=self._read_serial, daemon=True)
            self.reader.start()
            self._open_monitor(name)
            if "QMP" not in self._monitor_message(monotonic() + 5):
                raise RuntimeError("Invalid QMP greeting.")
            self.command("qmp_capabilities")
        except BaseException:
            self.close()
            raise

    def _open_monitor(self, name):
        deadline = monotonic() + 5
        while True:
            try:
                self.qmp_file = open(rf"\\.\pipe\{name}", "r+b", buffering=0)
                return
            except OSError as error:
                if monotonic() >= deadline or self.process.poll() is not None:
                    raise RuntimeError(f"Could not open the QEMU control pipe. See {self.log_path}.") from error
                sleep(0.02)

    def _monitor_message(self, deadline):
        handle = msvcrt.get_osfhandle(self.qmp_file.fileno())
        while b"\n" not in self.qmp_buffer:
            if monotonic() >= deadline:
                raise RuntimeError("Timed out waiting for QMP response.")
            available = wintypes.DWORD()
            if not PEEK_PIPE(handle, None, 0, None, ctypes.byref(available), None):
                raise ctypes.WinError(ctypes.get_last_error())
            if available.value:
                self.qmp_buffer.extend(self.qmp_file.read(available.value))
            else:
                sleep(0.005)
        end = self.qmp_buffer.index(b"\n")
        payload = json.loads(self.qmp_buffer[:end])
        del self.qmp_buffer[:end + 1]
        return payload

    def _record(self, direction, line):
        with self.log_lock:
            print(f"{direction} {line}", file=self.log, flush=True)

    def _read_serial(self):
        line = bytearray()
        try:
            for byte in iter(lambda: self.process.stdout.read(1), b""):
                if byte == b"\x06":
                    self.acks.put(True)
                elif byte == b"\n":
                    message = line.rstrip(b"\r").decode("ascii", errors="replace")
                    self._record("RX", message)
                    self.lines.put(message)
                    line.clear()
                else:
                    line.extend(byte)
        finally:
            self.acks.put(False)
            self.lines.put(None)

    def command(self, execute, arguments=None):
        request = {"execute": execute}
        if arguments:
            request["arguments"] = arguments
        self.qmp_file.write((json.dumps(request) + "\n").encode("ascii"))
        deadline = monotonic() + 5
        while True:
            payload = self._monitor_message(deadline)
            if "return" in payload:
                return payload["return"]
            if "error" in payload:
                raise RuntimeError(payload["error"]["desc"])

    def capture_matrix(self, path):
        name = f"matrix-{uuid4().hex}.png"
        self.command("screendump", {"filename": name, "format": "png"})
        (self.firmware_dir / name).replace(Path(path).resolve())

    def send(self, line):
        if "\n" in line or "\r" in line:
            raise ValueError("Send one frame at a time.")
        self._record("TX", line)
        for value in (line + "\n").encode("ascii"):
            self.process.stdin.write(bytes([value]))
            try:
                acknowledged = self.acks.get(timeout=1.5)
            except Empty as error:
                raise RuntimeError(f"USART1 stopped acknowledging bytes in {line!r}.") from error
            if not acknowledged:
                raise RuntimeError("QEMU closed USART1.")

    def read(self, timeout):
        line = self.lines.get(timeout=timeout)
        if line is None:
            raise RuntimeError("QEMU stopped before the expected serial message.")
        if line.startswith("PANIC"):
            raise RuntimeError(line)
        return line

    def wait_for(self, prefix, timeout=5, on_message=None):
        deadline = monotonic() + timeout
        while True:
            try:
                line = self.read(max(0, deadline - monotonic()))
            except Empty as error:
                raise RuntimeError(f"Timed out waiting for {prefix}.") from error
            if on_message:
                on_message(line)
            if line.startswith(prefix):
                return line

    def close(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                self.process.wait(timeout=5)
            if self.reader is not None:
                self.reader.join(timeout=2)
            self.process.stdin.close()
            self.process.stdout.close()
        if self.qmp_file is not None:
            self.qmp_file.close()
        if self.log is not None:
            self.log.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
