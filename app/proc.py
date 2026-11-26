"""Roda um motor (processo à parte) e entrega cada linha JSON do stdout como um evento (dict)."""
import json
import signal
import subprocess
import sys
import threading

WINDOWS = sys.platform == "win32"
ESPERA_CANCELAR = 8.0      # segundos entre pedir para parar e matar o processo


def flags():
    if WINDOWS:
        return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


class Execucao:
    """`pedido_stdin`: texto enviado ao stdin (o motor Node lê UM pedido por linha e aceita {"cmd":"cancel"} depois).
    Sem `pedido_stdin`, o stdin fica fechado e o cancelamento é por sinal (o motor Python trata CTRL_BREAK/SIGTERM)."""

    def __init__(self, cmd, cwd, env=None, pedido_stdin=None):
        self.cancelado = False
        self._pelo_stdin = pedido_stdin is not None
        self._cauda = []
        self.proc = subprocess.Popen(
            cmd, cwd=str(cwd), env=env, text=True, encoding="utf-8", errors="replace", bufsize=1,
            stdin=subprocess.PIPE if self._pelo_stdin else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, **flags())
        threading.Thread(target=self._drenar_stderr, daemon=True).start()
        if self._pelo_stdin:
            self.proc.stdin.write(pedido_stdin.rstrip("\n") + "\n")
            self.proc.stdin.flush()

    def _drenar_stderr(self):
        try:
            for linha in self.proc.stderr:
                self._cauda = (self._cauda + [linha])[-20:]
        except Exception:
            pass

    def eventos(self):
        for linha in self.proc.stdout:
            try:
                ev = json.loads(linha)
            except json.JSONDecodeError:
                continue
            if isinstance(ev, dict):
                yield ev

    def esperar(self):
        try:
            if self._pelo_stdin and self.proc.stdin and not self.proc.stdin.closed:
                self.proc.stdin.close()
        except OSError:
            pass
        return self.proc.wait()

    def cauda_stderr(self):
        return "".join(self._cauda)[-300:].strip()

    def cancelar(self):
        """Pede para parar com educação; se o motor não sair em ESPERA_CANCELAR segundos, mata a árvore inteira."""
        self.cancelado = True
        if self.proc.poll() is not None:
            return
        try:
            if self._pelo_stdin:
                self.proc.stdin.write('{"cmd":"cancel"}\n')
                self.proc.stdin.flush()
            elif WINDOWS:
                self.proc.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                self.proc.terminate()
        except (OSError, ValueError):
            pass
        t = threading.Timer(ESPERA_CANCELAR, self.matar)
        t.daemon = True
        t.start()

    def matar(self):
        if self.proc.poll() is not None:
            return
        if WINDOWS:     # /T = filhos também (yt-dlp, ffmpeg)
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            self.proc.kill()
