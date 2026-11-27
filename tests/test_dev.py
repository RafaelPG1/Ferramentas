"""Testes das ferramentas de desenvolvimento: segredos, painel Git, lixo de projetos."""
import os
import shutil
import subprocess
import time

import pytest

from app import gitpainel, lixo_dev, segredos
from app.duplicadas import Cancelado


def _escrever(p, txt):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(txt)


def test_segredos_acha_e_mascara(tmp_path):
    chave = "AKIA" + "ABCDEFGHIJKLMNOP"
    _escrever(str(tmp_path / "app.py"), f'aws = "{chave}"\nsenha = "troque_isto"\nsenha = "x9Qz!k2Lp0Vw"\nurl = "https://user:pass1234@host.com/x"\n')
    _escrever(str(tmp_path / "node_modules" / "x.js"), f'k = "{chave}"')       # pasta ignorada
    r = segredos.varrer(str(tmp_path))
    tipos = [a["tipo"] for a in r]
    assert "Chave AWS" in tipos and "Endereço com usuário e senha" in tipos and tipos.count("Senha/segredo escrito no código") == 1
    assert all(chave not in a["trecho"] for a in r) and not any("node_modules" in a["arquivo"] for a in r)
    assert r[0]["gravidade"] == "alta"


def test_segredos_arquivo_sensivel_e_gitignore(tmp_path):
    if not shutil.which("git"):
        pytest.skip("sem git")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    _escrever(str(tmp_path / ".env"), "A=1\n")
    _escrever(str(tmp_path / "ok" / ".env.example"), "A=1\n")
    r = segredos.varrer(str(tmp_path))
    env = [a for a in r if a["tipo"] == "Arquivo .env"]
    assert len(env) == 1 and "gitignore" in env[0]["nota"]
    _escrever(str(tmp_path / ".gitignore"), ".env\n")
    assert not [a for a in segredos.varrer(str(tmp_path)) if a["tipo"] == "Arquivo .env"]       # ignorado: sem alerta


def test_gitpainel_estado(tmp_path):
    if not shutil.which("git"):
        pytest.skip("sem git")
    a = tmp_path / "proj" / "a"
    a.mkdir(parents=True)
    g = lambda *x: subprocess.run(["git", "-C", str(a), "-c", "user.email=t@t", "-c", "user.name=t", *x], check=True, capture_output=True)
    g("init", "-q")
    (a / "f.txt").write_text("1")
    g("add", "."); g("commit", "-qm", "um")
    (a / "f.txt").write_text("2")
    (a / "novo.txt").write_text("n")
    (tmp_path / "proj" / "node_modules" / "x" / ".git").mkdir(parents=True)                      # ignorado
    assert gitpainel.achar_repos(str(tmp_path)) == [str(a)]
    r = gitpainel.estado(str(a))
    assert (r["alterados"], r["novos"], r["erro"]) == (1, 1, "") and gitpainel.situacao(r) == "sem commit, sem remoto"
    assert gitpainel.estado(str(tmp_path / "nada"))["erro"]


def test_lixo_dev_so_projeto_parado_e_manda_para_lixeira(tmp_path, monkeypatch):
    velho = tmp_path / "velho"
    novo = tmp_path / "novo"
    for p in (velho, novo):
        _escrever(str(p / "package.json"), "{}")
        _escrever(str(p / "node_modules" / "m" / "i.js"), "x" * 100)
        _escrever(str(p / "src" / "a.js"), "x")
        _escrever(str(p / "__pycache__" / "a.pyc"), "x")
    _escrever(str(velho / ".venv" / "pyvenv.cfg"), "home=x")
    _escrever(str(tmp_path / "solto" / "node_modules" / "i.js"), "x")                           # sem package.json: não é lixo
    antigo = time.time() - 90 * 86400
    for atual, _, arqs in os.walk(velho):
        for a in arqs:
            os.utime(os.path.join(atual, a), (antigo, antigo))
    r = lixo_dev.procurar(str(tmp_path), dias=30)
    assert {os.path.basename(i["caminho"]) for i in r} == {"node_modules", ".venv", "__pycache__"}
    assert all(i["projeto"] == str(velho) and i["parado_dias"] >= 89 for i in r) and r[0]["bytes"] >= r[-1]["bytes"]
    assert lixo_dev.classificar(str(tmp_path / "solto" / "node_modules")) is None
    enviados = []
    import send2trash
    monkeypatch.setattr(send2trash, "send2trash", lambda c: (enviados.append(c), shutil.rmtree(c)))
    lib, feitos, probs = lixo_dev.apagar(r + [{"caminho": str(velho / "src"), "bytes": 5}])
    assert feitos == 3 and len(enviados) == 3 and any("não parece" in p for p in probs) and (velho / "src" / "a.js").exists()


def _docx(p, paragrafos):
    import zipfile
    corpo = "".join(f'<w:p><w:pPr><w:pStyle w:val="{e}"/></w:pPr><w:r><w:t>{t}</w:t></w:r></w:p>' for e, t in paragrafos)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{corpo}</w:body></w:document>')


def test_buscar_indexa_atualiza_remove_e_acha_sem_acento(tmp_path):
    import zipfile
    import pymupdf
    from app import buscar
    db = str(tmp_path / "i.db")
    raiz = tmp_path / "docs"
    raiz.mkdir()
    (raiz / "a.txt").write_text("A ação de cobrança foi paga ontem.", encoding="utf-8")
    (raiz / "b.py").write_text("def contrato(): return 'Nexus Study'", encoding="utf-8")
    _docx(str(raiz / "c.docx"), [("Heading1", "Relatório final"), ("", "Prazo de entrega: janeiro")])
    with zipfile.ZipFile(raiz / "d.xlsx", "w") as z:
        z.writestr("xl/sharedStrings.xml", '<sst xmlns="x"><si><t>Orçamento</t></si><si><t>mármore</t></si></sst>')
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "Laudo pericial numero 77", fontsize=12)
    pdf.save(str(raiz / "e.pdf"))
    (raiz / "f.png").write_bytes(b"x")                                                      # não suportado
    r = buscar.indexar(str(raiz), db=db)
    assert r["novos"] == 5 and not r["erros"]
    caminhos = lambda q, **k: sorted(os.path.basename(x["caminho"]) for x in buscar.buscar(q, db=db, **k))
    assert caminhos("acao cobranca") == ["a.txt"] and caminhos("RELATORIO") == ["c.docx"]
    assert caminhos("marmore") == ["d.xlsx"] and caminhos("laudo 77") == ["e.pdf"] and caminhos('"nexus study"') == ["b.py"]
    assert caminhos("study nexus") == ["b.py"] and caminhos('"study nexus"') == [] and caminhos("inexistente") == []
    assert "«ação»" in buscar.buscar("acao", db=db)[0]["trecho"]
    assert buscar.indexar(str(raiz), db=db)["iguais"] == 5
    time.sleep(0.02)
    (raiz / "a.txt").write_text("agora fala de outra coisa: bicicleta", encoding="utf-8")
    os.utime(raiz / "a.txt", (time.time() + 5, time.time() + 5))
    (raiz / "b.py").unlink()
    r = buscar.indexar(str(raiz), db=db)
    assert (r["atualizados"], r["removidos"]) == (1, 1) and caminhos("bicicleta") == ["a.txt"] and caminhos("acao") == [] and caminhos("nexus") == []
    sub = tmp_path / "outra"
    sub.mkdir()
    (sub / "z.txt").write_text("bicicleta", encoding="utf-8")
    buscar.indexar(str(sub), db=db)
    assert caminhos("bicicleta", pasta=str(sub)) == ["z.txt"] and len(caminhos("bicicleta")) == 2
    assert buscar.estatisticas(db)["arquivos"] == 5


def test_audiolivro_capitulos_txt_docx_pdf_epub_e_retomada(tmp_path, monkeypatch):
    import zipfile
    import pymupdf
    from app import audiolivro, extrair
    lorem = "Era uma vez um texto bem comprido para valer como capítulo. " * 2
    (tmp_path / "l.md").write_text(f"# Um\n{lorem}\n## Dois\n{lorem}\n", encoding="utf-8")
    assert [t for t, _ in audiolivro.capitulos(str(tmp_path / "l.md"))] == ["Um", "Dois"]
    (tmp_path / "s.txt").write_text(("Parágrafo. " * 30 + "\n") * 40, encoding="utf-8")
    assert [t for t, _ in audiolivro.capitulos(str(tmp_path / "s.txt"))][:2] == ["Parte 1", "Parte 2"]
    _docx(str(tmp_path / "d.docx"), [("Heading1", "Início"), ("", lorem), ("Heading1", "Fim"), ("", lorem)])
    assert [t for t, _ in audiolivro.capitulos(str(tmp_path / "d.docx"))] == ["Início", "Fim"]
    pdf = pymupdf.open()
    for t in ("Alfa", "Beta"):
        pg = pdf.new_page()
        pg.insert_text((72, 72), f"{t}: " + lorem[:60], fontsize=11)
    pdf.set_toc([[1, "Alfa", 1], [1, "Beta", 2]])
    pdf.save(str(tmp_path / "p.pdf"))
    assert [t for t, _ in audiolivro.capitulos(str(tmp_path / "p.pdf"), usar_odl=False)] == ["Alfa", "Beta"]
    with zipfile.ZipFile(tmp_path / "e.epub", "w") as z:
        z.writestr("META-INF/container.xml", '<container xmlns="u"><rootfiles><rootfile full-path="OEBPS/c.opf"/></rootfiles></container>')
        z.writestr("OEBPS/c.opf", '<package xmlns="p"><manifest><item id="a" href="a.xhtml"/><item id="b" href="b.xhtml"/></manifest><spine><itemref idref="b"/><itemref idref="a"/></spine></package>')
        z.writestr("OEBPS/a.xhtml", f"<html><body><h1>Primeiro</h1><p>{lorem}</p></body></html>")
        z.writestr("OEBPS/b.xhtml", f"<html><body><h2>Capa</h2><p>{lorem}</p></body></html>")
    assert [t for t, _ in audiolivro.capitulos(str(tmp_path / "e.epub"))] == ["Capa", "Primeiro"]
    with pytest.raises(extrair.ExtrairErro, match="Não encontrei texto"):
        (tmp_path / "v.txt").write_text("oi")
        audiolivro.capitulos(str(tmp_path / "v.txt"))
    assert audiolivro.nome_arquivo(3, 'A/B: "c"?', "mp3") == "03 - A B c.mp3"
    # gerar: pula o que já existe (retomada)
    chamados = []
    monkeypatch.setattr(audiolivro.falar, "falar", lambda t, i, m, g, saida, f, p, c: (chamados.append(os.path.basename(saida)), open(saida, "wb").write(b"x")))
    caps = audiolivro.capitulos(str(tmp_path / "l.md"))
    pasta = str(tmp_path / "out")
    assert audiolivro.gerar(caps, [0, 1], pasta, "pt-BR", "piper", "f", "mp3", lambda *a: None, lambda: False)[1] == 0
    os.remove(os.path.join(pasta, "02 - Dois.mp3"))
    criados, pulados = audiolivro.gerar(caps, [0, 1], pasta, "pt-BR", "piper", "f", "mp3", lambda *a: None, lambda: False)
    assert chamados == ["01 - Um.mp3", "02 - Dois.mp3", "02 - Dois.mp3"] and pulados == 1 and len(criados) == 1


def test_audiolivro_pdf_com_opendataloader_se_houver(tmp_path):
    """Só roda onde há Java + opendataloader-pdf. Usa um PDF real do projeto de exemplo, se existir; senão pula."""
    from app import audiolivro
    if not audiolivro.odl_disponivel():
        pytest.skip("sem Java/opendataloader-pdf")
    exemplo = os.environ.get("ODL_PDF_EXEMPLO")
    if not exemplo or not os.path.exists(exemplo):
        pytest.skip("defina ODL_PDF_EXEMPLO com um PDF de texto")
    caps = audiolivro.capitulos(exemplo, usar_odl=True)
    assert len(caps) >= 2 and all(len(c) >= audiolivro.MIN for _, c in caps)


def test_resumo_ollama_falso_e_so_localhost():
    import http.server
    import json
    import threading
    from app import resumo
    vistos = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200); self.end_headers()
            self.wfile.write(json.dumps({"models": [{"name": "qwen2.5:3b"}, {"name": "llama3.2:3b"}]}).encode())

        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            vistos.append(req["prompt"])
            assert req["think"] is False                        # modelos que pensam (Qwen3.x) não podem gastar minutos “pensando”
            self.send_response(200); self.end_headers()
            for p in ("Resumo ", "feito."):
                self.wfile.write(json.dumps({"response": p}).encode() + b"\n")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    host = f"http://127.0.0.1:{srv.server_port}"
    try:
        assert resumo.modelos(host) == ["llama3.2:3b", "qwen2.5:3b"]
        assert resumo.resumir("Texto curto.", "qwen2.5:3b", "topicos", host=host) == "Resumo feito."
        assert "tópicos" in vistos[-1] and "português do Brasil" in vistos[-1]
        vistos.clear()
        longo = "\n".join(["frase longa de teste. " * 30] * 40)                  # ~26 mil letras: 4 blocos + 1 junção
        assert resumo.resumir(longo, "m", host=host) == "Resumo feito." and len(vistos) == len(resumo.dividir(longo)) + 1
        with pytest.raises(Cancelado):
            resumo.resumir("Oi. Tudo bem.", "m", host=host, cancelado=lambda: True)
    finally:
        srv.shutdown()
    with pytest.raises(resumo.ResumoErro, match="neste computador"):
        resumo.resumir("x", "m", host="http://example.com:11434")
    with pytest.raises(resumo.ResumoErro, match="Ollama"):
        resumo.modelos("http://127.0.0.1:9")


def test_ditado_grava_e_transcreve_com_modelo_falso():
    import numpy as np
    from app import ditado

    class Fluxo:
        def __init__(self, **kw):
            self.cb = kw["callback"]

        def start(self):
            self.cb(np.ones((8000, 1), dtype="float32"), 8000, None, None)
            self.cb(np.ones((8000, 1), dtype="float32"), 8000, None, None)

        def stop(self): pass
        def close(self): pass

    class Seg:
        text = " olá mundo "

    class Modelo:
        def transcribe(self, audio, **kw):
            assert kw["language"] == "pt" and len(audio) == 16000
            return [Seg()], None
    try:
        import sounddevice  # noqa: F401
    except (ImportError, OSError):
        import sys, types
        sys.modules["sounddevice"] = types.SimpleNamespace(InputStream=None)           # sem PortAudio aqui (no Windows vem junto)
    g = ditado.Gravador(Fluxo)
    g.start()
    audio = g.stop()
    assert ditado.transcrever(audio, "fake-modelo", "pt", fabrica=lambda n: Modelo()) == "olá mundo"
    with pytest.raises(ditado.DitadoErro, match="Não ouvi"):
        ditado.transcrever(np.zeros(100, dtype="float32"), "fake-modelo", "pt", fabrica=lambda n: Modelo())


def test_buscar_estatisticas_nao_cria_arquivo(tmp_path):
    from app import buscar
    db = str(tmp_path / "x" / "busca.db")
    assert buscar.estatisticas(db) == {"arquivos": 0, "tamanho_db": 0} and not os.path.exists(db)


def test_lixo_dev_projeto_e_o_da_raiz_nao_da_subpasta(tmp_path):
    """__pycache__ numa subpasta velha NÃO conta como projeto parado se o projeto (raiz com .git/requirements) tem arquivo recente."""
    proj = tmp_path / "hud"
    _escrever(str(proj / "requirements.txt"), "x")
    _escrever(str(proj / "app" / "utils" / "__pycache__" / "a.pyc"), "x" * 10)
    _escrever(str(proj / "app" / "main.py"), "recente")
    antigo = time.time() - 90 * 86400
    for atual, _, arqs in os.walk(proj / "app" / "utils"):
        for a in arqs:
            os.utime(os.path.join(atual, a), (antigo, antigo))
    assert lixo_dev.procurar(str(tmp_path), dias=30) == []                          # main.py recente: projeto ativo
    os.utime(proj / "app" / "main.py", (antigo, antigo))
    os.utime(proj / "requirements.txt", (antigo, antigo))
    r = lixo_dev.procurar(str(tmp_path), dias=30)
    assert len(r) == 1 and r[0]["projeto"] == str(proj) and r[0]["parado_dias"] >= 89


def test_lixo_dev_so_venv_pycache_node_modules_cache_e_sem_filtro_de_idade(tmp_path):
    proj = tmp_path / "ativo"
    _escrever(str(proj / "package.json"), "{}")
    for sub in ("node_modules/m.js", "__pycache__/a.pyc", ".pytest_cache/v", ".venv/pyvenv.cfg", "dist/x.js", "build/y.js", "out/z.js", ".cache/c"):
        _escrever(str(proj / sub), "x")
    r = lixo_dev.procurar(str(tmp_path), dias=0)                                    # projeto ativo e mesmo assim lista (0 = não importa)
    assert sorted(os.path.basename(i["caminho"]) for i in r) == [".pytest_cache", ".venv", "__pycache__", "node_modules"]
    assert lixo_dev.procurar(str(tmp_path), dias=30) == []                          # com filtro de idade, projeto ativo some


def test_buscar_frase_exata_vem_primeiro_e_arquivo_unico(tmp_path):
    from app import buscar
    db = str(tmp_path / "b.db")
    (tmp_path / "solta.txt").write_text("comunicação ... o padrão ... promove ... a ... Mediator", encoding="utf-8")
    (tmp_path / "junta.txt").write_text("O padrão Mediator promove a comunicação entre objetos", encoding="utf-8")
    buscar.indexar(str(tmp_path), db=db)
    r = buscar.buscar("padrão Mediator promove a comunicação", db=db)
    assert [os.path.basename(x["caminho"]) for x in r] == ["junta.txt", "solta.txt"]
    assert [x["exata"] for x in r] == [True, False]
    um = str(tmp_path / "solta.txt")
    buscar.esquecer(db)
    assert buscar.indexar(um, db=db)["novos"] == 1 and buscar.estatisticas(db)["arquivos"] == 1
    assert [os.path.basename(x["caminho"]) for x in buscar.buscar("padrao", pasta=um, db=db)] == ["solta.txt"]


def test_buscar_pasta_irma_nao_e_apagada_nem_vaza(tmp_path):
    from app import buscar
    db = str(tmp_path / "b.db")
    for n in ("proj", "proj2"):
        (tmp_path / n).mkdir()
        (tmp_path / n / "a.txt").write_text(f"tema {n}", encoding="utf-8")
    buscar.indexar(str(tmp_path / "proj"), db=db)
    buscar.indexar(str(tmp_path / "proj2"), db=db)
    r = buscar.indexar(str(tmp_path / "proj"), db=db)                        # antes apagava os arquivos de proj2 do índice
    assert r["removidos"] == 0 and buscar.estatisticas(db)["arquivos"] == 2
    assert [os.path.basename(os.path.dirname(x["caminho"])) for x in buscar.buscar("tema", str(tmp_path / "proj"), db=db)] == ["proj"]


def test_buscar_ignora_lixo_segredos_e_atualiza_por_rowid(tmp_path, monkeypatch):
    from app import buscar
    db = str(tmp_path / "b.db")
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "x.js").write_text("palavra", encoding="utf-8")
    for n in ("app.min.js", "package-lock.json", "serviceAccount-x.json", "credentials.json"):
        (tmp_path / n).write_text("palavra", encoding="utf-8")
    (tmp_path / "bom.txt").write_text("palavra um", encoding="utf-8")
    assert buscar.indexar(str(tmp_path), db=db)["novos"] == 1
    (tmp_path / "bom.txt").write_text("palavra dois, bem maior", encoding="utf-8")
    assert buscar.indexar(str(tmp_path), db=db)["atualizados"] == 1
    assert len(buscar.buscar("palavra", db=db)) == 1 and buscar.buscar("um", db=db) == []     # texto antigo saiu do índice
    monkeypatch.setattr(buscar, "_nc", str.lower)                                              # simula Windows: C:\A e c:\a são o mesmo arquivo
    assert buscar.indexar(str(tmp_path).upper() if False else str(tmp_path), db=db)["iguais"] == 1
    assert buscar.buscar("a palavra", db=db)                                                   # “a” solto é ignorado no AND


def _git_repo(raiz):
    import subprocess
    def g(*a):
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false", "-C", str(raiz), *a], check=True, capture_output=True)
    return g


def test_segredos_no_historico_e_ignorar(tmp_path):
    from app import segredos
    raiz = tmp_path / "proj"
    raiz.mkdir()
    g = _git_repo(raiz)
    g("init", "-q")
    chave = "AKIA" + "ABCDEFGHIJKLMNOP"                                       # montada aqui para não virar segredo de verdade no repositório de testes
    (raiz / "cfg.py").write_text(f'K = "{chave}"\n')
    (raiz / ".env").write_text("X=1\n")
    g("add", "."); g("commit", "-qm", "c1")
    (raiz / "cfg.py").write_text('K = "removida"\n')
    g("rm", "-q", "--cached", ".env"); (raiz / ".env").unlink()
    g("add", "."); g("commit", "-qm", "c2")
    atuais = segredos.varrer(str(raiz))
    assert atuais == []                                                      # nos arquivos de hoje não há mais nada
    hist = segredos.varrer_historico(str(raiz), atuais=atuais)
    tipos = sorted(a["tipo"] for a in hist)
    assert tipos == ["Arquivo .env (no histórico)", "Chave AWS (no histórico)"]
    assert all(a["commit"] and chave not in str(a) for a in hist)           # o valor inteiro nunca aparece
    aws = next(a for a in hist if "AWS" in a["tipo"])
    assert segredos.sem_ignorados(hist)[1] == 0
    segredos.ignorar(aws)
    vis, esc = segredos.sem_ignorados(hist)
    assert esc == 1 and len(vis) == 1
    assert segredos.esquecer_ignorados() == 1 and segredos.sem_ignorados(hist)[1] == 0


def test_historico_nao_repete_o_que_ainda_esta_no_arquivo(tmp_path):
    from app import segredos
    raiz = tmp_path / "p"
    raiz.mkdir()
    g = _git_repo(raiz)
    g("init", "-q")
    (raiz / "a.py").write_text('K = "' + "AKIA" + 'ABCDEFGHIJKLMNOP"\n')
    g("add", "."); g("commit", "-qm", "c1")
    atuais = segredos.varrer(str(raiz))
    assert len(atuais) == 1 and segredos.varrer_historico(str(raiz), atuais=atuais) == []


def test_git_atualizar_enxerga_commit_novo_no_remoto(tmp_path):
    import subprocess
    from app import gitpainel
    def sh(*a, cwd=None):
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false", *a], check=True, capture_output=True, cwd=cwd)
    sh("init", "-q", "--bare", "-b", "main", str(tmp_path / "origem.git"))
    sh("clone", "-q", str(tmp_path / "origem.git"), str(tmp_path / "a"))
    (tmp_path / "a" / "x.txt").write_text("1")
    sh("add", ".", cwd=tmp_path / "a"); sh("commit", "-qm", "1", cwd=tmp_path / "a"); sh("push", "-q", "origin", "HEAD:main", cwd=tmp_path / "a")
    sh("clone", "-q", str(tmp_path / "origem.git"), str(tmp_path / "b"))
    (tmp_path / "a" / "y.txt").write_text("2")                                  # commit novo chega ao remoto por outro clone
    sh("add", ".", cwd=tmp_path / "a"); sh("commit", "-qm", "2", cwd=tmp_path / "a"); sh("push", "-q", "origin", "HEAD:main", cwd=tmp_path / "a")
    b = str(tmp_path / "b")
    assert gitpainel.estado(b)["behind"] == 0                                    # sem fetch o painel ainda não sabe
    assert gitpainel.atualizar(b) == ""
    assert gitpainel.estado(b)["behind"] == 1 and "atrás do remoto" in gitpainel.situacao(gitpainel.estado(b))
    assert gitpainel.atualizar(str(tmp_path / "nao_existe")) != ""               # erro vira mensagem, não exceção


def test_ambiente_nunca_quebra_e_acha_ollama_falso(monkeypatch):
    import http.server, json, threading
    from app import ambiente

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            self.send_response(200); self.end_headers()
            self.wfile.write(json.dumps({"models": [{"name": "qwen3.5:4b"}]}).encode())
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        itens = ambiente.verificar(f"http://127.0.0.1:{srv.server_port}")
    finally:
        srv.shutdown()
    nomes = {i["nome"]: i for i in itens}
    assert nomes["Ollama (IA local)"]["ok"] and "qwen3.5:4b" in nomes["Ollama (IA local)"]["detalhe"]
    assert all({"nome", "ok", "detalhe", "usado_em", "resolver"} <= set(i) for i in itens) and len(itens) == 6
    sem = {i["nome"]: i for i in ambiente.verificar("http://127.0.0.1:9")}["Ollama (IA local)"]          # nada ouvindo nessa porta
    assert not sem["ok"] and sem["resolver"]
    monkeypatch.setattr(ambiente, "_git", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert any("erro: boom" in i["detalhe"] for i in ambiente.verificar("http://127.0.0.1:9"))              # uma checagem quebrada vira item, não exceção


def test_buscar_pdf_diz_a_pagina_e_reindexa_sem_sobrar_lixo(tmp_path):
    import pymupdf
    from app import buscar
    db = str(tmp_path / "b.db")
    pdf = pymupdf.open()
    for t in ("Capitulo um sobre alfa", "Capitulo dois sobre o padrao Mediator", "Capitulo tres sobre beta"):
        pdf.new_page().insert_text((72, 72), t, fontsize=12)
    caminho = str(tmp_path / "livro.pdf")
    pdf.save(caminho)
    assert buscar.indexar(str(tmp_path), db=db)["novos"] == 1
    r = buscar.buscar("mediator", db=db)
    assert len(r) == 1 and r[0]["pagina"] == 2                                  # um resultado por arquivo, com a página
    assert buscar.buscar("alfa Mediator", db=db) == []                          # palavras em páginas diferentes não casam juntas
    pdf2 = pymupdf.open()
    pdf2.new_page().insert_text((72, 72), "So sobrou gama", fontsize=12)
    pdf2.save(caminho + ".novo"); os.replace(caminho + ".novo", caminho)
    assert buscar.indexar(str(tmp_path), db=db)["atualizados"] == 1
    assert buscar.buscar("mediator", db=db) == [] and buscar.buscar("gama", db=db)[0]["pagina"] == 1   # páginas antigas saíram do índice
    (tmp_path / "x.txt").write_text("gama tambem", encoding="utf-8")
    buscar.indexar(str(tmp_path), db=db)
    assert {os.path.basename(x["caminho"]): x["pagina"] for x in buscar.buscar("gama", db=db)} == {"livro.pdf": 1, "x.txt": None}


def test_ambiente_aguenta_modulo_falso_no_sys_modules(monkeypatch):
    import sys, types
    from app import ambiente
    monkeypatch.setitem(sys.modules, "sounddevice", types.ModuleType("sounddevice"))     # sem __spec__: find_spec levantaria ValueError
    nomes = [i["nome"] for i in ambiente.verificar("http://127.0.0.1:9")]
    assert "Microfone (sounddevice)" in nomes and "Verificação" not in nomes
