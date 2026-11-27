"""Telas de desenvolvimento e voz, clicando de verdade (com o trabalho pesado trocado por falsos)."""
import os
import time

import pytest
from PySide6.QtCore import Qt

from tests.test_interface import esperar, jan  # noqa: F401


def _fim(jan):
    esperar(lambda: jan.tarefa is None)


def test_menu_novas_paginas(jan):
    from app import janela as J
    assert [J.PAGINAS[i] for i in range(35, 43)] == ["Caçar segredos", "Painel Git", "Lixo de projetos", "Buscar nos arquivos", "Ditado", "Audiolivro", "Resumo com IA", "Censurar print"]
    areas = {a: [pg for _, fs in gs for _, _, pg in fs] for a, gs in J.AREAS}
    assert areas["Dev"] == [36, 37, 35, 42] and 38 in areas["Arquivos"] and areas["Texto"][-3:] == [39, 40, 41]
    assert sorted(sum(areas.values(), [])) == list(range(43))                               # todas as páginas têm lugar no menu


def test_tela_segredos(jan, tmp_path):
    (tmp_path / "a.py").write_text('k = "AKIA' + 'ABCDEFGHIJKLMNOP"\n')
    jan.menu.setCurrentRow(35)
    jan.sg_pasta.campo.setText(str(tmp_path))
    jan._sg_procurar(); _fim(jan)
    assert jan.sg_tab.rowCount() == 1 and jan.sg_tab.item(0, 1).text() == "Chave AWS" and "ABCDEFGH" not in jan.sg_tab.item(0, 4).text()
    jan.sg_pasta.campo.setText(str(tmp_path / "nao_existe"))
    jan._sg_procurar()
    assert jan.tarefa is None


def test_tela_git_e_lixo(jan, tmp_path, monkeypatch):
    import shutil
    import subprocess
    from app import lixo_dev
    if shutil.which("git"):
        r = tmp_path / "p" / "a"
        r.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(r)], check=True)
        (r / "x.txt").write_text("1")
        jan.menu.setCurrentRow(36)
        jan.gt_pasta.campo.setText(str(tmp_path))
        jan._gt_verificar(); _fim(jan)
        assert jan.gt_tab.rowCount() == 1 and "sem commit" in jan.gt_tab.item(0, 2).text()
    proj = tmp_path / "q"
    (proj / "node_modules").mkdir(parents=True)
    (proj / "node_modules" / "m.js").write_text("x" * 50)
    (proj / "package.json").write_text("{}")
    antigo = time.time() - 60 * 86400
    for p in (proj / "package.json", proj / "node_modules" / "m.js"):
        os.utime(p, (antigo, antigo))
    jan.menu.setCurrentRow(37)
    jan.lx_pasta.campo.setText(str(proj.parent))
    assert jan.lx_dias.value() == 0                                                          # padrão: não importa a idade
    jan.lx_dias.setValue(30)
    jan._lx_procurar(); _fim(jan)
    assert jan.lx_tab.rowCount() == 1 and jan.lx_tab.item(0, 0).checkState() == Qt.Checked
    import send2trash, shutil as sh
    monkeypatch.setattr(send2trash, "send2trash", lambda c: sh.rmtree(c))
    from app import janela as J
    monkeypatch.setattr(J, "confirmar", lambda *a, **k: True)
    jan._lx_apagar(); _fim(jan)
    assert not (proj / "node_modules").exists() and jan.lx_tab.rowCount() == 0


def test_tela_buscar(jan, tmp_path):
    (tmp_path / "n.txt").write_text("Contrato de locação assinado em março.", encoding="utf-8")
    jan.menu.setCurrentRow(38)
    jan.bs_pasta.campo.setText(str(tmp_path))
    jan._bs_indexar(); _fim(jan)
    assert "1 novo" in jan.rotulo.text() or "1 arquivo" in jan.bs_resumo.text()
    jan.bs_busca.setText("locacao")
    jan._bs_buscar(); _fim(jan)                     # Buscar já atualiza o índice sozinho e mostra o resultado
    assert jan.bs_tab.rowCount() == 1 and "«locação»" in jan.bs_tab.item(0, 1).text()
    assert jan.bs_tab.item(0, 0).text().replace("\u200b", "") == "n.txt"           # relativo: não repete a pasta escolhida
    (tmp_path / "novo.txt").write_text("outra locação aqui", encoding="utf-8")       # arquivo criado depois: sem clicar em nada além de Buscar
    jan._bs_buscar(); _fim(jan)
    assert jan.bs_tab.rowCount() == 2
    jan.bs_busca.setText("zzz")
    jan._bs_buscar(); _fim(jan)
    assert jan.bs_tab.rowCount() == 0 and "Nada encontrado" in jan.bs_resumo.text()


def test_buscar_um_arquivo_so_e_auto_ao_escolher(jan, tmp_path):
    (tmp_path / "a.txt").write_text("segredo do projeto alfa", encoding="utf-8")
    (tmp_path / "b.txt").write_text("segredo do projeto beta", encoding="utf-8")
    jan.menu.setCurrentRow(38)
    jan.bs_pasta.campo.setText(str(tmp_path / "a.txt"))
    jan.bs_pasta.escolhida.emit(str(tmp_path / "a.txt"))                      # escolher já indexa, sem botão
    _fim(jan)
    assert "1 arquivo" in jan.bs_resumo.text()                                # só o a.txt entrou no índice
    jan.bs_busca.setText("segredo")
    jan._bs_buscar(); _fim(jan)
    assert jan.bs_tab.rowCount() == 1 and jan.bs_tab.item(0, 0).text() == "a.txt"


def test_tela_ditado(jan, monkeypatch):
    import numpy as np
    from app import ditado
    jan.menu.setCurrentRow(39)

    class G:
        def start(self): pass
        def stop(self): return np.ones(16000, dtype="float32")
    monkeypatch.setattr(ditado, "Gravador", G)
    monkeypatch.setattr(ditado, "transcrever", lambda audio, modelo, idioma: f"texto {modelo} {idioma}")
    jan._di_alternar()
    assert jan.di_grav is not None and "Parar" in jan.di_botao.text()
    jan._di_alternar(); _fim(jan)
    assert jan.di_texto.toPlainText() == "texto small pt" and jan.di_grav is None
    assert ditado.codigo_whisper("") is None and ditado.codigo_whisper("he") == "he"


def test_tela_audiolivro(jan, tmp_path, monkeypatch):
    from app import audiolivro, falar
    lorem = "Era uma vez um texto bem comprido para valer como capítulo. " * 2
    livro = tmp_path / "Meu Livro.md"
    livro.write_text(f"# Um\n{lorem}\n# Dois\n{lorem}\n", encoding="utf-8")
    jan.menu.setCurrentRow(40)
    jan.al_arq.campo.setText(str(livro))
    jan.al_pasta.campo.setText(str(tmp_path))
    jan._al_ler(); _fim(jan)
    assert jan.al_tab.rowCount() == 2
    jan.al_tab.item(1, 0).setCheckState(Qt.Unchecked)
    feitos = []
    monkeypatch.setattr(audiolivro.falar, "falar", lambda t, i, m, g, saida, f, p, c: (feitos.append(saida), open(saida, "wb").write(b"x")))
    monkeypatch.setattr(falar, "modelos_faltando", lambda m, i: [])
    jan._al_gerar(); _fim(jan)
    assert [os.path.basename(f) for f in feitos] == ["01 - Um.mp3"] and os.path.isdir(tmp_path / "Audiolivro - Meu Livro")


def test_tela_resumo(jan, monkeypatch):
    from app import resumo
    jan.menu.setCurrentRow(41)
    monkeypatch.setattr(resumo, "modelos", lambda host=resumo.HOST: ["qwen2.5:3b"])
    monkeypatch.setattr(resumo, "resumir", lambda texto, modelo, estilo, prog, canc: f"{modelo}|{estilo}|{texto[:3]}")
    jan.rs_entrada.setPlainText("Texto de teste.")
    jan._rs_resumir(); _fim(jan)
    assert jan.rs_saida.toPlainText() == "qwen2.5:3b|curto|Tex"
    monkeypatch.setattr(resumo, "modelos", lambda host=resumo.HOST: (_ for _ in ()).throw(resumo.ResumoErro("Ollama não está respondendo.")))
    jan.rs_modelo.clear()
    jan.rs_modelo.addItem("x", "")
    jan._rs_resumir()
    assert jan.tarefa is None and "Ollama" in jan.rotulo.text()


def test_ouvir_texto_tela_falar(jan, monkeypatch):
    from app import falar
    jan.menu.setCurrentRow(34)
    jan.f_texto.setPlainText("Olá mundo.")
    chamado = {}
    monkeypatch.setattr(falar, "falar", lambda *a: chamado.update(a=a) or open(a[4], "wb").write(b"x"))
    monkeypatch.setattr(falar, "modelos_faltando", lambda m, i: [])
    jan._f_gerar(True); _fim(jan)
    assert chamado["a"][5] == "mp3" and "_ouvir_" in chamado["a"][4]
    jan.f_motor.setCurrentIndex(jan.f_motor.findData("piper"))
    assert jan.f_aviso.isHidden()


def test_lixo_procura_sozinho_e_mostra_caminho_relativo(jan, tmp_path):
    proj = tmp_path / "meu_proj" / "backend"
    (proj / "__pycache__").mkdir(parents=True)
    (proj / "__pycache__" / "a.pyc").write_text("x")
    (tmp_path / "meu_proj" / "requirements.txt").write_text("x")
    jan.menu.setCurrentRow(37)
    jan.lx_pasta.campo.setText(str(tmp_path / "meu_proj"))
    jan.lx_pasta.escolhida.emit(str(tmp_path / "meu_proj"))                  # o mesmo sinal do botão “Escolher…”
    _fim(jan)
    assert jan.lx_tab.rowCount() == 1
    texto = jan.lx_tab.item(0, 1).text().replace("​", "")
    assert texto == os.path.join("backend", "__pycache__") and str(tmp_path) not in texto          # relativo à pasta escolhida
    assert str(proj / "__pycache__") in jan.lx_tab.item(0, 1).toolTip().replace("\\", "/") or str(tmp_path) in jan.lx_tab.item(0, 1).toolTip()
    jan.lx_tab.setRowCount(0)
    jan.lx_pasta.campo.editingFinished.emit()                                 # mesma pasta já procurada: não repete
    assert jan.tarefa is None and jan.lx_tab.rowCount() == 0
    jan.lx_pasta.campo.setText(str(tmp_path))
    jan.lx_pasta.campo.editingFinished.emit()                                 # pasta nova digitada: procura sozinho
    _fim(jan)
    assert jan.lx_tab.rowCount() == 1


def test_tabelas_nunca_cortam_texto(jan):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QTableWidgetItem
    jan.show()
    for t in (jan.sg_tab, jan.gt_tab, jan.lx_tab, jan.bs_tab, jan.mi_tab, jan.r_tab, jan.e_maiores):
        assert t.wordWrap() and t.textElideMode() == Qt.ElideNone
    t = jan.sg_tab
    t.setRowCount(2)
    for r, txt in enumerate(["curto", "pasta\\" * 60 + "arquivo_com_nome_bem_grande.js"]):
        for c in range(t.columnCount()):
            t.setItem(r, c, QTableWidgetItem(txt if c == 2 else "x"))      # coluna 2 (Arquivo) é a que estica
    jan.menu.setCurrentRow(35)
    t.resize(700, 400)
    t._ajuste.timeout.emit()
    assert t.rowHeight(1) > t.rowHeight(0) * 2                              # linha comprida cresceu em vez de ser cortada


def test_tabela_refaz_quebra_quando_a_largura_muda(jan):
    from PySide6.QtWidgets import QApplication, QTableWidgetItem
    jan.menu.setCurrentRow(35)
    jan.show()
    t = jan.sg_tab
    t.setRowCount(1)
    for c, x in enumerate(["média", "Chave", "a.js", "1", "AIza...", "Em Firebase web essa chave é pública por desenho; o que protege são as regras e a restrição da chave. Se for de servidor, é segredo."]):
        t.setItem(0, c, QTableWidgetItem(x))
    for larg in (900, 500):
        t.resize(larg, 400)
        for _ in range(6):
            QApplication.processEvents()
        assert t.rowHeight(0) >= t.sizeHintForRow(0)                       # a linha sempre tem altura para o texto inteiro


def test_buscar_oculta_palavras_soltas_se_ha_frase_exata(jan, tmp_path):
    (tmp_path / "junta.txt").write_text("O padrão Mediator promove comunicação", encoding="utf-8")
    (tmp_path / "solta.txt").write_text("comunicação, padrão, Mediator, promove", encoding="utf-8")
    jan.menu.setCurrentRow(38)
    jan.bs_pasta.campo.setText(str(tmp_path))
    jan.bs_busca.setText("padrão Mediator promove comunicação")
    jan._bs_buscar(); _fim(jan)
    assert jan.bs_tab.rowCount() == 1 and "Há mais 1" in jan.bs_resumo.text()
    jan.bs_soltas.setChecked(True)
    jan._bs_buscar(); _fim(jan)
    assert jan.bs_tab.rowCount() == 2


def test_buscar_durante_indexacao_fica_na_fila(jan, tmp_path):
    (tmp_path / "a.txt").write_text("contrato assinado", encoding="utf-8")
    jan.menu.setCurrentRow(38)
    jan.bs_pasta.campo.setText(str(tmp_path))
    jan.bs_busca.setText("contrato")
    jan._bs_indexar()                              # como se tivesse acabado de escolher a pasta
    jan._bs_buscar()                               # clicou em Buscar com a indexação ainda rodando: não recusa, enfileira
    _fim(jan)
    assert jan.bs_tab.rowCount() == 1


def test_tela_segredos_ignorar_e_esquecer(jan, tmp_path):
    (tmp_path / "a.py").write_text('k = "AKIA' + 'ABCDEFGHIJKLMNOP"\n')
    jan.menu.setCurrentRow(35)
    jan.sg_pasta.campo.setText(str(tmp_path))
    jan._sg_procurar(); _fim(jan)
    assert jan.sg_tab.rowCount() == 1
    jan._sg_ignorar()                                                   # sem linha escolhida: avisa
    assert "Clique numa linha" in jan.rotulo.text()
    jan.sg_tab.selectRow(0)
    jan._sg_ignorar()
    assert jan.sg_tab.rowCount() == 0
    jan._sg_procurar(); _fim(jan)
    assert jan.sg_tab.rowCount() == 0 and "1 ignorado" in jan.sg_resumo.text()
    jan._sg_esquecer()
    jan._sg_procurar(); _fim(jan)
    assert jan.sg_tab.rowCount() == 1


def test_tela_segredos_historico_do_git(jan, tmp_path):
    import subprocess
    g = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false", "-C", str(tmp_path), *a], check=True, capture_output=True)
    g("init", "-q")
    (tmp_path / "a.py").write_text('k = "AKIA' + 'ABCDEFGHIJKLMNOP"\n')
    g("add", "."); g("commit", "-qm", "1")
    (tmp_path / "a.py").write_text("k = 1\n")
    g("add", "."); g("commit", "-qm", "2")
    jan.menu.setCurrentRow(35)
    jan.sg_pasta.campo.setText(str(tmp_path))
    jan._sg_procurar(); _fim(jan)
    assert jan.sg_tab.rowCount() == 0
    jan.sg_hist.setChecked(True)
    jan._sg_procurar(); _fim(jan)
    assert jan.sg_tab.rowCount() == 1 and "histórico" in jan.sg_tab.item(0, 1).text()


def test_instalacao_mostra_ferramentas_opcionais(jan):
    jan.menu.setCurrentRow(3)
    esperar(lambda: "Ollama" in jan.i_op.text(), 20)
    t = jan.i_op.text()
    assert "Git" in t and "Microfone" in t and "Java" in t
