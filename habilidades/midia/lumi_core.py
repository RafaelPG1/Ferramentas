# Copiado do projeto lumi_video (core.py); a única mudança é esta linha. Só o núcleo de cortar/remover trecho/juntar; o editor de timeline não veio.
"""Núcleo da ferramenta de montagem de vídeos da Lumi.

Tudo aqui é independente de terminal: a Lumi (ou qualquer script) pode importar
`extract_clip`, `remove_range` e `join_videos` diretamente. O processamento é
feito chamando o FFmpeg via subprocess (sem dependências Python obrigatórias).

Decisões de projeto:
- Sempre recodifica (H.264 + AAC): cortes exatos no quadro e junções seguras
  mesmo com resoluções/FPS/codecs diferentes.
- Só o 1º stream de vídeo e a 1ª faixa de áudio são mantidos.
- A saída é escrita em arquivo temporário e só então renomeada, então uma
  falha ou Ctrl+C nunca deixa um arquivo final corrompido nem apaga um existente.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Callable, Optional, Sequence, Tuple, Union

PathLike = Union[str, os.PathLike]
ProgressCallback = Callable[[float], None]  # recebe fração de 0.0 a 1.0

OUTPUT_EXTENSIONS = (".mp4", ".mkv", ".mov")
TOLERANCE = 0.1  # segundos de folga ao comparar tempos com a duração do vídeo

# Parâmetros de codificação (ajustáveis por quem importa o módulo).
VIDEO_CRF = 18
VIDEO_PRESET = "medium"
AUDIO_BITRATE = "192k"
AUDIO_RATE = 48000


class VideoToolError(Exception):
    """Erro esperado (entrada inválida, FFmpeg ausente, falha no processamento)."""


class OutputExistsError(VideoToolError):
    """O arquivo de saída já existe e `overwrite` é False."""


# --------------------------------------------------------------------------- #
# Localização do FFmpeg / FFprobe
# --------------------------------------------------------------------------- #
def find_ffmpeg() -> str:
    """Procura o ffmpeg: variável LUMI_FFMPEG, PATH e, por fim, imageio-ffmpeg."""
    env = os.environ.get("LUMI_FFMPEG")
    if env:
        if Path(env).is_file():
            return env
        raise VideoToolError(f"LUMI_FFMPEG aponta para um arquivo inexistente: {env}")
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # opcional; traz um ffmpeg embutido (sem ffprobe)

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    raise VideoToolError(
        "FFmpeg não encontrado. Instale-o (Windows: winget install Gyan.FFmpeg) "
        "ou rode: pip install imageio-ffmpeg"
    )


def find_ffprobe() -> Optional[str]:
    """Retorna o ffprobe, se existir (PATH ou ao lado do ffmpeg). Senão, None."""
    env = os.environ.get("LUMI_FFPROBE")
    if env and Path(env).is_file():
        return env
    found = shutil.which("ffprobe")
    if found:
        return found
    ffmpeg = Path(find_ffmpeg())
    for name in ("ffprobe", "ffprobe.exe"):
        sibling = ffmpeg.with_name(name)
        if sibling.is_file():
            return str(sibling)
    return None


_encoder_checked = False


def _ensure_encoders() -> None:
    global _encoder_checked
    if _encoder_checked:
        return
    out = subprocess.run(
        [find_ffmpeg(), "-hide_banner", "-encoders"],
        capture_output=True, text=True, errors="replace",
    ).stdout
    for needed in ("libx264", " aac "):
        if needed not in out:
            raise VideoToolError(
                f"Este FFmpeg não tem o encoder {needed.strip()}. "
                "Use um build completo (ex.: Gyan.FFmpeg no Windows)."
            )
    _encoder_checked = True


# --------------------------------------------------------------------------- #
# Tempos
# --------------------------------------------------------------------------- #
_NUM = re.compile(r"^\d+(?:\.\d+)?$")


def parse_time(value: Union[str, int, float]) -> float:
    """Converte '90', '90.5', '1:30', '01:02:03.5' (ou número) em segundos."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = float(value)
        if seconds != seconds or seconds in (float("inf"), float("-inf")) or seconds < 0:
            raise VideoToolError(f"Tempo inválido: {value!r}")
        return seconds
    if not isinstance(value, str):
        raise VideoToolError(f"Tempo inválido: {value!r}")
    parts = value.strip().replace(",", ".").split(":")
    if not 1 <= len(parts) <= 3 or not all(_NUM.match(p) for p in parts):
        raise VideoToolError(
            f"Tempo inválido: {value!r} (use MM:SS, ex.: 01:30 = 1 min 30 s; "
            "ou HH:MM:SS; ou só segundos, ex.: 90)"
        )
    if len(parts) > 1 and any(float(p) >= 60 for p in parts[1:]):
        raise VideoToolError(f"Tempo inválido: {value!r} (minutos/segundos devem ser < 60)")
    seconds = 0.0
    for p in parts:
        seconds = seconds * 60 + float(p)
    return seconds


def format_time(seconds: float) -> str:
    """Segundos -> HH:MM:SS.mmm."""
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def format_clock(seconds: float) -> str:
    """Formato curto para humanos: 'MM:SS' (ou 'H:MM:SS' a partir de 1 h).

    Mostra frações só quando existem: 90 -> '01:30'; 90.5 -> '01:30.5'.
    """
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    frac = f".{ms:03d}".rstrip("0") if ms else ""
    return f"{h}:{m:02d}:{s:02d}{frac}" if h else f"{m:02d}:{s:02d}{frac}"


# --------------------------------------------------------------------------- #
# Análise de vídeo
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class VideoInfo:
    path: Path
    duration: float          # segundos
    width: int               # largura exibida (já considerando rotação)
    height: int
    fps: float
    fps_expr: str            # fração exata, ex.: '30000/1001'
    vcodec: str
    has_audio: bool
    acodec: Optional[str] = None
    sample_rate: Optional[int] = None

    def describe(self) -> str:
        audio = f"{self.acodec}, {self.sample_rate} Hz" if self.has_audio else "sem áudio"
        return (
            f"{format_clock(self.duration)} | {self.width}x{self.height} | "
            f"{self.fps:.3f} fps | {self.vcodec} | áudio: {audio}"
        )


def _fps_from(expr: str) -> Optional[Fraction]:
    try:
        num, _, den = expr.partition("/")
        frac = Fraction(float(num)) if not den else Fraction(int(num), int(den))
    except (ValueError, ZeroDivisionError):
        return None
    if frac <= 0 or frac > 1000:
        return None
    return frac.limit_denominator(1001)


def _check_file(path: PathLike) -> Path:
    p = Path(path).expanduser()
    if not p.exists():
        raise VideoToolError(f"Arquivo não encontrado: {p}")
    if not p.is_file():
        raise VideoToolError(f"Não é um arquivo: {p}")
    if not os.access(p, os.R_OK):
        raise VideoToolError(f"Sem permissão de leitura: {p}")
    return p


_PROBE_CACHE: dict = {}


def _stamp(p: Path):
    st = p.stat()
    return (str(p.resolve()), st.st_mtime_ns, st.st_size)


def probe(path: PathLike) -> VideoInfo:
    """Lê as propriedades de um vídeo. Usa ffprobe; se não houver, o próprio ffmpeg.
    O resultado fica em cache enquanto o arquivo não mudar (caminho, data e tamanho): o editor valida o plano a
    cada clique e rodar o ffprobe em todos os clipes toda vez levava segundos."""
    p = _check_file(path)
    key = ("v",) + _stamp(p)
    hit = _PROBE_CACHE.get(key)
    if hit is not None:
        return hit
    ffprobe = find_ffprobe()
    info = _probe_with_ffprobe(p, ffprobe) if ffprobe else _probe_with_ffmpeg(p)
    if info.duration <= 0:
        raise VideoToolError(f"Não consegui determinar a duração de: {p}")
    _PROBE_CACHE[key] = info
    return info


@dataclass(frozen=True)
class AudioInfo:
    path: Path
    duration: float
    codec: str
    sample_rate: int
    channels: int


_LAYOUT_CHANNELS = {"mono": 1, "stereo": 2, "2.1": 3, "3.0": 3, "quad": 4, "4.0": 4,
                    "5.0": 5, "5.1": 6, "6.1": 7, "7.1": 8}


def probe_audio(path: PathLike) -> AudioInfo:
    """Lê as propriedades da 1ª faixa de áudio de um arquivo (áudio ou vídeo). Com cache, como `probe`."""
    p = _check_file(path)
    key = ("a",) + _stamp(p)
    hit = _PROBE_CACHE.get(key)
    if hit is not None:
        return hit
    info = _probe_audio_uncached(p)
    _PROBE_CACHE[key] = info
    return info


def _probe_audio_uncached(p: Path) -> "AudioInfo":
    ffprobe = find_ffprobe()
    if ffprobe:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", str(p)],
            capture_output=True, text=True, errors="replace",
        )
        if proc.returncode != 0:
            raise VideoToolError(f"Arquivo de áudio inválido ou corrompido: {p}")
        data = json.loads(proc.stdout or "{}")
        audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
        if audio is None:
            raise VideoToolError(f"O arquivo não contém áudio: {p}")
        duration = float(data.get("format", {}).get("duration") or audio.get("duration") or 0)
        info = AudioInfo(p, duration, audio.get("codec_name", "?"),
                         int(audio.get("sample_rate") or 0), int(audio.get("channels") or 2))
    else:  # só ffmpeg disponível: lê o texto de `-i`
        text = subprocess.run([find_ffmpeg(), "-hide_banner", "-i", str(p)],
                              capture_output=True, text=True, errors="replace").stderr
        dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
        line = re.search(r"Stream #[^\n]*?: Audio: ([^\n]+)", text)
        if not dur or not line:
            raise VideoToolError(f"Arquivo de áudio inválido ou sem áudio: {p}")
        desc = line.group(1)
        hz = re.search(r"(\d+) Hz", desc)
        layout = next((c.strip() for c in desc.split(",") if c.strip() in _LAYOUT_CHANNELS), "stereo")
        h, m, s = dur.groups()
        info = AudioInfo(p, int(h) * 3600 + int(m) * 60 + float(s),
                         desc.split(",")[0].split(" ")[0],
                         int(hz.group(1)) if hz else 0, _LAYOUT_CHANNELS[layout])
    if info.duration <= 0:
        raise VideoToolError(f"Não consegui determinar a duração de: {p}")
    return info


def _probe_with_ffprobe(p: Path, ffprobe: str) -> VideoInfo:
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", str(p)],
        capture_output=True, text=True, errors="replace",
    )
    if proc.returncode != 0:
        raise VideoToolError(f"Arquivo de vídeo inválido ou corrompido: {p}")
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    video = next(
        (s for s in streams
         if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    if video is None:
        raise VideoToolError(f"O arquivo não contém vídeo: {p}")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    width, height = int(video.get("width", 0)), int(video.get("height", 0))
    rotation = 0.0
    for sd in video.get("side_data_list", []) or []:
        if "rotation" in sd:
            rotation = float(sd["rotation"])
    if "rotate" in (video.get("tags") or {}):
        rotation = float(video["tags"]["rotate"])
    if round(abs(rotation)) % 180 == 90:
        width, height = height, width

    fps = (_fps_from(video.get("avg_frame_rate", "")) or
           _fps_from(video.get("r_frame_rate", "")) or Fraction(30))
    duration = data.get("format", {}).get("duration") or video.get("duration") or 0
    return VideoInfo(
        path=p, duration=float(duration), width=width, height=height,
        fps=float(fps), fps_expr=f"{fps.numerator}/{fps.denominator}",
        vcodec=video.get("codec_name", "?"),
        has_audio=audio is not None,
        acodec=audio.get("codec_name") if audio else None,
        sample_rate=int(audio["sample_rate"]) if audio and audio.get("sample_rate") else None,
    )


def _probe_with_ffmpeg(p: Path) -> VideoInfo:
    """Alternativa quando só há ffmpeg (ex.: via imageio-ffmpeg): lê o texto de `-i`."""
    proc = subprocess.run(
        [find_ffmpeg(), "-hide_banner", "-i", str(p)],
        capture_output=True, text=True, errors="replace",
    )
    text = proc.stderr  # ffmpeg sai com erro (sem saída), mas descreve o arquivo
    dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    vline = re.search(r"Stream #[^\n]*?: Video: ([^\n]+)", text)
    if not dur or not vline:
        raise VideoToolError(f"Arquivo de vídeo inválido ou sem vídeo: {p}")
    vtext = vline.group(1)
    size = re.search(r"\b(\d{2,5})x(\d{2,5})\b", vtext)
    if not size:
        raise VideoToolError(f"Não consegui ler a resolução de: {p}")
    width, height = int(size.group(1)), int(size.group(2))
    rot = re.search(r"rotation of (-?[\d.]+) degrees", text) or re.search(r"rotate\s*:\s*(-?\d+)", text)
    if rot and round(abs(float(rot.group(1)))) % 180 == 90:
        width, height = height, width
    fps_m = re.search(r"([\d.]+) fps", vtext) or re.search(r"([\d.]+) tbr", vtext)
    fps = (_fps_from(fps_m.group(1)) if fps_m else None) or Fraction(30)
    aline = re.search(r"Stream #[^\n]*?: Audio: ([^\n]+)", text)
    acodec = sample_rate = None
    if aline:
        acodec = aline.group(1).split(",")[0].split(" ")[0]
        hz = re.search(r"(\d+) Hz", aline.group(1))
        sample_rate = int(hz.group(1)) if hz else None
    h, m, s = dur.groups()
    return VideoInfo(
        path=p, duration=int(h) * 3600 + int(m) * 60 + float(s),
        width=width, height=height, fps=float(fps),
        fps_expr=f"{fps.numerator}/{fps.denominator}",
        vcodec=vtext.split(",")[0].split(" ")[0],
        has_audio=aline is not None, acodec=acodec, sample_rate=sample_rate,
    )


# --------------------------------------------------------------------------- #
# Saída e execução do FFmpeg
# --------------------------------------------------------------------------- #
def validate_output(
    output: PathLike, inputs: Sequence[PathLike] = (), overwrite: bool = False
) -> Path:
    """Valida o destino. Lança OutputExistsError se existir e overwrite=False."""
    out = Path(output).expanduser()
    if out.suffix.lower() not in OUTPUT_EXTENSIONS:
        raise VideoToolError(
            f"Extensão de saída não suportada: {out.suffix or '(nenhuma)'} "
            f"(use {', '.join(OUTPUT_EXTENSIONS)})"
        )
    if not out.parent.is_dir():
        raise VideoToolError(f"A pasta de saída não existe: {out.parent}")
    if out.is_dir():
        raise VideoToolError(f"O destino é uma pasta, não um arquivo: {out}")
    for src in inputs:
        if out.exists() and Path(src).exists() and os.path.samefile(out, src):
            raise VideoToolError("A saída não pode ser o mesmo arquivo de entrada.")
    if out.exists() and not overwrite:
        raise OutputExistsError(f"O arquivo já existe: {out}")
    return out


def _encode_args(out: Path) -> list:
    args = ["-c:v", "libx264", "-preset", VIDEO_PRESET, "-crf", str(VIDEO_CRF),
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", AUDIO_BITRATE]
    if out.suffix.lower() in (".mp4", ".mov"):
        args += ["-movflags", "+faststart"]
    return args


def _run_ffmpeg(
    args: list, out: Path, total: float, on_progress: Optional[ProgressCallback]
) -> None:
    """Executa o ffmpeg gravando em arquivo temporário e renomeando ao final."""
    _ensure_encoders()
    tmp = out.with_name(f".lumi_tmp_{os.getpid()}_{out.name}")
    cmd = [find_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error",
           "-nostats", "-progress", "pipe:1", "-y", *args, str(tmp)]
    if sum(len(a) for a in cmd) > 30000:
        raise VideoToolError("Comando longo demais (vídeos demais de uma vez).")
    errlog = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errlog,
                            text=True, errors="replace")
    try:
        for line in proc.stdout:  # type: ignore[union-attr]
            key, _, val = line.strip().partition("=")
            if on_progress and key in ("out_time_us", "out_time_ms") and val.lstrip("-").isdigit():
                on_progress(max(0.0, min(1.0, int(val) / 1_000_000 / total)))
        code = proc.wait()
    except BaseException:  # inclui Ctrl+C
        proc.kill()
        proc.wait()
        tmp.unlink(missing_ok=True)
        raise
    finally:
        if proc.stdout:
            proc.stdout.close()
    errlog.seek(0)
    err = errlog.read().decode(errors="replace").strip()
    errlog.close()
    if code != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        tail = "\n".join(err.splitlines()[-6:]) or "sem detalhes"
        raise VideoToolError(f"Falha no FFmpeg (código {code}):\n{tail}")
    os.replace(tmp, out)
    if on_progress:
        on_progress(1.0)


def _even(info: VideoInfo) -> str:
    """Filtro que força dimensões pares (exigência do H.264 yuv420p)."""
    if info.width % 2 or info.height % 2:
        return ",scale=trunc(iw/2)*2:trunc(ih/2)*2"
    return ""


def _check_range(info: VideoInfo, start, end) -> Tuple[float, float]:
    s = parse_time(start)
    e = info.duration if end is None else parse_time(end)
    if e > info.duration + TOLERANCE:
        raise VideoToolError(
            f"O fim ({format_time(e)}) passa da duração do vídeo ({format_time(info.duration)})."
        )
    e = min(e, info.duration)
    if s >= e:
        raise VideoToolError("O início deve ser menor que o fim.")
    if s >= info.duration - TOLERANCE / 10:
        raise VideoToolError("O início está no fim (ou depois) do vídeo.")
    return s, e


# --------------------------------------------------------------------------- #
# Operação 1: extrair trecho
# --------------------------------------------------------------------------- #
def extract_clip(
    source: PathLike, start, end, output: PathLike,
    overwrite: bool = False, on_progress: Optional[ProgressCallback] = None,
) -> Path:
    """Extrai o trecho [start, end] de `source`. `end=None` significa até o fim."""
    info = probe(source)
    s, e = _check_range(info, start, end)
    out = validate_output(output, [source], overwrite)
    args = ["-ss", f"{s:.3f}", "-i", str(info.path), "-t", f"{e - s:.3f}",
            "-map", "0:v:0", "-map", "0:a:0?"]
    if _even(info):
        args += ["-vf", _even(info).lstrip(",")]
    _run_ffmpeg(args + _encode_args(out), out, e - s, on_progress)
    return out


# --------------------------------------------------------------------------- #
# Operação 2: remover intervalo e juntar o resto
# --------------------------------------------------------------------------- #
def remove_range(
    source: PathLike, start, end, output: PathLike,
    overwrite: bool = False, on_progress: Optional[ProgressCallback] = None,
) -> Path:
    """Remove [start, end] de `source` e junta o que sobrou. `end=None` = até o fim."""
    info = probe(source)
    s, e = _check_range(info, start, end)
    out = validate_output(output, [source], overwrite)
    if s <= TOLERANCE / 10 and e >= info.duration:
        raise VideoToolError("O intervalo cobre o vídeo inteiro; não sobraria nada.")
    if s <= TOLERANCE / 10:            # remove o começo: sobra só o final
        return extract_clip(source, e, None, out, overwrite, on_progress)
    if e >= info.duration:             # remove o final: sobra só o começo
        return extract_clip(source, 0, s, out, overwrite, on_progress)

    # O mesmo arquivo é aberto DUAS vezes (parte antes e parte depois do corte),
    # cada uma com seu -t/-ss. Medido: usar um único -i com dois `trim` fazia o
    # FFmpeg usar ~4 GB de RAM (vídeo 720p de 2 min) contra ~0,3 GB desta forma,
    # que ainda é mais rápida por não decodificar o trecho removido.
    even = _even(info)
    graph = [
        f"[0:v:0]setpts=PTS-STARTPTS{even}[v0]",
        f"[1:v:0]setpts=PTS-STARTPTS{even}[v1]",
    ]
    if info.has_audio:
        graph += [
            "[0:a:0]asetpts=PTS-STARTPTS[a0]",
            "[1:a:0]asetpts=PTS-STARTPTS[a1]",
            "[v0][a0][v1][a1]concat=n=2:v=1:a=1[vc][a]",
        ]
        maps = ["-map", "[v]", "-map", "[a]"]
    else:
        graph.append("[v0][v1]concat=n=2:v=1:a=0[vc]")
        maps = ["-map", "[v]"]
    # Fixa o FPS depois do concat: em FFmpeg 7.x o concat não informa a taxa de
    # quadros e o ffmpeg cai em 25 fps, descartando quadros (medido: 30 -> 25).
    graph.append(f"[vc]fps={info.fps_expr}[v]")
    args = ["-t", f"{s:.3f}", "-i", str(info.path),
            "-ss", f"{e:.3f}", "-i", str(info.path),
            "-filter_complex", ";".join(graph), *maps]
    _run_ffmpeg(args + _encode_args(out), out, info.duration - (e - s), on_progress)
    return out


# --------------------------------------------------------------------------- #
# Operação 3: juntar vários vídeos
# --------------------------------------------------------------------------- #
def parse_resolution(value) -> Tuple[int, int]:
    """Aceita (w, h) ou 'WxH'. Ajusta para valores pares."""
    if isinstance(value, str):
        m = re.fullmatch(r"\s*(\d{2,5})\s*[xX*]\s*(\d{2,5})\s*", value)
        if not m:
            raise VideoToolError(f"Resolução inválida: {value!r} (use ex.: 1280x720)")
        w, h = int(m.group(1)), int(m.group(2))
    else:
        w, h = int(value[0]), int(value[1])
    if w < 16 or h < 16:
        raise VideoToolError("Resolução pequena demais.")
    return w - w % 2, h - h % 2


def join_videos(
    inputs: Sequence[PathLike], output: PathLike,
    resolution=None, fps: Optional[float] = None,
    overwrite: bool = False, on_progress: Optional[ProgressCallback] = None,
) -> Path:
    """Junta os vídeos na ordem dada.

    Todos são normalizados para a mesma resolução (com barras pretas, sem
    distorcer), FPS e áudio (48 kHz estéreo). Vídeos sem áudio ganham silêncio.
    Por padrão usa a resolução e o FPS do primeiro vídeo.
    """
    if len(inputs) < 2:
        raise VideoToolError("Informe pelo menos 2 vídeos para juntar.")
    infos = [probe(p) for p in inputs]
    out = validate_output(output, inputs, overwrite)
    width, height = (parse_resolution(resolution) if resolution is not None
                     else (infos[0].width - infos[0].width % 2,
                           infos[0].height - infos[0].height % 2))
    if fps is not None and not 0 < float(fps) <= 240:
        raise VideoToolError("FPS inválido (use um valor entre 0 e 240).")
    fps_expr = (str(float(fps)) if fps is not None else infos[0].fps_expr)
    any_audio = any(i.has_audio for i in infos)

    args, graph, labels = [], [], []
    for n, info in enumerate(infos):
        args += ["-i", str(info.path)]
        graph.append(
            f"[{n}:v:0]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"setsar=1,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"fps={fps_expr},format=yuv420p,setpts=PTS-STARTPTS[v{n}]"
        )
        labels.append(f"[v{n}]")
        if any_audio:
            if info.has_audio:
                graph.append(
                    f"[{n}:a:0]aresample={AUDIO_RATE},"
                    f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
                    f"asetpts=PTS-STARTPTS[a{n}]"
                )
            else:  # silêncio com a duração do vídeo, para manter o sincronismo
                graph.append(
                    f"anullsrc=r={AUDIO_RATE}:cl=stereo,"
                    f"atrim=duration={info.duration:.3f},asetpts=PTS-STARTPTS[a{n}]"
                )
            labels.append(f"[a{n}]")
    graph.append(
        "".join(labels) + f"concat=n={len(infos)}:v=1:a={1 if any_audio else 0}"
        + ("[vc][a]" if any_audio else "[vc]")
    )
    # Fixa o FPS depois do concat (ver remove_range: FFmpeg 7.x cai em 25 fps).
    graph.append(f"[vc]fps={fps_expr}[v]")
    maps = ["-map", "[v]"] + (["-map", "[a]"] if any_audio else [])
    args += ["-filter_complex", ";".join(graph), *maps]
    total = sum(i.duration for i in infos)
    _run_ffmpeg(args + _encode_args(out), out, total, on_progress)
    return out
