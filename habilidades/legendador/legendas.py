"""Montagem de legendas: segmentos do Whisper -> frases -> blocos SRT bem formatados.

Ideia central: traduzimos FRASES (não pedaços soltos do Whisper), porque o contexto melhora a tradução.
Depois a frase traduzida é redividida em blocos de legenda, e o tempo é distribuído
proporcionalmente ao tamanho de cada bloco dentro do intervalo em que a frase foi falada.
"""
import math

FIM_FRASE = ".!?…。！？"
FECHAMENTOS = "\"'”’»)]"
PONTUACAO_CORTE = ",;:.!?…，。！？、；："


def termina_frase(texto):
    t = texto.rstrip().rstrip(FECHAMENTOS)
    return bool(t) and t[-1] in FIM_FRASE


def agrupar_frases(segs, sem_espaco=False, lacuna_max=1.2, dur_max=12.0, chars_max=350):
    """Junta segmentos consecutivos que formam uma mesma frase.
    segs: lista de {"ini","fim","texto"}. Só junta se a frase anterior não terminou,
    a pausa é curta e o resultado não fica longo demais."""
    grupos, atual = [], None
    for s in segs:
        txt = s["texto"].strip()
        if not txt:
            continue
        if atual is not None:
            junta = (not termina_frase(atual["texto"])
                     and s["ini"] - atual["fim"] < lacuna_max
                     and s["fim"] - atual["ini"] <= dur_max
                     and len(atual["texto"]) + len(txt) <= chars_max
                     and atual.get("falante") == s.get("falante"))      # nunca junta falas de pessoas diferentes
            if junta:
                atual["texto"] += ("" if sem_espaco else " ") + txt
                atual["fim"] = s["fim"]
                if "palavras" in atual:
                    if s.get("palavras"):
                        atual["palavras"] = atual["palavras"] + s["palavras"]
                    else:
                        del atual["palavras"]                       # falta tempo de palavra num trecho: não dá p/ usar
                continue
            grupos.append(atual)
        atual = {"ini": s["ini"], "fim": s["fim"], "texto": txt}
        if "falante" in s:
            atual["falante"] = s["falante"]
        if s.get("palavras"):
            atual["palavras"] = list(s["palavras"])
    if atual:
        grupos.append(atual)
    return grupos


def dividir_texto(texto, n, sem_espaco=False):
    """Divide o texto em n partes de tamanho parecido, preferindo cortar depois de pontuação."""
    unidades = list(texto) if sem_espaco else texto.split()
    sep = "" if sem_espaco else " "
    n = min(n, len(unidades))
    if n <= 1:
        return [texto]
    acum, t = [], 0
    for u in unidades:
        t += len(u) + (0 if sem_espaco else 1)
        acum.append(t)
    total = acum[-1]
    partes, inicio = [], 0
    for i in range(1, n):
        alvo = total * i / n
        melhor, melhor_score = None, None
        for c in range(inicio + 1, len(unidades) - (n - i) + 1):
            score = abs(acum[c - 1] - alvo) - (8 if unidades[c - 1][-1] in PONTUACAO_CORTE else 0)
            if melhor_score is None or score < melhor_score:
                melhor, melhor_score = c, score
        partes.append(sep.join(unidades[inicio:melhor]))
        inicio = melhor
    partes.append(sep.join(unidades[inicio:]))
    return partes


def quebrar_linhas(texto, max_linha, sem_espaco=False):
    """Uma linha se couber; senão duas linhas equilibradas."""
    if len(texto) <= max_linha:
        return texto
    return "\n".join(dividir_texto(texto, 2, sem_espaco))


def _tempos_por_palavra(texto, partes, palavras, sem_espaco):
    """Para cada parte do texto, (início, fim) REAIS: início da 1ª palavra e fim da última palavra daquela parte.
    Só funciona se as palavras reconstroem exatamente o texto; senão devolve None (usa-se a proporção)."""
    toks = [(p[0], p[1], p[2].strip()) for p in palavras if p[2].strip()]
    sep = "" if sem_espaco else " "
    if not toks or sep.join(t[2] for t in toks) != texto:
        return None
    ini_c, fim_c, pos = [], [], 0                       # onde cada palavra começa/termina (em caracteres)
    for t in toks:
        ini_c.append(pos)
        pos += len(t[2])
        fim_c.append(pos)
        pos += len(sep)
    tempos, cursor = [], 0
    for p in partes:
        a, b = cursor, cursor + len(p)
        i = next((k for k, f in enumerate(fim_c) if f > a), None)
        j = next((k for k in range(len(toks) - 1, -1, -1) if ini_c[k] < b), None)
        if i is None or j is None or j < i:
            return None
        tempos.append((toks[i][0], toks[j][1]))
        cursor = b + len(sep)
    return tempos


def frase_para_blocos(texto, ini, fim, max_chars=84, max_dur=7.0, sem_espaco=False, palavras=None):
    """Transforma uma frase falada entre ini e fim em 1 ou mais blocos de legenda (até 2 linhas cada).
    Com 'palavras' ([[ini, fim, texto], ...]) cada bloco começa quando sua 1ª palavra é falada (tempo real);
    sem elas, o tempo é repartido proporcionalmente ao tamanho do texto (aproximado)."""
    texto = texto.strip() if sem_espaco else " ".join(texto.split())
    if not texto:
        return []
    dur = max(fim - ini, 0.2)
    n = max(math.ceil(len(texto) / max_chars), math.ceil(dur / max_dur), 1)
    partes = dividir_texto(texto, n, sem_espaco)
    reais = _tempos_por_palavra(texto, partes, palavras, sem_espaco) if palavras else None
    if reais:
        return [{"ini": a, "fim": b, "texto": quebrar_linhas(p, max_chars // 2, sem_espaco)}
                for p, (a, b) in zip(partes, reais)]
    total = sum(len(p) for p in partes) or 1
    blocos, t = [], ini
    for p in partes:
        d = dur * len(p) / total
        blocos.append({"ini": t, "fim": t + d, "texto": quebrar_linhas(p, max_chars // 2, sem_espaco)})
        t += d
    return blocos


def ajustar_tempos(blocos, min_dur=1.0, cps=20.0, max_dur=8.0, folga=0.04):
    """Garante leitura confortável sem sobrepor blocos: estende blocos curtos quando há espaço
    antes do próximo e corta sobreposições."""
    for i, b in enumerate(blocos):
        prox = blocos[i + 1]["ini"] if i + 1 < len(blocos) else float("inf")
        chars = len(b["texto"].replace("\n", " "))
        necessario = min(max(min_dur, chars / cps), max_dur)
        if b["fim"] - b["ini"] < necessario:
            b["fim"] = min(b["ini"] + necessario, prox - folga)
        if b["fim"] > prox - folga:
            b["fim"] = prox - folga
        if b["fim"] <= b["ini"]:
            b["fim"] = b["ini"] + 0.1
    for a, b in zip(blocos, blocos[1:]):  # segurança final: nunca sobrepor
        if b["ini"] < a["fim"]:
            b["ini"] = a["fim"]
            if b["fim"] <= b["ini"]:
                b["fim"] = b["ini"] + 0.1
    return blocos


def montar_blocos(frases, sem_espaco=False, max_chars=None):
    """frases: lista de {"ini","fim","texto"} (já no idioma final) -> blocos prontos para SRT.
    max_chars = tamanho máximo de um bloco (2 linhas); padrão 84 (40 em chinês/japonês...)."""
    max_chars = max_chars or (40 if sem_espaco else 84)
    blocos = []
    for f in frases:
        blocos += frase_para_blocos(f["texto"], f["ini"], f["fim"], max_chars=max_chars, sem_espaco=sem_espaco,
                                    palavras=f.get("palavras"))
    return ajustar_tempos(blocos)


def tempo_srt(t):
    ms = int(round(max(t, 0.0) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def escrever_srt(blocos, caminho):
    linhas = []
    for i, b in enumerate(blocos, 1):
        linhas += [str(i), f"{tempo_srt(b['ini'])} --> {tempo_srt(b['fim'])}", b["texto"], ""]
    caminho.write_text("\n".join(linhas), encoding="utf-8")
