"""Ajustes em legendas .srt e .vtt: atrasar/adiantar, converter, juntar e dividir. Sem Qt, só texto."""
import os
import re
from dataclasses import dataclass


@dataclass
class Fala:
    ini: float          # segundos
    fim: float
    texto: str


_TEMPO = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})")


def _seg(m):
    h, mi, s, ms = int(m.group(1) or 0), int(m.group(2)), int(m.group(3)), int(m.group(4).ljust(3, "0"))
    return h * 3600 + mi * 60 + s + ms / 1000


def ler(texto):
    """.srt ou .vtt -> [Fala]. Ignora o cabeçalho WEBVTT, NOTE e STYLE. Levanta ValueError se não achar nenhuma legenda."""
    texto = texto.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    falas = []
    for bloco in re.split(r"\n[ \t]*\n", texto.strip()):
        linhas = bloco.split("\n")
        i = next((k for k, l in enumerate(linhas) if "-->" in l), None)
        if i is None:
            continue
        tempos = _TEMPO.findall(linhas[i])
        marcas = [m for m in _TEMPO.finditer(linhas[i])]
        if len(marcas) < 2:
            continue
        falas.append(Fala(_seg(marcas[0]), _seg(marcas[1]), "\n".join(linhas[i + 1:]).strip("\n")))
    if not falas:
        raise ValueError("Não encontrei legendas neste arquivo (esperava .srt ou .vtt).")
    return falas


def _fmt(s, sep):
    ms = int(round(max(0.0, s) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def escrever_srt(falas):
    return "\n".join(f"{n}\n{_fmt(f.ini, ',')} --> {_fmt(f.fim, ',')}\n{f.texto}\n" for n, f in enumerate(falas, 1))


def escrever_vtt(falas):
    return "WEBVTT\n\n" + "\n".join(f"{_fmt(f.ini, '.')} --> {_fmt(f.fim, '.')}\n{f.texto}\n" for f in falas)


def escrever(falas, formato):
    return escrever_vtt(falas) if formato == "vtt" else escrever_srt(falas)


def deslocar(falas, segundos):
    """Soma `segundos` (pode ser negativo) a todos os tempos. Quem ficaria inteiro antes do 0 some; quem cruza o 0 é cortado em 0.
    -> (falas, quantas_sumiram)"""
    novas, sumiram = [], 0
    for f in falas:
        ini, fim = f.ini + segundos, f.fim + segundos
        if fim <= 0:
            sumiram += 1
            continue
        novas.append(Fala(max(0.0, ini), fim, f.texto))
    return novas, sumiram


def juntar(listas, intervalo=0.0):
    """Põe uma legenda depois da outra: a 2ª começa quando a 1ª termina (+ `intervalo`), e assim por diante."""
    saida, base = [], 0.0
    for falas in listas:
        saida += [Fala(f.ini + base, f.fim + base, f.texto) for f in falas]
        base = max(f.fim for f in saida) + intervalo if saida else base
    return saida


def dividir(falas, t):
    """Parte em duas no tempo `t`. A 2ª recomeça do 0. Uma fala que cruza `t` aparece nas duas, cortada. -> (antes, depois)"""
    antes = [Fala(f.ini, min(f.fim, t), f.texto) for f in falas if f.ini < t]
    depois = [Fala(max(f.ini, t) - t, f.fim - t, f.texto) for f in falas if f.fim > t]
    return antes, depois


def ler_arquivo(caminho):
    """-> (falas, formato 'srt'|'vtt'). Aceita UTF-8 (com ou sem BOM) e Windows antigo (cp1252)."""
    dados = open(caminho, "rb").read()
    try:
        txt = dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        txt = dados.decode("cp1252", errors="replace")
    return ler(txt), ("vtt" if txt.lstrip("﻿").lstrip().startswith("WEBVTT") else "srt")


def nome_livre(caminho_base, sufixo, ext):
    """Ao lado do original, sem nunca sobrescrever: nome.ajustado.srt, nome.ajustado (1).srt…"""
    base = os.path.splitext(caminho_base)[0] + sufixo
    p, n = f"{base}.{ext}", 1
    while os.path.exists(p):
        p, n = f"{base} ({n}).{ext}", n + 1
    return p


def salvar(caminho, falas, formato):
    with open(caminho, "w", encoding="utf-8", newline="\n") as f:
        f.write(escrever(falas, formato))
