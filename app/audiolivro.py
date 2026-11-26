"""Transforma um livro/documento (EPUB, PDF, DOCX, TXT, MD) em um áudio por capítulo, usando as vozes de falar.py. Sem Qt.
PDF: se houver Java + opendataloader-pdf, usa o leitor dele (ordem de leitura e títulos melhores); senão usa o PyMuPDF."""
import importlib.util
import os
import re
import shutil
import tempfile

from . import extrair, falar
from .duplicadas import Cancelado

SUPORTADOS = (".epub", ".pdf", ".docx", ".txt", ".md")
ALVO = 12000                      # letras por parte quando o arquivo não traz capítulos
MIN = 40                          # capítulo com menos letras que isso é descartado (folha em branco, "Sumário"...)


def odl_disponivel():
    return bool(shutil.which("java")) and importlib.util.find_spec("opendataloader_pdf") is not None


def por_tamanho(texto, alvo=ALVO):
    """Partes de ~`alvo` letras cortadas no fim de parágrafo."""
    partes, atual = [], ""
    for par in re.split(r"\n+", texto):
        if atual and len(atual) + len(par) > alvo:
            partes.append(atual)
            atual = ""
        atual += par + "\n"
    if atual.strip():
        partes.append(atual)
    return [(f"Parte {i}", p.strip()) for i, p in enumerate(partes, 1)]


def limpar_markdown(md):
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)
    md = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", md)
    md = re.sub(r"^\s*\|.*\|\s*$", "", md, flags=re.M)                      # linhas de tabela
    md = re.sub(r"^#+\s*", "", md, flags=re.M)
    return re.sub(r"[*_`>]+", "", md)


def _por_titulos_md(md):
    """Divide Markdown em capítulos nos títulos # e ##."""
    caps, titulo, corpo = [], "", []
    for linha in md.splitlines():
        m = re.match(r"^#{1,2}\s+(.+)", linha)
        if m:
            if corpo:
                caps.append((titulo, "\n".join(corpo)))
            titulo, corpo = limpar_markdown(m.group(1)).strip(), []
        else:
            corpo.append(linha)
    caps.append((titulo, "\n".join(corpo)))
    return [(t, limpar_markdown(c).strip()) for t, c in caps]


def _pdf_markdown(caminho):
    import opendataloader_pdf
    with tempfile.TemporaryDirectory(prefix="_odl_") as tmp:
        opendataloader_pdf.convert(input_path=[caminho], output_dir=tmp, format="markdown", image_output="off", quiet=True)
        md = os.path.join(tmp, os.path.splitext(os.path.basename(caminho))[0] + ".md")
        with open(md, encoding="utf-8", errors="replace") as f:
            return f.read()


def _pdf_capitulos(caminho, usar_odl):
    if usar_odl and odl_disponivel():
        try:
            caps = [c for c in _por_titulos_md(_pdf_markdown(caminho)) if len(c[1]) >= MIN]
            if len(caps) >= 2:
                return caps
        except Exception:
            pass                                                           # Java/ODL falhou: cai no PyMuPDF
    paginas = extrair.pdf_paginas(caminho)
    try:
        import pymupdf
        with pymupdf.open(caminho) as d:
            toc = [t for t in d.get_toc() if t[0] == 1]
    except Exception:
        toc = []
    if len(toc) >= 2:
        caps = []
        for i, (_, titulo, pg) in enumerate(toc):
            fim = toc[i + 1][2] - 1 if i + 1 < len(toc) else len(paginas)
            caps.append((titulo.strip(), "\n".join(paginas[pg - 1:max(fim, pg)])))
        return caps
    return por_tamanho("\n".join(paginas))


def capitulos(caminho, usar_odl=True):
    """[(titulo, texto)] com pelo menos MIN letras. Levanta extrair.ExtrairErro se não conseguir ler."""
    ext = os.path.splitext(caminho)[1].lower()
    if ext == ".epub":
        caps = extrair.epub_capitulos(caminho)
    elif ext == ".pdf":
        caps = _pdf_capitulos(caminho, usar_odl)
    elif ext == ".docx":
        caps, titulo, corpo = [], "", []
        for estilo, t in extrair.docx_paragrafos(caminho):
            if re.match(r"(?i)^(heading ?1|t.?tulo ?1)$", estilo):
                if corpo:
                    caps.append((titulo, "\n".join(corpo)))
                titulo, corpo = t, []
            else:
                corpo.append(t)
        caps.append((titulo, "\n".join(corpo)))
        if len(caps) < 2:
            caps = por_tamanho("\n".join(corpo))
    elif ext in (".txt", ".md"):
        with open(caminho, "rb") as f:
            texto = extrair.decodificar(f.read(extrair.LIMITE_TEXTO))
        caps = _por_titulos_md(texto) if ext == ".md" and re.search(r"^#{1,2}\s", texto, re.M) else por_tamanho(texto)
    else:
        raise extrair.ExtrairErro(f"Formato não suportado: {ext}")
    caps = [(t.strip(), c.strip()) for t, c in caps if len(c.strip()) >= MIN]
    if not caps:
        raise extrair.ExtrairErro("Não encontrei texto nesse arquivo (PDF escaneado? precisa de OCR).")
    return [(t or f"Parte {i}", c) for i, (t, c) in enumerate(caps, 1)]


def nome_arquivo(i, titulo, ext):
    seguro = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", titulo)
    seguro = re.sub(r"\s+", " ", seguro).strip(" .")[:50]
    return f"{i:02d} - {seguro}.{ext}" if seguro else f"{i:02d}.{ext}"


def gerar(caps, escolhidos, pasta, idioma, motor, genero, formato, progresso, cancelado):
    """Um áudio por capítulo escolhido, dentro de `pasta`. Capítulo que já tem arquivo é pulado (dá para continuar depois).
    Retorna (criados, pulados)."""
    os.makedirs(pasta, exist_ok=True)
    criados, pulados = [], 0
    for n, i in enumerate(escolhidos):
        if cancelado():
            raise Cancelado()
        titulo, texto = caps[i]
        saida = os.path.join(pasta, nome_arquivo(i + 1, titulo, formato))
        if os.path.exists(saida):
            pulados += 1
            continue
        falar.falar(texto, idioma, motor, genero, saida, formato,
                    lambda r, f, n=n: progresso(f"Capítulo {i + 1}: {titulo[:40]} — {r}", (n + f) / len(escolhidos)), cancelado)
        criados.append(saida)
    return criados, pulados
