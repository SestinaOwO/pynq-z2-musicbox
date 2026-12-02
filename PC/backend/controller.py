"""All serial I/O and controller mutations belong to one worker thread.

The UI estimates a clock from the play ACK; the board owns musical scheduling.
No audio capture, spectrum measurement, FPGA programming, reset or auto-play.
"""
from collections import deque
from concurrent.futures import Future
from pathlib import Path
import copy
import hashlib
import math
import queue
import re
import tempfile
import threading
import time
import unicodedata
from itertools import chain

def hdmi_title(filename):
    stem=Path(filename).stem
    ascii_text=unicodedata.normalize("NFKD",stem).encode("ascii","ignore").decode("ascii")
    return " ".join("".join(c for c in ascii_text if 32<=ord(c)<=126).split())[:64] or "Untitled track"

from midi_score import load_midi
from protocol import ProtocolLink
from win_serial import Serial, list_ports
from audio_import import AudioImport

# Single-byte percussion demos retained by V8 main.c and their response markers.
DEMO_REPLIES = {
    "h": "Upload never starts playback. Requires musicbox_audio_v8 / MBX8.",
    "r": "AUDIO",
    "d": "MELODY START:",
    "c": "CHORD:",
}


class UserError(ValueError):
    pass


class Controller:
    def __init__(self, serial_factory=Serial, port_lister=list_ports,
                 clock=time.monotonic):
        self.serial_factory, self.port_lister, self.clock = serial_factory, port_lister, clock
        self.serial = self.link = self.score = None
        self.score_id = 0
        self.metadata = None
        self.timeline = None
        self.owner = None
        self.last_seen = clock()
        self.verified = self.uploaded = self.uploading = False
        self.title_supported=False
        self.play_epoch = None
        self.frozen_ms = 0
        self.mode = "disconnected"
        self.message = "导入 MIDI 或音频曲目，转换完成后可上传播放。"
        self.import_job = None
        self.import_client = None
        self.import_options = None
        self.import_name = ""
        self.import_state = {"id": 0, "active": False, "percent": 0, "error": ""}
        self.audio_cache = None
        self.midi_bytes = None
        self.port = ""
        self.gain = None
        self.clip = None
        self.active = None
        self.late = None
        self.hp_db = None
        self.upload_index = self.acknowledged = 0
        self.stopping = self.disconnect_after_stop = False
        self.playback_id = 0
        self.logs = deque(maxlen=600)
        self.log_id = 0
        self.tasks = queue.Queue(maxsize=32)
        self.lock = threading.Lock()
        self.snapshot = {}
        self.closed = threading.Event()
        self.thread = None
        self.log("V8 时值播放器，音频转谱保留持续时间。")
        self._publish()

    def log(self, text):
        self.log_id += 1
        self.logs.append({"id": self.log_id, "time": time.strftime("%H:%M:%S"), "text": str(text)})

    def start(self):
        self.thread = threading.Thread(target=self._run, name="musicbox-serial", daemon=True)
        self.thread.start()

    def call(self, action, client, **args):
        future = Future()
        try:
            self.tasks.put_nowait((future, action, client, args))
        except queue.Full:
            raise UserError("操作过于频繁，请稍后重试") from None
        try:
            return future.result(timeout=8)
        except TimeoutError:
            # A queued command must not execute much later, after HTTP timeout.
            # A running operation cannot be cancelled; the caller is warned.
            future.cancel()
            raise

    def touch(self, client):
        # HTTP readers never access the serial object.
        with self.lock:
            if self.owner == client or self.import_client == client:
                self.last_seen = self.clock()
            return copy.deepcopy(self.snapshot)

    def _authorize(self, client):
        if self.owner and self.owner != client:
            raise UserError("另一页面正在控制开发板，请先在那个页面断开连接。")
        if self.import_client and self.import_client != client:
            raise UserError("另一页面正在转换音频，请等待转换完成。")

    def _idle(self):
        if not self.link or not self.verified:
            raise UserError("请先运行 READY V8 并连接开发板")
        if self.link.busy or self.uploading or self.stopping or self.mode == "demo" or self.import_job:
            raise UserError("请等待当前操作完成，或点击停止并静音")

    def _drop(self):
        if self.serial:
            self.serial.close()
        self.serial = self.link = None
        self.verified = self.uploaded = self.uploading = False
        self.title_supported=False
        self.play_epoch = None
        self.stopping = self.disconnect_after_stop = False
        self.owner = None
        self.port = ""
        self.mode = "disconnected"
        self.gain = self.clip = self.active = self.late = self.hp_db = None

    def _fail(self, message):
        self.uploading = self.uploaded = self.verified = False
        self.play_epoch = None
        self.mode = "error"
        self.message = message + " 尚未确认停音；可尝试停止，必要时在板端恢复。"
        self.log("ERROR: " + self.message)
        # A protocol error might leave the board playing. Attempt a bounded
        # stop, without claiming success before the explicit stop ACK.
        if self.link and not self.stopping:
            self._stop()
        elif self.stopping:
            self.stopping = False
            if self.disconnect_after_stop:
                self._drop()
                self.message = "断开前未收到停音确认，不能保证开发板已停音。"

    def _observe(self, line):
        if line.startswith("CONTROL ERROR") or line.startswith("CODEC INIT FAILED"):
            self._fail("板端程序已报告控制或初始化错误")
            return
        if line.startswith("MB4 OK Q "):
            fields = dict(re.findall(r"(\w+)=([0-9A-Fa-f]+)", line))
            for name in ("gain", "clip", "late"):
                if name in fields:
                    setattr(self, name, int(fields[name]))
            if "active" in fields:
                self.active = int(fields["active"], 16)
            board_mode = line.split()[3]
            if board_mode == "EMPTY" and self.uploaded:
                self.uploaded = False
                self.message = "开发板曲目已丢失或重置，需要重新上传。"
            if board_mode != "PLAYING" and self.play_epoch is not None:
                self.frozen_ms = min(self.score.end_ms, self._elapsed())
                self.play_epoch = None
                if not self.uploading and not self.stopping:
                    self.mode = "ready" if self.uploaded else "connected"
                    self.message = "开发板已不在播放状态。"
        if "headphone gain = " in line:
            match = re.search(r"headphone gain = (-?\d+) dB", line)
            if match:
                self.hp_db = int(match[1])
        if line.startswith("AUDIO busy="):
            match = re.search(r"active_mask=0x([0-9a-fA-F]+); clipped_since_stop=([01]); digital_gain=x([1248])\.", line)
            if match:
                self.active = int(match[1], 16)
                self.clip = int(match[2])
                self.gain = int(match[3]).bit_length() - 1
        if line.startswith("MELODY DONE;") and self.mode == "demo":
            self.mode = "ready" if self.uploaded else "connected"
            self.message = "板载小星星演示完成，尾音自然衰减。"
        if line.startswith("MB4 DONE") and self.play_epoch is not None:
            elapsed = self._elapsed()
            values = dict(re.findall(r"(\w+)=(\d+)", line))
            self.clip = int(values.get("clip", self.clip or 0))
            self.late = int(values.get("late_ms", 0))
            self.gain = int(values.get("gain", self.gain or 0))
            self.log(f"PC WALL TIME: {elapsed / 1000:.3f} s; score expected: {self.score.end_ms / 1000:.3f} s")
            self.frozen_ms = self.score.end_ms
            self.play_epoch = None
            self.mode = "finished"
            self.message = "播放完成，剩余尾音自然衰减。"

    def _elapsed(self):
        return max(0, int((self.clock() - self.play_epoch) * 1000)) if self.play_epoch is not None else self.frozen_ms

    def _stop(self, disconnect=False):
        self._cancel_import("音频转换已取消。")
        self.uploaded = self.uploaded and not self.uploading
        self.uploading = False
        self.play_epoch = None
        self.frozen_ms = 0
        if not self.link:
            return
        self.link.cancel()
        self.stopping = True
        self.disconnect_after_stop = disconnect
        self.mode = "stopping"
        self.message = "正在请求停止并静音，等待开发板确认…"
        def stopped(line):
            self.stopping = False
            if self.disconnect_after_stop:
                self._drop()
                self.message = "开发板已确认停止并静音；串口已断开。"
            else:
                self.mode = "ready" if self.uploaded else "connected"
                self.message = "已确认停止并静音。"
                self.link.command("@Q", "MB4 OK Q", self._confirm)
        self.link.command("@S", "MB4 OK S", stopped)

    def _cancel_import(self, message):
        if not self.import_job:
            return
        self.import_job.close()
        self.import_job = None
        self.import_client = None
        self.import_state.update(active=False, error=message)
        self.mode = "connected" if self.serial else "disconnected"
        self.message = message
        self.log(message)

    @staticmethod
    def _score_options(options):
        if not isinstance(options, dict):
            raise UserError("转换参数必须为对象")
        try:
            values = {
                "speed": float(options.get("speed", 1)),
                "transpose": int(options.get("transpose", 0)),
                "max_strength": int(options.get("max_strength", 24576)),
                "decay": int(options.get("decay", 13)),
            }
            if not math.isfinite(values["speed"]) or not 0.25 <= values["speed"] <= 4:
                raise ValueError("速度范围为 0.25–4")
            if not -48 <= values["transpose"] <= 48:
                raise ValueError("移调范围为 -48–48")
            if not 1 <= values["max_strength"] <= 65535 or not 8 <= values["decay"] <= 15:
                raise ValueError("力度或衰减超出范围")
            return values
        except (TypeError, ValueError, OverflowError) as exc:
            raise UserError(str(exc)) from None

    def _load_score(self, data, name, options, source=None):
        values = self._score_options(options)
        with tempfile.TemporaryDirectory(prefix="musicbox_midi_") as folder:
            path = Path(folder) / "input.mid"
            path.write_bytes(data)
            try:
                score = load_midi(path, **values)
            except ValueError as exc:
                raise UserError(str(exc)) from None
        self.score = score
        self.score_id += 1
        self.uploaded = False
        self.frozen_ms = self.acknowledged = 0
        self.midi_bytes = data
        self.metadata = {
            "id": self.score_id, "filename": name, "count": len(score.events),
            "end_ms": score.end_ms, "crc": f"{score.crc:08X}",
            "summary": score.summary, "options": values, "source": source,
        }
        if source:
            self.metadata["summary"] = (
                f"{source['format']} / {source['subtype']}，"
                f"{source['start']:.1f} 秒起，提取 {source['seconds']:.2f} 秒，"
                f"{source['pipeline']}。\n" + score.summary
            )
        self.timeline = {
            "id": self.score_id, "end_ms": score.end_ms,
            "events": [[e.time_ms, e.note, e.strength, e.decay,e.duration_ms] for e in score.events],
        }
        self.mode = "connected" if self.serial else "disconnected"
        self.message = "曲目已就绪，可预览动效或上传到开发板。"
        self.log(f"解析 {name}：{len(score.events)} 音符，{score.end_ms} ms，CRC {score.crc:08X}")

    def _check_import(self):
        job = self.import_job
        if not job:
            return
        if self.clock() - self.last_seen > 12:
            self._cancel_import("页面失联，音频转换已取消。")
            return
        self.import_state.update(job.progress())
        self.message = self.import_state["message"]
        if not job.finished():
            return
        try:
            midi, source = job.result()
            source.pop("notes", None)
            self._load_score(midi, self.import_name, self.import_options, source)
            self.audio_cache = (job.cache_key, midi, source)
            self.import_state.update(active=False, percent=100, error="")
        except Exception as exc:
            message = f"音频转换失败：{exc}"
            self.import_state.update(active=False, error=message)
            self.mode = "connected" if self.serial else "disconnected"
            self.message = message
            self.log(message)
        finally:
            job.close()
            self.import_job = None
            self.import_client = None

    def _confirm(self, line):
        self.title_supported="title=1" in line.split()
        if "version=8" not in line.split():
            self.verified=False
            self.message="需要 V8 固件与 MBX8 硬件，请先完成升级。"
            self.log(self.message)
            return
        self.verified = True
        if self.mode == "connecting":
            self.mode = "connected"
            self.message = "协议连接成功。上传完成后仍保持静音，请手动播放。"

    def _upload_next(self, response=None):
        if response and response.startswith("MB4 OK E "):
            self.acknowledged += 1
        command = next(self.lines, None)
        if command is None:
            self.uploading = False
            self.uploaded = True
            self.mode = "ready"
            self.message = "上传与 CRC 校验成功，尚未播放。"
            self.log(f"已确认 {self.acknowledged} 个音符，CRC 校验通过。")
            return
        expected = "MB4 OK " + command[1]
        if command.startswith("@E "):
            expected += f" {self.upload_index:08X}"
            self.upload_index += 1
        self.link.command(command, expected, self._upload_next)

    def _execute(self, action, client, args):
        self._authorize(client)
        if self.import_job and action not in ("stop", "disconnect", "ports", "logs", "timeline", "midi"):
            raise UserError("音频正在转换，请等待完成或点击取消转换")
        if action == "ports":
            return {"ports": self.port_lister()}
        if action == "connect":
            if self.serial:
                raise UserError("串口已经连接")
            if args.get("ready_confirmed") is not True:
                raise UserError("请勾选确认开发板正在运行 V8 固件")
            port = str(args.get("port", "")).upper()
            if not re.fullmatch(r"COM[1-9][0-9]{0,3}", port):
                raise UserError("请选择有效的 Windows COM 端口")
            self.serial = self.serial_factory(port)
            self.owner, self.last_seen = client, self.clock()
            self.port, self.mode = port, "connecting"
            self.message = "串口已打开，正在确认 MB4 上传协议…"
            self.link = ProtocolLink(self.serial, self.log, self._fail, self.clock, self._observe)
            self.link.command("@Q", "MB4 OK Q", self._confirm)
            self.log(f"连接 {port} / 115200 8N1，等待 V8 时值协议确认。")
        elif action == "stop":
            self._stop()
        elif action == "disconnect":
            self._stop(disconnect=True)
        elif action in ("load", "load_audio"):
            if self.uploading or self.play_epoch is not None or self.mode == "demo" or (self.link and self.link.busy):
                raise UserError("请先停止当前操作，再更换曲目或转换参数")
            data = args["data"]
            limit = (256 if action == "load_audio" else 16) * 1024 * 1024
            if not data or len(data) > limit:
                raise UserError("曲目文件为空或超过大小上限")
            name = str(args.get("name", "曲目.mid")).replace("\\", "/").split("/")[-1][:160]
            options = self._score_options(args.get("options", {}))
            if action == "load":
                if Path(name).suffix.lower() not in (".mid", ".midi"):
                    raise UserError("请选择 MIDI 文件")
                self._load_score(data, name, options)
            else:
                if Path(name).suffix.lower() not in (".wav", ".flac", ".ogg", ".mp3"):
                    raise UserError("请选择 WAV、FLAC、OGG 或 MP3")
                start = float(args.get("start", 0))
                seconds = float(args.get("seconds", 0))
                arrangement = args.get("arrangement", "full")
                if arrangement not in ("full", "melody", "melody_strict"):
                    raise UserError("请选择丰富伴奏、旋律优先或旧版单旋律")
                if not math.isfinite(start) or start < 0 or not math.isfinite(seconds) or not 0 <= seconds <= 1800:
                    raise UserError("起点需要为非负数，时长 0 表示整首，最多 30 分钟")
                cache_key = (hashlib.sha256(data).hexdigest(), start, seconds, arrangement)
                if self.audio_cache and cache_key == self.audio_cache[0]:
                    self._load_score(self.audio_cache[1], name, options, self.audio_cache[2])
                    self.import_state = {"id": self.import_state["id"] + 1, "active": False,
                                         "percent": 100, "error": ""}
                else:
                    self.import_job = AudioImport(data, start, seconds, arrangement)
                    self.import_client = client
                    self.import_name, self.import_options = name, options
                    self.last_seen = self.clock()
                    self.uploaded = False
                    self.mode = "converting"
                    self.import_state = {"id": self.import_state["id"] + 1, "active": True,
                                         "percent": 0, "error": "", "message": "正在准备音频转换…"}
                    self.message = self.import_state["message"]
                    mode_label = {"melody": "旋律优先 · 旋律保留 v2", "melody_strict": "旧版单旋律", "full": "丰富伴奏"}[arrangement]
                    self.log(f"开始转换 {name}，{mode_label} · v3 精简 + 补音 + 时值保持。")
                return {"ok": True, "import_id": self.import_state["id"]}
        elif action == "upload":
            self._idle()
            if self.score is None:
                raise UserError("请先选择 MIDI 文件")
            self.uploaded = False
            self.uploading = True
            self.upload_index = self.acknowledged = 0
            self.play_epoch = None
            self.frozen_ms = 0
            self.mode = "uploading"
            self.message = "正在静音上传，逐音符确认，完成后进行 CRC 校验…"
            self.lines = iter(self.score.upload_lines())
            if self.title_supported:
                title=hdmi_title(self.metadata["filename"])
                self.lines=chain(self.lines,("@N "+title.encode("ascii").hex().upper(),))
                self.log("HDMI TITLE: "+title)
            self._upload_next()
        elif action == "play":
            self._idle()
            if not self.uploaded:
                raise UserError("请先在本次连接中上传并校验当前曲目")
            self.mode = "starting"
            self.message = "等待开发板播放确认…"
            def started(line):
                self.play_epoch = self.clock()
                self.playback_id += 1
                self.frozen_ms = 0
                self.clip, self.late = 0, 0
                self.mode = "playing"
                self.message = "开发板播放中 · 画面按乐谱和播放应答估时。"
            self.link.command("@P", "MB4 OK P", started)
        elif action == "gain":
            self._idle()
            value = args.get("shift")
            if type(value) is not int or value not in range(4):
                raise UserError("增益只支持 x1 / x2 / x4 / x8")
            if value >= 2 and args.get("confirmed") is not True:
                raise UserError("x4 / x8 多声部可能削顶，需要额外确认")
            def gained(line):
                self.play_epoch = None
                self.frozen_ms = 0
                self.gain = value
                self.mode = "ready" if self.uploaded else "connected"
                self.message = "增益已调整，旧音符已停止；需要手动重新播放。"
            self.link.command(f"@G {value:X}", "MB4 OK G", gained)
        elif action == "volume":
            self._idle()
            key = args.get("direction")
            if key not in ("+", "-"):
                raise UserError("无效的音量方向")
            self.link.command(key, ("OUTPUT MUTED;", "OUTPUT PLAYING;"), newline=False)
        elif action == "query":
            self._idle()
            if self.play_epoch is not None:
                raise UserError("请在当前乐曲结束或停止后读取状态")
            self.link.command("@Q", "MB4 OK Q")
        elif action == "demo":
            self._idle()
            if self.play_epoch is not None:
                raise UserError("请先停止当前 MIDI 播放")
            key = args.get("key")
            if not isinstance(key, str) or key not in DEMO_REPLIES:
                raise UserError("请选择页面上的板端演示指令")

            def replied(line):
                if key == "d":
                    self.mode = "demo"
                    self.message = "开发板正在演示小星星，音符记录实时写入日志。"
                elif key == "c":
                    self.message = "开发板已触发 C5–E5–G5 和弦。"

            self.link.command(key, DEMO_REPLIES[key], replied, newline=False)
        elif action == "timeline":
            return self.timeline or {"id": 0, "events": [], "end_ms": 0}
        elif action == "midi":
            if self.midi_bytes is None:
                raise UserError("尚未导入曲目")
            return self.midi_bytes
        elif action == "logs":
            return {"text": "\n".join(f"[{e['time']}] {e['text']}" for e in self.logs)}
        else:
            raise UserError("不支持的操作")
        return {"ok": True}

    def _publish(self):
        elapsed = min(self.score.end_ms if self.score else 0, self._elapsed())
        state = {"mode": self.mode, "message": self.message, "connected": self.serial is not None,
                 "verified": self.verified, "port": self.port, "uploaded": self.uploaded,
                 "uploading": self.uploading, "busy": bool(self.link and self.link.busy),
                 "score": self.metadata, "elapsed_ms": elapsed, "playing": self.play_epoch is not None,
                 "playback_id": self.playback_id,
                 "import": dict(self.import_state),
                 "upload_progress": (self.acknowledged / len(self.score.events)) if self.score and self.uploading else (1 if self.uploaded else 0),
                 "gain_shift": self.gain, "clip": self.clip, "active": self.active,
                 "late_ms": self.late, "hp_db": self.hp_db, "logs": list(self.logs)[-100:]}
        with self.lock:
            self.snapshot = state

    def step(self):
        try:
            future, action, client, args = self.tasks.get_nowait()
        except queue.Empty:
            pass
        else:
            if future.set_running_or_notify_cancel():
                try:
                    result = self._execute(action, client, args)
                    self._publish()
                    future.set_result(result)
                except Exception as exc:
                    future.set_exception(exc)
        self._check_import()
        if self.link:
            try:
                self.link.poll()
                with self.lock:
                    expired = self.owner and self.clock() - self.last_seen > 12
                if expired and not self.disconnect_after_stop:
                    self.log("页面超过 12 秒失联，请求停止并静音后释放串口。")
                    self._stop(disconnect=True)
            except Exception as exc:
                self.log("串口连接中断：" + str(exc))
                self._drop()
                self.message = "串口连接中断，不能保证开发板已停音。请检查连接和板端状态。"
        self._publish()

    def _run(self):
        while not self.closed.wait(0.005):
            self.step()
        self._cancel_import("播放器已退出，转换已取消。")
        if self.link:
            try:
                self._stop(disconnect=True)
                deadline = time.monotonic() + 1.5
                while self.link and time.monotonic() < deadline:
                    self.link.poll()
                    time.sleep(0.01)
            except OSError:
                pass
            finally:
                self._drop()

    def close(self):
        self.closed.set()
        if self.thread:
            self.thread.join(timeout=3)
