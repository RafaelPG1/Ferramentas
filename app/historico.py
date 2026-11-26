"""Histórico de operações que mexem em nomes/lugares de arquivos (renomear, organizar), com desfazer. Sem Qt.
Fica num JSON na pasta de dados do app e sobrevive a fechar o programa. Cada operação guarda os pares (origem, destino)."""
import json
import os
import shutil
import time
import uuid
from pathlib import Path

MAX_OPS = 50
MAX_PARES = 20000


def pasta_dados():
    base = os.environ.get("FERRAMENTAS_DADOS")
    if base:
        return Path(base)
    if os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Ferramentas"
    return Path.home() / ".local" / "share" / "Ferramentas"


def _arq():
    return pasta_dados() / "historico.json"


def _ler():
    try:
        d = json.loads(_arq().read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _gravar(ops):
    _arq().parent.mkdir(parents=True, exist_ok=True)
    tmp = _arq().with_suffix(".tmp")
    tmp.write_text(json.dumps(ops, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _arq())


def registrar(tipo, titulo, pares, pastas_criadas=()):
    """-> id. `pares` = [(origem, destino)] já feitos. Mantém só as últimas MAX_OPS operações."""
    if not pares:
        return None
    ops = _ler()
    op = {"id": uuid.uuid4().hex[:12], "quando": time.strftime("%Y-%m-%d %H:%M:%S"), "tipo": tipo, "titulo": titulo,
          "pares": [[a, b] for a, b in pares[:MAX_PARES]], "total": len(pares), "criadas": list(pastas_criadas), "desfeito": False}
    ops.append(op)
    try:
        _gravar(ops[-MAX_OPS:])
    except OSError:
        return None                       # histórico é conforto: nunca derruba a operação que já deu certo
    return op["id"]


def listar():
    """Mais recente primeiro."""
    return list(reversed(_ler()))


def desfazer(op_id):
    """Move cada destino de volta para a origem. -> (feitos, [problemas]). O que não deu (destino sumiu, origem ocupada)
    fica na operação para tentar de novo; nada é sobrescrito."""
    ops = _ler()
    op = next((o for o in ops if o["id"] == op_id), None)
    if not op:
        raise ValueError("Essa operação não está mais no histórico.")
    if op["desfeito"]:
        raise ValueError("Essa operação já foi desfeita.")
    feitos, problemas, sobrou = 0, [], []
    for a, b in reversed(op["pares"]):
        if not os.path.lexists(b):
            problemas.append(f"Não achei mais: {b}")
        elif os.path.lexists(a):
            problemas.append(f"Já existe um arquivo no lugar de origem: {a}")
        else:
            try:
                os.makedirs(os.path.dirname(a), exist_ok=True)
                shutil.move(b, a)
                feitos += 1
                continue
            except OSError as e:
                problemas.append(f"{b}: {e}")
        sobrou.append([a, b])
    for d in sorted(op["criadas"], key=len, reverse=True):          # só apaga pastas que a própria operação criou e que ficaram vazias
        try:
            os.rmdir(d)
        except OSError:
            pass
    op["pares"] = list(reversed(sobrou))
    op["desfeito"] = not sobrou
    _gravar(ops)
    return feitos, problemas


def marcar_desfeito(op_id):
    """Para quem desfez por fora (o botão Desfazer da tela Renomear)."""
    ops = _ler()
    for o in ops:
        if o["id"] == op_id:
            o["desfeito"], o["pares"] = True, []
            try:
                _gravar(ops)
            except OSError:
                pass
