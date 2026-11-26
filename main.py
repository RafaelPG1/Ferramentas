"""Ponto de entrada do Ferramentas: abre a interface.

    python main.py              abre a janela (se existir .venv, relança dentro dele sozinho)
    python main.py --instalar   cria o .venv e instala os pacotes (o mesmo que o instalar.bat)
"""
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
VENV = RAIZ / ".venv"


def python_do_venv():
    for rel in ("Scripts/python.exe", "bin/python"):
        p = VENV / rel
        if p.is_file():
            return p
    return None


def dentro_do_venv():
    return Path(sys.prefix).resolve() == VENV.resolve()


def erro(msg):
    print(msg, file=sys.stderr)
    if os.name == "nt":            # duplo clique no main.py: o console fecha sozinho, então mostra uma caixa
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, "Ferramentas", 0x10)
        except Exception:
            pass
    return 1


def instalar():
    if not python_do_venv():
        subprocess.check_call([sys.executable, "-m", "venv", str(VENV)])
    py = str(python_do_venv())
    subprocess.check_call([py, "-m", "pip", "install", "--upgrade", "pip"])
    subprocess.check_call([py, "-m", "pip", "install", "-r", str(RAIZ / "requirements.txt")])
    print("\nPronto. Agora rode:  python main.py")
    return 0


def main(argv):
    if "--instalar" in argv:
        try:
            return instalar()
        except (subprocess.CalledProcessError, OSError) as e:
            return erro(f"A instalação falhou: {e}\nVeja a mensagem acima e o LEIA-ME (Erros comuns).")
    venv_py = python_do_venv()
    if venv_py and not dentro_do_venv() and not os.environ.get("ESTUDIO_RELANCADO"):
        return subprocess.call([str(venv_py), str(Path(__file__).resolve()), *argv],
                               env={**os.environ, "ESTUDIO_RELANCADO": "1"})
    try:
        from app.janela import principal
    except ImportError as e:
        return erro(f"Faltam pacotes do Python ({e.name}).\nRode:  python main.py --instalar\n(ou dê dois cliques em instalar.bat)")
    return principal()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
