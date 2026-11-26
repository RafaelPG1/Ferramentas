"""Tradução de texto: Google (online, gratuito, sem chave) ou NLLB-200 (local, offline)."""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .linguas import LINGUAS, base, normalizar

NLLB_REPO = "JustFrederik/nllb-200-distilled-600M-ct2-int8"  # ~620 MB, licença CC-BY-NC 4.0 (uso não comercial)
NLLB_ARQUIVOS = ["model.bin", "config.json", "shared_vocabulary.*", "sentencepiece.bpe.model"]


class TraducaoErro(Exception):
    pass


def _eh_so_pontuacao(t):
    return not any(ch.isalnum() for ch in t)


def aplicar_glossario(textos, glossario):
    """Substitui termos do idioma de origem pelo termo desejado ANTES de traduzir (melhor esforço)."""
    if not glossario:
        return textos
    out = []
    for t in textos:
        for a, b in glossario:
            t = t.replace(a, b)
        out.append(t)
    return out


def carregar_glossario(caminho):
    """Linhas 'termo original=termo em português'; '#' comenta. Retorna lista ordenada do termo mais longo ao mais curto."""
    itens = []
    try:
        linhas = Path(caminho).read_text("utf-8").splitlines()
    except (FileNotFoundError, TypeError):
        return itens
    for ln in linhas:
        ln = ln.strip()
        if ln and not ln.startswith("#") and "=" in ln:
            a, b = (x.strip() for x in ln.split("=", 1))
            if a and b:
                itens.append((a, b))
    return sorted(itens, key=lambda x: -len(x[0]))


# ------------------------------------------------------------------ Google (online)
class TradutorGoogle:
    nome = "Google (online)"

    def __init__(self, origem, destino, workers=4):
        self.src = "auto" if origem is None else LINGUAS[origem][1]
        self.dst = LINGUAS[destino][1]
        self.workers = workers
        self._falhou = threading.Event()   # se uma frase falhar de vez, as demais desistem rápido
        self._trava = threading.Lock()     # o Google aceita ~5 pedidos/s: espaçamos o início de cada pedido
        self._proximo = 0.0

    def _um(self, texto):
        from deep_translator import GoogleTranslator
        ultimo = None
        for tentativa in range(5):
            if self._falhou.is_set():
                raise TraducaoErro("Tradução online interrompida após falha anterior.")
            with self._trava:
                espera = self._proximo - time.time()
                if espera > 0:
                    time.sleep(espera)
                self._proximo = time.time() + 0.3
            try:
                r = GoogleTranslator(source=self.src, target=self.dst).translate(texto)
                if r and r.strip():
                    return r.strip()
                ultimo = "resposta vazia"
            except Exception as e:
                ultimo = e
            muitos = "too many" in str(ultimo).lower() or "429" in str(ultimo)
            time.sleep(4 * 2 ** tentativa if muitos else 1.5 * (tentativa + 1))  # limite de requisições: espera mais
        self._falhou.set()
        raise TraducaoErro(f"Tradução online falhou: {ultimo}")

    def traduzir(self, textos, progresso):
        saida = [None] * len(textos)
        pendentes = [i for i, t in enumerate(textos) if not _eh_so_pontuacao(t)]
        for i, t in enumerate(textos):
            if _eh_so_pontuacao(t):
                saida[i] = t
        feitos = 0
        with ThreadPoolExecutor(self.workers) as ex:
            for i, r in zip(pendentes, ex.map(lambda k: self._um(textos[k]), pendentes)):
                saida[i] = r
                feitos += 1
                progresso("Traduzindo (online)", feitos / max(len(pendentes), 1))
        return saida


# ------------------------------------------------------------------ NLLB (local)
class TradutorNLLB:
    nome = "NLLB-200 600M (local)"

    def __init__(self, origem, destino, pasta_modelos, threads=None):
        if origem is None:
            raise TraducaoErro("O tradutor local precisa saber o idioma de origem (a detecção do Whisper é usada).")
        self.src = LINGUAS[origem][2]
        self.dst = LINGUAS[destino][2]
        self.pasta = Path(pasta_modelos)
        self.threads = threads or max(2, (os.cpu_count() or 4) // 2)
        self._tr = self._sp = None

    def _carregar(self):
        if self._tr:
            return
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        try:
            import ctranslate2
            import sentencepiece
            from huggingface_hub import snapshot_download
            caminho = snapshot_download(NLLB_REPO, cache_dir=str(self.pasta / "nllb"), allow_patterns=NLLB_ARQUIVOS)
            self._tr = ctranslate2.Translator(caminho, device="cpu", compute_type="int8", intra_threads=self.threads)
            self._sp = sentencepiece.SentencePieceProcessor(str(Path(caminho) / "sentencepiece.bpe.model"))
        except Exception as e:
            raise TraducaoErro(f"Não consegui carregar o tradutor local (na primeira vez baixa ~620 MB). Detalhe: {e}")

    def traduzir(self, textos, progresso, lote=8):
        self._carregar()
        saida = list(textos)
        idx = [i for i, t in enumerate(textos) if not _eh_so_pontuacao(t)]
        for k in range(0, len(idx), lote):
            parte = idx[k:k + lote]
            fonte = [[self.src] + self._sp.encode(textos[i], out_type=str) + ["</s>"] for i in parte]
            res = self._tr.translate_batch(fonte, target_prefix=[[self.dst]] * len(parte), beam_size=4,
                                           max_decoding_length=256)
            for i, r in zip(parte, res):
                saida[i] = self._sp.decode(r.hypotheses[0][1:]).strip()   # [0] é o token do idioma
            progresso("Traduzindo (local)", min((k + lote) / max(len(idx), 1), 1.0))
        return saida
