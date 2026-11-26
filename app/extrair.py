"""Tira texto de arquivos (txt/código, docx, xlsx, pptx, odt, epub, pdf). Usado pela busca e pelo audiolivro. Sem Qt."""
import html
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

TEXTO = {".txt", ".md", ".csv", ".json", ".log", ".srt", ".vtt", ".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".htm", ".css", ".xml", ".yml", ".yaml",
         ".ini", ".toml", ".sql", ".sh", ".bat", ".ps1", ".java", ".c", ".h", ".cpp", ".cs", ".go", ".rs", ".rb", ".php", ".tex", ".env.example", ".cfg"}
OFFICE = {".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".epub"}
SUPORTADAS = TEXTO | OFFICE | {".pdf"}
LIMITE_TEXTO = 20_000_000          # bytes lidos de um arquivo de texto/Office
_ESPACOS = re.compile(r"[ \t ]+")


class ExtrairErro(Exception):
    pass


def decodificar(dados):
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", errors="replace")


def _zip_xml(z, nome):
    try:
        return ET.fromstring(z.read(nome))
    except (KeyError, ET.ParseError) as e:
        raise ExtrairErro(f"arquivo Office incompleto ({nome})") from e


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _texto_xml(raiz, quebra, texto):
    """Junta o texto dos elementos `texto` (ex.: t); cada elemento `quebra` (ex.: p, si) fecha uma linha."""
    linhas, atual = [], []

    def andar(el):
        n = _local(el.tag)
        if n in texto and el.text:
            atual.append(el.text)
        for f in el:
            andar(f)
        if n in quebra:
            linhas.append("".join(atual))
            atual.clear()
    andar(raiz)
    if atual:
        linhas.append("".join(atual))
    return "\n".join(l for l in linhas if l.strip())


def docx_paragrafos(caminho):
    """[(estilo, texto)] — estilo é o id do estilo do parágrafo (ex.: 'Heading1', 'Ttulo1') ou ''."""
    with zipfile.ZipFile(caminho) as z:
        raiz = _zip_xml(z, "word/document.xml")
    saida = []
    for p in raiz.iter():
        if _local(p.tag) != "p":
            continue
        estilo = ""
        for e in p.iter():
            if _local(e.tag) == "pStyle":
                estilo = next(iter(e.attrib.values()), "")
                break
        t = "".join(e.text or "" for e in p.iter() if _local(e.tag) == "t").strip()
        if t:
            saida.append((estilo, t))
    return saida


class _Html(HTMLParser):
    BLOCOS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "blockquote"}

    def __init__(self):
        super().__init__()
        self.partes, self.titulo, self._em_titulo, self._ignora = [], "", False, 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._ignora += 1
        if tag in ("h1", "h2", "h3") and not self.titulo:
            self._em_titulo = True
        if tag in self.BLOCOS:
            self.partes.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._ignora = max(0, self._ignora - 1)
        if tag in ("h1", "h2", "h3"):
            self._em_titulo = False
        if tag in self.BLOCOS:
            self.partes.append("\n")

    def handle_data(self, d):
        if self._ignora:
            return
        self.partes.append(d)
        if self._em_titulo:
            self.titulo += d


def html_para_texto(markup):
    """(titulo, texto) de um trecho de HTML/XHTML."""
    p = _Html()
    p.feed(markup)
    linhas = [_ESPACOS.sub(" ", l).strip() for l in "".join(p.partes).splitlines()]
    return _ESPACOS.sub(" ", p.titulo).strip(), "\n".join(l for l in linhas if l)


def epub_capitulos(caminho):
    """[(titulo, texto)] na ordem de leitura (spine) do EPUB; ignora itens sem texto."""
    with zipfile.ZipFile(caminho) as z:
        cont = _zip_xml(z, "META-INF/container.xml")
        opf = next((e.attrib["full-path"] for e in cont.iter() if _local(e.tag) == "rootfile"), None)
        if not opf:
            raise ExtrairErro("EPUB sem pacote de conteúdo")
        raiz = _zip_xml(z, opf)
        base = posixpath.dirname(opf)
        itens = {e.attrib["id"]: e.attrib.get("href", "") for e in raiz.iter() if _local(e.tag) == "item"}
        ordem = [itens[e.attrib["idref"]] for e in raiz.iter() if _local(e.tag) == "itemref" and e.attrib.get("idref") in itens]
        saida = []
        for href in ordem:
            nome = posixpath.normpath(posixpath.join(base, href.split("#")[0]))
            try:
                titulo, texto = html_para_texto(decodificar(z.read(nome)))
            except KeyError:
                continue
            if len(texto) > 80:
                saida.append((titulo, texto))
    return saida


def pdf_paginas(caminho):
    """Texto de cada página (PyMuPDF)."""
    try:
        import pymupdf
    except ImportError:
        raise ExtrairErro("Falta o pacote pymupdf. Rode: pip install pymupdf")
    try:
        with pymupdf.open(caminho) as d:
            if d.needs_pass:
                raise ExtrairErro("PDF protegido por senha")
            return [p.get_text() for p in d]
    except ExtrairErro:
        raise
    except Exception as e:
        raise ExtrairErro(f"PDF ilegível: {e}") from e


def texto_de(caminho):
    """Texto de qualquer arquivo suportado (para busca)."""
    import os
    ext = os.path.splitext(caminho)[1].lower()
    if ext == ".pdf":
        return "\n".join(pdf_paginas(caminho))
    if ext in OFFICE:
        try:
            with zipfile.ZipFile(caminho) as z:
                if ext == ".docx":
                    return "\n".join(t for _, t in docx_paragrafos(caminho))
                if ext == ".epub":
                    return "\n".join(t for _, t in epub_capitulos(caminho))
                if ext == ".xlsx":
                    return _texto_xml(_zip_xml(z, "xl/sharedStrings.xml"), {"si"}, {"t"})
                if ext == ".pptx":
                    slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[-1]))
                    return "\n".join(_texto_xml(_zip_xml(z, n), {"p"}, {"t"}) for n in slides)
                return html.unescape(re.sub(r"<[^>]+>", " ", decodificar(z.read("content.xml"))))     # odt/ods/odp
        except zipfile.BadZipFile as e:
            raise ExtrairErro("arquivo Office corrompido") from e
    with open(caminho, "rb") as f:
        return decodificar(f.read(LIMITE_TEXTO))
