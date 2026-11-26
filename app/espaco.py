"""Quanto espaço cada pasta ocupa (tamanho dos arquivos), com as subpastas, e os maiores arquivos. Só LÊ. Sem Qt."""
import heapq
import os
from dataclasses import dataclass, field

from .duplicadas import Cancelado


@dataclass
class Espaco:
    raiz: str
    total: dict = field(default_factory=dict)       # pasta -> bytes (com tudo que há dentro)
    direto: dict = field(default_factory=dict)      # pasta -> bytes dos arquivos soltos nela
    n_arq: dict = field(default_factory=dict)       # pasta -> nº de arquivos soltos nela
    filhos: dict = field(default_factory=dict)      # pasta -> [subpastas]
    maiores: list = field(default_factory=list)     # [(bytes, caminho)] do maior para o menor
    erros: list = field(default_factory=list)
    arquivos: int = 0

    def subpastas(self, pasta):
        """[(subpasta, bytes)] da maior para a menor."""
        return sorted(((c, self.total.get(c, 0)) for c in self.filhos.get(pasta, [])), key=lambda t: -t[1])


def analisar(raiz, cancelado=lambda: False, progresso=lambda texto, fracao: None, top=100):
    r = Espaco(raiz)
    junc = getattr(os.path, "isjunction", lambda p: False)
    ordem, pilha, heap, soma = [], [raiz], [], 0
    while pilha:
        if cancelado():
            raise Cancelado()
        pasta = pilha.pop()
        direto = n = 0
        subs = []
        try:
            with os.scandir(pasta) as it:
                for e in it:
                    try:
                        if e.is_symlink() or junc(e.path):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            subs.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            t = e.stat(follow_symlinks=False).st_size
                            direto += t
                            n += 1
                            if len(heap) < top:
                                heapq.heappush(heap, (t, e.path))
                            elif t > heap[0][0]:
                                heapq.heapreplace(heap, (t, e.path))
                    except OSError as ex:
                        r.erros.append(f"{e.path}: {ex.strerror}")
        except OSError as ex:
            r.erros.append(f"Sem acesso: {pasta} ({ex.strerror})")
            continue
        ordem.append(pasta)
        r.filhos[pasta], r.direto[pasta], r.n_arq[pasta] = subs, direto, n
        pilha.extend(subs)
        r.arquivos += n
        soma += direto
        progresso(f"{r.arquivos} arquivos…", 0.0)
    for pasta in reversed(ordem):                     # filhos antes dos pais
        r.total[pasta] = r.direto[pasta] + sum(r.total.get(c, 0) for c in r.filhos[pasta])
    r.maiores = sorted(heap, reverse=True)
    progresso("Pronto", 1.0)
    return r
