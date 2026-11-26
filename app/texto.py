"""Ferramentas de texto, sem Qt: contar, tirar linhas repetidas e trocar vários trechos de uma vez."""
import re


def contar(t):
    return {"caracteres": len(t), "sem_espacos": len(re.sub(r"\s", "", t)), "palavras": len(t.split()),
            "linhas": len(t.splitlines())}


def sem_duplicadas(t, ignorar_caixa=False, manter_vazias=True):
    """Mantém a PRIMEIRA ocorrência de cada linha. Espaços nas pontas não contam. -> (texto, quantas_removidas)"""
    vistos, saida, removidas = set(), [], 0
    for linha in t.splitlines():
        k = linha.strip().casefold() if ignorar_caixa else linha.strip()
        if k == "" and manter_vazias:
            saida.append(linha)
        elif k in vistos:
            removidas += 1
        else:
            vistos.add(k)
            saida.append(linha)
    return "\n".join(saida) + ("\n" if t.endswith("\n") and saida else ""), removidas


def trocar_lote(t, pares, ignorar_caixa=False):
    """`pares`: uma troca por linha, no formato  antigo => novo  (aplicadas em ordem). -> (texto, total_de_trocas)"""
    total = 0
    for n, linha in enumerate(pares.splitlines(), 1):
        if not linha.strip():
            continue
        if "=>" not in linha:
            raise ValueError(f"Linha {n}: use  antigo => novo")
        antigo, novo = (x.strip() for x in linha.split("=>", 1))
        if not antigo:
            raise ValueError(f"Linha {n}: falta o texto antes do =>")
        t, k = re.subn(re.escape(antigo), lambda m: novo, t, flags=re.I if ignorar_caixa else 0)
        total += k
    return t, total
