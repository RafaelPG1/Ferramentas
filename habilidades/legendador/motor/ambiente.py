"""Isolamento do ambiente do motor: caches DENTRO da pasta da habilidade, sem telemetria e com downloads
bloqueados por padrão (só o comando 'instalar', depois de autorizado na tela, libera).

Precisa rodar ANTES de importar huggingface_hub / faster_whisper (eles leem estas variáveis ao serem importados).
"""
import os
from pathlib import Path

CHAVES_OFFLINE = ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "LEGENDADOR_OFFLINE")


def variaveis(raiz, offline=True):
    models = Path(raiz) / "models"
    v = {
        "HF_HOME": str(models / "hf_home"),
        "HF_HUB_CACHE": str(models / "hf_home" / "hub"),
        "XDG_CACHE_HOME": str(models / "cache"),
        "TORCH_HOME": str(models / "cache" / "torch"),
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "HF_HUB_DISABLE_SYMLINKS_WARNING": "1",
        "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
        "DO_NOT_TRACK": "1",
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    if offline:
        v.update({k: "1" for k in CHAVES_OFFLINE})
    return v


def configurar(raiz, offline=True, ambiente=None):
    """Aplica as variáveis em os.environ (ou no dicionário 'ambiente', usado ao montar o env de um subprocesso)."""
    env = os.environ if ambiente is None else ambiente
    for k in CHAVES_OFFLINE:
        env.pop(k, None)
    env.update(variaveis(raiz, offline))
    return env


def desativar_telemetria_onnx():
    """O onnxruntime para Windows manda eventos de telemetria por padrão; desliga se a versão permitir."""
    try:
        import onnxruntime
        if hasattr(onnxruntime, "disable_telemetry_events"):
            onnxruntime.disable_telemetry_events()
            return True
    except Exception:
        pass
    return False
