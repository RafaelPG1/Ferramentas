"""Apaga os arquivos que sobraram da ferramenta Metadados (já removida do programa).
Como usar: coloque este arquivo na pasta do projeto (onde fica o main.py) e rode:  python apagar_metadados.py
Ele lista o que vai apagar e só apaga se você digitar S."""
import shutil
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
ALVOS = [RAIZ / "app" / "metadados.py", RAIZ / "app" / "exiftool.py", RAIZ / "habilidades" / "exiftool",
         *(RAIZ / "app" / "__pycache__").glob("metadados.*"), *(RAIZ / "app" / "__pycache__").glob("exiftool.*")]
existem = [a for a in ALVOS if a.exists()]
if not existem:
    raise SystemExit("Nada para apagar: já está limpo.")
print("Vai apagar:")
for a in existem:
    print("  ", a.relative_to(RAIZ))
if input("Apagar mesmo? (S/N) ").strip().lower() != "s":
    raise SystemExit("Cancelado. Nada foi apagado.")
for a in existem:
    shutil.rmtree(a) if a.is_dir() else a.unlink()
print("Pronto.")
