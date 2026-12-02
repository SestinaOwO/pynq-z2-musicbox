"""Own one cancellable audio conversion subprocess and its temporary files."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time


class AudioImport:
    def __init__(self, data, start, seconds, arrangement="full"):
        if arrangement not in ("full", "melody", "melody_strict"):
            raise ValueError("无效的音频转谱模式")
        self.cache_key = (hashlib.sha256(data).hexdigest(), start, seconds, arrangement)
        self.directory = tempfile.TemporaryDirectory(prefix="musicbox_v8_")
        self.folder = Path(self.directory.name)
        self.process = None
        self.log_file = None
        self.next_progress = 0
        self.last_progress = {"percent": 0, "message": "正在准备转换…"}
        try:
            (self.folder / "source.audio").write_bytes(data)
            (self.folder / "request.json").write_text(
                json.dumps({"start": start, "seconds": seconds, "arrangement": arrangement}), encoding="utf-8"
            )
            self.log_file = (self.folder / "worker.log").open("wb")
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.process = subprocess.Popen(
                [sys.executable, "-B", "-X", "utf8", str(Path(__file__).with_name("audio_worker.py")),
                 str(self.folder)],
                stdout=self.log_file, stderr=subprocess.STDOUT, creationflags=flags,
            )
        except Exception:
            self.close()
            raise

    def progress(self):
        if time.monotonic() < self.next_progress:
            return self.last_progress
        self.next_progress = time.monotonic() + 0.2
        path = self.folder / "progress.json"
        if path.exists():
            try:
                self.last_progress = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        return self.last_progress

    def finished(self):
        return self.process.poll() is not None

    def result(self):
        error = self.folder / "error.json"
        if error.exists():
            raise ValueError(json.loads(error.read_text(encoding="utf-8"))["error"])
        if self.process.returncode != 0:
            raise ValueError("音频转换进程未能完成，请检查启动窗口的 Python 环境")
        metadata = json.loads((self.folder / "result.json").read_text(encoding="utf-8"))
        return (self.folder / "converted.mid").read_bytes(), metadata

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self.log_file:
            self.log_file.close()
        self.directory.cleanup()
