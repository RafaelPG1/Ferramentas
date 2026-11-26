"""Duplicadas, Renomear em lote e Texto: motores (sem Qt) e as telas de verdade (clica e confere os arquivos em disco)."""
import os
import time
from pathlib import Path

import pytest

from app import duplicadas as D, renomear as R, texto as T
from tests.test_interface import esperar, jan  # noqa: F401  (jan é uma fixture)


def _w(p, dados, mtime=None):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(dados if isinstance(dados, bytes) else dados.encode())
    if mtime:
        os.utime(p, (mtime, mtime))
    return p


@pytest.fixture
def arvore(tmp_path):
    """3 cópias do mesmo arquivo + um do mesmo tamanho mas diferente + 2 grandes que só diferem depois do 1º MiB."""
    _w(tmp_path / "a/x.bin", "AAAA", 1000)
    _w(tmp_path / "b/y.bin", "AAAA", 2000)
    _w(tmp_path / "c/x (1).bin", "AAAA", 500)             # a mais antiga, mas com "(1)": não deve ser o ★
    _w(tmp_path / "d/outro.bin", "BBBB", 1000)            # mesmo tamanho, conteúdo diferente
    comum = os.urandom(1 << 20)
    _w(tmp_path / "g/p1.dat", comum + b"X" * 4096, 100)
    _w(tmp_path / "g/p2.dat", comum + b"Y" * 4096, 100)   # começo igual, fim diferente
    _w(tmp_path / "g/p3.dat", comum + b"X" * 4096, 200)
    _w(tmp_path / "vazio1", b"")
    _w(tmp_path / "vazio2", b"")
    _w(tmp_path / ".git/obj1", "AAAA")                    # ignorado
    return tmp_path


def test_procurar_acha_so_conteudo_identico(arvore):
    r = D.procurar(str(arvore))
    nomes = [sorted(os.path.basename(a.path) for a in g.arquivos) for g in r.grupos]
    assert sorted(nomes) == sorted([["p1.dat", "p3.dat"], ["x (1).bin", "x.bin", "y.bin"]])
    assert r.grupos[0].tamanho > 1 << 20                  # ordenado por espaço repetido: o grande vem primeiro
    g = next(g for g in r.grupos if len(g.arquivos) == 3)
    assert os.path.basename(g.arquivos[0].path) == "x.bin"      # ★ = mais antigo SEM "(1)"; "x (1)" fica por último


def test_procurar_ignora_hardlink_e_link_simbolico(tmp_path):
    a = _w(tmp_path / "a.txt", "conteudo")
    os.link(a, tmp_path / "hard.txt")
    os.symlink(a, tmp_path / "sym.txt")
    assert D.procurar(str(tmp_path)).grupos == []          # nenhum é uma cópia de verdade


def test_procurar_sem_subpastas_e_cancelar(arvore):
    assert D.procurar(str(arvore), subpastas=False).grupos == []
    with pytest.raises(D.Cancelado):
        D.procurar(str(arvore), cancelado=lambda: True)


def _busca(arvore):
    r = D.procurar(str(arvore))
    return r, next(g for g in r.grupos if len(g.arquivos) == 3)


def test_remover_recusa_marcar_todas_as_copias(arvore):
    r, g = _busca(arvore)
    todos = {a.path for a in g.arquivos}
    with pytest.raises(ValueError, match="todos os arquivos estão marcados"):
        D.remover(r.grupos, todos, "excluir", str(arvore))
    assert all(os.path.exists(p) for p in todos)           # nada foi tocado


def test_quarentena_move_mantem_estrutura_e_anota_manifesto(arvore):
    r, g = _busca(arvore)
    marc = {g.arquivos[1].path, g.arquivos[2].path}
    out = D.remover(r.grupos, marc, "quarentena", str(arvore))
    assert sorted(out.feitos) == sorted(marc) and not out.falhas and out.liberado == 8
    assert os.path.exists(g.arquivos[0].path) and not any(os.path.exists(p) for p in marc)
    assert len(list((arvore / D.QUARENTENA).rglob("*.bin"))) == 2
    assert (arvore / D.QUARENTENA / D.MANIFESTO).read_text(encoding="utf-8-sig").count("\n") == 3   # cabeçalho + 2
    assert D.procurar(str(arvore)).grupos[0].tamanho > 1 << 20      # a quarentena não entra na busca seguinte


def test_excluir_apaga_so_o_marcado(arvore):
    r, g = _busca(arvore)
    alvo = g.arquivos[2].path
    out = D.remover(r.grupos, {alvo}, "excluir", str(arvore))
    assert out.feitos == [alvo] and not os.path.exists(alvo) and os.path.exists(g.arquivos[0].path)


def test_arquivo_que_mudou_depois_da_busca_nao_e_tocado(arvore):
    r, g = _busca(arvore)
    alvo = Path(g.arquivos[2].path)
    alvo.write_text("OUTRA COISA MAIOR")                   # mudou: tamanho e conteúdo
    out = D.remover(r.grupos, {str(alvo)}, "excluir", str(arvore))
    assert out.feitos == [] and "mudou" in out.falhas[0][1] and alvo.exists()


def test_conteudo_trocado_com_mesmo_tamanho_e_data_e_barrado_pelo_hash(arvore):
    r, g = _busca(arvore)
    alvo = Path(g.arquivos[2].path)
    st = alvo.stat()
    alvo.write_bytes(b"ZZZZ")                              # mesmo tamanho
    os.utime(alvo, ns=(st.st_atime_ns, st.st_mtime_ns))    # e mesma data: só o hash denuncia
    out = D.remover(r.grupos, {str(alvo)}, "excluir", str(arvore))
    assert out.feitos == [] and "conteúdo" in out.falhas[0][1] and alvo.exists()


def test_se_as_copias_que_ficariam_sumiram_recusa(arvore):
    r, g = _busca(arvore)
    os.remove(g.arquivos[0].path)
    os.remove(g.arquivos[1].path)
    with pytest.raises(ValueError, match="sumiu ou mudou"):
        D.remover(r.grupos, {g.arquivos[2].path}, "excluir", str(arvore))
    assert os.path.exists(g.arquivos[2].path)


def test_cancelar_no_meio_devolve_o_que_ja_foi_feito(arvore):
    r, g = _busca(arvore)
    primeiro = g.arquivos[1].path                          # é o primeiro a ser apagado
    out = D.remover(r.grupos, {primeiro, g.arquivos[2].path}, "excluir", str(arvore), lambda: not os.path.exists(primeiro))
    assert out.cancelado and out.feitos == [primeiro] and os.path.exists(g.arquivos[2].path)


def test_nomes_parecidos_de_musica_viram_um_grupo(tmp_path):
    for n, c in (("1.OH GRANDE AMOR.mp3", "a"), ("OH GRANDE AMOR.mp3", "bb"), ("26_OH_GRANDE_AMOR.mp3", "ccc"), ("OUTRA MUSICA.mp3", "d")):
        _w(tmp_path / n, c)
    (g,) = D.procurar(str(tmp_path)).grupos
    assert [os.path.basename(a.path) for a in g.arquivos][0] == "OH GRANDE AMOR.mp3"        # ★ = nome limpo
    assert sorted(os.path.basename(a.path) for a in g.arquivos[1:]) == ["1.OH GRANDE AMOR.mp3", "26_OH_GRANDE_AMOR.mp3"]
    assert g.n_iguais == 0 and g.sobra == 0                                                  # conteúdos diferentes: só palpite
    assert D.procurar(str(tmp_path), nomes=False).grupos == []                              # sem a opção, não aparece


def test_copias_do_windows_mesmo_vazias_sao_achadas(tmp_path):
    for n in ("teste.txt", "teste - Copia.txt", "teste - Copia (2).txt", "teste verdeiro.txt", "oi tudo bem.txt"):
        _w(tmp_path / n, b"")                                                                # como no Explorer: "Novo documento" copiado
    (g,) = D.procurar(str(tmp_path)).grupos
    assert os.path.basename(g.arquivos[0].path) == "teste.txt" and len(g.arquivos) == 3 and g.n_iguais == 2


def test_remover_membro_so_de_nome_parecido_e_avisa_quantos_diferem(tmp_path):
    _w(tmp_path / "Musica.mp3", "aaa")
    outro = _w(tmp_path / "1.Musica.mp3", "bbbb")
    r = D.procurar(str(tmp_path))
    assert D.sem_copia_exata(r.grupos, {str(outro)}) == 1
    out = D.remover(r.grupos, {str(outro)}, "quarentena", str(tmp_path))
    assert out.feitos == [str(outro)] and (tmp_path / "Musica.mp3").exists() and not outro.exists()


# ───────────── renomear ─────────────
def _arqs(d, *nomes):
    return [str(_w(Path(d) / n, n)) for n in nomes]


def test_renomear_modelo_numera_em_ordem_natural(tmp_path):
    a = _arqs(tmp_path, "f10.jpg", "f2.jpg", "f1.jpg")
    plano = R.planejar(R.listar(a), R.Regra(trocar="Foto {n}", digitos=2))
    assert [(os.path.basename(i.origem), i.novo) for i in plano] == [("f1.jpg", "Foto 01.jpg"), ("f2.jpg", "Foto 02.jpg"), ("f10.jpg", "Foto 03.jpg")]   # {n} conta a posição, não o número velho


def test_renomear_troca_caixa_e_extensao(tmp_path):
    a = _arqs(tmp_path, "Meu ARQUIVO velho.JPG")
    (i,) = R.planejar(a, R.Regra(procurar="VELHO", trocar="novo", caixa="titulo", ext_min=True))
    assert i.novo == "Meu Arquivo Novo.jpg" and not i.erro


def test_renomear_pasta_pega_so_os_arquivos_de_dentro(tmp_path):
    _arqs(tmp_path, "a.txt", "b.txt", "sub/c.txt", "desktop.ini")
    assert [os.path.basename(p) for p in R.listar([str(tmp_path)])] == ["a.txt", "b.txt"]


@pytest.mark.parametrize("modelo,erro", [("con", "reservado"), ("a:b", "proibido"), ("fim.", "ponto"), ("{nome}?", "proibido")])
def test_renomear_recusa_nomes_invalidos(tmp_path, modelo, erro):
    (i,) = R.planejar(_arqs(tmp_path, "x"), R.Regra(trocar=modelo))      # sem extensão: o ponto ficaria no fim
    assert erro in i.erro


def test_renomear_detecta_conflitos(tmp_path):
    a = _arqs(tmp_path, "a.txt", "b.txt", "z.txt")
    dois = R.planejar(a[:2], R.Regra(trocar="igual"))
    assert all("mesmo nome" in i.erro for i in dois)
    (existe,) = R.planejar(a[:1], R.Regra(procurar="a", trocar="z"))
    assert "já existe" in existe.erro


def test_aplicar_troca_nomes_entre_si_e_desfaz(tmp_path):
    a, b = _arqs(tmp_path, "a.txt", "b.txt")
    R.aplicar([(a, b), (b, a)])
    assert Path(a).read_text() == "b.txt" and Path(b).read_text() == "a.txt"


def test_aplicar_falha_no_meio_devolve_tudo(tmp_path):
    a, c, ocupado = _arqs(tmp_path, "a.txt", "c.txt", "ocupado.txt")
    with pytest.raises(OSError):
        R.aplicar([(a, str(tmp_path / "novo.txt")), (c, ocupado)])
    assert sorted(os.listdir(tmp_path)) == ["a.txt", "c.txt", "ocupado.txt"]      # nada sobrou nem mudou


# ───────────── texto ─────────────
def test_texto_contar_e_linhas_repetidas_e_troca():
    assert T.contar("um dois\ntrês") == {"caracteres": 12, "sem_espacos": 10, "palavras": 3, "linhas": 2}
    assert T.sem_duplicadas("a\nb\na\n  b \nA\n") == ("a\nb\nA\n", 2)
    assert T.sem_duplicadas("a\nA\n", ignorar_caixa=True) == ("a\n", 1)
    assert T.trocar_lote("gato Gato cão", "gato => cachorro\ncão=>peixe", True) == ("cachorro cachorro peixe", 3)
    with pytest.raises(ValueError, match="Linha 2"):
        T.trocar_lote("x", "a=>b\nsem seta")
    with pytest.raises(ValueError, match="Linha 1"):
        T.trocar_lote("x", " => b")


# ───────────── telas ─────────────
def _procurar(jan, pasta):
    jan.menu.setCurrentRow(6)
    jan.d_pasta.campo.setText(str(pasta))
    jan.b_procurar.click()
    esperar(lambda: jan.tarefa is None)


def test_tela_duplicadas_procura_marca_e_move_para_quarentena(jan, arvore):
    _procurar(jan, arvore)
    assert jan.d_arvore.topLevelItemCount() == 2 and "grupos" in jan.rotulo.text()
    assert not jan.b_quar.isEnabled()                          # nada marcado, nada a fazer
    jan._dup_marcar_copias()
    assert jan.b_quar.isEnabled() and "marcados" in jan.d_resumo.text()
    jan.b_quar.click()
    esperar(lambda: jan.tarefa is None)
    assert "quarentena" in jan.rotulo.text() and (arvore / "a/x.bin").exists()
    assert not (arvore / "b/y.bin").exists() and jan.d_arvore.topLevelItemCount() == 0
    assert not jan.b_quar.isEnabled()


def test_tela_duplicadas_marcar_copias_ignora_quem_so_tem_nome_parecido(jan, tmp_path):
    _w(tmp_path / "Musica.mp3", "aaa")
    _w(tmp_path / "Musica - Copia.mp3", "aaa")
    _w(tmp_path / "1.Musica.mp3", "bbbb")                         # nome parecido, conteúdo diferente
    _procurar(jan, tmp_path)
    jan.b_marcar.click()                                          # o clique de verdade (um bug antigo desmarcava tudo)
    assert {os.path.basename(p) for p in jan._dup_marcados()} == {"Musica - Copia.mp3"}
    textos = [it.text(4) for it in jan._dup_itens()]
    assert sorted(textos) == ["DIFERENTE do ★", "idêntico ao ★", "manter"]


def test_tela_duplicadas_marcar_exceto_estrela_clicando_marca_as_copias(jan, arvore):
    _procurar(jan, arvore)
    jan.b_marcar.click()
    assert {os.path.basename(p) for p in jan._dup_marcados()} == {"y.bin", "x (1).bin", "p3.dat"} and jan.b_quar.isEnabled()


def test_tela_duplicadas_sem_copia_exata_explica_porque_nao_marcou(jan, tmp_path):
    _w(tmp_path / "Musica.mp3", "aaa")
    _w(tmp_path / "1.Musica.mp3", "bbbb")
    _procurar(jan, tmp_path)
    jan.b_marcar.click()
    assert jan._dup_marcados() == set() and "Nenhuma cópia exata" in jan.rotulo.text()


def test_tela_duplicadas_marcar_tudo_de_um_grupo_e_recusado(jan, arvore):
    _procurar(jan, arvore)
    for it in jan._dup_itens():
        it.setCheckState(0, J_CHECKED)
    jan.b_quar.click()
    assert jan.tarefa is None and jan.rotulo.property("tipo") == "erro" and "todos os arquivos estão marcados" in jan.rotulo.text()
    assert (arvore / "b/y.bin").exists()


def test_tela_duplicadas_excluir_pede_confirmacao_e_cancelar_nao_apaga(jan, arvore, monkeypatch):
    _procurar(jan, arvore)
    jan._dup_marcar_copias()
    monkeypatch.setattr(jan, "_perguntar", lambda *a, **k: (False, False))
    jan.b_dexcluir.click()
    assert jan.tarefa is None and (arvore / "b/y.bin").exists()
    monkeypatch.setattr(jan, "_perguntar", lambda *a, **k: (True, False))
    jan.b_dexcluir.click()
    esperar(lambda: jan.tarefa is None)
    assert not (arvore / "b/y.bin").exists() and (arvore / "a/x.bin").exists()


def test_tela_renomear_previa_aplica_e_desfaz(jan, tmp_path):
    a = _arqs(tmp_path / "fotos", "IMG_2.JPG", "IMG_10.JPG", "IMG_1.JPG")
    jan.menu.setCurrentRow(7)
    jan.r_orig.definir([str(tmp_path / "fotos")])
    assert jan.r_tab.rowCount() == 3 and not jan.b_renomear.isEnabled()          # nomes iguais: nada a fazer
    jan.r_trocar.setText("Viagem {n}")
    jan.r_digitos.setValue(2)
    jan.r_ext.setChecked(True)
    assert jan.r_tab.item(0, 1).text() == "Viagem 01.jpg" and jan.b_renomear.isEnabled()
    jan.b_renomear.click()
    assert sorted(os.listdir(tmp_path / "fotos")) == ["Viagem 01.jpg", "Viagem 02.jpg", "Viagem 03.jpg"]
    assert (tmp_path / "fotos/Viagem 01.jpg").read_text() == "IMG_1.JPG" and jan.b_desfazer_ren.isEnabled()
    jan.b_desfazer_ren.click()
    assert sorted(os.listdir(tmp_path / "fotos")) == ["IMG_1.JPG", "IMG_10.JPG", "IMG_2.JPG"]


def test_tela_renomear_com_conflito_nao_deixa_aplicar(jan, tmp_path):
    _arqs(tmp_path, "a.txt", "b.txt")
    jan.menu.setCurrentRow(7)
    jan.r_orig.definir([str(tmp_path)])
    jan.r_trocar.setText("igual")
    assert not jan.b_renomear.isEnabled() and "problema" in jan.r_resumo.text()
    jan.b_renomear.click()
    assert sorted(os.listdir(tmp_path)) == ["a.txt", "b.txt"]


def test_tela_texto_conta_remove_repetidas_troca_e_desfaz(jan):
    jan.menu.setCurrentRow(8)
    jan.t_ed.setPlainText("casa\nCasa\ncasa\ncarro")
    assert "4 palavras" in jan.t_contagem.text() and "4 linhas" in jan.t_contagem.text()
    jan.t_ign.setChecked(True)
    jan._t_sem_duplicadas()
    assert jan.t_ed.toPlainText() == "casa\ncarro"
    jan.t_pares.setPlainText("casa => lar")
    jan._t_trocar()
    assert jan.t_ed.toPlainText() == "lar\ncarro"
    jan.t_ed.undo()
    assert jan.t_ed.toPlainText() == "casa\ncarro"             # trocar foi um passo só
    jan.t_pares.setPlainText("sem seta")
    jan._t_trocar()
    assert jan.t_pares.property("erro") and "Linha 1" in jan.rotulo.text()


def test_tela_texto_abre_arquivo_antigo_do_windows(jan, tmp_path):
    p = tmp_path / "velho.txt"
    p.write_bytes("ação é coração".encode("cp1252"))
    jan._t_abrir(str(p))
    assert jan.t_ed.toPlainText() == "ação é coração"


from PySide6.QtCore import Qt  # noqa: E402
J_CHECKED = Qt.Checked


def test_caixas_numericas_mostram_o_valor(jan):
    """Regressão: com setas escondidas o campo de digitar ficava com 1 pixel de largura (caixa vazia)."""
    from PySide6.QtWidgets import QDoubleSpinBox, QSpinBox
    for pg in range(len(jan.menu.ordem)):
        jan.menu.setCurrentRow(pg)
        for _ in range(3):
            jan.repaint()
            QApplication.processEvents()
        for cls in (QSpinBox, QDoubleSpinBox):
            for sp in jan.findChildren(cls):
                if sp.isVisible():
                    assert sp.lineEdit().width() > 30, (pg, sp.objectName(), sp.lineEdit().width())


from PySide6.QtWidgets import QApplication  # noqa: E402


def test_renomear_procurar_vazio_troca_o_nome_inteiro_e_procurar_cheio_so_o_trecho(tmp_path):
    a = _arqs(tmp_path, "teste 1.txt", "teste 2.txt")
    assert [i.novo for i in R.planejar(a, R.Regra(procurar="teste", trocar="muito"))] == ["muito 1.txt", "muito 2.txt"]
    assert [i.novo for i in R.planejar(a, R.Regra(trocar="{nome} - {n}", inicio=5))] == ["teste 1 - 5.txt", "teste 2 - 6.txt"]
    assert [i.novo for i in R.planejar(a, R.Regra())] == ["teste 1.txt", "teste 2.txt"]          # nada preenchido: nada muda


# ───────────── ordem dos botões nas caixas: (Cancelar | confirmar), cancelar à esquerda ─────────────
def _ordem_e_clicar(indice):
    """Dentro da caixa aberta: devolve os rótulos da esquerda para a direita e clica no botão `indice`."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QPushButton
    ordem = []

    def f():
        w = QApplication.activeModalWidget()
        bs = sorted(w.findChildren(QPushButton), key=lambda b: b.mapTo(w, b.rect().topLeft()).x())
        ordem.extend(b.text() for b in bs)
        bs[indice].click()
    QTimer.singleShot(150, f)
    return ordem


def test_confirmar_tem_cancelar_a_esquerda_e_confirmar_a_direita(jan):
    ordem = _ordem_e_clicar(-1)
    assert J_confirmar(jan, "Excluir tudo?", "texto", "Excluir") is True and ordem == ["Cancelar", "Excluir"]
    ordem = _ordem_e_clicar(0)
    assert J_confirmar(jan, "Excluir tudo?", "texto", "Excluir") is False


def test_confirmar_fechar_com_esc_conta_como_cancelar(jan):
    from PySide6.QtCore import QTimer
    QTimer.singleShot(150, lambda: QApplication.activeModalWidget().reject())
    assert J_confirmar(jan, "t", "x", "Excluir") is False


def test_caixa_de_conflito_cancelar_a_esquerda_e_manter_ambos_a_direita(jan):
    from app import arquivos as A
    ordem = _ordem_e_clicar(-1)
    v, _ = J_perguntar(jan, "Já existe", "x", [("Cancelar operação", None), ("Pular", "pular"), ("Substituir", "sub"),
                                              ("Manter ambos", "ambos")], 3)
    assert ordem == ["Cancelar operação", "Pular", "Substituir", "Manter ambos"] and v == "ambos"


def test_perguntas_do_legendador_tambem_cancelam_a_esquerda(jan):
    class R:
        def responder(self, v): pass
        def responder_parte(self, v): pass
    jan._perg.trabalho = R()
    ordem = _ordem_e_clicar(0)
    jan._perg.apagar({"ks": [1], "video": "v", "bytes": 1})
    assert ordem == ["Manter", "Apagar as partes"]
    ordem = _ordem_e_clicar(0)
    jan._perg.chk_juntar = jan.a_painel.chk_juntar
    jan._perg.juntar({"n": 2, "video": "v", "pasta": "/p"})
    assert ordem == ["Não juntar (deixar as partes)", "Abrir a pasta das partes", "Juntar agora"]
    ordem = _ordem_e_clicar(0)
    jan._perg.parte({"k": 1, "n": 2, "video": "v", "minutos": 1, "pasta_cortes": "/c", "pasta_resultados": "/r", "prontas": [1, 2]})
    assert ordem[0] == "Parar aqui" and ordem[-1] == "Processar esta parte"


from app.janela import confirmar as J_confirmar, perguntar as J_perguntar  # noqa: E402
