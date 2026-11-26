"""Baixa UMA VEZ os modelos locais (Whisper, tradutor NLLB e voz Piper) para a pasta modelos\\.
Depois disso o 'modo privado' funciona sem internet. Precisa de internet só nesta etapa.

Uso: python preparar_modelos.py [--modelo turbo] [--idioma pt-BR]
Usa as mesmas classes do programa, então os arquivos ficam exatamente onde ele procura."""
import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", default="turbo")
    ap.add_argument("--idioma", default="pt-BR", help="idioma de destino (define a voz Piper)")
    a = ap.parse_args()
    import linguas
    destino = linguas.normalizar(a.idioma)
    modelos = RAIZ / "modelos"
    falhas = []

    print(f"1/3 Whisper '{a.modelo}' (transcrição)...", flush=True)
    try:
        from faster_whisper import WhisperModel
        WhisperModel(a.modelo, device="cpu", compute_type="int8", download_root=str(modelos / "whisper"))
    except Exception as e:
        falhas.append(f"Whisper: {e}")

    print("2/3 NLLB (tradução local, ~620 MB)...", flush=True)
    try:
        from traducao import TradutorNLLB
        TradutorNLLB("en", destino, modelos)._carregar()
    except Exception as e:
        falhas.append(f"NLLB: {e}")

    print(f"3/3 Voz Piper para '{destino}' (~60 MB)...", flush=True)
    try:
        from vozes import MotorPiper
        MotorPiper(destino, modelos)._carregar()
    except Exception as e:
        falhas.append(f"Piper: {e}")

    if falhas:
        print("\nALGUNS MODELOS NÃO FORAM BAIXADOS:", flush=True)
        for f in falhas:
            print(f"  - {f}", flush=True)
        return 1
    print("\nPronto: modelos locais instalados. O modo privado já pode rodar sem internet.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
