"""Painel de repositórios Git: só LEITURA. Mostra o que ficou sem commit e sem enviar. Só usa a rede se você pedir (git fetch, que não mexe nos seus arquivos). Sem Qt."""
import os
import subprocess
import sys

from .duplicadas import Cancelado

PULAR = {"node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", ".next", "site-packages", "$RECYCLE.BIN"}


def achar_repos(raiz, profundidade=4, cancelado=lambda: False):
    """Pastas com .git até `profundidade` níveis. Não entra dentro de um repositório achado."""
    raiz = os.path.abspath(raiz)
    base = raiz.rstrip(os.sep).count(os.sep)
    achados = []
    for atual, dirs, arqs in os.walk(raiz):
        if cancelado():
            raise Cancelado()
        if ".git" in dirs or ".git" in arqs:
            achados.append(atual)
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d not in PULAR and not d.startswith(".") and atual.count(os.sep) - base < profundidade]
    return sorted(achados, key=str.lower)


def _git(repo, *args, timeout=30):
    extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")          # nunca fica esperando senha digitada num terminal que não existe
    p = subprocess.run(["git", "-c", "core.quotepath=false", "-C", repo, *args], stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env, **extra)
    if p.returncode:
        raise RuntimeError((p.stderr.strip().splitlines() or ["erro do git"])[-1])
    return p.stdout


def estado(repo):
    """{nome, caminho, branch, upstream, ahead, behind, alterados, novos, conflitos, ultimo, erro}"""
    r = {"nome": os.path.basename(repo), "caminho": repo, "branch": "", "upstream": "", "ahead": 0, "behind": 0,
         "alterados": 0, "novos": 0, "conflitos": 0, "ultimo": "", "erro": ""}
    try:
        for linha in _git(repo, "status", "--porcelain=v2", "--branch").splitlines():
            if linha.startswith("# branch.head "):
                r["branch"] = linha[14:]
            elif linha.startswith("# branch.upstream "):
                r["upstream"] = linha[18:]
            elif linha.startswith("# branch.ab "):
                a, b = linha[12:].split()
                r["ahead"], r["behind"] = int(a[1:]), int(b[1:])
            elif linha.startswith(("1 ", "2 ")):
                r["alterados"] += 1
            elif linha.startswith("u "):
                r["conflitos"] += 1
            elif linha.startswith("? "):
                r["novos"] += 1
        try:
            r["ultimo"] = _git(repo, "log", "-1", "--format=%cs").strip()
        except RuntimeError:
            r["ultimo"] = ""          # repositório sem commits ainda
    except FileNotFoundError:
        r["erro"] = "git não encontrado (instale: winget install Git.Git)"
    except (RuntimeError, subprocess.SubprocessError, OSError) as e:
        r["erro"] = str(e)
    return r


def atualizar(repo):
    """git fetch (só baixa o que há de novo no remoto; não mexe em seus arquivos nem na branch). Retorna '' se deu certo, senão a mensagem de erro."""
    try:
        _git(repo, "fetch", "--quiet", timeout=45)
        return ""
    except FileNotFoundError:
        return "git não encontrado"
    except subprocess.TimeoutExpired:
        return "demorou demais (45 s): sem internet ou pede senha"
    except (RuntimeError, subprocess.SubprocessError, OSError) as e:
        return str(e)


def situacao(r):
    """Texto curto do que falta fazer neste repositório."""
    if r["erro"]:
        return "erro"
    partes = []
    if r["conflitos"]:
        partes.append("conflito")
    if r["alterados"] or r["novos"]:
        partes.append("sem commit")
    if r["ahead"]:
        partes.append("sem enviar")
    if r["behind"]:
        partes.append("atrás do remoto")
    if not r["upstream"] and r["branch"] not in ("", "(detached)"):
        partes.append("sem remoto")
    return ", ".join(partes) or "em dia"
