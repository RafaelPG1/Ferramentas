"""Conferência do arquivo baixado: existe, tem tamanho > 0 e o ffprobe consegue ler a duração."""
from __future__ import annotations

import json
import math
import os
import subprocess
from pathlib import Path

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def duracao_ffprobe(ffprobe: Path, arquivo: Path, timeout: float = 60.0) -> float | None:
    """Duração em segundos lida pelo ffprobe, ou None se ele não conseguiu ler (arquivo corrompido, sem mídia...)."""
    try:
        r = subprocess.run([str(ffprobe), "-v", "error", "-show_entries", "format=duration", "-of", "json",
                            "-i", str(arquivo)],
                           capture_output=True, timeout=timeout, creationflags=_CREATE_NO_WINDOW)
        if r.returncode != 0:
            return None
        d = float(json.loads(r.stdout.decode("utf-8", "replace")).get("format", {}).get("duration"))
        return d if math.isfinite(d) and d > 0 else None
    except Exception:
        return None


def _mmss(s: float) -> str:
    s = int(round(s))
    return f"{s // 3600}h{(s % 3600) // 60:02d}min{s % 60:02d}s" if s >= 3600 else f"{s // 60}min{s % 60:02d}s"


def conferir(arquivo: Path, ffprobe: Path) -> tuple[bool, str]:
    """(ok, texto no padrão VERIFICADO:/FALHOU:)."""
    try:
        if not arquivo.is_file():
            return False, f"FALHOU: o arquivo {arquivo} não está lá."
        tam = arquivo.stat().st_size
        if tam <= 0:
            return False, f"FALHOU: o arquivo {arquivo.name} está vazio."
        if not ffprobe.is_file():
            return False, "FALHOU: não achei o ffprobe para conferir o arquivo."
        dur = duracao_ffprobe(ffprobe, arquivo)
        if dur is None:
            return False, f"FALHOU: o ffprobe não conseguiu ler a duração de {arquivo.name}; o arquivo pode estar incompleto."
        return True, f"VERIFICADO: o arquivo existe, tem {tam / 1048576:.1f} MB e duração legível de {_mmss(dur)} (ffprobe)."
    except Exception as e:
        return False, f"FALHOU: erro ao conferir o arquivo ({e})."
