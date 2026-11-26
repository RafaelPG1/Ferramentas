"""Transcrição com faster-whisper (CTranslate2), rodando na CPU em int8."""
import gc
import os
import sys
from pathlib import Path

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
        audio, language=idioma, task="transcribe", beam_size=5,
        word_timestamps=True,                     # deixa início/fim dos trechos mais precisos
        vad_filter=True, vad_parameters={"min_silence_duration_ms": 500},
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
        if recentes[-2:] == [texto, texto]:
            continue                               # mesma frase repetida 3x seguidas: laço do modelo
        recentes.append(texto)
        palavras = [[round(float(w.start), 3), round(float(w.end), 3), w.word] for w in (s.words or [])]
        segs.append({"ini": round(float(s.start), 3), "fim": round(float(s.end), 3), "texto": texto,
                     "palavras": palavras})          # tempo por palavra: usado para separar falantes
    if not segs:
        raise TranscricaoErro("Nenhuma fala foi detectada no vídeo.")
    return info.language, float(info.language_probability), segs
