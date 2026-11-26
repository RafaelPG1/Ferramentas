"""Ponte entre o motor (thread de trabalho) e a interface (thread principal)."""
from __future__ import annotations

import os
import threading
import traceback
from typing import Any, Optional

from PySide6.QtCore import QObject, Signal, Slot

from engine import (
    Cancelled, TransferError, analyze_targets,
    ConflictAnswer, ConflictInfo, DeleteEngine, DeleteSummary, ErrorAnswer, ErrorInfo, Mode,
    TransferEngine, TransferResult,
)


def _keep_awake(enable: bool) -> None:
    """Impede que o Windows entre em suspensão durante operações longas."""
    if os.name != "nt":
        return
    try:
        import ctypes

        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if enable else 0)
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


class TransferWorker(QObject):
    """Executa copiar, mover ou excluir fora da thread da interface.

    Use com ``moveToThread``: conecte ``QThread.started`` a ``run``.
    Quando o motor precisa de uma decisão (conflito, erro, confirmação de exclusão), o worker emite
    um sinal e **espera** na thread de trabalho até a interface chamar ``provide_answer``.
    ``cancel`` e ``provide_answer`` podem ser chamados da thread da UI.
    """

    progress = Signal(object)          # engine.Progress
    conflict_asked = Signal(object)    # engine.ConflictInfo  -> responder ConflictAnswer | None
    error_asked = Signal(object)       # engine.ErrorInfo     -> responder ErrorAnswer | None
    delete_asked = Signal(object)      # engine.DeleteSummary -> responder bool
    finished = Signal(object)          # engine.TransferResult

    def __init__(self, mode: Mode, source, dest: Optional[str], verify: bool) -> None:
        super().__init__()
        self._mode, self._source, self._dest, self._verify = mode, source, dest, verify
        self._cancel = threading.Event()
        self._answer_ready = threading.Event()
        self._answer: Any = None

    # ---- chamados pela UI ------------------------------------------------ #
    def cancel(self) -> None:
        self._cancel.set()
        self._answer_ready.set()              # destrava qualquer espera por decisão

    def provide_answer(self, answer: Any) -> None:
        self._answer = answer
        self._answer_ready.set()

    # ---- thread de trabalho ---------------------------------------------- #
    @Slot()
    def run(self) -> None:
        _keep_awake(True)
        try:
            if self._mode is Mode.DELETE:
                engine = DeleteEngine(
                    self._source,
                    on_progress=self.progress.emit,
                    confirm=self._ask_delete,
                    on_error=self._ask_error,
                    cancel_event=self._cancel,
                )
            else:
                engine = TransferEngine(
                    self._mode,
                    self._source,
                    self._dest or "",
                    verify=self._verify,
                    on_progress=self.progress.emit,
                    on_conflict=self._ask_conflict,
                    on_error=self._ask_error,
                    cancel_event=self._cancel,
                )
            result = engine.run()
        except Exception as exc:              # rede de segurança: nunca deixa a UI esperando
            result = TransferResult(self._mode, fatal=f"Erro inesperado: {exc}")
            result.warnings.append(traceback.format_exc())
        finally:
            _keep_awake(False)
        self.finished.emit(result)

    def _wait_for(self, signal: Signal, payload: Any) -> Any:
        self._answer_ready.clear()
        self._answer = None
        signal.emit(payload)
        self._answer_ready.wait()
        return None if self._cancel.is_set() else self._answer

    def _ask_conflict(self, info: ConflictInfo) -> Optional[ConflictAnswer]:
        return self._wait_for(self.conflict_asked, info)

    def _ask_error(self, info: ErrorInfo) -> Optional[ErrorAnswer]:
        return self._wait_for(self.error_asked, info)

    def _ask_delete(self, summary: DeleteSummary) -> bool:
        return bool(self._wait_for(self.delete_asked, summary))


class ScanWorker(QObject):
    """Analisa (somente leitura) o que o usuário escolheu para excluir (pastas e/ou arquivos)."""

    result = Signal(int, object, str)      # token, DeleteSummary | None, mensagem de erro ("" = cancelado)

    def __init__(self, paths, token: int, cancel: threading.Event) -> None:
        super().__init__()
        self._paths, self._token, self._cancel = paths, token, cancel

    @Slot()
    def run(self) -> None:
        try:
            self.result.emit(self._token, analyze_targets(self._paths, self._cancel), "")
        except Cancelled:
            self.result.emit(self._token, None, "")
        except TransferError as exc:
            self.result.emit(self._token, None, str(exc))
        except Exception as exc:
            self.result.emit(self._token, None, f"Não foi possível analisar a pasta: {exc}")
