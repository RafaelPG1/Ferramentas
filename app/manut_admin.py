"""Processo elevado: lê o pedido (JSON), roda UMA ação da lista ACOES_ADMIN e grava a resposta. Uso: python -m app.manut_admin pedido.json resposta.json
Progresso vai para resposta.json.log; se existir resposta.json.cancel, a ação para."""
import json
import os
import sys


def main(pedido, resposta):
    def prog(texto, frac):
        with open(resposta + ".log", "a", encoding="utf-8") as f:
            f.write(f"{frac:.3f}\t{texto}\n")
    try:
        from . import manutencao as M                          # dentro do try: se faltar algo, a falha vira resposta em vez de sumir
        from .duplicadas import Cancelado
    except Exception as e:                                     # noqa: BLE001
        return _gravar(resposta, {"ok": False, "msg": f"O helper não conseguiu iniciar: {type(e).__name__}: {e}"})
    try:
        p = json.load(open(pedido, encoding="utf-8"))
        if p.get("acao") not in M.ACOES_ADMIN:
            raise ValueError("Ação não permitida.")
        r = {"ok": True, "msg": M.executar_acao(p["acao"], p.get("args") or {}, prog, lambda: os.path.exists(resposta + ".cancel"))}
    except Cancelado:
        r = {"ok": False, "cancelado": True, "msg": "Cancelado."}
    except Exception as e:                                       # noqa: BLE001 — qualquer falha vira resposta, o app mostra
        r = {"ok": False, "msg": str(e)}
    _gravar(resposta, r)


def _gravar(resposta, r):
    with open(resposta, "w", encoding="utf-8") as f:
        json.dump(r, f)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
