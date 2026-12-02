"""Single-writer MB4 transport, extracted from the verified V5 Tk controller.

No retry of uncertain commands. Stop is a barrier: stale responses before its
ACK are ignored, and the caller cannot play until that ACK has been received.
"""
from collections import deque
import time


class ProtocolLink:
    def __init__(self, serial, log, fail, clock=time.monotonic, observe=None):
        self.serial, self.log, self.fail = serial, log, fail
        self.clock, self.observe = clock, observe or (lambda line: None)
        self.buffer = bytearray()
        self.pending = None
        self.commands = deque()

    @property
    def busy(self):
        return self.pending is not None or bool(self.commands)

    def command(self, text, expected, callback=None, *, newline=True):
        self.commands.append((text, expected, callback, newline))

    def cancel(self):
        self.pending = None
        self.commands.clear()

    def poll(self):
        self.buffer.extend(self.serial.read())
        if len(self.buffer) > 65536:
            raise OSError("串口响应过长，请断开并检查开发板")
        while b"\n" in self.buffer:
            raw, _, rest = self.buffer.partition(b"\n")
            self.buffer = bytearray(rest)
            line = raw.decode("ascii", "replace").strip()
            if not line:
                continue
            if not line.startswith("MB4 OK E "):
                self.log("RX  " + line)
            self.observe(line)
            if line.startswith("MB4 ERR"):
                self.cancel()
                self.fail("开发板拒绝操作：" + line)
                continue
            expected = self.pending[1] if self.pending else ()
            if isinstance(expected, str):
                expected = (expected,)
            if any(line == marker or line.startswith(marker + " ") for marker in expected):
                _, _, callback, _ = self.pending
                self.pending = None
                if callback:
                    callback(line)
        if self.pending and self.clock() > self.pending[3]:
            command = self.pending[0]
            self.cancel()
            self.fail(f"等待应答超时：{command}；未自动重试。请停止后重新上传。")
        if not self.pending and self.commands:
            text, expected, callback, newline = self.commands.popleft()
            self.serial.write((text + ("\n" if newline else "")).encode("ascii"))
            if not text.startswith("@E "):
                self.log("TX  " + text)
            self.pending = (text, expected, callback, self.clock() + 3.0)
