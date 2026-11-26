"""node.exe PORTÁTIL (bin/node.exe): baixado do site oficial, com SHA-256 conferido, rodando só este motor.

Verificação do hash:
  1. O SHA-256 esperado vem do SHASUMS256.txt da MESMA versão em nodejs.org (linha `win-x64/node.exe`).
  2. Se NODE_SHA256_FIXADO estiver preenchido, o arquivo também precisa bater com ele (protege contra um
     SHASUMS256.txt adulterado no servidor). Preencha depois de conferir por conta própria (veja o LEIA-ME).
  Limite: a assinatura GPG do SHASUMS256.txt NÃO é verificada.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from . import Cancelado

NODE_VERSION = "24.13.1"
NODE_BASE = f"https://nodejs.org/dist/v{NODE_VERSION}/"
NODE_EXE_URL = NODE_BASE + "win-x64/node.exe"
NODE_SUMS_URL = NODE_BASE + "SHASUMS256.txt"
NODE_SHA256_FIXADO = ""          # ex.: "ab12...": preencher após conferir o hash por fora
NODE_MAX_BYTES = 250 * 1024 * 1024
HOSTS_NODE = ("nodejs.org",)
_UA = "baixar_videos/0.2 (Lumi)"
_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


class _RedirecionamentoSeguro(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts):
        self._hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _host_ok(newurl, self._hosts):
            raise urllib.error.URLError(f"redirecionamento para origem não permitida: {urllib.parse.urlsplit(newurl).hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _host_ok(url: str, hosts) -> bool:
    p = urllib.parse.urlsplit(url)
    h = (p.hostname or "").lower()
    return p.scheme == "https" and any(h == x or h.endswith("." + x) for x in hosts)


def _abrir(url: str, hosts, metodo: str = "GET", cabecalhos: dict | None = None, timeout: float = 20.0):
    if not _host_ok(url, hosts):
        raise urllib.error.URLError("origem não permitida")
    req = urllib.request.Request(url, method=metodo, headers={"User-Agent": _UA, **(cabecalhos or {})})
    return urllib.request.build_opener(_RedirecionamentoSeguro(hosts)).open(req, timeout=timeout)


def tamanho_remoto(url: str, hosts, timeout: float = 15.0) -> int | None:
    """Tamanho REAL em bytes informado pelo servidor (HEAD; se não vier, GET de 1 byte com Range). None se não deu."""
    try:
        with _abrir(url, hosts, "HEAD", timeout=timeout) as r:
            n = r.headers.get("Content-Length")
            if n and n.isdigit() and int(n) > 0:
                return int(n)
    except Exception:
        pass
    try:
        with _abrir(url, hosts, "GET", {"Range": "bytes=0-0"}, timeout=timeout) as r:
            m = re.search(r"/(\d+)$", r.headers.get("Content-Range", ""))
            if m:
                return int(m.group(1))
    except Exception:
        pass
    return None


def hash_esperado(sums_texto: str) -> str | None:
    for linha in sums_texto.splitlines():
        partes = linha.split()
        if len(partes) == 2 and partes[1].lstrip("*") == "win-x64/node.exe" and _HEX64.match(partes[0].lower()):
            return partes[0].lower()
    return None


def sha256_arquivo(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def versao(node: Path, timeout: float = 15.0) -> str | None:
    try:
        r = subprocess.run([str(node), "--version"], capture_output=True, timeout=timeout, creationflags=_CREATE_NO_WINDOW)
        return r.stdout.decode("utf-8", "replace").strip() if r.returncode == 0 else None
    except Exception:
        return None


def _manifesto(bin_dir: Path) -> Path:
    return bin_dir / "node.json"


def estado(bin_dir: Path) -> str:
    """'ok' (existe e o SHA-256 confere com o registrado na instalação) | 'ausente' | 'corrompido'."""
    node = bin_dir / "node.exe"
    if not node.is_file():
        return "ausente"
    try:
        reg = json.loads(_manifesto(bin_dir).read_text(encoding="utf-8"))
        return "ok" if str(reg.get("sha256", "")).lower() == sha256_arquivo(node) else "corrompido"
    except Exception:
        return "corrompido"


def instalar(bin_dir: Path, parar: Callable[[], bool], aviso: Callable[[str], None]) -> Path:
    """Baixa, confere o hash e confere a versão. Levanta RuntimeError com mensagem em português se algo não bater."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    destino, parcial = bin_dir / "node.exe", bin_dir / "node.exe.part"
    aviso(f"Obtendo o hash oficial do Node.js {NODE_VERSION}")
    try:
        with _abrir(NODE_SUMS_URL, HOSTS_NODE) as r:
            esperado = hash_esperado(r.read(512 * 1024).decode("utf-8", "replace"))
    except Exception as e:
        raise RuntimeError(f"Não consegui obter o SHASUMS256.txt do nodejs.org ({type(e).__name__}).") from None
    if not esperado:
        raise RuntimeError("O SHASUMS256.txt não lista win-x64/node.exe. Instalação abortada.")
    if NODE_SHA256_FIXADO and NODE_SHA256_FIXADO.lower() != esperado:
        raise RuntimeError("O hash publicado pelo nodejs.org NÃO bate com o hash fixado na habilidade. Instalação abortada.")

    aviso(f"Baixando o Node.js {NODE_VERSION} portátil")
    h, total = hashlib.sha256(), 0
    try:
        with _abrir(NODE_EXE_URL, HOSTS_NODE, timeout=30) as r, open(parcial, "wb") as f:
            while True:
                if parar():
                    raise Cancelado()
                bloco = r.read(1 << 20)
                if not bloco:
                    break
                total += len(bloco)
                if total > NODE_MAX_BYTES:
                    raise RuntimeError("O node.exe é maior do que o esperado; download abortado.")
                h.update(bloco)
                f.write(bloco)
    except (Cancelado, RuntimeError):
        parcial.unlink(missing_ok=True)
        raise
    except Exception as e:
        parcial.unlink(missing_ok=True)
        raise RuntimeError(f"Falha ao baixar o node.exe ({type(e).__name__}). Verifique a internet.") from None
    if h.hexdigest() != esperado:
        parcial.unlink(missing_ok=True)
        raise RuntimeError("O node.exe baixado NÃO confere com o hash oficial. Instalação abortada por segurança.")
    os.replace(parcial, destino)
    v = versao(destino)
    if v != f"v{NODE_VERSION}":
        destino.unlink(missing_ok=True)
        raise RuntimeError(f"O node.exe não rodou como esperado (versão lida: {v!r}). Removido.")
    _manifesto(bin_dir).write_text(json.dumps({"version": NODE_VERSION, "sha256": esperado, "bytes": total, "source": NODE_EXE_URL}, indent=2), encoding="utf-8")
    aviso(f"Node.js {NODE_VERSION} instalado ({total / 1048576:.1f} MB, hash conferido)")
    return destino
