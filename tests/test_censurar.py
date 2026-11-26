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
