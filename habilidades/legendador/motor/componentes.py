"""O que o motor precisa para funcionar: pacotes, FFmpeg e modelos. Plano com tamanhos, checagem de presença e download.

Nada aqui baixa por conta própria: `baixar()` só é chamada pelo comando 'instalar' (que a Lumi só roda depois de
mostrar o tamanho e receber autorização na tela).
"""
import importlib.util
import json
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import linguas, traducao, vozes

# Whisper (faster-whisper): repositório de cada tamanho e tamanho aproximado do download (ESTIMADO; o valor real é
# consultado no Hugging Face quando há internet, no momento de pedir autorização).
REPOS_WHISPER = {
    "tiny": "Systran/faster-whisper-tiny", "base": "Systran/faster-whisper-base",
    "small": "Systran/faster-whisper-small", "medium": "Systran/faster-whisper-medium",
    "large-v3": "Systran/faster-whisper-large-v3", "turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}
MB_WHISPER = {"tiny": 75, "base": 145, "small": 484, "medium": 1530, "large-v3": 3090, "turbo": 1620}
PACOTES_ONLINE = {"deep_translator", "edge_tts"}      # só do modo online; fora do requirements padrão
PACOTES_KOKORO = {"kokoro_onnx"}                      # só da voz Kokoro (opcional); fora do requirements padrão
MB_NLLB = 620                 # (comentário do próprio traducao.py)
MB_PIPER = 65                 # voz de qualidade média; estimado
MB_DIARIZACAO = 46.6          # MEDIDO: modelo de voz 39,6 MB + segmentação 7,0 MB (GitHub k2-fsa/sherpa-onnx)


@dataclass
class Componente:
    id: str
    nome: str
    origem: str
    mb: float
    medido: bool = False          # True = tamanho conferido; False = estimativa
    presente: bool = False
    repo: str = ""
    padroes: list = field(default_factory=list)


@dataclass
class Plano:
    itens: list = field(default_factory=list)          # Componente
    erros: list = field(default_factory=list)          # impedimentos que baixar não resolve
    pacotes_faltando: list = field(default_factory=list)

    @property
    def faltando(self):
        return [c for c in self.itens if not c.presente]

    @property
    def pronto(self):
        return not (self.faltando or self.erros or self.pacotes_faltando)

    def faltas(self):
        def rotulo(p):
            if p in PACOTES_ONLINE:
                return f"pacote opcional do modo online '{p}' (Setup: python setup.py --so-habilidades)"
            if p in PACOTES_KOKORO:
                return f"pacote opcional da voz Kokoro '{p}' (Setup: python setup.py --so-habilidades)"
            return f"pacote Python '{p}' (Setup: python setup.py --so-habilidades)"
        return ([rotulo(p) for p in self.pacotes_faltando] + list(self.erros)
                + [f"{c.nome} (~{c.mb:.0f} MB)" for c in self.faltando])

    def para_json(self):
        return {"pronto": self.pronto, "faltas": self.faltas(), "erros": self.erros,
                "pacotes_faltando": self.pacotes_faltando, "componentes": [asdict(c) for c in self.itens]}


MIN_BYTES_PIPER = 5_000_000      # as vozes Piper têm dezenas de MB; abaixo disto é download interrompido


def voz_piper_completa(pasta, voz):
    """Os DOIS arquivos existem, o .onnx não está truncado e o .json é válido. (O piper-tts grava direto no arquivo
    final: um download interrompido deixa um .onnx pela metade, com tamanho > 0.)"""
    onnx, cfg = Path(pasta) / f"{voz}.onnx", Path(pasta) / f"{voz}.onnx.json"
    try:
        if not (onnx.is_file() and cfg.is_file()) or onnx.stat().st_size < MIN_BYTES_PIPER:
            return False
        json.loads(cfg.read_text("utf-8"))
        return True
    except (OSError, ValueError):
        return False


def _tem_snapshot(pasta_cache, repo, arquivo="model.bin"):
    base = Path(pasta_cache) / f"models--{repo.replace('/', '--')}" / "snapshots"
    return any(p.is_file() and p.stat().st_size > 0 for p in base.glob(f"*/{arquivo}"))


def pacotes_necessarios(privacidade, modo, traduzir, falantes, voz=None):
    pac = ["numpy", "faster_whisper"]
    if traduzir and privacidade == "local":
        pac += ["ctranslate2", "sentencepiece", "huggingface_hub"]
    if modo == "dublar":
        if privacidade != "local":
            pac.append("edge_tts")
        else:
            pac.append("kokoro_onnx" if voz == "kokoro" else "piper")
    if traduzir and privacidade != "local":
        pac.append("deep_translator")
    if falantes:
        pac.append("sherpa_onnx")
    return pac


def plano(raiz, modelo="turbo", privacidade="local", destino="pt-BR", modo="dublar", traduzir=True, falantes=False,
          voz_nome=None, voz=None):
    raiz = Path(raiz)
    models = raiz / "models"
    p = Plano()
    p.pacotes_faltando = [m for m in pacotes_necessarios(privacidade, modo, traduzir, falantes, voz)
                          if importlib.util.find_spec(m) is None]

    # Whisper (sempre)
    repo = REPOS_WHISPER.get(modelo)
    if repo:
        p.itens.append(Componente(f"whisper:{modelo}", f"Whisper '{modelo}' (transcrição)", f"huggingface.co/{repo}",
                                  MB_WHISPER[modelo], False, _tem_snapshot(models / "whisper", repo), repo,
                                  ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json",
                                   "vocabulary.*"]))
    elif not Path(modelo).exists():
        p.erros.append(f"modelo Whisper desconhecido: '{modelo}' (use tiny, base, small, medium, large-v3 ou turbo)")

    # Tradução local
    if traduzir and privacidade == "local":
        p.itens.append(Componente("nllb", "NLLB-200 (tradução local)", f"huggingface.co/{traducao.NLLB_REPO}", MB_NLLB,
                                  False, _tem_snapshot(models / "nllb", traducao.NLLB_REPO), traducao.NLLB_REPO,
                                  list(traducao.NLLB_ARQUIVOS)))

    # Voz local: Kokoro (mais natural, mais lenta) ou Piper (padrão)
    if modo == "dublar" and privacidade == "local" and voz == "kokoro":
        if destino not in vozes.KOKORO_LINGUA:
            p.erros.append(f"não há voz Kokoro para o idioma '{destino}'; use um destes: "
                           + ", ".join(sorted(vozes.KOKORO_LINGUA)) + " ou a voz Piper")
        else:
            p.itens.append(Componente("kokoro", "Voz Kokoro (modelo e vozes)", "github.com/thewh1teagle/kokoro-onnx",
                                      vozes.MB_KOKORO, True, vozes.kokoro_completo(models / "kokoro")))
    elif modo == "dublar" and privacidade == "local":
        voz_piper = voz_nome or vozes.VOZES_PIPER.get(destino)
        if not voz_piper:
            p.erros.append(f"não há voz local (Piper) para o idioma '{destino}'; use um destes: "
                           + ", ".join(sorted(vozes.VOZES_PIPER)))
        else:
            ok = voz_piper_completa(models / "piper", voz_piper)
            p.itens.append(Componente(f"piper:{voz_piper}", f"Voz Piper '{voz_piper}'",
                                      "huggingface.co/rhasspy/piper-voices", MB_PIPER, False, ok, "rhasspy/piper-voices"))

    # Separação de falantes
    if falantes:
        from . import falantes as f
        d = models / "diarizacao"
        ok = all((d / n).is_file() and (d / n).stat().st_size >= f.TAMANHO_MIN[n]
                 for n in (f.ARQ_SEGMENTACAO, f.ARQ_EMBEDDING))
        p.itens.append(Componente("diarizacao", "Separação de falantes (sherpa-onnx)", "github.com/k2-fsa/sherpa-onnx",
                                  MB_DIARIZACAO, True, ok))
    return p


def tamanho_remoto_mb(c):
    """Tamanho REAL do download no Hugging Face (só metadados; nada do usuário é enviado). None se não der."""
    if not c.repo or c.id.startswith("piper:"):
        return None
    try:
        from fnmatch import fnmatch

        from huggingface_hub import HfApi
        info = HfApi().model_info(c.repo, files_metadata=True, timeout=15)
        total = sum((s.size or 0) for s in info.siblings if any(fnmatch(s.rfilename, pad) for pad in c.padroes))
        return round(total / 1e6, 1) if total else None
    except Exception:
        return None


def baixar(c, raiz):
    """Baixa UM componente para dentro de <habilidade>/models. Só o comando 'instalar' chama isto."""
    models = Path(raiz) / "models"
    if c.id.startswith("whisper:"):
        from faster_whisper.utils import download_model
        download_model(c.repo, cache_dir=str(models / "whisper"))
    elif c.id == "nllb":
        from huggingface_hub import snapshot_download
        snapshot_download(traducao.NLLB_REPO, cache_dir=str(models / "nllb"), allow_patterns=list(traducao.NLLB_ARQUIVOS))
    elif c.id.startswith("piper:"):
        from piper.download_voices import download_voice
        voz = c.id.split(":", 1)[1]
        destino = models / "piper"
        destino.mkdir(parents=True, exist_ok=True)
        tmp = destino / f".baixando_{voz}"          # o download vai para cá e só é movido depois de conferido
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        try:
            download_voice(voz, tmp)
            if not voz_piper_completa(tmp, voz):
                raise OSError(f"o download da voz '{voz}' veio incompleto ou corrompido; descartei")
            for arq in (f"{voz}.onnx", f"{voz}.onnx.json"):
                (tmp / arq).replace(destino / arq)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    elif c.id == "kokoro":
        vozes.baixar_kokoro(models / "kokoro")
    elif c.id == "diarizacao":
        from . import falantes as f
        f.garantir_modelos(models)
    else:
        raise ValueError(f"componente desconhecido: {c.id}")


def traduz(modo, pedido):
    """O pedido precisa de tradução? (dublar sempre; legendar só 'traduzida'; transcrever só traduzida/ambas)"""
    if modo == "dublar":
        return True
    if modo == "legendar":
        return pedido.get("legenda", "traduzida") == "traduzida"
    return pedido.get("transcricao", "original") in ("traduzida", "ambas")


def destino_normalizado(idioma):
    return linguas.normalizar(idioma or "pt-BR")
