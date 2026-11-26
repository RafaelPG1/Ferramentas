"""Ditado por voz LOCAL: grava do microfone e transcreve com o Whisper que já está instalado. O áudio não sai do computador. Sem Qt."""
import threading

from . import legendador

TAXA = 16000
_cache = {}                        # modelo carregado fica na memória: a 2ª frase não paga o tempo de carga
_trava = threading.Lock()


class DitadoErro(Exception):
    pass


class Gravador:
    """start() começa a gravar; stop() devolve o áudio (float32 mono 16 kHz)."""

    def __init__(self, fabrica=None):
        self._fabrica, self._blocos, self._fluxo = fabrica, [], None

    def start(self):
        try:
            import sounddevice as sd
        except (ImportError, OSError):
            raise DitadoErro("Falta o pacote sounddevice. Rode: pip install sounddevice")
        self._blocos = []
        try:
            self._fluxo = (self._fabrica or sd.InputStream)(samplerate=TAXA, channels=1, dtype="float32", callback=lambda d, *a: self._blocos.append(d.copy()))
            self._fluxo.start()
        except Exception as e:
            raise DitadoErro(f"Não consegui abrir o microfone: {e}")

    def stop(self):
        if self._fluxo:
            self._fluxo.stop()
            self._fluxo.close()
            self._fluxo = None
        import numpy as np
        return np.concatenate(self._blocos).reshape(-1) if self._blocos else np.zeros(0, dtype="float32")


def _modelo(nome, fabrica=None):
    with _trava:
        if nome not in _cache:
            if fabrica is None:
                if not legendador._tem_whisper(nome):
                    raise DitadoErro(f"O modelo Whisper '{nome}' não está instalado. Instale na página Instalação (nada é baixado sem você pedir).")
                from faster_whisper import WhisperModel
                fabrica = lambda n: WhisperModel(n, device="cpu", compute_type="int8", download_root=str(legendador.RAIZ / "modelos" / "whisper"),
                                                 local_files_only=True)
            _cache[nome] = fabrica(nome)
        return _cache[nome]


def transcrever(audio, modelo="small", idioma="pt", fabrica=None):
    """Texto do áudio (float32 mono 16 kHz). idioma: código Whisper ('pt', 'en'...) ou None para detectar."""
    if len(audio) < TAXA * 0.4:
        raise DitadoErro("Não ouvi nada. Fale mais perto do microfone e segure um pouco mais.")
    segs, _ = _modelo(modelo, fabrica).transcribe(audio, language=idioma or None, vad_filter=True, beam_size=1)
    texto = " ".join(s.text.strip() for s in segs).strip()
    if not texto:
        raise DitadoErro("Não entendi nenhuma fala.")
    return texto


def codigo_whisper(idioma):
    """'pt-BR' -> 'pt'; '' -> None (o Whisper detecta sozinho)."""
    if not idioma:
        return None
    c = legendador.linguas.LINGUAS[idioma][1].split("-")[0]
    return "he" if c == "iw" else c
