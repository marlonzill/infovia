import threading
import time
from typing import Callable, Optional


class ExecutionCancelledError(Exception):
    """Exceção lançada quando o usuário solicita cancelamento da execução."""


class ExecutionController:
    """
    Controlador thread-safe para gerenciar Pausar, Retomar e Cancelar
    durante a execução da automação Playwright em thread separada.
    """

    def __init__(
        self,
        on_log: Optional[Callable[[str, str], None]] = None,
        on_progress: Optional[Callable[[float, str], None]] = None,
        on_frame: Optional[Callable[[bytes], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
        on_result_row: Optional[Callable[[dict], None]] = None,
    ):
        self._resume_event = threading.Event()
        self._resume_event.set()
        self._cancel_event = threading.Event()
        self._state = "idle"
        self._lock = threading.Lock()

        self.on_log = on_log
        self.on_progress = on_progress
        self.on_frame = on_frame
        self.on_status = on_status
        self.on_result_row = on_result_row

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    @property
    def is_paused(self) -> bool:
        return not self._resume_event.is_set() and not self._cancel_event.is_set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def start(self):
        with self._lock:
            self._cancel_event.clear()
            self._resume_event.set()
            self._state = "running"
        self._emit_status("running")

    def pause(self):
        if self.is_cancelled:
            return
        with self._lock:
            self._resume_event.clear()
            self._state = "paused"
        self._emit_status("paused")
        self.log("⏸ Execução pausada pelo usuário. Aguardando retomada...", "warning")

    def resume(self):
        if self.is_cancelled:
            return
        with self._lock:
            self._resume_event.set()
            self._state = "running"
        self._emit_status("running")
        self.log("▶ Execução retomada.", "info")

    def cancel(self):
        with self._lock:
            self._cancel_event.set()
            self._resume_event.set()
            self._state = "cancelling"
        self._emit_status("cancelling")
        self.log("🛑 Cancelamento solicitado. Finalizando etapa atual com segurança...", "warning")

    def finish(self, cancelled: bool = False):
        with self._lock:
            self._state = "cancelled" if cancelled else "completed"
        self._emit_status(self._state)

    def checkpoint(self):
        """
        Verifica se há cancelamento ou pausa ativa.
        Deve ser chamado entre contratos, itens e etapas críticas.
        """
        if self._cancel_event.is_set():
            raise ExecutionCancelledError("Execução cancelada pelo usuário.")

        while not self._resume_event.is_set():
            if self._cancel_event.is_set():
                raise ExecutionCancelledError("Execução cancelada pelo usuário.")
            time.sleep(0.15)

        if self._cancel_event.is_set():
            raise ExecutionCancelledError("Execução cancelada pelo usuário.")

    def log(self, msg: str, level: str = "info"):
        if self.on_log:
            self.on_log(msg, level)

    def progress(self, pct: float, text: str):
        if self.on_progress:
            self.on_progress(min(max(pct, 0.0), 1.0), text)

    def emit_frame(self, page):
        if not self.on_frame or page is None:
            return
        try:
            img_bytes = page.screenshot(type="jpeg", quality=70)
            self.on_frame(img_bytes)
        except Exception:
            pass

    def emit_result_row(self, row: dict):
        if self.on_result_row:
            self.on_result_row(row)

    def _emit_status(self, status: str):
        if self.on_status:
            self.on_status(status)
