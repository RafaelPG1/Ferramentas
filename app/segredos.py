"""Procura chaves, tokens e senhas esquecidas num projeto ANTES de publicar. Só lê; nunca mostra o valor inteiro. Sem Qt."""
import math
import os
import re
import subprocess
import sys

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
                        achados.append({"gravidade": "alta", "tipo": tipo, "arquivo": caminho, "linha": 0, "trecho": "",
                                        "nota": {"versionado": "JÁ está versionado no Git: tire do histórico e troque a chave.",
                                                 "fora do .gitignore": "Não está no .gitignore: vai subir no próximo commit."}.get(sit, "Não suba este arquivo.")})
                    break
            if nome.lower().endswith((".min.js", ".map", ".lock")) or nome in ("package-lock.json", "pnpm-lock.yaml"):
                continue
            txt = _texto(caminho)
            if txt is None:
                continue
            for i, linha in enumerate(txt.splitlines(), 1):
                linha = linha[:3000]
                for tipo, grav, rx, nota in PADROES:
                    m = rx.search(linha)
                    if not m:
                        continue
                    valor = m.group(1) if m.groups() else m.group(0)
                    if tipo.startswith("Senha") and (FALSOS.search(valor) or _entropia(valor) < 2.5):
                        continue
                    achados.append({"gravidade": grav, "tipo": tipo, "arquivo": caminho, "linha": i, "trecho": mascarar(valor), "nota": nota or ""})
                    break
    achados.sort(key=lambda a: (GRAVIDADE[a["gravidade"]], a["arquivo"], a["linha"]))
    return achados
