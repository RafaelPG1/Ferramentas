"""Adaptador da habilidade BAIXAR VÍDEOS: fala com o motor Node (habilidades/baixar_videos/motor/dist/*.mjs).

O motor lê UM pedido JSON no stdin e escreve eventos JSON no stdout (protocolo em motor/src/cli/protocol.ts).
Binários (yt-dlp, FFmpeg) ficam em habilidades/baixar_videos/bin/. Só há rede ao instalar ou baixar.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

from .proc import Execucao

RAIZ = Path(__file__).resolve().parents[1] / "habilidades" / "baixar_videos"
sys.path.insert(0, str(RAIZ))                        # bvlib (node portátil, conferência com ffprobe)
from bvlib import nodeportatil, verificacao          # noqa: E402

MOTOR = RAIZ / "motor" / "dist" / "baixar-videos-motor.mjs"
BIN = RAIZ / "bin"
FFPROBE = BIN / "ffmpeg" / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
STAGE = RAIZ / "saida" / "_tmp"
FORMATOS = ("mp4", "mkv", "mp3", "m4a", "opus")
NODE_MIN = 22
MB_TOTAL = 296.5            # node 87 + yt-dlp 17 + ffmpeg 192 (medido pela habilidade em 29/10/2026)

# chaves de API e tokens do usuário NÃO passam para o motor
_ENV_OK = ("SystemRoot", "windir", "ComSpec", "PATH", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
           "HOMEDRIVE", "HOMEPATH", "ProgramData", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OS", "HOME",
           "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy")


class BaixadorErro(Exception):
    pass


def _env():
    env = {k: os.environ[k] for k in _ENV_OK if k in os.environ}
    env["NODE_NO_WARNINGS"] = "1"
    return env


def limpar(texto, n=300):
    """Nenhuma URL completa em log ou mensagem (privacidade): vira <link>."""
    return re.sub(r"https?://[^\s\"'<>)]+", "<link>", str(texto))[:n]


def url_valida(url):
    """Devolve a url limpa ou levanta BaixadorErro. Só http(s), sem espaços, sem usuário/senha."""
    u = str(url or "").strip()
    if not u:
        raise BaixadorErro("Cole o link do vídeo.")
    if len(u) > 2048 or re.search(r"[\s\x00-\x1f]", u):
        raise BaixadorErro("O link tem espaços/caracteres inválidos ou é grande demais.")
    p = urllib.parse.urlsplit(u)
    if p.scheme not in ("http", "https") or not p.hostname or "." not in p.hostname:
        raise BaixadorErro("O link precisa ser um endereço http(s) completo.")
    if p.username or p.password:
        raise BaixadorErro("O link não pode ter usuário/senha embutidos.")
    return u


def qualidade_id(texto):
    """'melhor' | '720' | '1080p' -> 'best' | 'h720' | 'h1080' (ids do motor)."""
    t = str(texto or "").strip().lower().rstrip("p")
    if t in ("", "best", "melhor"):
        return "best"
    if re.fullmatch(r"[1-9]\d{2,3}", t):
        return f"h{t}"
    raise BaixadorErro("Qualidade inválida. Use 'melhor' ou a altura (720, 1080).")


# ───────────────────────────── node ──────────────────────────────────────────────
def _versao_node(exe):
    v = nodeportatil.versao(Path(exe))
    m = re.match(r"v(\d+)\.", v or "")
    return int(m.group(1)) if m else 0


def achar_node():
    """Node portátil da habilidade (hash conferido) > Node do sistema (>= 22). None se não houver."""
    if nodeportatil.estado(BIN) == "ok":
        return BIN / "node.exe"
    sistema = shutil.which("node")
    return Path(sistema) if sistema and _versao_node(sistema) >= NODE_MIN else None


def _motor(req, node):
    return Execucao([str(node), str(MOTOR), "--cancel-on-eof"], RAIZ, _env(), json.dumps(req))


def componentes():
    """{'motor','node','ytdlp','ffmpeg'} -> 'ok' | 'ausente' | 'corrompido'."""
    est = {"motor": "ok" if MOTOR.is_file() else "ausente", "node": "ok" if achar_node() else "ausente",
           "ytdlp": "ausente", "ffmpeg": "ausente"}
    node = achar_node()
    if est["motor"] == "ok" and node:
        try:
            ex = _motor({"cmd": "status", "dataDir": str(RAIZ)}, node)
            for ev in ex.eventos():
                if ev.get("event") == "status":
                    m = {"ok": "ok", "missing": "ausente", "corrupt": "corrompido"}
                    est["ytdlp"], est["ffmpeg"] = m.get(ev.get("ytdlp"), "ausente"), m.get(ev.get("ffmpeg"), "ausente")
            ex.esperar()
        except OSError:
            pass
    return est


def faltas(est):
    nomes = {"motor": "o motor (motor/dist)", "node": "o Node.js (>= 22)", "ytdlp": "o yt-dlp", "ffmpeg": "o FFmpeg"}
    return [f"{nomes[k]} ({est[k]})" for k in nomes if est[k] != "ok"]


def instalar(aviso, parar=lambda: False):
    """Baixa o que falta (node portátil, yt-dlp, FFmpeg) com SHA-256 conferido. Chamar SÓ depois de autorização."""
    est = componentes()
    if est["motor"] != "ok":
        raise BaixadorErro("O motor (motor/dist/baixar-videos-motor.mjs) não está na pasta. Reinstale o projeto.")
    if est["node"] != "ok":
        try:
            nodeportatil.instalar(BIN, parar, aviso)
        except Exception as e:
            raise BaixadorErro(limpar(e)) from None
    node = achar_node()
    ex = _motor({"cmd": "install", "dataDir": str(RAIZ)}, node)
    erro = None
    for ev in ex.eventos():
        if parar():
            ex.cancelar()
        if ev.get("event") == "install":
            aviso(f"{ev.get('label', '')} {'' if ev.get('percent') is None else ev['percent']}".strip())
        elif ev.get("event") == "error":
            erro = ev
    ex.esperar()
    if erro:
        raise BaixadorErro(limpar(erro.get("message")))


# ───────────────────────────── download ──────────────────────────────────────────
def _nome_livre(pasta, nome):
    alvo, n = Path(pasta) / nome, 2
    while alvo.exists():
        alvo = Path(pasta) / f"{Path(nome).stem} ({n}){Path(nome).suffix}"
        n += 1
    return alvo


def baixar(url, pasta, formato="mp4", qualidade="melhor", on_evento=lambda ev: None, registrar=lambda ex: None):
    """Baixa `url` para `pasta` (que já deve existir) e devolve o Path final. O arquivo só aparece na pasta depois de
    pronto e conferido (existe, > 0 bytes, duração lida pelo ffprobe). Um arquivo existente nunca é sobrescrito.
    `registrar(ex)` recebe a Execucao para a interface poder cancelar. Levanta BaixadorErro."""
    url = url_valida(url)
    if formato not in FORMATOS:
        raise BaixadorErro(f"Formato '{formato}' não existe. Use: {', '.join(FORMATOS)}.")
    q = qualidade_id(qualidade)
    pasta = Path(pasta)
    if not pasta.is_dir():
        raise BaixadorErro(f"A pasta '{pasta}' não existe. Nada foi criado.")
    faltam = faltas(componentes())
    if faltam:
        raise BaixadorErro("Falta instalar: " + "; ".join(faltam) + ". Use a aba Instalação.")
    node = achar_node()
    stage = STAGE / f"job-{int(time.time())}-{os.getpid()}"
    stage.mkdir(parents=True, exist_ok=True)
    ex = _motor({"cmd": "download", "dataDir": str(RAIZ), "url": url, "format": formato, "quality": q,
                 "stageDir": str(stage)}, node)
    registrar(ex)
    resultado = erro = None
    try:
        for ev in ex.eventos():
            on_evento(ev)
            if ev.get("event") == "result":
                resultado = ev
            elif ev.get("event") == "error":
                erro = ev
        codigo = ex.esperar()
        if ex.cancelado or (erro and erro.get("code") == "cancelled"):
            raise BaixadorErro("Cancelado. Nada foi salvo na pasta de destino.")
        if erro or not resultado or not resultado.get("filePath"):
            raise BaixadorErro(limpar(erro.get("message") if erro else
                                      f"o motor terminou sem resposta (código {codigo}). {ex.cauda_stderr()}", 200))
        origem = Path(resultado["filePath"])
        if not origem.is_file() or stage.resolve() not in origem.resolve().parents:
            raise BaixadorErro("O arquivo final não está na pasta de trabalho esperada.")
        final = _nome_livre(pasta, origem.name)
        shutil.move(str(origem), str(final))
        ok, texto = verificacao.conferir(final, FFPROBE)
        if not ok:
            raise BaixadorErro(f"{texto} (o arquivo ficou em {final})")
        return final
    finally:
        shutil.rmtree(stage, ignore_errors=True)
