"""Busca DENTRO dos arquivos com índice local (SQLite FTS5): indexa uma vez, procura em milissegundos.
O índice guarda o TEXTO dos seus arquivos no seu computador (pasta de dados do app); apague busca.db para esquecer tudo. Sem Qt."""
import os
import re
import sqlite3
import time

from . import extrair, historico
from .duplicadas import Cancelado

PULAR = {".git", "node_modules", ".venv", "venv", "__pycache__", "site-packages", "$RECYCLE.BIN", "System Volume Information", "AppData", "dist", "build",
         "vendor", ".next", ".nuxt", "coverage", "bower_components"}                      # código de terceiros/gerado: só enche o índice de lixo
LOCK = {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "composer.lock", "poetry.lock"}
MINIFICADO = re.compile(r"(?i)\.min\.(js|css)$|\.bundle\.js$|\.chunk\.js$")
SEGREDO = re.compile(r"(?i)(serviceaccount|firebase-adminsdk|service-account|credentials?|secrets?|\.env)")   # o índice guarda o texto em claro: não entra
_nc = os.path.normcase                       # Windows ignora maiúscula/minúscula em caminho; o índice também precisa ignorar
VERSAO = 3
LIMITE_ARQ = {".pdf": 300_000_000}
LIMITE_PADRAO = 50_000_000


def caminho_db():
    return os.path.join(historico.pasta_dados(), "busca.db")


def _abrir(db=None):
    db = db or caminho_db()
    os.makedirs(os.path.dirname(db), exist_ok=True)
    c = sqlite3.connect(db)
    if c.execute("PRAGMA user_version").fetchone()[0] < VERSAO:     # índice antigo (formato diferente): joga fora, é refeito sozinho na próxima busca
        c.execute("DROP TABLE IF EXISTS arquivos")
        c.execute("DROP TABLE IF EXISTS texto")
        c.execute(f"PRAGMA user_version = {VERSAO}")
    c.execute("CREATE TABLE IF NOT EXISTS arquivos(caminho TEXT PRIMARY KEY, mtime REAL, tamanho INTEGER, rid INTEGER, rid_fim INTEGER)")   # rid..rid_fim = linhas do texto deste arquivo
    c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS texto USING fts5(caminho UNINDEXED, pagina UNINDEXED, conteudo, tokenize='unicode61 remove_diacritics 2')")
    return c


def indexar(pasta, cancelado=lambda: False, progresso=lambda *a: None, db=None):
    """Põe/atualiza no índice os arquivos de `pasta` (ou de UM arquivo) e tira os que sumiram. Só relê o que mudou. Retorna contagens."""
    pasta = os.path.abspath(pasta)
    r = {"novos": 0, "atualizados": 0, "iguais": 0, "removidos": 0, "erros": []}
    c = _abrir(db)
    try:
        if os.path.isfile(pasta):
            sql, arg = "WHERE caminho LIKE ? ESCAPE '\\'", _escapar(pasta)
            varredura = [(os.path.dirname(pasta), [], [os.path.basename(pasta)])]
        else:
            sql, arg = "WHERE caminho LIKE ? ESCAPE '\\'", _prefixo(pasta)
            varredura = os.walk(pasta)
        # chave = caminho normalizado (Windows: c:\A == C:\a); guarda o caminho como está gravado e o rid do texto
        conhecidos = {_nc(p): (p, m, t, rid, fim) for p, m, t, rid, fim in c.execute(f"SELECT caminho, mtime, tamanho, rid, rid_fim FROM arquivos {sql}", (arg,))}
        vistos, n, olhados = set(), 0, 0
        for atual, dirs, arqs in varredura:
            dirs[:] = [d for d in dirs if d not in PULAR]
            for nome in arqs:
                if cancelado():
                    c.commit()
                    raise Cancelado()
                olhados += 1
                if olhados % 500 == 0:
                    progresso(f"Conferindo arquivos… {olhados}", -1)
                ext = os.path.splitext(nome)[1].lower()
                if ext not in extrair.SUPORTADAS or nome.lower() in LOCK or MINIFICADO.search(nome) or SEGREDO.search(nome):
                    continue
                cam = os.path.join(atual, nome)
                chave = _nc(cam)
                try:
                    st = os.stat(cam)
                except OSError:
                    continue
                vistos.add(chave)
                if st.st_size > LIMITE_ARQ.get(ext, LIMITE_PADRAO):
                    r["erros"].append(f"{cam}: grande demais, não indexado")
                    continue
                antigo = conhecidos.get(chave)
                if antigo and (antigo[1], antigo[2]) == (st.st_mtime, st.st_size):
                    r["iguais"] += 1
                    continue
                n += 1
                progresso(f"Lendo {os.path.basename(cam)}", -1)
                try:
                    if ext == ".pdf":
                        partes = [(i, t) for i, t in enumerate(extrair.pdf_paginas(cam), 1) if t.strip()]      # uma linha por página: dá para dizer em qual página achou
                        if not partes:
                            r["erros"].append(f"{cam}: sem texto (PDF escaneado? o app não faz OCR)")
                    else:
                        partes = [(None, extrair.texto_de(cam))]
                except (extrair.ExtrairErro, OSError) as e:
                    r["erros"].append(f"{cam}: {e}")
                    partes = []
                if antigo:
                    c.execute("DELETE FROM texto WHERE rowid BETWEEN ? AND ?", (antigo[3], antigo[4]))      # por rowid é instantâneo; por caminho varreria a tabela toda
                partes = partes or [(None, "")]                     # registra mesmo assim: não tenta de novo até mudar
                ids = [c.execute("INSERT INTO texto(caminho, pagina, conteudo) VALUES (?, ?, ?)", (cam, pg, t)).lastrowid for pg, t in partes]
                c.execute("INSERT OR REPLACE INTO arquivos VALUES (?, ?, ?, ?, ?)", (cam if not antigo else antigo[0], st.st_mtime, st.st_size, ids[0], ids[-1]))
                r["atualizados" if antigo else "novos"] += 1
                if n % 40 == 0:
                    c.commit()
        for chave, (cam, _m, _t, rid, fim) in conhecidos.items():
            if chave not in vistos:
                c.execute("DELETE FROM texto WHERE rowid BETWEEN ? AND ?", (rid, fim))
                c.execute("DELETE FROM arquivos WHERE caminho = ?", (cam,))
                r["removidos"] += 1
        c.commit()
    finally:
        c.close()
    return r


def _escapar(p):
    return p.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _prefixo(pasta):
    """LIKE de tudo DENTRO da pasta. Com a barra no fim: 'proj' não pega 'proj2'."""
    return _escapar(pasta.rstrip("\\/")) + _escapar(os.sep) + "%"


def _consulta(texto):
    """Palavras viram AND (qualquer ordem); entre aspas vira frase exata."""
    partes = []
    achados = re.findall(r'"([^"]+)"|(\w+)', texto)
    curtas = all(not f and len(w) < 2 for f, w in achados)
    for frase, palavra in achados:
        if not frase and len(palavra) < 2 and not curtas:
            continue                                                # “a”, “o”, “e” soltos casam com quase tudo: só atrapalham o AND
        itens = re.findall(r"\w+", frase or palavra)
        if itens:
            partes.append('"' + " ".join(itens) + '"' + ("" if frase else "*"))
    return " ".join(partes)


def buscar(texto, pasta=None, limite=300, db=None):
    """[{caminho, pagina, trecho, exata}] melhores primeiro (pagina só em PDF); trecho marca o achado com «». Sem acento e sem diferença de maiúscula."""
    q = _consulta(texto)
    if not q:
        return []
    c = _abrir(db)
    try:
        def consulta(match):
            sql = "SELECT caminho, pagina, snippet(texto, 2, '«', '»', ' … ', 14) FROM texto WHERE texto MATCH ?"
            args = [match]
            if pasta:
                alvo = os.path.abspath(pasta)
                if os.path.isfile(alvo):
                    sql += " AND caminho LIKE ? ESCAPE '\\'"
                    args.append(_escapar(alvo))
                else:
                    sql += " AND caminho LIKE ? ESCAPE '\\'"
                    args.append(_prefixo(alvo))
            vistos, saida = set(), []                                  # PDF tem uma linha por página: fica a melhor página de cada arquivo
            for cam, pg, sn in c.execute(sql + " ORDER BY rank LIMIT ?", (*args, limite * 5)):
                if cam not in vistos:
                    vistos.add(cam)
                    saida.append((cam, pg, sn))
            return saida[:limite]

        palavras = re.findall(r"\w+", texto)
        exatas = {}
        if len(palavras) > 1 and '"' not in texto:                  # as palavras juntas e em ordem valem mais que palavras soltas
            exatas = {p: (pg, sn) for p, pg, sn in consulta('"' + " ".join(palavras) + '"')}
        rows = consulta(q)
    except sqlite3.OperationalError as e:
        raise ValueError(f"Busca inválida: {e}") from e
    finally:
        c.close()
    juntas = '"' in texto or len(palavras) <= 1
    res = []
    for p, pg, sn in rows:
        pg, sn = exatas.get(p, (pg, sn))
        res.append({"caminho": p, "pagina": pg, "trecho": " ".join(sn.split()), "exata": p in exatas or juntas})
    return sorted(res, key=lambda a: not a["exata"])                # sorted é estável: dentro de cada grupo mantém o ranking


def estatisticas(db=None):
    """{arquivos, tamanho_db}. Não cria o índice se ele ainda não existe (abrir o programa não deve gravar nada)."""
    db = db or caminho_db()
    if not os.path.exists(db):
        return {"arquivos": 0, "tamanho_db": 0}
    c = _abrir(db)
    try:
        n, = c.execute("SELECT COUNT(*) FROM arquivos").fetchone()
    finally:
        c.close()
    return {"arquivos": n, "tamanho_db": os.path.getsize(db)}


def esquecer(db=None):
    """Apaga o índice inteiro (o texto dos seus arquivos que ficou guardado)."""
    db = db or caminho_db()
    if os.path.exists(db):
        os.remove(db)
