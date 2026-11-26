"""Mídia: extrair áudio, comprimir, cortar trecho, juntar vídeos. Usa o núcleo do lumi_video (habilidades/midia/lumi_core.py). Sem Qt."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "habilidades" / "midia"))
import lumi_core as C   # noqa: E402

from .duplicadas import Cancelado   # noqa: E402,F401

Erro = C.VideoToolError
FORMATOS_AUDIO = {"mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
                  "m4a": ["-c:a", "aac", "-b:a", "192k"],
                  "wav": ["-c:a", "pcm_s16le"],
                  "opus": ["-c:a", "libopus", "-b:a", "128k"]}
VIDEO_EXT = (".mp4", ".mkv", ".mov")


def _cb(progresso, cancelado):
    """Cancelar = levantar dentro do callback: o lumi_core mata o ffmpeg e apaga o temporário."""
    def f(frac):
        if cancelado():
            raise Cancelado()
        progresso(frac)
    return f


def nome_livre(origem, sufixo, ext):
    """Ao lado do original, sem sobrescrever: nome (1).ext…"""
    base, n = os.path.splitext(origem)[0] + sufixo, 0
    while True:
        p = f"{base}{f' ({n})' if n else ''}.{ext.lstrip('.')}"
        if not os.path.exists(p):
            return p
        n += 1


def info(caminho):
    return C.probe(caminho)


def extrair_audio(origem, saida, formato="mp3", progresso=lambda f: None, cancelado=lambda: False):
    if formato not in FORMATOS_AUDIO:
        raise Erro(f"Formato de áudio não suportado: {formato}")
    i = C.probe(origem)
    if not i.has_audio:
        raise Erro("Este vídeo não tem faixa de áudio.")
    out = Path(saida)
    if out.exists():
        raise Erro(f"O arquivo já existe: {out}")
    if not out.parent.is_dir():
        raise Erro(f"A pasta de saída não existe: {out.parent}")
    C._run_ffmpeg(["-i", str(i.path), "-vn", "-map", "0:a:0", *FORMATOS_AUDIO[formato]], out, i.duration, _cb(progresso, cancelado))
    return out


# nível -> (crf, altura máxima ou None)
NIVEIS = {"leve": (23, None), "médio": (28, None), "forte": (32, 720)}


def comprimir(origem, saida, nivel="médio", progresso=lambda f: None, cancelado=lambda: False):
    crf, altura = NIVEIS[nivel]
    i = C.probe(origem)
    out = C.validate_output(saida, [origem])
    filtro = f"scale=-2:'min({altura},ih)'" if altura else "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    args = ["-i", str(i.path), "-map", "0:v:0", "-map", "0:a:0?", "-vf", filtro,
            "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k"]
    if out.suffix.lower() in (".mp4", ".mov"):
        args += ["-movflags", "+faststart"]
    C._run_ffmpeg(args, out, i.duration, _cb(progresso, cancelado))
    return out


def cortar(origem, saida, ini, fim, modo="manter", progresso=lambda f: None, cancelado=lambda: False):
    """modo 'manter': fica só o trecho ini..fim. 'remover': tira o trecho e junta o resto. fim vazio = até o fim."""
    fim = fim if (fim is not None and str(fim).strip()) else None
    f = C.extract_clip if modo == "manter" else C.remove_range
    return f(origem, ini, fim, saida, on_progress=_cb(progresso, cancelado))


def juntar(origens, saida, progresso=lambda f: None, cancelado=lambda: False):
    return C.join_videos(origens, saida, on_progress=_cb(progresso, cancelado))
