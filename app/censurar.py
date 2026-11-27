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


ALCAS = ("tl", "t", "tr", "r", "br", "b", "bl", "l")
CURSORES = {"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor, "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor,
            "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor, "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor}
MINIMO = 4
ALCA_PX = 9                                              # tamanho (e área de clique) dos quadradinhos de redimensionar, em pixels da tela


def redimensionar(r0, alca, p, limite):
    """Novo QRect ao puxar a `alca` de `r0` até o ponto `p` (coordenadas da imagem). Nunca sai da imagem nem fica menor que MINIMO."""
    esq, topo, dir_, base = r0.left(), r0.top(), r0.right(), r0.bottom()
    if "l" in alca:
        esq = min(max(p.x(), 0), dir_ - MINIMO + 1)
    if "r" in alca:
        dir_ = max(min(p.x(), limite.width() - 1), esq + MINIMO - 1)
    if "t" in alca:
        topo = min(max(p.y(), 0), base - MINIMO + 1)
    if "b" in alca:
        base = max(min(p.y(), limite.height() - 1), topo + MINIMO - 1)
    return QRect(QPoint(esq, topo), QPoint(dir_, base))


class Tela(QWidget):
    """Mostra a imagem JÁ com as coberturas. Arrastar no vazio cria uma área; clicar numa área a seleciona:
    arraste para mover, puxe os quadradinhos para mudar o tamanho, Delete apaga. Shift+arrastar cria área nova por cima de outra."""
    mudou = Signal()

    def __init__(self):
        super().__init__()
        self.img, self.itens, self.modo, self.sel = None, [], "tarja", None
        self.zoom, self.pan = 1.0, QPoint(0, 0)                                  # zoom 1 = imagem inteira na tela
        self._prev, self._base, self._acao, self._hist = None, None, None, []
        self.setMinimumSize(QSize(320, 360))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.CrossCursor)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setMouseTracking(True)

    # ── dados
    def definir(self, img):
        self.img, self.itens, self.sel, self._hist = img, [], None, []
        self.zoom, self.pan = 1.0, QPoint(0, 0)
        self._refazer()

    def _guardar(self):
        self._hist.append(list(self.itens))
        del self._hist[:-50]

    def desfazer(self):
        if self._hist:
            self.itens = self._hist.pop()
            self.sel = None
            self._refazer()

    def limpar(self):
        if self.itens:
            self._guardar()
        self.itens, self.sel = [], None
        self._refazer()

    def apagar_selecionada(self):
        if self.sel is not None:
            self._guardar()
            del self.itens[self.sel]
            self.sel = None
            self._refazer()

    def trocar_modo(self, modo):
        """Muda o modo para as próximas áreas e, se há uma selecionada, também para ela."""
        self.modo = modo
        if self.sel is not None and self.itens[self.sel][1] != modo:
            self._guardar()
            self.itens[self.sel] = (self.itens[self.sel][0], modo)
            self._refazer()

    def resultado(self):
        return aplicar(self.img, self.itens) if self.img is not None else None

    def _refazer(self):
        self._prev = aplicar(self.img, self.itens) if self.img is not None else None
        self.update()
        self.mudou.emit()

    # ── geometria
    def _centro(self, e):
        return QPoint(int((self.width() - self.img.width() * e) / 2), int((self.height() - self.img.height() * e) / 2))

    def _escala(self):
        """(escala, deslocamento) da imagem na tela: encaixada sem distorcer, vezes o zoom, mais o arrasto (pan)."""
        e = min(self.width() / self.img.width(), self.height() / self.img.height()) * self.zoom
        return e, self._centro(e) + self.pan

    def _prender_pan(self, e):
        """Não deixa a imagem fugir da tela: se cabe, fica centrada; se não cabe, a borda nunca passa do meio."""
        c = self._centro(e)
        x, y = c.x() + self.pan.x(), c.y() + self.pan.y()
        w, h = self.img.width() * e, self.img.height() * e
        x = c.x() if w <= self.width() else min(0, max(self.width() - w, x))
        y = c.y() if h <= self.height() else min(0, max(self.height() - h, y))
        self.pan = QPoint(int(x - c.x()), int(y - c.y()))

    def zoom_em(self, pt, fator):
        """Aproxima/afasta mantendo parado o ponto da imagem que está sob `pt` (coordenadas do widget)."""
        if self.img is None:
            return
        e0, off0 = self._escala()
        ix, iy = (pt.x() - off0.x()) / e0, (pt.y() - off0.y()) / e0
        self.zoom = min(16.0, max(1.0, self.zoom * fator))
        e1 = min(self.width() / self.img.width(), self.height() / self.img.height()) * self.zoom
        c = self._centro(e1)
        self.pan = QPoint(int(pt.x() - ix * e1 - c.x()), int(pt.y() - iy * e1 - c.y()))
        self._prender_pan(e1)
        self.update()

    def ajustar(self):
        self.zoom, self.pan = 1.0, QPoint(0, 0)
        self.update()

    def wheelEvent(self, ev):
        if self.img is not None and ev.modifiers() & Qt.ControlModifier:        # Ctrl+roda = zoom; roda sozinha continua rolando a página
            self.zoom_em(ev.position().toPoint(), 1.25 if ev.angleDelta().y() > 0 else 0.8)
            ev.accept()
        else:
            ev.ignore()

    def _para_imagem(self, pt):
        e, off = self._escala()
        x = min(max(round((pt.x() - off.x()) / e), 0), self.img.width())
        y = min(max(round((pt.y() - off.y()) / e), 0), self.img.height())
        return QPoint(x, y)

    def _na_tela(self, r):
        e, off = self._escala()
        return QRect(off.x() + round(r.x() * e), off.y() + round(r.y() * e), max(1, round(r.width() * e)), max(1, round(r.height() * e)))

    def _alcas(self, rt):
        cx, cy = rt.center().x(), rt.center().y()
        pos = {"tl": rt.topLeft(), "t": QPoint(cx, rt.top()), "tr": rt.topRight(), "r": QPoint(rt.right(), cy),
               "br": rt.bottomRight(), "b": QPoint(cx, rt.bottom()), "bl": rt.bottomLeft(), "l": QPoint(rt.left(), cy)}
        return {n: QRect(q.x() - ALCA_PX // 2, q.y() - ALCA_PX // 2, ALCA_PX, ALCA_PX) for n, q in pos.items()}

    def _achar(self, pt):
        """(índice, alça) do que está sob o ponteiro: alça da selecionada primeiro, depois a área de cima para baixo."""
        if self.img is None:
            return None, None
        if self.sel is not None:
            for n, q in self._alcas(self._na_tela(self.itens[self.sel][0])).items():
                if q.adjusted(-2, -2, 2, 2).contains(pt):
                    return self.sel, n
        for i in range(len(self.itens) - 1, -1, -1):
            if self._na_tela(self.itens[i][0]).contains(pt):
                return i, None
        return None, None

    # ── desenho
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
        p.drawImage(alvo, self._base if self._acao and self._acao["tipo"] != "pan" else self._prev)           # arrastando: base sem a área que está sendo mexida
        if self._acao and self._acao["tipo"] != "pan":
            rt = self._na_tela(self._acao["rect"])
            p.setPen(QPen(QColor("#ff5c7a"), 2, Qt.DashLine))
            p.setBrush(QColor(255, 92, 122, 60))
            p.drawRect(rt)
        elif self.sel is not None:
            rt = self._na_tela(self.itens[self.sel][0])
            p.setPen(QPen(QColor("#8fd3ff"), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(rt)
            p.setBrush(QColor("#ffffff"))
            p.setPen(QPen(QColor("#1b1840"), 1))
            for q in self._alcas(rt).values():
                p.drawRect(q)

    # ── mouse
    def mousePressEvent(self, ev):
        if self.img is not None and ev.button() in (Qt.MiddleButton, Qt.RightButton):     # botão do meio/direito arrasta a imagem
            self._acao = {"tipo": "pan", "ini": ev.position().toPoint(), "pan0": QPoint(self.pan), "rect": QRect()}
            self._base = self._prev
            self.setCursor(Qt.ClosedHandCursor)
            return
        if self.img is None or ev.button() != Qt.LeftButton:
            return
        self.setFocus()
        pt = ev.position().toPoint()
        i, alca = (None, None) if ev.modifiers() & Qt.ShiftModifier else self._achar(pt)
        self.sel = i
        if i is None:                                                             # vazio: começa área nova
            a = self._para_imagem(pt)
            self._acao = {"tipo": "novo", "ini": a, "rect": QRect(a, a)}
            self._base = self._prev
        else:
            r0, modo = self.itens[i]
            self._acao = {"tipo": "redim" if alca else "mover", "i": i, "alca": alca, "r0": r0, "rect": QRect(r0), "ini": self._para_imagem(pt), "modo": modo}
            self._base = aplicar(self.img, self.itens[:i] + self.itens[i + 1:])    # sem a área mexida: ela aparece só como contorno
        self.update()
        self.mudou.emit()

    def mouseMoveEvent(self, ev):
        pt = ev.position().toPoint()
        if not self._acao:
            i, alca = self._achar(pt)
            self.setCursor(CURSORES[alca] if alca else Qt.SizeAllCursor if i is not None else Qt.CrossCursor)
            return
        a, q = self._acao, self._para_imagem(pt)
        if a["tipo"] == "pan":
            self.pan = a["pan0"] + (pt - a["ini"])
            self._prender_pan(self._escala()[0])
            self.update()
            return
        if a["tipo"] == "novo":
            a["rect"] = QRect(a["ini"], q).normalized()
        elif a["tipo"] == "mover":
            r = QRect(a["r0"]).translated(q - a["ini"])
            dx = -r.left() if r.left() < 0 else min(0, self.img.width() - 1 - r.right())
            dy = -r.top() if r.top() < 0 else min(0, self.img.height() - 1 - r.bottom())
            a["rect"] = r.translated(dx, dy)                                      # não deixa a área sair da imagem
        else:
            a["rect"] = redimensionar(a["r0"], a["alca"], q, self.img.rect())
        self.update()

    def mouseReleaseEvent(self, ev):
        a, self._acao, self._base = self._acao, None, None
        if not a:
            return
        if a["tipo"] == "pan":
            self.setCursor(Qt.CrossCursor)
            return
        r = a["rect"]
        if a["tipo"] == "novo":
            if r.width() >= MINIMO and r.height() >= MINIMO:
                self._guardar()
                self.itens.append((r.intersected(self.img.rect()), self.modo))
                self.sel = len(self.itens) - 1
                self._refazer()
                return
            self.sel = None
        elif r != a["r0"]:
            self._guardar()
            self.itens[a["i"]] = (r, a["modo"])
            self._refazer()
            return
        self.update()
        self.mudou.emit()

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.apagar_selecionada()
        elif self.sel is not None and ev.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):      # ajuste fino de 1 px (Shift = 10)
            d = 10 if ev.modifiers() & Qt.ShiftModifier else 1
            dx = {Qt.Key_Left: -d, Qt.Key_Right: d}.get(ev.key(), 0)
            dy = {Qt.Key_Up: -d, Qt.Key_Down: d}.get(ev.key(), 0)
            r = self.itens[self.sel][0].translated(dx, dy)
            if self.img.rect().contains(r):
                self._guardar()
                self.itens[self.sel] = (r, self.itens[self.sel][1])
                self._refazer()
        else:
            super().keyPressEvent(ev)
