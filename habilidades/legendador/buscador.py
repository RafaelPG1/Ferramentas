"""Busca de vídeos no disco. 100% local: só lê nomes, tamanhos e datas dos arquivos.
Não abre o conteúdo dos vídeos e não usa rede."""
import os
import string
import unicodedata
from dataclasses import dataclass

EXT_VIDEO = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".flv", ".wmv", ".mpg", ".mpeg", ".3gp"}
EXT_AUDIO = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"}

# Pastas que quase nunca têm vídeos seus e deixam a busca lenta (comparação sem diferenciar maiúsculas).
IGNORAR_SISTEMA = {n.lower() for n in (
    "$Recycle.Bin", "System Volume Information", "Windows", "Program Files", "Program Files (x86)",
    "ProgramData", "AppData", "$WinREAgent", "Recovery", "WindowsApps",
    "node_modules", ".git", ".venv", "venv", "__pycache__", "site-packages")}

MAX_PROFUNDIDADE = 64


@dataclass(frozen=True)
class Achado:
    caminho: str
    nome: str
    pasta: str
    tamanho: int
    modificado: float


def normalizar(texto):
    """Minúsculas e sem acentos: 'Férias' e 'ferias' ficam iguais."""
    t = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in t if not unicodedata.combining(c))


def discos():
    """Raízes de todos os discos. No Windows: C:\\, D:\\ ... ; no Linux/macOS: /."""
    if os.name == "nt":
        return [f"{letra}:\\" for letra in string.ascii_uppercase if os.path.exists(f"{letra}:\\")]
    return ["/"]


def _sem_aninhadas(raizes):
    """Remove pastas que já estão dentro de outra pasta da lista (evita varrer e listar duas vezes)."""
    uteis = []
    for r in sorted({os.path.abspath(r) for r in raizes if r}, key=len):
        chave = os.path.normcase(r)
        dentro = False
        for u in uteis:
            base = os.path.normcase(u)
            if chave == base or chave.startswith(base.rstrip(os.sep) + os.sep):
                dentro = True
                break
        if not dentro:
            uteis.append(r)
    return uteis


def _eh_juncao(entrada):
    f = getattr(entrada, "is_junction", None)   # Python 3.12+; no 3.11 as junções do Windows não são detectadas aqui
    try:
        return bool(f()) if f else False
    except OSError:
        return False


def buscar(raizes, termo="", extensoes=EXT_VIDEO, ignorar_sistema=True, cancelado=lambda: False,
           ao_achar=None, ao_pasta=None, limite=None):
    """Varre as pastas (e subpastas) procurando arquivos de mídia.

    termo: todas as palavras precisam aparecer no nome do arquivo ou no nome da pasta dele (sem acento,
           sem diferenciar maiúsculas). Vazio = todos os arquivos com as extensões pedidas.
    ao_achar(Achado) é chamado a cada arquivo; ao_pasta(caminho, qtd_pastas) a cada ~50 pastas.
    Retorna (quantidade_achada, limite_atingido, pastas_visitadas). Pastas sem permissão são ignoradas."""
    palavras = normalizar(termo).split()
    extensoes = {e.lower() for e in extensoes}
    vistos = set()
    achados = 0
    pastas = 0
    pilha = [(r, 0) for r in reversed(_sem_aninhadas(raizes))]
    while pilha:
        if cancelado():
            return achados, False, pastas
        atual, prof = pilha.pop()
        pastas += 1
        if ao_pasta and pastas % 50 == 0:
            ao_pasta(atual, pastas)
        nome_pasta = normalizar(os.path.basename(atual.rstrip("\\/")) or atual)
        subpastas = []
        try:
            with os.scandir(atual) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if _eh_juncao(e) or prof + 1 > MAX_PROFUNDIDADE:
                                continue
                            if ignorar_sistema and e.name.lower() in IGNORAR_SISTEMA:
                                continue
                            subpastas.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            if os.path.splitext(e.name)[1].lower() not in extensoes:
                                continue
                            if palavras:
                                alvo = normalizar(e.name) + " " + nome_pasta
                                if not all(p in alvo for p in palavras):
                                    continue
                            chave = os.path.normcase(e.path)
                            if chave in vistos:
                                continue
                            st = e.stat(follow_symlinks=False)
                            vistos.add(chave)
                            achados += 1
                            if ao_achar:
                                ao_achar(Achado(e.path, e.name, atual, st.st_size, st.st_mtime))
                            if limite and achados >= limite:
                                return achados, True, pastas
                    except OSError:
                        continue
        except OSError:      # sem permissão, disco removível saiu, etc.
            continue
        pilha.extend((p, prof + 1) for p in reversed(subpastas))
    return achados, False, pastas
