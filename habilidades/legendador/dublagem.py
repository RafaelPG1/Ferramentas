"""Dublagem: pega as frases traduzidas (com os tempos originais) e as vozes geradas e monta UMA trilha de áudio
sincronizada com o vídeo, pronta para o FFmpeg trocar pela fala original.

Sincronia: cada frase começa quando a original começava. Se a voz traduzida é mais longa que o tempo disponível
(até o início da próxima fala), ela é ACELERADA (limite --vel-max, padrão 1,5x, para continuar inteligível).
Se mesmo assim não couber, ela invade o silêncio seguinte e empurra as próximas falas um pouco (o atraso máximo
é informado no fim). Nunca há duas vozes sobrepostas.
"""
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np

TAXA = 24000  # Hz da trilha de dublagem (mono)


class DublagemErro(Exception):
    """Erro com mensagem pronta para o usuário."""


def decodificar(ffmpeg, arquivo):
    """Qualquer áudio (mp3 do Edge, wav do Piper...) -> float32 mono TAXA Hz."""
    if str(arquivo).lower().endswith(".wav"):          # caminho rápido (Kokoro): sem abrir um FFmpeg por frase
        try:
            with wave.open(str(arquivo)) as w:
                if w.getframerate() == TAXA and w.getnchannels() == 1 and w.getsampwidth() == 2:
                    return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        except (wave.Error, EOFError):
            pass                                        # formato diferente: cai no FFmpeg
    p = subprocess.run([ffmpeg, "-v", "error", "-i", str(arquivo), "-f", "f32le", "-ac", "1", "-ar", str(TAXA), "-"],
                       capture_output=True)
    if p.returncode != 0 or not p.stdout:
        raise DublagemErro(f"Não consegui ler o áudio gerado ({arquivo}): " + p.stderr.decode("utf-8", "replace")[-300:])
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def aparar_silencio(a, limiar=0.004, margem=0.03):
    """Tira o silêncio do começo/fim (as vozes costumam trazer 0,1–0,3 s) para a fala cair no tempo certo."""
    forte = np.flatnonzero(np.abs(a) > limiar)
    if forte.size == 0:
        return a
    m = int(margem * TAXA)
    return a[max(forte[0] - m, 0): forte[-1] + m + 1]


def acelerar(ffmpeg, a, vel):
    """Acelera sem mudar o tom (filtro atempo do FFmpeg)."""
    p = subprocess.run([ffmpeg, "-v", "error", "-f", "f32le", "-ar", str(TAXA), "-ac", "1", "-i", "-",
                        "-filter:a", f"atempo={vel:.4f}", "-f", "f32le", "-ar", str(TAXA), "-ac", "1", "-"],
                       input=a.tobytes(), capture_output=True)
    if p.returncode != 0 or not p.stdout:
        raise DublagemErro("Falha ao ajustar a velocidade da voz: " + p.stderr.decode("utf-8", "replace")[-300:])
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def mudar_tom(ffmpeg, a, fator):
    """Muda o tom (e o timbre) SEM mudar a duração: fator > 1 deixa a voz mais aguda, < 1 mais grave.
    Reamostra (muda tom e duração) e depois corrige a duração com atempo."""
    filtro = f"asetrate={TAXA * fator:.0f},aresample={TAXA},atempo={1 / fator:.5f}"
    p = subprocess.run([ffmpeg, "-v", "error", "-f", "f32le", "-ar", str(TAXA), "-ac", "1", "-i", "-",
                        "-filter:a", filtro, "-f", "f32le", "-ar", str(TAXA), "-ac", "1", "-"],
                       input=a.tobytes(), capture_output=True)
    if p.returncode != 0 or not p.stdout:
        raise DublagemErro("Falha ao ajustar o tom da voz: " + p.stderr.decode("utf-8", "replace")[-300:])
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def agendar(ini, fim, duracoes, total, vel_max=1.5, folga=0.15):
    """Decide onde cada voz começa e com que velocidade.
    ini/fim: tempos originais de cada frase; duracoes: duração (s) da voz de cada frase, ou None se não há voz;
    total: duração do vídeo. Retorna lista (mesmo tamanho) de {'inicio','vel','dur'} ou None."""
    n = len(ini)
    plano = [None] * n
    cursor = 0.0
    validos = [i for i in range(n) if duracoes[i]]
    for k, i in enumerate(validos):
        d = duracoes[i]
        inicio = max(ini[i], cursor)
        prox = ini[validos[k + 1]] if k + 1 < len(validos) else total
        janela = max(prox - inicio - folga, fim[i] - inicio, 0.3)   # tempo que dá para usar sem invadir a próxima fala
        vel = min(max(d / janela, 1.0), vel_max)
        if vel < 1.04:
            vel = 1.0                                               # diferença imperceptível: não mexe
        dur = d / vel
        if inicio + dur > total:                                    # não deixa passar do fim do vídeo
            vel = min(max(d / max(total - inicio, 0.3), vel), 2.0)
            dur = d / vel
        plano[i] = {"inicio": inicio, "vel": vel, "dur": dur}
        cursor = inicio + dur + folga
    return plano


def montar_trilha(ffmpeg, ini, fim, arquivos, total, vel_max, progresso, rotulo="Montando a dublagem", tons=None):
    """arquivos: Path|None por frase. tons: fator de tom por frase (None/1.0 = sem mudar), usado para dar uma voz
    diferente a cada falante. Retorna (trilha float32, estatísticas)."""
    n = len(ini)
    clipes = [None] * n
    # decodifica em paralelo (cada mp3 do Edge abre um FFmpeg; em série isso custa minutos por hora de vídeo)
    with ThreadPoolExecutor(max_workers=6) as pool:
        brutos = list(pool.map(lambda a: None if a is None else decodificar(ffmpeg, a), arquivos))
    for i, a in enumerate(arquivos):
        if a is not None:
            c = aparar_silencio(brutos[i])
            if c.size and tons and tons[i] and abs(tons[i] - 1.0) > 0.01:
                c = mudar_tom(ffmpeg, c, tons[i])
            clipes[i] = c if c.size else None
        progresso(rotulo, 0.4 * (i + 1) / n)
    duracoes = [c.size / TAXA if c is not None else None for c in clipes]
    plano = agendar(ini, fim, duracoes, total, vel_max)

    trilha = np.zeros(int(total * TAXA) + TAXA, dtype=np.float32)
    stats = {"falas": 0, "aceleradas": 0, "vel_max": 1.0, "atraso_max": 0.0, "cortadas": 0}
    fade = int(0.01 * TAXA)
    with ThreadPoolExecutor(max_workers=6) as pool:                   # acelera em paralelo só quem precisa
        rapidos = list(pool.map(lambda i: acelerar(ffmpeg, clipes[i], plano[i]["vel"])
                                if plano[i] is not None and plano[i]["vel"] > 1.0 else None, range(n)))
    for i, p in enumerate(plano):
        progresso(rotulo, 0.4 + 0.6 * (i + 1) / n)
        if p is None:
            continue
        c = clipes[i]
        if rapidos[i] is not None:
            c = rapidos[i]
            stats["aceleradas"] += 1
        if c.size > 2 * fade:                                      # microfade: evita estalos nas emendas
            c[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
            c[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
        pos = int(p["inicio"] * TAXA)
        fim_pos = min(pos + c.size, trilha.size)
        if fim_pos - pos < c.size:
            stats["cortadas"] += 1
        trilha[pos:fim_pos] += c[:fim_pos - pos]
        stats["falas"] += 1
        stats["vel_max"] = max(stats["vel_max"], p["vel"])
        stats["atraso_max"] = max(stats["atraso_max"], p["inicio"] - ini[i])
    if stats["falas"] == 0:
        raise DublagemErro("Nenhuma voz foi gerada: não há o que dublar.")
    trilha = trilha[:int(total * TAXA)]
    pico = float(np.max(np.abs(trilha)))
    if pico > 0:
        trilha *= 0.9 / pico                                       # volume confortável e sem estourar
    return trilha, stats


def salvar_wav(trilha, caminho):
    pcm = (np.clip(trilha, -1, 1) * 32767).astype("<i2")
    with wave.open(str(caminho), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes(pcm.tobytes())
