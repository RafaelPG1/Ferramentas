"""Mostra buracos (> 3 s) sem fala transcrita, com o volume (rms) de cada um, para você ouvir e conferir.
Uso: python lacunas.py video.mp4 caminho\\transcricao.json
rms alto = tem som (pode ser fala perdida OU música/efeito): ouça o trecho para decidir."""
import json
import sys

import numpy as np

import video as V

a = V.extrair_audio(V.achar_ffmpeg(), sys.argv[1])
segs = json.load(open(sys.argv[2], encoding="utf-8"))["segmentos"]
b = [0.0] + [x for s in segs for x in (s["ini"], s["fim"])] + [len(a) / 16000]
for g0, g1 in zip(b[0::2], b[1::2]):
    if g1 - g0 > 3:
        c = a[int(g0 * 16000):int(g1 * 16000)]
        print(f"{g0:7.1f}s -> {g1:7.1f}s  ({g1 - g0:.0f}s)  rms={np.sqrt((c ** 2).mean()):.3f}")