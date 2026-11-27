"""Procura chaves, tokens e senhas esquecidas num projeto ANTES de publicar. Só lê; nunca mostra o valor inteiro. Sem Qt."""
import hashlib
import json
import math
import os
import re
import subprocess
import sys

from . import gitpainel, historico
from .duplicadas import Cancelado

PULAR_PASTAS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", ".next", ".cache", "site-packages", ".idea", ".vscode"}
LIMITE_ARQ = 1_500_000
GRAVIDADE = {"alta": 0, "média": 1, "baixa": 2}
PADROES = [
    ("Chave privada (PEM)", "alta", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP |ENCRYPTED )?PRIVATE KEY"), None),
    ("Conta de serviço Google/Firebase (admin)", "alta", re.compile(r'"type"\s*:\s*"service_account"'), None),
    ("Chave AWS", "alta", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), None),
    ("Token do GitHub", "alta", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{50,}"), None),
    ("Chave Anthropic/OpenAI", "alta", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}"), None),
    ("Chave Groq", "alta", re.compile(r"\bgsk_[A-Za-z0-9]{32,}"), None),
    ("Token do Slack", "alta", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), None),
    ("Chave secreta Stripe", "alta", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}"), None),
    ("Endereço com usuário e senha", "alta", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s/:@\"']+:[^\s/@\"']{3,}@[^\s/\"']+"), None),
    ("Chave de API do Google (AIza…)", "média", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
     "Em Firebase web essa chave é pública por desenho; o que protege são as regras e a restrição da chave. Se for de servidor, é segredo."),
    ("Senha/segredo escrito no código", "média",
     re.compile(r"""(?i)\b(?:password|passwd|senha|secret|api[_-]?key|access[_-]?token|auth[_-]?token|private[_-]?key)\b["']?\s*[:=]\s*["']([^"'\s]{8,})["']"""), None),
]
FALSOS = re.compile(r"(?i)^(your|seu|sua|xxx|example|exemplo|changeme|trocar|troque|placeholder|<|\$\{|\{\{|process\.env|os\.environ|\*{3,}|\.{3})|(.)\2{5,}")
NOMES_SENSIVEIS = [
    (re.compile(r"(?i)^\.env(\.(?!example|sample|template|dist)[\w.-]+)?$"), "Arquivo .env"),
    (re.compile(r"(?i)\.(pem|key|p12|pfx)$"), "Arquivo de chave/certificado"),
    (re.compile(r"(?i)^id_(rsa|ed25519|ecdsa|dsa)$"), "Chave SSH privada"),
    (re.compile(r"(?i)(serviceaccount|firebase-adminsdk|service-account).*\.json$"), "Credencial de conta de serviço"),
    (re.compile(r"(?i)^(credentials|client_secret.*)\.json$"), "Arquivo de credenciais"),
]


def mascarar(valor):
    """Mostra só o começo: 'AKIA…(20 caracteres)'. Nunca o valor inteiro."""
    return f"{valor[:4]}…({len(valor)} caracteres)"


def _entropia(s):
    return -sum(s.count(c) / len(s) * math.log2(s.count(c) / len(s)) for c in set(s)) if s else 0


def _git(raiz, *args):
    extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        return subprocess.run(["git", "-C", raiz, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=20, **extra).returncode
    except (OSError, subprocess.SubprocessError):
        return None


def _raiz_git(caminho):
    p = os.path.dirname(os.path.abspath(caminho))
    while True:
        if os.path.exists(os.path.join(p, ".git")):
            return p
        pai = os.path.dirname(p)
        if pai == p:
            return None
        p = pai


def _situacao_git(caminho):
    """'versionado' | 'fora do .gitignore' | 'ignorado' | '' (sem git ou fora de repositório)."""
    raiz = _raiz_git(caminho)
    if not raiz:
        return ""
    rel = os.path.relpath(caminho, raiz)
    if _git(raiz, "ls-files", "--error-unmatch", "--", rel) == 0:
        return "versionado"
    ig = _git(raiz, "check-ignore", "-q", "--", rel)
    return "ignorado" if ig == 0 else ("fora do .gitignore" if ig == 1 else "")


def _texto(caminho):
    try:
        if os.path.getsize(caminho) > LIMITE_ARQ:
            return None
        with open(caminho, "rb") as f:
            dados = f.read()
    except OSError:
        return None
    return None if b"\0" in dados[:4096] else dados.decode("utf-8", errors="replace")


def _achar_na_linha(linha):
    """(tipo, gravidade, valor, nota) do primeiro padrão que bate na linha, ou None."""
    for tipo, grav, rx, nota in PADROES:
        m = rx.search(linha)
        if not m:
            continue
        valor = m.group(1) if m.groups() else m.group(0)
        if tipo.startswith("Senha") and (FALSOS.search(valor) or _entropia(valor) < 2.5):
            continue
        return tipo, grav, valor, nota or ""
    return None


def _id(tipo, chave):
    """Impressão digital do achado (hash): serve para ignorar sem guardar o segredo em lugar nenhum."""
    return hashlib.sha256(f"{tipo}\0{chave}".encode("utf-8", "replace")).hexdigest()[:20]


def _eh_lixo(nome):
    return nome.lower().endswith((".min.js", ".map", ".lock")) or nome in ("package-lock.json", "pnpm-lock.yaml")


def varrer(pasta, cancelado=lambda: False, progresso=lambda *a: None):
    """Retorna lista de achados {gravidade, tipo, arquivo, linha, trecho, nota}, mais graves primeiro."""
    achados, n = [], 0
    for raiz, dirs, arqs in os.walk(pasta):
        dirs[:] = [d for d in dirs if d not in PULAR_PASTAS]
        for nome in arqs:
            if cancelado():
                raise Cancelado()
            caminho = os.path.join(raiz, nome)
            n += 1
            if n % 50 == 0:
                progresso(f"Lendo… {n} arquivos", -1)
            for rx, tipo in NOMES_SENSIVEIS:
                if rx.search(nome):
                    sit = _situacao_git(caminho)
                    if sit != "ignorado":
                        achados.append({"gravidade": "alta", "tipo": tipo, "arquivo": caminho, "linha": 0, "trecho": "", "id": _id(tipo, os.path.normcase(caminho)),
                                        "nota": {"versionado": "JÁ está versionado no Git: tire do histórico e troque a chave.",
                                                 "fora do .gitignore": "Não está no .gitignore: vai subir no próximo commit."}.get(sit, "Não suba este arquivo.")})
                    break
            if _eh_lixo(nome):
                continue
            txt = _texto(caminho)
            if txt is None:
                continue
            for i, linha in enumerate(txt.splitlines(), 1):
                h = _achar_na_linha(linha[:3000])
                if h:
                    tipo, grav, valor, nota = h
                    achados.append({"gravidade": grav, "tipo": tipo, "arquivo": caminho, "linha": i, "trecho": mascarar(valor), "nota": nota, "id": _id(tipo, valor)})
    achados.sort(key=lambda a: (GRAVIDADE[a["gravidade"]], a["arquivo"], a["linha"]))
    return achados


def varrer_historico(pasta, cancelado=lambda: False, progresso=lambda *a: None, atuais=(), limite_commits=3000):
    """Procura nos commits ANTIGOS (git log -p) o que foi apagado dos arquivos mas continua no histórico. `atuais` = achados da varredura normal
    (não repete o que ainda está nos arquivos). Só lê. Retorna a mesma lista de achados, com `commit` preenchido."""
    pasta = os.path.abspath(pasta)
    repos = gitpainel.achar_repos(pasta, 4, cancelado)
    if not repos:
        raiz = _raiz_git(os.path.join(pasta, "x"))
        repos = [raiz] if raiz else []
    vistos = {a["id"] for a in atuais if a.get("id")}
    achados = []
    extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    for repo in repos:
        progresso(f"Histórico de {os.path.basename(repo)}…", -1)
        try:
            proc = subprocess.Popen(["git", "-c", "core.quotepath=false", "-C", repo, "log", "--all", "-p", "-U0", "--no-color", "--no-ext-diff", "--no-renames",
                                     f"-n{limite_commits}", "--format=@@C%h %cs"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    text=True, encoding="utf-8", errors="replace", **extra)
        except FileNotFoundError:
            raise ValueError("Git não encontrado (instale: winget install Git.Git)")
        commit, arq, linhas = "", "", 0
        try:
            for linha in proc.stdout:
                linhas += 1
                if linhas % 500 == 0 and cancelado():
                    raise Cancelado()
                if linhas > 5_000_000:
                    break
                if linha.startswith("@@C"):
                    commit, arq = linha[3:].strip(), ""
                    continue
                if linha.startswith("+++ "):
                    arq = linha[4:].strip()
                    arq = arq[2:] if arq.startswith("b/") else ""
                    nome = os.path.basename(arq)
                    for rx, tipo in NOMES_SENSIVEIS:
                        caminho = os.path.normpath(os.path.join(repo, arq))
                        ident = _id(tipo, os.path.normcase(caminho))
                        if arq and rx.search(nome) and ident not in vistos:
                            vistos.add(ident)
                            achados.append({"gravidade": "alta", "tipo": tipo + " (no histórico)", "arquivo": caminho, "linha": 0, "trecho": "", "id": ident,
                                            "commit": commit, "nota": f"Esteve no commit {commit}. Apagar o arquivo não tira dos commits antigos: troque as chaves que havia nele."})
                        if arq and rx.search(nome):
                            break
                    continue
                if not arq or not linha.startswith("+") or _eh_lixo(os.path.basename(arq)):
                    continue
                h = _achar_na_linha(linha[1:3001])
                if not h:
                    continue
                tipo, grav, valor, nota = h
                ident = _id(tipo, valor)
                if ident in vistos:
                    continue
                vistos.add(ident)
                achados.append({"gravidade": grav, "tipo": tipo + " (no histórico)", "arquivo": os.path.normpath(os.path.join(repo, arq)), "linha": 0, "trecho": mascarar(valor),
                                "id": ident, "commit": commit,
                                "nota": f"Esteve no commit {commit}. Apagar do arquivo não tira dos commits antigos: troque/revogue a chave." + (" " + nota if nota else "")})
        finally:
            proc.kill()
            proc.wait()
    achados = [a for a in achados if os.path.normcase(a["arquivo"]).startswith(os.path.normcase(pasta))]
    achados.sort(key=lambda a: (GRAVIDADE[a["gravidade"]], a["arquivo"]))
    return achados


# ───────── achados ignorados (guarda só o hash, nunca o segredo) ─────────
def _arq_ignorados():
    return os.path.join(historico.pasta_dados(), "segredos_ignorados.json")


def carregar_ignorados():
    try:
        with open(_arq_ignorados(), encoding="utf-8") as f:
            return set(json.load(f))
    except (OSError, ValueError):
        return set()


def ignorar(achado):
    ids = carregar_ignorados() | {achado["id"]}
    os.makedirs(os.path.dirname(_arq_ignorados()), exist_ok=True)
    with open(_arq_ignorados(), "w", encoding="utf-8") as f:
        json.dump(sorted(ids), f)


def esquecer_ignorados():
    n = len(carregar_ignorados())
    try:
        os.remove(_arq_ignorados())
    except OSError:
        pass
    return n


def sem_ignorados(achados):
    """(visíveis, quantos foram escondidos por já terem sido ignorados)."""
    ig = carregar_ignorados()
    vis = [a for a in achados if a.get("id") not in ig]
    return vis, len(achados) - len(vis)
