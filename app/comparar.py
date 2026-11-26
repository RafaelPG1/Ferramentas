"""Compara duas pastas: o que só existe em A, só em B, o que tem o mesmo caminho mas conteúdo diferente. Só LÊ. Sem Qt."""
import os
import stat
from dataclasses import dataclass, field

from .duplicadas import BLOCO, QUARENTENA, Cancelado

TOLERANCIA_NS = 2_000_000_000          # FAT guarda a data de 2 em 2 s


@dataclass
class Dif:
    rel: str
    tam_a: int
    tam_b: int


@dataclass
class Comparacao:
    so_a: list = field(default_factory=list)          # [(rel, tamanho)]
    so_b: list = field(default_factory=list)
    diferentes: list = field(default_factory=list)    # [Dif]
    iguais: int = 0
    bytes_iguais: int = 0
    erros: list = field(default_factory=list)


def listar(raiz, cancelado=lambda: False, erros=None):
    """{chave: (rel, tamanho, mtime_ns)}. A chave ignora maiúsculas no Windows. Links e junções ficam de fora."""
    junc = getattr(os.path, "isjunction", lambda p: False)
    achados, pilha = {}, [raiz]
    while pilha:
        if cancelado():
            raise Cancelado()
        pasta = pilha.pop()
        try:
            with os.scandir(pasta) as it:
                for e in it:
                    if e.is_symlink() or junc(e.path):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if e.name.casefold() != QUARENTENA:
                            pilha.append(e.path)
                    elif e.is_file(follow_symlinks=False):
                        st = e.stat(follow_symlinks=False)
                        rel = os.path.relpath(e.path, raiz)
                        achados[os.path.normcase(rel)] = (rel, st.st_size, st.st_mtime_ns)
        except OSError as ex:
            erros is not None and erros.append(f"Sem acesso: {pasta} ({ex.strerror})")
    return achados


def mesmo_conteudo(a, b, cancelado=lambda: False, soma=None):
    """Compara byte a byte (para no primeiro bloco diferente)."""
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            if cancelado():
                raise Cancelado()
            x, y = fa.read(BLOCO), fb.read(BLOCO)
            soma and soma(len(x))
            if x != y:
                return False
            if not x:
                return True


def comparar(a, b, cancelado=lambda: False, progresso=lambda texto, fracao: None, conteudo=True):
    r = Comparacao()
    progresso("Listando a pasta A…", 0.0)
    la = listar(a, cancelado, r.erros)
    progresso("Listando a pasta B…", 0.0)
    lb = listar(b, cancelado, r.erros)
    r.so_a = sorted(((v[0], v[1]) for k, v in la.items() if k not in lb), key=lambda t: t[0].casefold())
    r.so_b = sorted(((v[0], v[1]) for k, v in lb.items() if k not in la), key=lambda t: t[0].casefold())
    comuns = [k for k in la if k in lb]
    total = sum(la[k][1] for k in comuns if la[k][1] == lb[k][1]) or 1
    feito = [0]

    def soma(n):
        feito[0] += n
        progresso("Comparando conteúdo", min(0.99, feito[0] / total))

    for k in sorted(comuns, key=str.casefold):
        rel, tam_a, ma = la[k]
        _, tam_b, mb = lb[k]
        if cancelado():
            raise Cancelado()
        if tam_a != tam_b:
            igual = False
        elif conteudo:
            try:
                igual = mesmo_conteudo(os.path.join(a, rel), os.path.join(b, lb[k][0]), cancelado, soma)
            except OSError as ex:
                r.erros.append(f"{rel}: {ex.strerror}")
                continue
        else:
            igual = abs(ma - mb) <= TOLERANCIA_NS
        if igual:
            r.iguais += 1
            r.bytes_iguais += tam_a
        else:
            r.diferentes.append(Dif(rel, tam_a, tam_b))
    progresso("Pronto", 1.0)
    return r
