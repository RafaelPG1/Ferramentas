"""Cobrir dados sensíveis de prints. Roda offscreen (sem janela de verdade)."""
import os

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from app import censurar
from tests.test_interface import jan  # noqa: F401  (jan é uma fixture)


def _img(w=200, h=100):
    i = QImage(w, h, QImage.Format_RGB32)
    for y in range(h):                                   # padrão cheio de detalhe: nenhum bloco é uniforme
        for x in range(w):
            i.setPixelColor(x, y, QColor((x * 7) % 256, (y * 13) % 256, (x * y) % 256))
    return i


def test_tarja_cobre_so_a_area_e_o_original_fica_igual():
    img, r = _img(), QRect(20, 20, 60, 30)
    antes = img.copy()
    out = censurar.aplicar(img, [(r, "tarja")])
    assert img == antes                                  # nada muda no original
    assert out.pixelColor(30, 30) == QColor(0, 0, 0) and out.pixelColor(79, 49) == QColor(0, 0, 0)
    assert out.pixelColor(19, 30) == img.pixelColor(19, 30) and out.pixelColor(80, 30) == img.pixelColor(80, 30)


def _detalhe(img, r):
    """Média da diferença entre pixels vizinhos: alta = há detalhe (texto), baixa = só mancha."""
    d = [abs(img.pixelColor(x, y).red() - img.pixelColor(x + 1, y).red()) for x in range(r.left(), r.right()) for y in range(r.top(), r.bottom() + 1)]
    return sum(d) / len(d)


@pytest.mark.parametrize("modo", ["pixelar", "borrar"])
def test_pixelar_e_borrar_escondem_o_detalhe(modo):
    img, r = _img(), QRect(10, 10, 120, 60)
    out = censurar.aplicar(img, [(r, modo)])
    assert _detalhe(out, r) < _detalhe(img, r) / 3        # sobrou muito pouca informação
    assert out.pixelColor(5, 5) == img.pixelColor(5, 5)   # fora fica intacto


def test_area_fora_da_imagem_e_cortada_sem_erro():
    out = censurar.aplicar(_img(), [(QRect(150, 50, 500, 500), "tarja"), (QRect(-30, -30, 40, 40), "borrar"), (QRect(300, 300, 5, 5), "tarja")])
    assert out.pixelColor(199, 99) == QColor(0, 0, 0)


def test_salvar_nunca_sobrescreve_e_nao_toca_no_original(tmp_path):
    orig = tmp_path / "print.png"
    _img().save(str(orig))
    bytes_antes = orig.read_bytes()
    a = censurar.salvar(_img(), str(orig))
    b = censurar.salvar(_img(), str(orig))
    assert os.path.basename(a) == "print_censurado.png" and os.path.basename(b) == "print_censurado (1).png"
    assert orig.read_bytes() == bytes_antes and not QImage(a).isNull()


def test_salvar_da_area_de_transferencia_vai_para_imagens(tmp_path, monkeypatch):
    monkeypatch.setattr(censurar.Path, "home", lambda: tmp_path)
    d = censurar.salvar(_img(), None)
    assert d.startswith(str(tmp_path / "Pictures" / "Censuradas")) and os.path.exists(d)


def test_mouse_marca_area_em_coordenadas_da_imagem(qtbot=None):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    t = censurar.Tela()
    t.setFixedSize(400, 300)
    t.definir(_img(200, 100))                             # escala 2, imagem centrada: sobra 50px em cima e embaixo
    t.show()
    QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, QPoint(20, 70))
    QTest.mouseMove(t, QPoint(100, 130))
    QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, QPoint(100, 130))
    assert len(t.itens) == 1 and t.itens[0][0] == QRect(10, 10, 41, 31)
    QTest.mouseClick(t, Qt.LeftButton, Qt.NoModifier, QPoint(300, 150))     # clique solto não cria área
    assert len(t.itens) == 1
    t.desfazer()
    assert t.itens == []


def test_pagina_exige_area_marcada_e_salva(jan, tmp_path):
    jan.menu.setCurrentRow(42)
    jan._ct_salvar()
    assert "primeiro" in jan.rotulo.text()
    orig = tmp_path / "p.png"
    _img().save(str(orig))
    jan._ct_carregar(QImage(str(orig)), str(orig))
    jan._ct_salvar()
    assert "Nenhuma área" in jan.rotulo.text()
    jan.ct_tela.itens.append((QRect(0, 0, 50, 50), "tarja"))
    jan._ct_salvar()
    assert (tmp_path / "p_censurado.png").exists() and "Salvo" in jan.rotulo.text()


def _tela(w=200, h=100):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    t = censurar.Tela()
    t.setFixedSize(400, 300)                              # escala 2; imagem centrada: 50 px de sobra em cima e embaixo
    t.definir(_img(w, h))
    t.show()
    return t


def _arrastar(t, de, ate, mods=Qt.NoModifier):
    QTest.mousePress(t, Qt.LeftButton, mods, QPoint(*de))
    QTest.mouseMove(t, QPoint(*ate))
    QTest.mouseRelease(t, Qt.LeftButton, mods, QPoint(*ate))


def test_selecionar_e_mover_area():
    t = _tela()
    _arrastar(t, (20, 70), (100, 130))                    # cria (10,10,41,31)
    assert t.sel == 0
    _arrastar(t, (60, 100), (80, 100))                    # clica DENTRO da área e arrasta 20 px na tela = 10 na imagem
    assert len(t.itens) == 1 and t.itens[0][0] == QRect(20, 10, 41, 31)
    t.desfazer()                                          # desfaz só o movimento
    assert t.itens[0][0] == QRect(10, 10, 41, 31)
    _arrastar(t, (60, 100), (600, 100))                   # arrastar para fora da imagem: fica presa na borda
    assert t.itens[0][0].right() == 199 and t.itens[0][0].width() == 41


def test_redimensionar_pelas_alcas_e_limites():
    t = _tela()
    _arrastar(t, (20, 70), (100, 130))
    rt = t._na_tela(t.itens[0][0])
    _arrastar(t, (rt.right(), rt.bottom()), (140, 150))   # alça inferior direita → (70, 50) na imagem
    assert t.itens[0][0] == QRect(10, 10, 61, 41)
    rt = t._na_tela(t.itens[0][0])
    _arrastar(t, (rt.left(), rt.center().y()), (900, rt.center().y()))      # alça esquerda puxada além do outro lado: respeita o mínimo
    assert t.itens[0][0].width() == censurar.MINIMO and t.itens[0][0].right() == 70
    assert censurar.redimensionar(QRect(10, 10, 20, 20), "tl", QPoint(-50, -50), QRect(0, 0, 100, 100)).topLeft() == QPoint(0, 0)


def test_clique_no_vazio_deseleciona_e_shift_cria_por_cima():
    t = _tela()
    _arrastar(t, (20, 70), (100, 130))
    QTest.mouseClick(t, Qt.LeftButton, Qt.NoModifier, QPoint(300, 250))
    assert t.sel is None and len(t.itens) == 1
    _arrastar(t, (40, 90), (80, 120), Qt.ShiftModifier)  # começa dentro da área existente, mas com Shift vira área nova
    assert len(t.itens) == 2


def test_delete_apaga_e_modo_vale_para_a_selecionada():
    t = _tela()
    _arrastar(t, (20, 70), (100, 130))
    t.trocar_modo("borrar")
    assert t.itens[0][1] == "borrar"
    t.setFocus()
    QTest.keyClick(t, Qt.Key_Right)
    assert t.itens[0][0].left() == 11
    QTest.keyClick(t, Qt.Key_Delete)
    assert t.itens == [] and t.sel is None
    t.desfazer()
    assert len(t.itens) == 1                              # apagar também se desfaz


def test_zoom_mantem_o_ponto_sob_o_mouse_e_limita():
    t = _tela()
    pt = QPoint(250, 120)
    antes = t._para_imagem(pt)
    t.zoom_em(pt, 4.0)
    assert t.zoom == 4.0 and abs(t._para_imagem(pt).x() - antes.x()) <= 1 and abs(t._para_imagem(pt).y() - antes.y()) <= 1
    t.zoom_em(pt, 1000)
    assert t.zoom == 16.0
    t.zoom_em(pt, 0.0001)
    assert t.zoom == 1.0 and t.pan == QPoint(0, 0)                  # voltou a caber: centrada
    t.zoom_em(pt, 3.0)
    t.ajustar()
    assert t.zoom == 1.0 and t.pan == QPoint(0, 0)


def test_arrastar_com_botao_direito_move_a_imagem_e_nao_foge_da_tela():
    t = _tela()
    t.zoom_em(QPoint(200, 150), 4.0)
    p0 = QPoint(t.pan)
    QTest.mousePress(t, Qt.RightButton, Qt.NoModifier, QPoint(200, 150))
    QTest.mouseMove(t, QPoint(230, 160))
    QTest.mouseRelease(t, Qt.RightButton, Qt.NoModifier, QPoint(230, 160))
    assert t.pan != p0 and t.itens == []                            # arrastou a imagem, não criou área
    QTest.mousePress(t, Qt.RightButton, Qt.NoModifier, QPoint(200, 150))
    QTest.mouseMove(t, QPoint(5000, 5000))
    QTest.mouseRelease(t, Qt.RightButton, Qt.NoModifier, QPoint(5000, 5000))
    e, off = t._escala()
    assert off.x() <= 0 and off.y() <= 0                            # a borda da imagem nunca passa para dentro da tela


def test_desenhar_com_zoom_cai_no_lugar_certo():
    t = _tela()
    t.zoom_em(QPoint(200, 150), 4.0)
    alvo = QRect(60, 40, 30, 20)
    rt = t._na_tela(alvo)
    _arrastar(t, (rt.left(), rt.top()), (rt.right(), rt.bottom()))
    r = t.itens[0][0]
    assert abs(r.left() - 60) <= 1 and abs(r.top() - 40) <= 1 and abs(r.width() - 30) <= 2 and abs(r.height() - 20) <= 2


def test_soltar_imagem_na_pagina_abre(jan, tmp_path):
    jan.menu.setCurrentRow(42)
    p = tmp_path / "print.png"
    _img().save(str(p))
    assert jan._extra_drop(42, [str(p)]) is True
    assert jan.ct_tela.img is not None and jan.ct_origem == str(p)
