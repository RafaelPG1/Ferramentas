"""Cobrir dados sensíveis de prints: tarja preta, pixelar ou borrar. Tudo local; o original nunca é alterado.
A imagem salva é refeita só a partir dos pixels (PNG novo): não leva EXIF nem metadados do original."""
import os
import time
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

MODOS = [("Tarja preta (100% seguro)", "tarja"), ("Pixelar forte", "pixelar"), ("Borrar forte", "borrar")]


def aplicar(img, itens):
    """Cópia de `img` com cada (QRect, modo) coberto. Só a tarja é irreversível de verdade; pixelar/borrar são fortes, mas texto pequeno pode vazar um pouco."""
    saida = img.convertToFormat(QImage.Format_RGB32)
    base = QImage(saida)
    p = QPainter(saida)
    for r, modo in itens:
        r = r.normalized().intersected(base.rect())
        if r.width() < 1 or r.height() < 1:
            continue
        if modo == "tarja":
            p.fillRect(r, QColor(0, 0, 0))
            continue
        menor = min(r.width(), r.height())
        bloco = max(12, menor // 3) if modo == "pixelar" else max(14, menor // 2)
        pequena = base.copy(r).scaled(max(1, r.width() // bloco), max(1, r.height() // bloco), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        volta = pequena.scaled(r.size(), Qt.IgnoreAspectRatio, Qt.FastTransformation if modo == "pixelar" else Qt.SmoothTransformation)
        p.drawImage(r.topLeft(), volta)
    p.end()
    return saida


def salvar(img, origem=None):
    """Grava PNG novo, sem sobrescrever nada: ao lado do original (`nome_censurado.png`) ou em Imagens/Censuradas quando veio da área de transferência."""
    if origem:
        pasta, nome = os.path.dirname(origem), os.path.splitext(os.path.basename(origem))[0] + "_censurado"
    else:
        pasta, nome = str(Path.home() / "Pictures" / "Censuradas"), "print_censurado_" + time.strftime("%Y%m%d-%H%M%S")
    os.makedirs(pasta, exist_ok=True)
    destino, n = os.path.join(pasta, nome + ".png"), 0
    while os.path.exists(destino):
        n += 1
        destino = os.path.join(pasta, f"{nome} ({n}).png")
    if not img.save(destino, "PNG"):
        raise OSError(f"Não consegui gravar {destino}")
    return destino


class Tela(QWidget):
    """Mostra a imagem JÁ com as coberturas; arrastar com o mouse marca uma área nova."""
    mudou = Signal()

    def __init__(self):
        super().__init__()
        self.img, self.itens, self.modo, self._prev, self._ini, self._fim = None, [], "tarja", None, None, None
        self.setMinimumSize(QSize(320, 360))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.CrossCursor)
        self.setFocusPolicy(Qt.ClickFocus)

    def definir(self, img):
        self.img, self.itens = img, []
        self._refazer()

    def desfazer(self):
        if self.itens:
            self.itens.pop()
            self._refazer()

    def limpar(self):
        self.itens = []
        self._refazer()

    def resultado(self):
        return aplicar(self.img, self.itens) if self.img is not None else None

    def _refazer(self):
        self._prev = aplicar(self.img, self.itens) if self.img is not None else None
        self.update()
        self.mudou.emit()

    def _escala(self):
        """(escala, deslocamento) que encaixa a imagem no widget sem distorcer."""
        e = min(self.width() / self.img.width(), self.height() / self.img.height())
        return e, QPoint(int((self.width() - self.img.width() * e) / 2), int((self.height() - self.img.height() * e) / 2))

    def _para_imagem(self, pt):
        e, off = self._escala()
        x = min(max(round((pt.x() - off.x()) / e), 0), self.img.width())
        y = min(max(round((pt.y() - off.y()) / e), 0), self.img.height())
        return QPoint(x, y)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0a0819"))
        if self._prev is None:
            p.setPen(QColor("#9d97c9"))
            p.drawText(self.rect(), Qt.AlignCenter, "Abra uma imagem ou cole um print (Ctrl+V)")
            return
        e, off = self._escala()
        alvo = QRect(off, QSize(int(self.img.width() * e), int(self.img.height() * e)))
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(alvo, self._prev)
        if self._ini is not None and self._fim is not None:
            r = QRect(self._ini, self._fim).normalized()
            p.setPen(QPen(QColor("#ff5c7a"), 2, Qt.DashLine))
            p.setBrush(QColor(255, 92, 122, 40))
            p.drawRect(r)

    def mousePressEvent(self, ev):
        if self.img is not None and ev.button() == Qt.LeftButton:
            self.setFocus()
            self._ini = self._fim = ev.position().toPoint()

    def mouseMoveEvent(self, ev):
        if self._ini is not None:
            self._fim = ev.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, ev):
        if self._ini is None:
            return
        a, b = self._para_imagem(self._ini), self._para_imagem(ev.position().toPoint())
        self._ini = self._fim = None
        r = QRect(a, b).normalized()
        if r.width() >= 4 and r.height() >= 4:             # clique solto não vira cobertura
            self.itens.append((r, self.modo))
            self._refazer()
        else:
            self.update()
