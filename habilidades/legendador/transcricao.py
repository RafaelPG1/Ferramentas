"""Transcrição com faster-whisper (CTranslate2), rodando na CPU em int8."""
import gc
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

# Se faltar memória com o modelo pedido, tenta estes (do mais pesado ao mais leve).
ORDEM_MODELOS = ["large-v3", "medium", "turbo", "small", "base", "tiny"]


class TranscricaoErro(Exception):
    pass


def _faltou_memoria(e):
    t = str(e).lower()
    return isinstance(e, MemoryError) or "alloc" in t or "memory" in t


def _ram_livre_gb():
    """RAM física livre em GB (só Windows; None se não der para medir)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        class _Mem(ctypes.Structure):
            _fields_ = [("len", ctypes.c_ulong), ("carga", ctypes.c_ulong)] + \
                       [(n, ctypes.c_ulonglong) for n in
                        ("total", "livre", "pag_total", "pag_livre", "virt_total", "virt_livre", "virt_ext")]
        m = _Mem()
        m.len = ctypes.sizeof(_Mem)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.livre / 1024 ** 3
    except Exception:
        return None


def _modelos_para_tentar(modelo):
    """O pedido primeiro; depois os mais leves que ele."""
    if modelo not in ORDEM_MODELOS:
        return [modelo]  # nome personalizado/caminho: sem fallback
    i = ORDEM_MODELOS.index(modelo)
    mais_leves = [m for m in ORDEM_MODELOS[i + 1:] if m != "turbo" or modelo == "large-v3"]
    return [modelo] + mais_leves


# ajustes de velocidade (main.py muda estes valores com --rapido): beam 1 = busca "gulosa", bem mais rápida
beam_size = 5
com_palavras = True       # tempo por palavra: só serve para separar falantes
prompt_inicial = ""       # nomes/termos que ajudam o Whisper a acertar a grafia (main.py preenche)
groq_modelo = "whisper-large-v3"


def transcrever(audio, duracao, modelo, idioma, pasta_modelos, progresso, threads=None):
    """audio: float32 mono 16 kHz. idioma: código Whisper ('en', 'zh'...) ou None para detectar.
    Retorna (idioma_detectado, probabilidade, lista de {"ini","fim","texto"})."""
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise TranscricaoErro("faster-whisper não instalado. Rode: pip install -r requirements.txt")

    if threads is None:
        threads = max(2, (os.cpu_count() or 4) // 2)  # núcleos físicos costumam render melhor que threads lógicas

    ultimo_erro = None
    candidatos = _modelos_para_tentar(modelo)
    for n, nome in enumerate(candidatos):
        # no 1º modelo, tenta também com poucas threads (cada thread aloca buffers próprios)
        for th in ([threads, 2] if n == 0 and threads > 2 else [threads if n == 0 else 2]):
            m = None
            try:
                m = WhisperModel(nome, device="cpu", compute_type="int8", cpu_threads=th,
                                 download_root=str(Path(pasta_modelos) / "whisper"))
                if nome != modelo:
                    _avisar(progresso, f"AVISO: sem memória para '{modelo}'; usando '{nome}' (qualidade um pouco menor).")
                return _transcrever_com(m, audio, duracao, idioma, progresso)
            except TranscricaoErro:
                raise
            except Exception as e:
                ultimo_erro = e
                if not _faltou_memoria(e):
                    raise TranscricaoErro(
                        f"Não consegui carregar o modelo '{nome}'. Na primeira vez ele é baixado: precisa de internet "
                        f"e espaço em disco. Detalhe: {e}")
                _avisar(progresso, f"Memória insuficiente com '{nome}' ({th} threads). Tentando uma opção mais leve...")
            finally:
                del m
                gc.collect()

    livre = _ram_livre_gb()
    extra = f" RAM livre agora: {livre:.1f} GB." if livre is not None else ""
    raise TranscricaoErro(
        f"Faltou memória mesmo com os modelos menores ({', '.join(candidatos)}).{extra} Feche navegador e outros "
        f"programas pesados e tente de novo; confira se o Python é de 64 bits e se a memória virtual do Windows "
        f"está em 'gerenciada pelo sistema' (e se há espaço livre no disco C:). Detalhe: {ultimo_erro}")


def _avisar(progresso, msg):
    fim = getattr(progresso, "fim", None)
    if callable(fim):
        fim()  # termina a linha de progresso antes de imprimir
    print(msg, flush=True)


def _transcrever_com(m, audio, duracao, idioma, progresso):
    seg_iter, info = m.transcribe(
        audio, language=idioma, task="transcribe", beam_size=beam_size,
        word_timestamps=com_palavras,                     # deixa início/fim dos trechos mais precisos
        vad_filter=True, vad_parameters={"min_silence_duration_ms": 500, "threshold": 0.3},  # 0.3: pega fala baixa/com música
        no_speech_threshold=0.85,                 # padrão 0.6 descartava fala real sob música/ruído
        initial_prompt=prompt_inicial or None,    # nomes próprios: o Whisper tende a escrever como no prompt
        condition_on_previous_text=False,         # evita repetições em cadeia
        hallucination_silence_threshold=2.0)      # corta "alucinações" em trechos de silêncio

    total = duracao or info.duration or 1.0
    segs, recentes = [], []
    for s in seg_iter:
        texto = (s.text or "").strip()
        progresso("Transcrevendo", min(float(s.end) / total, 1.0))
        if not texto:
            continue
        if s.no_speech_prob > 0.8 and s.avg_logprob < -1.0:
            continue                               # provavelmente ruído/música
        if recentes[-4:] == [texto] * 4:
            continue                               # mesma frase 5x seguidas: laço do modelo (3x pode ser fala real)
        recentes.append(texto)
        palavras = [[round(float(w.start), 3), round(float(w.end), 3), w.word] for w in (s.words or [])]
        segs.append({"ini": round(float(s.start), 3), "fim": round(float(s.end), 3), "texto": texto,
                     "palavras": palavras})          # tempo por palavra: usado para separar falantes
    if not segs:
        raise TranscricaoErro("Nenhuma fala foi detectada no vídeo.")
    return info.language, float(info.language_probability), segs


# ----------------------------------------------------------------------------- nuvem (Groq): Whisper large-v3 em GPU
# Chave: variável de ambiente GROQ_API_KEY (nunca vai para arquivo nem para o log). Plano gratuito: ~2 h de áudio por
# hora e 8 h por dia; acima disso o Groq responde 429 e esperamos o tempo que ele pedir.
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
_NOMES_LINGUAS = {"english": "en", "portuguese": "pt", "spanish": "es", "french": "fr", "german": "de", "italian": "it",
                  "japanese": "ja", "korean": "ko", "chinese": "zh", "russian": "ru", "arabic": "ar", "hindi": "hi",
                  "turkish": "tr", "dutch": "nl", "polish": "pl", "indonesian": "id", "vietnamese": "vi",
                  "thai": "th", "ukrainian": "uk"}
_dormir = time.sleep                                   # trocável nos testes


def _cortes(audio, alvo=420.0, janela=8.0, sr=16000):
    """Pontos de corte (em amostras) a cada ~'alvo' s, cada um no instante mais silencioso dentro de ±'janela' s,
    para não partir uma palavra no meio. Inclui 0 e o fim."""
    pontos, passo = [0], int(0.1 * sr)
    k = 1
    while k * alvo * sr < len(audio) - (alvo / 2) * sr:
        centro = int(k * alvo * sr)
        a, b = max(centro - int(janela * sr), pontos[-1] + passo), min(centro + int(janela * sr), len(audio))
        quadros = (b - a) // passo
        if quadros > 1:
            x = audio[a:a + quadros * passo].reshape(quadros, passo)
            centro = a + int(np.argmin(np.sqrt((x ** 2).mean(axis=1)))) * passo + passo // 2
        pontos.append(centro)
        k += 1
    pontos.append(len(audio))
    return pontos


def _flac(audio):
    from video import achar_ffmpeg
    p = subprocess.run([achar_ffmpeg(), "-v", "error", "-f", "f32le", "-ar", "16000", "-ac", "1", "-i", "-",
                        "-c:a", "flac", "-f", "flac", "-"], input=audio.astype(np.float32).tobytes(),
                       capture_output=True)
    if p.returncode != 0 or not p.stdout:
        raise TranscricaoErro("Não consegui preparar o áudio para enviar: " + p.stderr.decode("utf-8", "replace")[-300:])
    return p.stdout


def _enviar_groq(chave, flac, idioma, progresso, rotulo):
    import requests
    dados = {"model": groq_modelo, "response_format": "verbose_json", "temperature": "0",
             "timestamp_granularities[]": "segment"}
    if idioma:
        dados["language"] = idioma
    if prompt_inicial:
        dados["prompt"] = prompt_inicial[:600]
    for tentativa in range(10):
        try:
            r = requests.post(GROQ_URL, headers={"Authorization": f"Bearer {chave}"}, data=dados,
                              files={"file": ("audio.flac", flac, "audio/flac")}, timeout=600)
        except requests.RequestException as e:
            espera, motivo = 5 * (tentativa + 1), f"falha de rede ({type(e).__name__})"
        else:
            if r.status_code == 200:
                return r.json()
            if r.status_code in (401, 403):
                raise TranscricaoErro("O Groq recusou a chave (GROQ_API_KEY). Confira se ela está certa e ativa.")
            if r.status_code not in (429, 500, 502, 503, 504):
                raise TranscricaoErro(f"Groq respondeu {r.status_code}: {r.text[:300]}")
            try:
                espera = min(float(r.headers.get("retry-after", 0)) or 5 * (tentativa + 1), 3700.0)
            except ValueError:
                espera = 5 * (tentativa + 1)
            motivo = "limite do plano gratuito" if r.status_code == 429 else f"servidor ocupado ({r.status_code})"
        _avisar(progresso, f"Groq: {motivo}; esperando {espera / 60:.1f} min e tentando de novo...")
        fim = time.time() + espera
        while time.time() < fim:
            progresso(rotulo, 0.0)                         # deixa o botão Cancelar funcionar durante a espera
            _dormir(min(1.0, max(fim - time.time(), 0)))
    raise TranscricaoErro("O Groq não respondeu depois de várias tentativas. Tente de novo mais tarde.")


def transcrever_groq(audio, duracao, modelo, idioma, pasta_modelos, progresso, threads=None):
    """Mesma interface de transcrever(), mas manda o áudio (em pedaços de ~7 min, FLAC (cabe nos 25 MB do plano gratuito)) ao Groq."""
    chave = os.environ.get("GROQ_API_KEY", "").strip()
    if not chave:
        raise TranscricaoErro("Falta a chave do Groq. Crie uma (grátis) em console.groq.com e defina a variável de "
                              "ambiente GROQ_API_KEY (no Windows: setx GROQ_API_KEY \"sua_chave\", depois feche e "
                              "abra o terminal). Ou use --asr local.")
    total = duracao or len(audio) / 16000 or 1.0
    pontos = _cortes(audio)
    segs, recentes, lingua = [], [], idioma
    rotulo = "Transcrevendo (nuvem)"
    for i in range(len(pontos) - 1):
        ini = pontos[i] / 16000
        flac = _flac(audio[pontos[i]:pontos[i + 1]])
        if len(flac) > 24_500_000:                         # limite do plano gratuito: 25 MB por arquivo
            raise TranscricaoErro("Um pedaço de áudio passou de 25 MB (áudio muito ruidoso?). Use --asr local.")
        js = _enviar_groq(chave, flac, lingua, progresso, rotulo)
        if lingua is None:
            nome = str(js.get("language", "")).lower()
            lingua = _NOMES_LINGUAS.get(nome) or (nome if len(nome) == 2 else None)
            if lingua is None:
                raise TranscricaoErro(f"O Groq detectou o idioma '{nome}' e eu não sei o código. Use --origem.")
        for s in js.get("segments", []):
            texto = (s.get("text") or "").strip()
            if not texto or (s.get("no_speech_prob", 0) > 0.8 and s.get("avg_logprob", 0) < -1.0):
                continue
            if recentes[-4:] == [texto] * 4:
                continue
            recentes.append(texto)
            segs.append({"ini": round(ini + float(s["start"]), 3), "fim": round(ini + float(s["end"]), 3),
                         "texto": texto, "palavras": []})
        progresso(rotulo, min(pontos[i + 1] / 16000 / total, 1.0))
    if not segs:
        raise TranscricaoErro("Nenhuma fala foi detectada no vídeo.")
    return lingua, 1.0, segs