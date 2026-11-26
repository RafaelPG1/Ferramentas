"""Pasta de destino: só pastas do usuário. Nunca cria pasta e nunca inventa destino."""
from __future__ import annotations

import importlib
import os
import unicodedata
from pathlib import Path


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s or "")) if unicodedata.category(c) != "Mn").casefold().strip()


# nome interno -> apelidos que o usuário pode falar
_APELIDOS = {
    "Downloads": ("downloads", "download", "transferencias", "baixados"),
    "Videos": ("videos", "video", "meus videos", "filmes"),
    "Documents": ("documentos", "documents", "meus documentos"),
    "Desktop": ("area de trabalho", "desktop", "tela inicial"),
}
# Pastas conhecidas do Windows (corrigem OneDrive e idioma). Se algo falhar, cai nas pastas padrão do perfil.
_KNOWN = {
    "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "Videos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
    "Documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "Desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
}
_NOMES_ONEDRIVE = {"Downloads": ("Downloads",), "Videos": ("Vídeos", "Videos"),
                   "Documents": ("Documentos", "Documents"), "Desktop": ("Área de Trabalho", "Desktop")}


def _known_folder(guid: str) -> Path | None:
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _GUID(ctypes.Structure):
            _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

        g = _GUID()
        ole = ctypes.OleDLL("ole32")
        ole.CLSIDFromString.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(_GUID)]
        ole.CLSIDFromString(guid, ctypes.byref(g))
        out = ctypes.c_wchar_p()
        sh = ctypes.WinDLL("shell32")
        sh.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(_GUID), wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
        if sh.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) != 0 or not out.value:
            return None
        p = Path(out.value)
        ctypes.WinDLL("ole32").CoTaskMemFree(out)
        return p
    except Exception:
        return None


def pastas_do_usuario() -> dict[str, list[Path]]:
    """nome interno -> caminhos candidatos (existentes ou não)."""
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    raizes_onedrive = [Path(v) for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if (v := os.environ.get(k))]
    out: dict[str, list[Path]] = {}
    for nome, guid in _KNOWN.items():
        c: list[Path] = []
        kf = _known_folder(guid)
        if kf:
            c.append(kf)
        c.append(home / nome)
        for r in raizes_onedrive:
            c.extend(r / n for n in _NOMES_ONEDRIVE[nome])
        out[nome] = c
    return out


def _dentro(p: Path, base: Path) -> bool:
    try:
        p.resolve().relative_to(base.resolve())
        return True
    except Exception:
        return False


def _resolver_proprio(texto: str) -> tuple[Path | None, str | None]:
    """Alternativa quando o file_controller da Lumi não está disponível: só Downloads, Vídeos, Documentos, Área de Trabalho."""
    pastas = pastas_do_usuario()
    t = str(texto or "").strip().strip('"')
    alvo_nome = next((k for k, ap in _APELIDOS.items() if _sem_acento(t) in ap), None)
    if alvo_nome:
        for c in pastas[alvo_nome]:
            if c.is_dir():
                return c, None
        return None, f"A pasta '{t}' não existe neste computador."
    p = Path(os.path.expandvars(t)).expanduser()
    if not p.is_absolute():
        return None, f"Não entendi a pasta '{t}'. Use Downloads, Vídeos, Documentos, Área de Trabalho ou um caminho completo dentro delas."
    if not any(_dentro(p, c) for lista in pastas.values() for c in lista):
        return None, (f"A pasta '{p}' fica fora das pastas permitidas (Downloads, Vídeos, Documentos e Área de Trabalho do usuário).")
    return p, None


def resolver_pasta(texto: str) -> tuple[Path | None, str | None]:
    """Pasta pedida -> (Path, None) ou (None, motivo). Tenta o file_controller da Lumi e, se ele não existir ou mudar,
    usa a verificação própria. Não cria a pasta."""
    p: Path | None = None
    try:
        fc = importlib.import_module("actions.arquivos.file_controller")
        cand = Path(fc._resolve_path(texto))
        if not fc._is_safe_path(cand):
            return None, (f"A pasta '{cand}' fica fora das áreas que o Lumi pode usar (sua pasta de usuário e as "
                          f"pastas Área de Trabalho, Documentos, Imagens, Downloads, Músicas e Vídeos).")
        p = cand
    except Exception:
        p, motivo = _resolver_proprio(texto)
        if p is None:
            return None, motivo
    if not p.exists():
        return None, f"A pasta '{p}' não existe. Não criei nada. Pergunte ao usuário qual pasta usar."
    if not p.is_dir():
        return None, f"'{p}' não é uma pasta."
    if not os.access(p, os.W_OK):
        return None, f"Não tenho permissão para gravar em '{p}'."
    return p, None
