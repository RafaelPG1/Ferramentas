"""Acha só: node_modules, ambientes Python (venv), __pycache__ e pastas de cache (.pytest_cache, .next...) e manda para a Lixeira. Sem Qt."""
import os
import time

from . import organizar
from .duplicadas import Cancelado

SEMPRE = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
CACHE_JS = {".next", ".nuxt", ".turbo", ".parcel-cache", ".svelte-kit"}
MARCADORES_JS = ("package.json",)
MARCADORES_PY = ("pyproject.toml", "setup.py", "requirements.txt", "setup.cfg")
PULAR = {".git", "$RECYCLE.BIN", "AppData", "Windows", "Program Files", "Program Files (x86)"}


def classificar(caminho):
    """(rótulo, como recriar) se `caminho` é lixo recriável deste projeto; senão None."""
    nome, pai = os.path.basename(caminho), os.path.dirname(caminho)
    tem = lambda *ms: any(os.path.exists(os.path.join(pai, m)) for m in ms)
    if nome == "node_modules" and tem(*MARCADORES_JS):
        return "node_modules", "npm install"
    if os.path.isfile(os.path.join(caminho, "pyvenv.cfg")):
        return "ambiente Python", "python -m venv e pip install"
    if nome in SEMPRE:
        return "cache Python", "volta sozinho"
    if nome in CACHE_JS and tem(*MARCADORES_JS):
        return "cache JS", "volta ao rodar o projeto"
    return None


def _tamanho(pasta, cancelado):
    total = 0
    for atual, _, arqs in os.walk(pasta):
        if cancelado():
            raise Cancelado()
        for a in arqs:
            try:
                total += os.lstat(os.path.join(atual, a)).st_size
            except OSError:
                pass
    return total


def _raiz_projeto(caminho, limite):
    """Pasta do projeto a que `caminho` pertence: a mais próxima (subindo até `limite`) com .git ou arquivo de projeto; senão a pasta-mãe."""
    pai = os.path.dirname(caminho)
    p = pai
    while True:
        if os.path.exists(os.path.join(p, ".git")) or any(os.path.exists(os.path.join(p, m)) for m in MARCADORES_JS + MARCADORES_PY):
            return p
        if p == limite or os.path.dirname(p) == p:
            return pai
        p = os.path.dirname(p)


def _ultima_atividade(projeto, ignorar):
    """Data (epoch) do arquivo mais recente do projeto, sem contar o lixo; olha também o .git (commits)."""
    mais = 0
    for atual, dirs, arqs in os.walk(projeto):
        prof = atual[len(projeto):].count(os.sep)
        dirs[:] = [d for d in dirs if d not in ignorar and d not in PULAR and prof < 4]
        for a in arqs:
            try:
                mais = max(mais, os.stat(os.path.join(atual, a)).st_mtime)
            except OSError:
                pass
    for g in (".git/index", ".git/logs/HEAD"):
        try:
            mais = max(mais, os.stat(os.path.join(projeto, g)).st_mtime)
        except OSError:
            pass
    return mais


def procurar(raiz, dias=30, cancelado=lambda: False, progresso=lambda *a: None):
    """Lixo recriável em projetos sem atividade há `dias` dias. Retorna [{caminho, projeto, rotulo, recriar, bytes, parado_dias}]."""
    raiz = organizar.validar_pasta(raiz)
    itens, cache_proj, vistos = [], {}, 0
    for atual, dirs, _ in os.walk(raiz):
        if cancelado():
            raise Cancelado()
        vistos += 1
        if vistos % 100 == 0:
            progresso(f"Procurando… {vistos} pastas", -1)
        manter = []
        for d in dirs:
            cam = os.path.join(atual, d)
            c = None if d in PULAR else classificar(cam)
            if c:
                projeto = _raiz_projeto(cam, raiz)
                if projeto not in cache_proj:
                    cache_proj[projeto] = _ultima_atividade(projeto, SEMPRE | CACHE_JS | {"node_modules", d})
                parado = (time.time() - cache_proj[projeto]) / 86400 if cache_proj[projeto] else 9999
                if parado >= dias:
                    progresso(f"Medindo {d}…", -1)
                    itens.append({"caminho": cam, "projeto": projeto, "rotulo": c[0], "recriar": c[1],
                                  "bytes": _tamanho(cam, cancelado), "parado_dias": int(parado)})
            elif d not in PULAR:
                manter.append(d)
        dirs[:] = manter
    return sorted(itens, key=lambda i: -i["bytes"])


def apagar(itens, cancelado=lambda: False):
    """Manda para a Lixeira, conferindo de novo cada item. Retorna (liberados_bytes, feitos, problemas)."""
    try:
        from send2trash import send2trash
    except ImportError:
        raise RuntimeError("Falta o pacote send2trash. Rode: pip install send2trash")
    feitos, liberado, problemas = 0, 0, []
    for it in itens:
        if cancelado():
            raise Cancelado()
        cam = it["caminho"]
        if not os.path.isdir(cam):
            problemas.append(f"{cam}: já não existe")
        elif not classificar(cam):
            problemas.append(f"{cam}: não parece mais lixo recriável; não mexi")
        else:
            try:
                send2trash(cam)
                feitos += 1
                liberado += it.get("bytes", 0)
            except Exception as e:
                problemas.append(f"{cam}: {e}")
    return liberado, feitos, problemas
