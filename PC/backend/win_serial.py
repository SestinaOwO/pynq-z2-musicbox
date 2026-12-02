"""Windows COM port wrapper using ctypes only; no package installation.

Exclusive synchronous handle, bounded reads/writes. Port is opened only after
the user presses Connect in the desktop application. DTR/RTS remain disabled.
"""
import ctypes as ct
from ctypes import wintypes as wt
import os
import re


class DCB(ct.Structure):
    _fields_ = [("length", wt.DWORD), ("baud", wt.DWORD), ("flags", wt.DWORD),
                ("reserved", wt.WORD), ("xon_limit", wt.WORD), ("xoff_limit", wt.WORD),
                ("byte_size", wt.BYTE), ("parity", wt.BYTE), ("stop_bits", wt.BYTE),
                ("xon", ct.c_char), ("xoff", ct.c_char), ("error", ct.c_char),
                ("eof", ct.c_char), ("event", ct.c_char), ("reserved1", wt.WORD)]


class Timeouts(ct.Structure):
    _fields_ = [(name, wt.DWORD) for name in (
        "interval", "read_multiplier", "read_constant", "write_multiplier", "write_constant")]


def list_ports():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
            ports, i = [], 0
            while True:
                try:
                    ports.append(winreg.EnumValue(key, i)[1])
                    i += 1
                except OSError:
                    break
        return sorted(set(ports), key=lambda name: int(name[3:]))
    except OSError:
        return []


class Serial:
    def __init__(self, port):
        if os.name != "nt" or not re.fullmatch(r"COM[1-9][0-9]*", port.upper()):
            raise ValueError("需要 Windows COM 串口，例如 COM15")
        self.api = ct.WinDLL("kernel32", use_last_error=True)
        api = self.api
        api.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.c_void_p,
                                   wt.DWORD, wt.DWORD, wt.HANDLE]
        api.CreateFileW.restype = wt.HANDLE
        for name, args in {
            "CloseHandle": [wt.HANDLE],
            "GetCommState": [wt.HANDLE, ct.POINTER(DCB)],
            "SetCommState": [wt.HANDLE, ct.POINTER(DCB)],
            "SetCommTimeouts": [wt.HANDLE, ct.POINTER(Timeouts)],
            "SetupComm": [wt.HANDLE, wt.DWORD, wt.DWORD],
            "PurgeComm": [wt.HANDLE, wt.DWORD],
            "ReadFile": [wt.HANDLE, ct.c_void_p, wt.DWORD, ct.POINTER(wt.DWORD), ct.c_void_p],
            "WriteFile": [wt.HANDLE, ct.c_void_p, wt.DWORD, ct.POINTER(wt.DWORD), ct.c_void_p],
        }.items():
            func = getattr(api, name)
            func.argtypes, func.restype = args, wt.BOOL
        device = "\\\\.\\" + port.upper()
        self.handle = api.CreateFileW(device, 0xC0000000, 0, None, 3, 0, None)
        if self.handle == ct.c_void_p(-1).value:
            self.handle = None
            raise ct.WinError(ct.get_last_error())
        try:
            config = DCB()
            config.length = ct.sizeof(DCB)
            self._check(api.GetCommState(self.handle, ct.byref(config)))
            config.baud, config.flags = 115200, 1  # fBinary; all flow control off
            config.byte_size, config.parity, config.stop_bits = 8, 0, 0
            self._check(api.SetCommState(self.handle, ct.byref(config)))
            timeouts = Timeouts(0xFFFFFFFF, 0, 0, 0, 1000)
            self._check(api.SetCommTimeouts(self.handle, ct.byref(timeouts)))
            self._check(api.SetupComm(self.handle, 65536, 4096))
            self._check(api.PurgeComm(self.handle, 0xF))
        except Exception:
            self.close()
            raise

    @staticmethod
    def _check(result):
        if not result:
            raise ct.WinError(ct.get_last_error())

    def read(self, size=4096):
        buffer = ct.create_string_buffer(size)
        done = wt.DWORD()
        self._check(self.api.ReadFile(self.handle, buffer, size, ct.byref(done), None))
        return buffer.raw[:done.value]

    def write(self, data):
        buffer = ct.create_string_buffer(data)
        done = wt.DWORD()
        self._check(self.api.WriteFile(self.handle, buffer, len(data), ct.byref(done), None))
        if done.value != len(data):
            raise OSError("串口写入超时；上传未完成，不要开始播放")

    def close(self):
        if self.handle is not None:
            self.api.CloseHandle(self.handle)
            self.handle = None
