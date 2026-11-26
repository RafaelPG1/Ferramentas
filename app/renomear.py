"""Renomear em lote. Sem Qt. `planejar` só calcula (a interface mostra a prévia); `aplicar` renomeia em duas fases
(origem -> temporário -> destino), então trocar nomes entre si funciona, e desfaz tudo se qualquer passo falhar."""
import os
import re
import struct
import time
import uuid
from dataclasses import dataclass

INVALIDOS = frozenset('<>:"/\\|?*')
RESERVADOS = frozenset({"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))})
SISTEMA = frozenset({"desktop.ini", "thumbs.db", ".ds_store"})


@dataclass
class Regra:
    procurar: str = ""          # vazio = "Trocar por" vira o nome inteiro (sem a extensão)
    trocar: str = ""            # marcadores: {nome} {n} {data} {hora} {ano} {mes} {dia} {foto} (ver MARCADORES)
    inicio: int = 1
    digitos: int = 1
    caixa: str = ""             # "", "min", "mai", "titulo"
    ext_min: bool = False


@dataclass
class Item:
    origem: str
    novo: str                   # só o nome (sem pasta)
    erro: str = ""

    @property
    def muda(self):
        return self.novo != os.path.basename(self.origem)

    @property
    def destino(self):
        return os.path.join(os.path.dirname(self.origem), self.novo)


def _natural(p):
    return (os.path.dirname(p).casefold(), [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", os.path.basename(p).casefold())])


def listar(caminhos):
    """Arquivos a renomear: os arquivos escolhidos + os de dentro das pastas escolhidas (sem subpastas)."""
    achados = {}
    for c in caminhos:
        if os.path.isdir(c):
            for n in os.listdir(c):
                p = os.path.join(c, n)
                if os.path.isfile(p) and n.casefold() not in SISTEMA:
                    achados[os.path.normcase(p)] = p
        elif os.path.isfile(c):
            achados[os.path.normcase(c)] = c
    return sorted(achados.values(), key=_natural)


def _caixa(s, modo):
    if modo == "min":
        return s.lower()
    if modo == "mai":
        return s.upper()
    if modo == "titulo":
        return " ".join(w.capitalize() for w in s.split(" "))
    return s


MARCADORES = (
    ("{n}", "número (1, 2, 3…; veja Número inicial e Dígitos)", "Viagem {n}  →  Viagem 1, Viagem 2…"),
    ("{nome}", "o nome atual (sem a extensão)", "{nome} (copia)  →  foto (copia)"),
    ("{data}", "data em que o arquivo foi modificado, AAAA-MM-DD", "{data} {nome}  →  2026-11-21 foto"),
    ("{hora}", "hora da modificação, HH-MM-SS", "{data}_{hora}  →  2026-11-21_14-30-05"),
    ("{ano} {mes} {dia}", "partes da data de modificação", "{ano}-{mes} {nome}  →  2026-11 foto"),
    ("{foto}", "data em que a FOTO foi tirada (JPEG com EXIF); sem EXIF usa a data de modificação", "{foto}  →  2026-08-03_17-45-10"),
)
_NOMES = {"n", "nome", "data", "hora", "ano", "mes", "dia", "foto"}


def desconhecidos(texto):
    """Marcadores {assim} que não existem (ex.: {dta}). Vazio = tudo certo."""
    return sorted({m for m in re.findall(r"\{([^{}]*)\}", texto) if m not in _NOMES})


def data_da_foto(caminho):
    """'AAAA-MM-DD_HH-MM-SS' lida do EXIF (DateTimeOriginal) de um JPEG, ou '' se não achar. Leitor mínimo, sem biblioteca."""
    try:
        with open(caminho, "rb") as f:
            if f.read(2) != b"\xff\xd8":
                return ""
            while True:
                m = f.read(4)
                if len(m) < 4 or m[0] != 0xFF:
                    return ""
                tam = struct.unpack(">H", m[2:4])[0]
                if m[1] == 0xE1:
                    d = f.read(tam - 2)
                    break
                if m[1] == 0xDA:
                    return ""
                f.seek(tam - 2, 1)
        if d[:6] != b"Exif\x00\x00":
            return ""
        t = d[6:]
        e = "<" if t[:2] == b"II" else ">"
        u16 = lambda o: struct.unpack(e + "H", t[o:o + 2])[0]
        u32 = lambda o: struct.unpack(e + "I", t[o:o + 4])[0]

        def achar(ifd, tag):
            for i in range(u16(ifd)):
                o = ifd + 2 + 12 * i
                if u16(o) == tag:
                    return o
            return None
        o = achar(u32(4), 0x8769)
        if o is None:
            return ""
        o = achar(u32(o + 8), 0x9003)
        if o is None:
            return ""
        v = t[u32(o + 8):u32(o + 8) + 19].decode("ascii")
        return re.sub(r"[: ]", lambda m: "-" if m.group() == ":" else "_", v) if re.fullmatch(r"\d{4}:\d\d:\d\d \d\d:\d\d:\d\d", v) else ""
    except (OSError, struct.error, UnicodeDecodeError, IndexError):
        return ""


def _novo_nome(origem, n, r):
    stem, ext = os.path.splitext(os.path.basename(origem))
    quando = [None]

    def tempo():
        if quando[0] is None:
            try:
                quando[0] = time.localtime(os.path.getmtime(origem))
            except OSError:
                quando[0] = time.localtime(0)
        return quando[0]

    def marcador(m, nome):
        k = m.group(1)
        if k == "n":
            return str(n).zfill(max(1, r.digitos))
        if k == "nome":
            return nome
        if k == "foto":
            return data_da_foto(origem) or time.strftime("%Y-%m-%d_%H-%M-%S", tempo())
        f = {"data": "%Y-%m-%d", "hora": "%H-%M-%S", "ano": "%Y", "mes": "%m", "dia": "%d"}.get(k)
        return time.strftime(f, tempo()) if f else m.group(0)

    def texto(nome):
        return re.sub(r"\{([^{}]*)\}", lambda m: marcador(m, nome), r.trocar)
    if r.procurar:
        stem = re.sub(re.escape(r.procurar), lambda m: texto(stem), stem, flags=re.I)
    elif r.trocar:
        stem = texto(stem)
    return _caixa(stem.strip(), r.caixa) + (ext.lower() if r.ext_min else ext)


def _erro_nome(nome):
    stem = os.path.splitext(nome)[0]
    if not stem:
        return "o nome ficaria vazio"
    if any(c in INVALIDOS or ord(c) < 32 for c in nome):
        return 'o nome tem caractere proibido ( \\ / : * ? " < > | )'
    if nome != nome.rstrip(" ."):
        return "o nome não pode terminar com espaço ou ponto"
    if nome.split(".")[0].strip().casefold() in RESERVADOS:
        return "nome reservado do Windows"
    if len(nome) > 255:
        return "nome longo demais"
    return ""


def planejar(caminhos, regra):
    itens = [Item(p, _novo_nome(p, regra.inicio + i, regra)) for i, p in enumerate(caminhos)]
    chaves = {}
    for it in itens:
        chaves.setdefault(os.path.normcase(it.destino), []).append(it)
    saindo = {os.path.normcase(i.origem) for i in itens if i.muda}      # estes nomes ficam livres
    ruins = desconhecidos(regra.trocar)
    for it in itens:
        if not it.muda:
            continue
        it.erro = f"marcador desconhecido: {{{ruins[0]}}}" if ruins else _erro_nome(it.novo)
        k = os.path.normcase(it.destino)
        if not it.erro and len(chaves[k]) > 1:
            it.erro = "outro arquivo ficaria com o mesmo nome"
        elif not it.erro and k != os.path.normcase(it.origem) and os.path.lexists(it.destino) and k not in saindo:
            it.erro = "já existe um arquivo com esse nome"
    return itens


def aplicar(pares):
    """pares = [(origem, destino)]. Tudo ou nada: se algo falhar, devolve o que já tinha mudado e levanta OSError."""
    fase1, fase2 = [], []
    try:
        for src, dst in pares:
            tmp = os.path.join(os.path.dirname(src), f".ren_{uuid.uuid4().hex}")
            os.rename(src, tmp)
            fase1.append((tmp, src, dst))
        for tmp, src, dst in fase1:
            if os.path.lexists(dst):                    # no Linux o rename sobrescreveria em silêncio
                raise FileExistsError(f"já existe: {dst}")
            os.rename(tmp, dst)
            fase2.append((tmp, src, dst))
    except OSError:
        feitos = {t for t, _, _ in fase2}
        for tmp, src, dst in reversed(fase1):
            try:
                os.rename(dst if tmp in feitos else tmp, src)
            except OSError:
                pass
        raise
    return list(pares)
