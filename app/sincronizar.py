"""Sincroniza uma legenda (.srt/.vtt) com a fala do vídeo, sozinho, usando o ffsubsync (MIT, https://github.com/smacke/ffsubsync). Sem Qt.
O ffsubsync roda como programa separado (sem janela): assim cancelar mata ele e o ffmpeg dele, e um erro dele nunca derruba o app."""
import importlib.util
import os
import queue
import re
import subprocess
import sys
import threading

from .duplicadas import Cancelado

_SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_OFFSET = re.compile(r"offset seconds:\s*(-?\d+(?:\.\d+)?)")
_ESCALA = re.compile(r"framerate scale factor:\s*(-?\d+(?:\.\d+)?)")
_ENTRADA = "import sys; from ffsubsync.ffsubsync import main; sys.exit(main())"     # `-m ffsubsync` não existe: o pacote não tem __main__


def disponivel():
    return importlib.util.find_spec("ffsubsync") is not None


def _matar(p):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=_SEM_JANELA)
    else:
        p.kill()


def _rodar(args, env, cancelado, linha):
    """Roda e devolve (código, texto). Confere `cancelado()` a cada 0,2 s e mata a árvore de processos."""
    p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, creationflags=_SEM_JANELA)
    fila, texto = queue.Queue(), []

    def ler():
        for b in iter(p.stdout.readline, b""):
            fila.put(b.decode("utf-8", errors="replace").rstrip())
        fila.put(None)
    threading.Thread(target=ler, daemon=True).start()
    while True:
        if cancelado():
            _matar(p)
            raise Cancelado()
        try:
            l = fila.get(timeout=0.2)
        except queue.Empty:
            continue
        if l is None:
            break
        texto.append(l)
        if l.strip():
            linha(l)
    p.wait()
    return p.returncode, "\n".join(texto)


def sincronizar(video, legenda, saida, ffmpeg, max_deslocamento=60, corrigir_velocidade=False, cancelado=lambda: False, linha=lambda t: None):
    """Grava a legenda sincronizada em `saida` (UTF-8). -> (deslocamento_s, escala). Nada é escrito se falhar ou cancelar.
    max_deslocamento: o quanto a legenda pode estar errada (s). Vídeo curto + valor grande dá resultado falso: o limite aqui é 1/3 da duração útil."""
    if not disponivel():
        raise ValueError("Falta o pacote ffsubsync. Rode o instalar.bat de novo (ou: pip install ffsubsync).")
    tmp = os.path.splitext(saida)[0] + ".tmp_sync.srt"
    args = [sys.executable, "-c", _ENTRADA, video, "-i", legenda, "-o", tmp, "--max-offset-seconds", str(int(max_deslocamento)),
            "--output-encoding", "utf-8", "--ffmpeg-path", ffmpeg]
    if not corrigir_velocidade:
        args.append("--no-fix-framerate")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", COLUMNS="200", NO_COLOR="1",
               PATH=os.path.dirname(ffmpeg) + os.pathsep + os.environ.get("PATH", ""))
    try:
        codigo, texto = _rodar(args, env, cancelado, linha)
        if codigo != 0 or not os.path.isfile(tmp):
            ultimas = [l.strip() for l in texto.splitlines() if l.strip()][-3:]
            raise ValueError("O ffsubsync não conseguiu sincronizar. " + " | ".join(ultimas))
        os.replace(tmp, saida)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    off, esc = _OFFSET.findall(texto), _ESCALA.findall(texto)
    return (float(off[-1]) if off else 0.0), (float(esc[-1]) if esc else 1.0)
