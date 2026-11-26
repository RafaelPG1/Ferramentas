"""Texto → áudio: usa as vozes da habilidade legendador (Edge online, Piper e Kokoro locais). Sem Qt."""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from . import legendador as L
from .duplicadas import Cancelado
from .midia import FORMATOS_AUDIO

import vozes as V   # noqa: E402  (o legendador põe a pasta dele no sys.path)

Erro = V.VozErro
MOTORES = [("Edge (online, mais natural)", "edge"), ("Piper (local, rápida, mais robótica)", "piper"), ("Kokoro (local, mais natural, mais lenta)", "kokoro")]
LIMITE = 300      # caracteres por pedaço: vozes erram menos e o cancelamento responde mais rápido


def dividir(texto, limite=LIMITE):
    """Quebra em pedaços de até `limite` letras, sempre no fim de frase (ou, se a frase for enorme, na vírgula/espaço)."""
    frases = []
    for par in re.split(r"\n\s*\n|\n", texto.strip()):
        frases += [f.strip() for f in re.split(r"(?<=[.!?…;:])\s+", par) if f.strip()]
    pedacos, atual = [], ""
    for f in frases:
        while len(f) > limite:
            corte = max(f.rfind(sep, 0, limite) for sep in (", ", " "))
            corte = corte if corte > 0 else limite
            f, resto = f[:corte].strip(), f[corte:].strip()
            if atual:
                pedacos.append(atual)
                atual = ""
            pedacos.append(f)
            f = resto
        if atual and len(atual) + 1 + len(f) > limite:
            pedacos.append(atual)
            atual = ""
        atual = f"{atual} {f}".strip()
    return pedacos + ([atual] if atual else [])


def modelos_faltando(motor, idioma):
    """[(nome, MB)] que serão baixados na 1ª vez com este motor (só olha arquivos, não usa a rede)."""
    if motor == "piper" and idioma in V.VOZES_PIPER and not L._tem_piper(idioma):
        return [(f"Voz Piper ({idioma})", L.MB_PIPER)]
    if motor == "kokoro":
        pasta = L.RAIZ / "modelos" / "kokoro"
        if not all((pasta / n).is_file() for n in V.KOKORO_ARQUIVOS):
            return [("Voz Kokoro", 120)]
    return []


def falar(texto, idioma, motor, genero, saida, formato, progresso, cancelado):
    """Gera o áudio completo em `saida`. progresso(texto, fração)."""
    if formato not in FORMATOS_AUDIO:
        raise Erro(f"Formato não suportado: {formato}")
    pedacos = dividir(texto)
    if not any(ch.isalnum() for ch in texto):
        raise Erro("Escreva um texto para a voz falar.")
    if os.path.exists(saida):
        raise Erro(f"O arquivo já existe: {saida}")

    def prog(rotulo, frac):
        if cancelado():
            raise Cancelado()
        progresso(rotulo, frac * 0.9)
    with tempfile.TemporaryDirectory(prefix="_fala_") as tmp:
        arquivos, _ = V.gerar_vozes(pedacos, idioma, motor, genero, tmp, L.RAIZ / "modelos", prog)
        lista = Path(tmp) / "lista.txt"
        lista.write_text("".join(f"file '{Path(a).as_posix()}'\n" for a in arquivos if a), encoding="utf-8")
        if cancelado():
            raise Cancelado()
        progresso("Juntando o áudio", 0.95)
        parcial = Path(saida).with_name(Path(saida).stem + ".parcial" + Path(saida).suffix)
        cmd = [L.V.achar_ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista), *FORMATOS_AUDIO[formato], str(parcial)]
        extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", **extra)
        if r.returncode:
            parcial.unlink(missing_ok=True)
            raise Erro("Não consegui juntar o áudio: " + (r.stderr.strip().splitlines() or ["erro do ffmpeg"])[-1])
        os.replace(parcial, saida)
    return saida
