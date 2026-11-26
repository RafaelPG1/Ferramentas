"""Acha lixo que não guarda nada: pastas vazias, arquivos de 0 bytes e atalhos quebrados. Sem Qt.
`procurar` só LÊ. `apagar` confere de novo cada item antes de mexer (pasta só some se ainda estiver vazia, arquivo só se ainda tiver 0 bytes,
atalho só se ainda estiver quebrado). Pastas de projeto (.git, node_modules, .venv…) e nomes que costumam ser vazios de propósito são ignorados."""
import json
import os
import tempfile

from .duplicadas import IGNORAR, Cancelado
from .organizar import validar_pasta

# 0 bytes de propósito: marcadores de pacote/pasta. Nome começando com "." (.gitkeep, .nomedia…) também fica.
VAZIOS_VALIDOS = {"__init__.py", "py.typed"}
MAX_ITENS = 10000


def _ignorar(nome):
    return nome.lower() in IGNORAR or nome.startswith(".")


def _lnk_quebrados(lnks, cancelado):
    """Windows: lê o destino de cada .lnk com o próprio Windows (WScript.Shell). Só marca como quebrado se há um destino
    local e ele não existe (destino de rede, de loja ou desconhecido nunca é marcado)."""
    from . import manutencao
    if not lnks or not manutencao.WIN:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        lista = os.path.join(tmp, "lnk.json")
        json.dump(lnks, open(lista, "w", encoding="utf-8"))
        c, t = manutencao.powershell(
            f"$sh = New-Object -ComObject WScript.Shell; $r = @(); foreach ($p in (Get-Content -Raw -Encoding UTF8 '{lista}' | ConvertFrom-Json)) "
            "{ try { $r += [pscustomobject]@{P=$p; T=$sh.CreateShortcut($p).TargetPath} } catch {} }; ConvertTo-Json -Compress -InputObject @($r)", 300, cancelado)
    if c != 0 or not t.strip():
        return []
    d = json.loads(t)
    return [x["P"] for x in (d if isinstance(d, list) else [d])
            if x["T"] and x["T"][1:3] == ":\\" and not os.path.exists(x["T"])]


def procurar(raiz, cancelado=lambda: False, progresso=lambda t, f: None, subpastas=True):
    """-> {"pastas": [...], "arquivos": [...], "atalhos": [...]} (caminhos). Nada é alterado."""
    raiz = validar_pasta(raiz)
    pastas, arquivos, atalhos, lnks, n = [], [], [], [], 0

    def vazia(d):                                    # pasta sem nenhum arquivo, só (talvez) outras pastas vazias
        nonlocal n
        if cancelado():
            raise Cancelado()
        n += 1
        if n % 200 == 0:
            progresso(f"Procurando… {n} pastas", -1)
        tem = False
        try:
            entradas = list(os.scandir(d))
        except OSError:
            return False
        for e in entradas:
            if e.is_symlink():
                tem = True
                if not os.path.exists(e.path):
                    atalhos.append(e.path)
            elif e.is_dir(follow_symlinks=False):
                if _ignorar(e.name):
                    tem = True
                elif subpastas:
                    if vazia(e.path):
                        pastas.append(e.path)
                    else:
                        tem = True
                else:
                    tem = True
            else:
                tem = True
                try:
                    if e.name.lower().endswith(".lnk"):
                        lnks.append(e.path)
                    elif e.stat().st_size == 0 and e.name not in VAZIOS_VALIDOS and not e.name.startswith("."):
                        arquivos.append(e.path)
                except OSError:
                    pass
        return not tem

    vazia(raiz)                                      # a própria pasta escolhida nunca é listada para apagar
    atalhos += _lnk_quebrados(lnks, cancelado)
    return {"pastas": sorted(pastas)[:MAX_ITENS], "arquivos": sorted(arquivos)[:MAX_ITENS], "atalhos": sorted(atalhos)[:MAX_ITENS]}


def apagar(itens, cancelado=lambda: False, progresso=lambda t, f: None):
    """itens = [(tipo, caminho)], tipo em pastas/arquivos/atalhos. -> (apagados, [problemas]). Pastas vão do fundo para cima."""
    ordem = {"arquivos": 0, "atalhos": 0, "pastas": 1}
    itens = sorted(itens, key=lambda x: (ordem[x[0]], -len(x[1]) if x[0] == "pastas" else 0))
    feitos, problemas = 0, []
    for i, (tipo, p) in enumerate(itens, 1):
        if cancelado():
            problemas.append("Cancelado: o restante não foi mexido.")
            break
        progresso(f"Apagando {i} de {len(itens)}", i / len(itens))
        try:
            if tipo == "pastas":
                os.rmdir(p)                           # o sistema recusa se entrou algo na pasta
            elif tipo == "arquivos":
                if os.path.getsize(p) != 0:
                    raise OSError("já não está vazio")
                os.remove(p)
            else:
                if p.lower().endswith(".lnk") or os.path.islink(p):
                    if os.path.islink(p) and os.path.exists(p):
                        raise OSError("já não está quebrado")
                    os.remove(p)
            feitos += 1
        except OSError as e:
            problemas.append(f"{p}: {e}")
    return feitos, problemas
