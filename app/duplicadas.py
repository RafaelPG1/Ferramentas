"""Acha arquivos repetidos, de qualquer tipo, e move para quarentena ou exclui os que o usuário marcar. Sem Qt.
Dois jeitos de achar, juntos num mesmo grupo:  (1) CONTEÚDO idêntico (SHA-256, certeza total);
(2) NOME parecido ("1.Música", "MÚSICA", "26_MUSICA", "Música - Cópia (2)"), que é só um palpite: o conteúdo pode ser diferente.
`procurar` só LÊ. A segurança está em `remover`: confere tudo ANTES de mexer em qualquer arquivo."""
import csv
import hashlib
import os
import re
import shutil
import stat
import time
import unicodedata
from dataclasses import dataclass, field, replace

QUARENTENA = "_quarentena_duplicadas"
MANIFESTO = "manifesto_quarentena.csv"
# Não entram na busca: apagar "repetidos" aqui quebra repositórios e projetos.
IGNORAR = frozenset({QUARENTENA, "$recycle.bin", "system volume information", ".git", "node_modules", ".venv"})
BLOCO = 1 << 20
VAZIO = hashlib.sha256(b"").hexdigest()
_COPIA = re.compile(r"(?:[\s_.-]*(?:\(\d+\)|copy|copia))+\s*$")
_COPIA_NO_NOME = re.compile(r"(\(\d+\)|[ _-](copy|c[óo]pia)( \(\d+\))?)\s*$", re.I)
_NUMERO_NA_FRENTE = re.compile(r"^\s*\d{1,3}[\s._)-]")


class Cancelado(Exception):
    pass


@dataclass(frozen=True)
class Arq:
    path: str
    size: int
    mtime_ns: int
    hash: str = ""        # só existe se o arquivo tem outro do mesmo tamanho e começo; "" = nenhum outro idêntico


@dataclass
class Grupo:
    id: int
    arquivos: list        # [0] é o que a ferramenta sugere MANTER (★)

    def iguais(self, a):
        return bool(a.hash) and a.hash == self.arquivos[0].hash

    @property
    def tamanho(self):
        return self.arquivos[0].size

    @property
    def n_iguais(self):   # cópias exatas do ★ (sem contar o próprio)
        return sum(self.iguais(a) for a in self.arquivos[1:])

    @property
    def sobra(self):      # espaço que sobra se ficar só o ★ (só conta as cópias EXATAS)
        return sum(a.size for a in self.arquivos[1:] if self.iguais(a))


@dataclass
class Busca:
    grupos: list = field(default_factory=list)
    erros: list = field(default_factory=list)
    varridos: int = 0


@dataclass
class Acao:
    feitos: list = field(default_factory=list)       # caminhos
    falhas: list = field(default_factory=list)       # (caminho, motivo)
    liberado: int = 0
    pasta: str = ""
    cancelado: bool = False


def chave_nome(nome):
    """Nome reduzido ao essencial: sem acento, maiúscula, número de faixa na frente, "(1)", "- Cópia" e pontuação."""
    stem, ext = os.path.splitext(nome)
    s = "".join(c for c in unicodedata.normalize("NFKD", stem.casefold()) if not unicodedata.combining(c))
    s = _COPIA.sub("", s)
    s = re.sub(r"[\W_]+", " ", s).strip()
    s = re.sub(r"^\d{1,3}\s+", "", s)
    return (s or re.sub(r"[\W_]+", " ", stem.casefold()).strip(), ext.casefold())


def _sha(path, cancelado, limite=None, soma=None):
    h, lido = hashlib.sha256(), 0
    with open(path, "rb") as f:
        while True:
            if cancelado():
                raise Cancelado()
            b = f.read(BLOCO if limite is None else min(BLOCO, limite - lido))
            if not b:
                break
            h.update(b)
            lido += len(b)
            soma and soma(len(b))
            if limite is not None and lido >= limite:
                break
    return h.hexdigest()


def _melhor_primeiro(a):
    """Quem fica: sem "(1)/cópia" no nome, sem número/underline de faixa na frente, e o mais antigo."""
    stem = os.path.splitext(os.path.basename(a.path))[0]
    return (bool(_COPIA_NO_NOME.search(stem)), bool(_NUMERO_NA_FRENTE.match(stem)) or "_" in stem, a.mtime_ns, len(a.path),
            a.path.casefold())


def procurar(raiz, cancelado=lambda: False, progresso=lambda texto, fracao: None, subpastas=True, nomes=True):
    out, todos, vistos = Busca(), [], set()
    junc = getattr(os.path, "isjunction", lambda p: False)

    def erro(e):
        out.erros.append(f"Sem acesso: {e.filename} ({e.strerror})")

    for pasta, dirs, arqs in os.walk(raiz, onerror=erro):
        if cancelado():
            raise Cancelado()
        dirs[:] = [d for d in dirs if d.casefold() not in IGNORAR and not junc(os.path.join(pasta, d))] if subpastas else []
        for n in arqs:
            p = os.path.join(pasta, n)
            try:
                st = os.lstat(p)
            except OSError as e:
                out.erros.append(f"{p}: {e.strerror}")
                continue
            if not stat.S_ISREG(st.st_mode):                            # links e coisas especiais ficam de fora
                continue
            chave = (st.st_dev, st.st_ino)
            if st.st_ino and chave in vistos:                           # mesmo arquivo com dois nomes (hardlink)
                continue
            vistos.add(chave)
            todos.append(Arq(p, st.st_size, st.st_mtime_ns))
        out.varridos = len(todos)
        progresso(f"Listando… {len(todos)} arquivos", 0.0)

    por_tamanho = {}
    for a in todos:
        if a.size:                                                      # vazios não se comparam por conteúdo (todos seriam "iguais")
            por_tamanho.setdefault(a.size, []).append(a)
    cand = [g for g in por_tamanho.values() if len(g) > 1]
    total = sum(a.size + min(a.size, BLOCO) for g in cand for a in g) or 1
    feito = [0]

    def soma(n):
        feito[0] += n
        progresso("Comparando conteúdo", min(0.99, feito[0] / total))

    hashes = {}
    for g in cand:
        parcial = {}
        for a in g:
            try:
                parcial.setdefault(_sha(a.path, cancelado, BLOCO, soma), []).append(a)
            except OSError as e:
                out.erros.append(f"{a.path}: {e.strerror}")
        for h_ini, sub in parcial.items():
            if len(sub) < 2:
                continue
            for a in sub:
                try:
                    hashes[a.path] = _sha(a.path, cancelado, None, soma) if a.size > BLOCO else h_ini   # até 1 MiB o começo é tudo
                except OSError as e:
                    out.erros.append(f"{a.path}: {e.strerror}")

    # junta numa mesma família quem tem o mesmo conteúdo OU (se pedido) o mesmo nome parecido
    pai = list(range(len(todos)))

    def raiz_de(i):
        while pai[i] != i:
            pai[i] = pai[pai[i]]
            i = pai[i]
        return i

    donos = {}
    for i, a in enumerate(todos):
        chaves = []
        if a.path in hashes:
            chaves.append(("h", a.size, hashes[a.path]))
        if nomes:
            k = chave_nome(os.path.basename(a.path))
            k[0] and chaves.append(("n", *k))
        for k in chaves:
            j = donos.setdefault(k, i)
            if j != i:
                pai[raiz_de(i)] = raiz_de(j)
    familias = {}
    for i, a in enumerate(todos):
        h = hashes.get(a.path) or (VAZIO if a.size == 0 else "")
        familias.setdefault(raiz_de(i), []).append(replace(a, hash=h))
    grupos = [sorted(v, key=_melhor_primeiro) for v in familias.values() if len(v) > 1]
    gs = [Grupo(0, v) for v in grupos]
    gs.sort(key=lambda g: (-g.sobra, -sum(a.size for a in g.arquivos[1:]), g.arquivos[0].path.casefold()))
    for i, g in enumerate(gs):
        g.id = i + 1
    out.grupos = gs
    progresso("Pronto", 1.0)
    return out


def sem_copia_exata(grupos, marcados):
    """Quantos dos arquivos marcados NÃO têm uma cópia exata ficando no grupo (só o nome é parecido)."""
    n = 0
    for g in grupos:
        ficam = {a.hash for a in g.arquivos if a.path not in marcados and a.hash}
        n += sum(1 for a in g.arquivos if a.path in marcados and a.hash not in ficam)
    return n


def _conferir(a, cancelado):
    st = os.stat(a.path)
    if st.st_size != a.size or st.st_mtime_ns != a.mtime_ns:
        raise ValueError("o arquivo mudou desde a busca; procure de novo")
    if a.hash and a.size and _sha(a.path, cancelado) != a.hash:
        raise ValueError("o conteúdo não bate mais com o da busca")


def _livre(p):
    base, ext = os.path.splitext(p)
    n = 1
    while os.path.exists(p):
        p = f"{base} ({n}){ext}"
        n += 1
    return p


def validar(grupos, marcados):
    """Levanta ValueError se a ação apagaria TODAS as cópias de algum grupo ou se o que ficaria sumiu/mudou."""
    for g in grupos:
        if not any(a.path in marcados for a in g.arquivos):
            continue
        ficam = [a for a in g.arquivos if a.path not in marcados]
        if not ficam:
            raise ValueError(f"Grupo {g.id}: todos os arquivos estão marcados. Deixe pelo menos um sem marcar.")
        ok = False
        for a in ficam:
            try:
                st = os.stat(a.path)
                ok = ok or (st.st_size == a.size and st.st_mtime_ns == a.mtime_ns)
            except OSError:
                pass
        if not ok:
            raise ValueError(f"Grupo {g.id}: o arquivo que ficaria sumiu ou mudou. Procure de novo.")


def remover(grupos, marcados, modo, raiz, cancelado=lambda: False, progresso=lambda texto, fracao: None):
    """modo: "quarentena" (move, mantendo as subpastas, e anota em manifesto_quarentena.csv) ou "excluir" (definitivo)."""
    if modo not in ("quarentena", "excluir"):
        raise ValueError("modo inválido")
    validar(grupos, marcados)
    alvos = [a for g in grupos for a in g.arquivos if a.path in marcados]
    out = Acao()
    base = os.path.join(raiz, QUARENTENA)
    sessao = os.path.join(base, time.strftime("%Y%m%d_%H%M%S"))
    out.pasta = sessao if modo == "quarentena" else ""
    manifesto = os.path.join(base, MANIFESTO)
    for i, a in enumerate(alvos):
        if cancelado():
            out.cancelado = True                  # para aqui, mas devolve o que JÁ foi feito (a janela precisa saber)
            break
        progresso(f"{'Movendo' if modo == 'quarentena' else 'Excluindo'} {i + 1}/{len(alvos)}", i / len(alvos))
        try:
            _conferir(a, cancelado)
            if modo == "excluir":
                os.remove(a.path)
            else:
                rel = os.path.relpath(a.path, raiz)
                if rel.startswith(".."):                         # fora da pasta analisada: só o nome
                    rel = os.path.basename(a.path)
                destino = _livre(os.path.join(sessao, rel))
                os.makedirs(os.path.dirname(destino), exist_ok=True)
                shutil.move(a.path, destino)
                novo = not os.path.exists(manifesto)
                with open(manifesto, "a", newline="", encoding="utf-8-sig") as fh:
                    w = csv.writer(fh, delimiter=";")
                    novo and w.writerow(["original", "destino", "data"])
                    w.writerow([a.path, destino, time.strftime("%Y-%m-%d %H:%M:%S")])
            out.feitos.append(a.path)
            out.liberado += a.size
        except Cancelado:
            out.cancelado = True
            break
        except (OSError, ValueError) as e:
            out.falhas.append((a.path, getattr(e, "strerror", None) or str(e)))
    return out
