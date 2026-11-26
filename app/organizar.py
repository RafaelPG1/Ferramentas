"""Organiza os arquivos soltos de uma pasta (ex.: Downloads) em subpastas por tipo e/ou mês. Sem Qt.
Só mexe nos arquivos do nível de cima, nunca em subpastas. Não sobrescreve: se o nome já existe no destino, vira 'nome (2).ext'."""
import os
import shutil
import time

from .duplicadas import Cancelado

CATEGORIAS = {
    "Vídeos": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".flv", ".wmv", ".ts"},
    "Imagens": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic", ".svg", ".tif", ".tiff", ".ico"},
    "Áudio": {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma"},
    "Documentos": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".odt", ".ods", ".csv", ".rtf", ".md", ".epub"},
    "Compactados": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"},
    "Programas": {".exe", ".msi", ".msix", ".apk", ".iso", ".dmg", ".appx"},
    "Legendas": {".srt", ".vtt", ".ass", ".sub"},
}
PARCIAIS = {".crdownload", ".part", ".tmp", ".download", ".partial", ".opdownload", ".ytdl"}
IGNORAR = {"desktop.ini", "thumbs.db", ".ds_store"}
MODOS = ("tipo", "data", "tipo+data")


def categoria(nome):
    ext = os.path.splitext(nome)[1].lower()
    return next((c for c, exts in CATEGORIAS.items() if ext in exts), "Outros")


def validar_pasta(pasta):
    p = os.path.abspath(pasta)
    if not os.path.isdir(p):
        raise ValueError("A pasta não existe.")
    if os.path.dirname(p) == p:
        raise ValueError("Não organizo a raiz de um disco. Escolha uma pasta como Downloads.")
    win = os.environ.get("SystemRoot") or os.environ.get("windir")
    if win and os.path.normcase(p).startswith(os.path.normcase(os.path.abspath(win))):
        raise ValueError("Não organizo pastas do Windows.")
    return p


def _livre(destino, reservados):
    base, ext = os.path.splitext(destino)
    n, p = 1, destino
    while os.path.lexists(p) or p in reservados:
        n += 1
        p = f"{base} ({n}){ext}"
    return p


def planejar(pasta, modo="tipo"):
    """-> (plano [(origem, destino)], ignorados). Nada é movido aqui."""
    if modo not in MODOS:
        raise ValueError("Modo inválido.")
    pasta = validar_pasta(pasta)
    plano, ignorados, reservados = [], 0, set()
    for e in sorted(os.scandir(pasta), key=lambda x: x.name.lower()):
        ext = os.path.splitext(e.name)[1].lower()
        if (not e.is_file(follow_symlinks=False) or e.name.startswith(".") or e.name.lower() in IGNORAR or ext in PARCIAIS):
            ignorados += 1
            continue
        partes = []
        if "tipo" in modo:
            partes.append(categoria(e.name))
        if "data" in modo:
            partes.append(time.strftime("%Y-%m", time.localtime(e.stat().st_mtime)))
        destino = _livre(os.path.join(pasta, *partes, e.name), reservados)
        reservados.add(destino)
        plano.append((e.path, destino))
    return plano, ignorados


def aplicar(plano, progresso=lambda t, f: None, cancelado=lambda: False):
    """-> (feitos [(origem, destino)], pastas_criadas, erros). Cancelar para no meio; o que já foi movido fica registrado e pode ser desfeito."""
    feitos, criadas, erros = [], [], []
    try:
        for i, (a, b) in enumerate(plano, 1):
            if cancelado():
                raise Cancelado()
            d = os.path.dirname(b)
            try:
                falta, x = [], d
                while not os.path.isdir(x):
                    falta.append(x)
                    x = os.path.dirname(x)
                if falta:
                    os.makedirs(d)
                    criadas.extend(falta)
                if os.path.lexists(b):
                    raise FileExistsError("já existe")
                shutil.move(a, b)
                feitos.append((a, b))
            except OSError as e:
                erros.append(f"{os.path.basename(a)}: {e}")
            progresso(f"Movendo {i} de {len(plano)}", i / len(plano))
    except Cancelado:
        return feitos, criadas, erros + ["Cancelado: o que já foi movido continua no histórico."]
    return feitos, criadas, erros
