"""Job Object do Windows: agrupa o node.exe e TODOS os processos que ele cria (yt-dlp, ffmpeg).

Por que existe: politica.parar() e tarefas.cancelar() só encerram o processo registrado (terminate). Se esse for o
node.exe, o yt-dlp.exe e o ffmpeg.exe filhos continuariam baixando. Com o Job Object, encerrar() mata a árvore inteira
mesmo que o node.exe já tenha morrido, e fechar o handle (inclusive se a Lumi cair) também mata o que sobrou
(JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE).

Se não for possível usar o Job Object (não é Windows, ou AssignProcessToJobObject falhou), cai em `taskkill /T /F`.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import threading

IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000

_JobObjectExtendedLimitInformation = 9
_KILL_ON_JOB_CLOSE = 0x2000
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _BASIC(ctypes.Structure):
    # Tamanhos fixos (c_uint32 no lugar de DWORD) para o layout ser o do Windows x64 em qualquer sistema.
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _EXTENDED(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BASIC),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _kernel32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    vp, u32, i32 = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int
    k.CreateJobObjectW.argtypes, k.CreateJobObjectW.restype = [vp, ctypes.c_wchar_p], vp
    k.SetInformationJobObject.argtypes, k.SetInformationJobObject.restype = [vp, i32, vp, u32], i32
    k.OpenProcess.argtypes, k.OpenProcess.restype = [u32, i32, u32], vp
    k.AssignProcessToJobObject.argtypes, k.AssignProcessToJobObject.restype = [vp, vp], i32
    k.TerminateJobObject.argtypes, k.TerminateJobObject.restype = [vp, ctypes.c_uint], i32
    k.CloseHandle.argtypes, k.CloseHandle.restype = [vp], i32
    return k


class JobObject:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._k = None
        self._h = None
        self.adotado = False          # True = o processo está de fato dentro do Job
        self.pid: int | None = None
        if IS_WINDOWS:
            try:
                self._k = _kernel32()
                h = self._k.CreateJobObjectW(None, None)
                if h:
                    info = _EXTENDED()
                    info.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
                    ok = self._k.SetInformationJobObject(h, _JobObjectExtendedLimitInformation,
                                                         ctypes.byref(info), ctypes.sizeof(info))
                    if ok:
                        self._h = h
                    else:
                        self._k.CloseHandle(h)
            except Exception:
                self._h = None

    @property
    def modo(self) -> str:
        return "job" if (self._h and self.adotado) else "taskkill"

    def adotar(self, pid: int) -> bool:
        """Coloca o processo no Job. Chame ANTES de mandar o pedido ao node (nada foi criado ainda)."""
        self.pid = pid
        if not self._h or not self._k:
            return False
        try:
            ph = self._k.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, 0, pid)
            if not ph:
                return False
            try:
                self.adotado = bool(self._k.AssignProcessToJobObject(self._h, ph))
            finally:
                self._k.CloseHandle(ph)
        except Exception:
            self.adotado = False
        return self.adotado

    def encerrar(self) -> None:
        """Mata TODOS os processos do Job. Seguro de chamar várias vezes e de qualquer thread."""
        with self._lock:
            if self._h and self.adotado and self._k:
                try:
                    self._k.TerminateJobObject(self._h, 1)
                    return
                except Exception:
                    pass
            self._matar_por_pid()

    def _matar_por_pid(self) -> None:
        pid = self.pid
        if not pid:
            return
        try:
            if IS_WINDOWS:
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10,
                               creationflags=CREATE_NO_WINDOW)
            else:
                os.kill(pid, 9)
        except Exception:
            pass

    def fechar(self) -> None:
        with self._lock:
            if self._h and self._k:
                try:
                    self._k.CloseHandle(self._h)   # KILL_ON_JOB_CLOSE: recolhe qualquer sobra
                except Exception:
                    pass
            self._h = None
