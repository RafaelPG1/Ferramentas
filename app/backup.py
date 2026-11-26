"""Backup incremental A -> B. Copia só o que é novo ou mudou. NUNCA apaga nada em B.
Arquivo que mudou: a versão antiga em B vai para B/_versoes_antigas/<data>/ antes de ser trocada. Sem Qt."""
import os
import shutil
import time
from dataclasses import dataclass, field

from .comparar import TOLERANCIA_NS, listar
from .duplicadas import Cancelado

VERSOES = "_versoes_antigas"


@dataclass
class Plano:
    a: str
    b: str
    novos: list = field(default_factory=list)       # [(rel, tamanho)]
    mudados: list = field(default_factory=list)
    iguais: int = 0
    so_em_b: int = 0                                 # ficam em B, só informado
    erros: list = field(default_factory=list)

    @property
    def bytes(self):
        return sum(t for _, t in self.novos + self.mudados)

    @property
    def vazio(self):
        return not (self.novos or self.mudados)


def _dentro(pasta, pai):
    pasta, pai = os.path.normcase(os.path.abspath(pasta)), os.path.normcase(os.path.abspath(pai))
    return pasta == pai or pasta.startswith(pai.rstrip(os.sep) + os.sep)


def validar(a, b):
    if not os.path.isdir(a):
        raise ValueError("A pasta original não existe.")
    if not os.path.isdir(b):
        raise ValueError("A pasta do backup não existe.")
    if os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b)):
        raise ValueError("Original e backup são a mesma pasta.")
    if _dentro(a, b):
        raise ValueError("A pasta original está dentro da pasta do backup. Escolha outra.")


def planejar(a, b, cancelado=lambda: False):
    validar(a, b)
    p = Plano(a, b)
    la = listar(a, cancelado, p.erros)
    if _dentro(b, a):                                  # backup dentro da origem: não copia a si mesmo
        rel_b = os.path.normcase(os.path.relpath(b, a))
        la = {k: v for k, v in la.items() if not (k == rel_b or k.startswith(rel_b + os.sep))}
    lb = {k: v for k, v in listar(b, cancelado, p.erros).items()
          if not k.startswith(os.path.normcase(VERSOES) + os.sep)}
    for k, (rel, tam, mt) in sorted(la.items()):
        if k not in lb:
            p.novos.append((rel, tam))
        elif lb[k][1] != tam or mt - lb[k][2] > TOLERANCIA_NS:      # A mais nova que B
            p.mudados.append((rel, tam))
        else:
            p.iguais += 1
    p.so_em_b = sum(1 for k in lb if k not in la)
    return p


def _copiar(src, dst, cancelado):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = os.path.join(os.path.dirname(dst), f".backup_tmp_{os.getpid()}_{os.path.basename(dst)}")
    try:
        with open(src, "rb") as fi, open(tmp, "wb") as fo:
            while True:
                if cancelado():
                    raise Cancelado()
                bloco = fi.read(1 << 20)
                if not bloco:
                    break
                fo.write(bloco)
        shutil.copystat(src, tmp)
        if os.path.getsize(tmp) != os.path.getsize(src):
            raise OSError("tamanho diferente após copiar")
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def executar(plano, cancelado=lambda: False, progresso=lambda texto, fracao: None):
    """-> (copiados, atualizados, erros[str], bytes). Cancelar para entre arquivos (o arquivo em curso é descartado)."""
    pasta_versoes = os.path.join(plano.b, VERSOES, time.strftime("%Y-%m-%d_%H-%M-%S"))
    itens = [(r, t, False) for r, t in plano.novos] + [(r, t, True) for r, t in plano.mudados]
    total, feito, novos, atual, erros = plano.bytes or 1, 0, 0, 0, []
    for rel, tam, muda in itens:
        if cancelado():
            raise Cancelado()
        progresso(f"{rel}", min(0.99, feito / total))
        src, dst = os.path.join(plano.a, rel), os.path.join(plano.b, rel)
        try:
            if muda and os.path.exists(dst):
                velho = os.path.join(pasta_versoes, rel)
                os.makedirs(os.path.dirname(velho), exist_ok=True)
                shutil.copy2(dst, velho)
            _copiar(src, dst, cancelado)
            novos, atual = (novos, atual + 1) if muda else (novos + 1, atual)
        except Cancelado:
            raise
        except OSError as ex:
            erros.append(f"{rel}: {ex.strerror or ex}")
        feito += tam
    progresso("Pronto", 1.0)
    return novos, atual, erros, feito
