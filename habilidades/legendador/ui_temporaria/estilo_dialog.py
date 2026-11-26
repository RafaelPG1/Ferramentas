"""Janela de estilo da legenda (fonte, tamanho, cores, fundo, posição) com prévia desenhada pelo próprio FFmpeg.

Parte da interface TEMPORÁRIA: nunca é importada pela ponte `acao.py` da Lumi.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSize, QThread, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QFontComboBox, QFormLayout,
                               QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QSlider, QVBoxLayout,
                               QWidget)

RAIZ_HAB = Path(__file__).resolve().parents[1]
if str(RAIZ_HAB) not in sys.path:
    sys.path.insert(0, str(RAIZ_HAB))

from motor import nucleo as M  # noqa: E402
from motor import video as V   # noqa: E402

# ----------------------------------------------------------------------------- estilo da legenda
ARQ_ESTILO = "estilo_legenda.json"


def carregar_estilo_salvo():
    try:
        return V.carregar_estilo(M.RAIZ / ARQ_ESTILO)
    except ValueError:
        return V.estilo_padrao()


def salvar_estilo(estilo):
    (M.RAIZ / ARQ_ESTILO).write_text(json.dumps(estilo, ensure_ascii=False, indent=2), "utf-8")


class BotaoCor(QPushButton):
    mudou = Signal()

    def __init__(self, cor="#FFFFFF"):
        super().__init__()
        self._cor = cor
        self.setFixedWidth(92)
        self.clicked.connect(self._escolher)
        self._pintar()

    def cor(self):
        return self._cor

    def definir(self, cor):
        self._cor = cor.upper()
        self._pintar()

    def _pintar(self):
        c = QColor(self._cor)
        claro = (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) > 140
        self.setText(self._cor.upper())
        self.setStyleSheet(f"background: {self._cor}; color: {'#000000' if claro else '#FFFFFF'}; "
                           f"border: 1px solid #6b7280; border-radius: 6px;")

    def _escolher(self):
        c = QColorDialog.getColor(QColor(self._cor), self, "Escolher cor")
        if c.isValid():
            self.definir(c.name())
            self.mudou.emit()


class PreviaLabel(QLabel):
    """Mostra a prévia COMPOSTA na hora (fundo + camada da legenda); clicar/arrastar emite a altura (0 = topo, 1 = base)
    onde o ponteiro está. Mover a legenda só desloca a camada: não chama o FFmpeg."""
    altura = Signal(float)

    def __init__(self):
        super().__init__("Gerando prévia…")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(300, 300)
        self.setCursor(Qt.SizeVerCursor)
        self._pix = None
        self._fundo = self._camada = None
        self._dy = 0.0
        self.ultima = None                    # último RGB composto (usado nos testes)
        self.setStyleSheet("background: #0b0c10; border: 1px solid #2a2f39; border-radius: 8px;")

    def definir(self, fundo=None, camada=None):
        if fundo is not None:
            self._fundo = fundo
        if camada is not None:
            self._camada = camada
        self._compor()

    def deslocar(self, dy):
        self._dy = dy
        self._compor()

    def _compor(self):
        if self._fundo is None:
            return
        compativel = self._camada is not None and self._camada.shape[:2] == self._fundo.shape[:2]
        rgb = (V.compor(self._fundo, self._camada, self._dy) if compativel     # (formato mudou: camada antiga não serve)
               else np.ascontiguousarray(self._fundo))
        self.ultima = rgb
        h, w, _ = rgb.shape
        self._pix = QPixmap.fromImage(QImage(rgb.data, w, h, w * 3, QImage.Format_RGB888).copy())
        self._ajustar()

    def _ajustar(self):
        if self._pix and not self._pix.isNull():
            self.setPixmap(self._pix.scaled(self.size() - QSize(4, 4), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._ajustar()

    def _emitir(self, pos):
        p = self.pixmap()
        if p is None or p.isNull():
            return
        topo = (self.height() - p.height()) / 2
        self.altura.emit(min(1.0, max(0.0, (pos.y() - topo) / max(p.height(), 1))))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._emitir(e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._emitir(e.position())


class PreviaThread(QThread):
    """Desenha (no FFmpeg) a camada da legenda e, se pedido, o fundo. A posição NÃO passa por aqui."""
    pronta = Signal(int, object, object, object, str)       # sequência, chave do fundo, fundo, camada, erro

    def __init__(self, seq, ffmpeg, w, h, estilo, chave_fundo, pedir_fundo, video, fundo_cor):
        super().__init__()
        self.args = (seq, ffmpeg, w, h, estilo, chave_fundo, pedir_fundo, video, fundo_cor)

    def run(self):
        seq, ffmpeg, w, h, estilo, chave, pedir, video, cor = self.args
        try:
            fundo = V.previa_fundo(ffmpeg, w, h, video, cor)[0] if pedir else None
            camada = V.camada_legenda(ffmpeg, w, h, estilo)[0]
            self.pronta.emit(seq, chave, fundo, camada, "")
        except Exception as e:  # a prévia nunca deve derrubar a janela
            self.pronta.emit(seq, chave, None, None, str(e))


class EstiloLegendaDialog(QDialog):
    """Fonte, tamanho, cores, fundo e posição da legenda gravada, com prévia desenhada pelo próprio ffmpeg."""

    def __init__(self, parent, estilo, video_exemplo=None):
        super().__init__(parent)
        self.setWindowTitle("Estilo da legenda")
        self.resize(980, 640)
        self.video_exemplo = video_exemplo
        self.estilo_final = None
        self._seq, self._thread, self._pendente = 0, None, False
        self._chave_fundo = None                 # fundo atualmente em cache
        self._m0 = None                          # margem (%) com que a camada em tela foi desenhada
        self._margens = {}                       # sequência -> margem usada naquele desenho
        self._camada_h = 0
        try:
            self.ffmpeg = V.achar_ffmpeg()
            self.dims = V.dimensoes_video(self.ffmpeg, video_exemplo) if video_exemplo else None
        except Exception:
            self.ffmpeg, self.dims = None, None
        e = V.normalizar_estilo(estilo)

        self.fonte = QFontComboBox()
        self._fonte_nome = e["fonte"]            # só muda quando o USUÁRIO escolhe (o combo troca sozinho se não achar)
        self.fonte.blockSignals(True)
        self.fonte.setCurrentFont(QFont(e["fonte"]))
        self.fonte.blockSignals(False)
        self.arq_fonte = e["arquivo_fonte"]
        self.lbl_arq = QLabel()
        self.b_arq = QPushButton("Usar arquivo de fonte…")
        self.b_arq.clicked.connect(self._escolher_arquivo)
        self.b_arq_limpar = QPushButton("×")
        self.b_arq_limpar.setFixedWidth(34)
        self.b_arq_limpar.setToolTip("Voltar a usar uma fonte instalada")
        self.b_arq_limpar.clicked.connect(self._limpar_arquivo)
        self.tamanho = QSlider(Qt.Horizontal)
        self.tamanho.setRange(30, 300)
        self.tamanho.setValue(e["tamanho"])
        self.lbl_tamanho = QLabel()
        self.lbl_tamanho.setWordWrap(True)
        self.cor_texto = BotaoCor(e["cor_texto"])
        self.contorno = QCheckBox("Contorno")
        self.contorno.setChecked(e["contorno"])
        self.cor_contorno = BotaoCor(e["cor_contorno"])
        self.fundo = QCheckBox("Fundo atrás do texto")
        self.fundo.setChecked(e["fundo"])
        self.cor_fundo = BotaoCor(e["cor_fundo"])
        self.opac = QSlider(Qt.Horizontal)
        self.opac.setRange(0, 100)
        self.opac.setValue(e["opacidade_fundo"])
        self.lbl_opac = QLabel()
        self.alin = QComboBox()
        for rot, val in (("Esquerda", "esquerda"), ("Centro", "centro"), ("Direita", "direita")):
            self.alin.addItem(rot, val)
        self.alin.setCurrentIndex(self.alin.findData(e["alinhamento"]))
        self.altura = QSlider(Qt.Horizontal)
        self.altura.setRange(0, 900)                      # décimos de % da altura
        self.altura.setValue(round(e["margem_v"] * 10))
        self.lbl_altura = QLabel()
        self.formato = QComboBox()
        self.formato.addItem("Do vídeo selecionado" if self.dims else "Horizontal 16:9 (nenhum vídeo selecionado)", "video")
        for rot, val in (("Horizontal 16:9", (1280, 720)), ("Vertical 9:16", (720, 1280)), ("Quadrado 1:1", (1080, 1080))):
            self.formato.addItem(rot, val)
        self.fundo_previa = QComboBox()
        self.fundo_previa.addItem("Fundo preto", "preto")
        self.fundo_previa.addItem("Fundo cinza", "cinza")
        if self.video_exemplo:
            self.fundo_previa.addItem("Quadro do vídeo selecionado", "video")
            self.fundo_previa.setCurrentIndex(2)
        self.previa = PreviaLabel()
        self.previa.altura.connect(lambda y: self.altura.setValue(round(min(90.0, max(0.0, (1 - y) * 100)) * 10)))
        self.DICA = "Dica: clique ou arraste na prévia para mudar a altura da legenda (a posição é instantânea)."
        self.msg = QLabel(self.DICA)
        self.msg.setStyleSheet("color: #7b8496;")
        self.msg.setWordWrap(True)

        def linha(*ws):
            h = QHBoxLayout()
            for w in ws:
                h.addWidget(w)
            h.addStretch()
            return h
        form = QFormLayout()
        form.setVerticalSpacing(9)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.addRow("Fonte:", self.fonte)
        form.addRow("", linha(self.b_arq, self.b_arq_limpar))
        form.addRow("", self.lbl_arq)
        form.addRow("Tamanho:", self.tamanho)
        form.addRow("", self.lbl_tamanho)
        form.addRow("Cor do texto:", linha(self.cor_texto))
        form.addRow(linha(self.contorno, self.cor_contorno))
        form.addRow(linha(self.fundo, self.cor_fundo))
        form.addRow("Opacidade do fundo:", self.opac)
        form.addRow("", self.lbl_opac)
        form.addRow("Alinhamento:", self.alin)
        form.addRow("Altura:", self.altura)
        form.addRow("", self.lbl_altura)
        form.addRow("Prévia no formato:", self.formato)
        form.addRow("Fundo da prévia:", self.fundo_previa)
        esq = QWidget()
        esq.setLayout(form)
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setWidget(esq)
        rolagem.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rolagem.setFixedWidth(400)

        b_pad = QPushButton("Restaurar padrão")
        b_pad.clicked.connect(self._restaurar)
        b_cancel = QPushButton("Cancelar")
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton("Salvar e usar")
        b_ok.setObjectName("iniciar")
        b_ok.clicked.connect(self._salvar)
        rod = QHBoxLayout()
        rod.addWidget(b_pad)
        rod.addStretch()
        rod.addWidget(b_cancel)
        rod.addWidget(b_ok)
        dir_ = QVBoxLayout()
        dir_.addWidget(self.previa, 1)
        dir_.addWidget(self.msg)
        corpo = QHBoxLayout()
        corpo.addWidget(rolagem, 0)
        corpo.addLayout(dir_, 1)
        raiz = QVBoxLayout(self)
        raiz.addLayout(corpo, 1)
        raiz.addLayout(rod)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._renderizar)
        self.fonte.currentFontChanged.connect(self._fonte_mudou)
        for w in (self.tamanho, self.opac):
            w.valueChanged.connect(self._mudou)
        self.altura.valueChanged.connect(self._altura_mudou)
        for w in (self.cor_texto, self.cor_contorno, self.cor_fundo):
            w.mudou.connect(self._mudou)
        for w in (self.contorno, self.fundo):
            w.toggled.connect(self._mudou)
        for w in (self.alin, self.formato, self.fundo_previa):
            w.currentIndexChanged.connect(self._mudou)
        self._sincronizar()
        self._renderizar()

    # ---- estado
    def estilo_atual(self):
        return V.normalizar_estilo({
            "fonte": self._fonte_nome, "arquivo_fonte": self.arq_fonte, "tamanho": self.tamanho.value(),
            "cor_texto": self.cor_texto.cor(), "contorno": self.contorno.isChecked(),
            "cor_contorno": self.cor_contorno.cor(), "fundo": self.fundo.isChecked(), "cor_fundo": self.cor_fundo.cor(),
            "opacidade_fundo": self.opac.value(), "alinhamento": self.alin.currentData(),
            "margem_v": self.altura.value() / 10})

    def _sincronizar(self):
        self.lbl_tamanho.setText(f"{self.tamanho.value()}%  (100% = automático para o formato do vídeo)")
        self.lbl_opac.setText(f"{self.opac.value()}%")
        self.lbl_altura.setText(f"{self.altura.value() / 10:.1f}% acima da borda de baixo")
        self.cor_contorno.setEnabled(self.contorno.isChecked() and not self.fundo.isChecked())
        self.contorno.setEnabled(not self.fundo.isChecked())
        self.cor_fundo.setEnabled(self.fundo.isChecked())
        self.opac.setEnabled(self.fundo.isChecked())
        self.fonte.setEnabled(not self.arq_fonte)
        self.b_arq_limpar.setVisible(bool(self.arq_fonte))
        self.lbl_arq.setText(f"Arquivo: {Path(self.arq_fonte).name}" if self.arq_fonte else "")
        self.lbl_arq.setVisible(bool(self.arq_fonte))
        conflito = self.fundo_previa.currentData() == "video" and self.formato.currentData() != "video"
        self.msg.setText('O quadro do vídeo só aparece no formato "Do vídeo selecionado" (neste formato a prévia usa '
                         'fundo preto; sua escolha foi mantida).' if conflito else self.DICA)

    def _fonte_mudou(self, f):
        self._fonte_nome = f.family()
        self._mudou()

    def _mudou(self, *_):
        self._sincronizar()
        self._timer.start(150)

    def _altura_mudou(self, *_):
        """Altura: move a camada NA HORA (sem FFmpeg) e só depois, parado, redesenha com o libass para ficar exato."""
        self._sincronizar()
        self._deslocar()
        self._timer.start(300)

    def _deslocar(self):
        if self._m0 is None or not self._camada_h:
            return
        u0 = round(self._m0 / 100 * 288)                 # o MarginV do libass é inteiro, em unidades de 1/288 da altura
        u1 = round(self.altura.value() / 10 / 100 * 288)
        self.previa.deslocar((u1 - u0) * self._camada_h / 288)

    def _restaurar(self):
        p = V.estilo_padrao()
        self.arq_fonte = None
        self._fonte_nome = p["fonte"]
        self.fonte.blockSignals(True)
        self.fonte.setCurrentFont(QFont(p["fonte"]))
        self.fonte.blockSignals(False)
        self.tamanho.setValue(p["tamanho"])
        self.cor_texto.definir(p["cor_texto"])
        self.contorno.setChecked(p["contorno"])
        self.cor_contorno.definir(p["cor_contorno"])
        self.fundo.setChecked(p["fundo"])
        self.cor_fundo.definir(p["cor_fundo"])
        self.opac.setValue(p["opacidade_fundo"])
        self.alin.setCurrentIndex(self.alin.findData(p["alinhamento"]))
        self.altura.setValue(round(p["margem_v"] * 10))
        self._mudou()

    def _escolher_arquivo(self):
        arq, _ = QFileDialog.getOpenFileName(self, "Arquivo de fonte", str(Path.home()), "Fontes (*.ttf *.otf *.ttc)")
        if not arq:
            return
        fid = QFontDatabase.addApplicationFont(arq)
        familias = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        if not familias:
            QMessageBox.warning(self, "Fonte", "Não consegui ler esse arquivo de fonte.")
            return
        self.arq_fonte = arq
        self._fonte_nome = familias[0]                  # o libass casa pelo nome da família que está DENTRO do arquivo
        self.fonte.blockSignals(True)
        self.fonte.setCurrentFont(QFont(familias[0]))
        self.fonte.blockSignals(False)
        self._mudou()

    def _limpar_arquivo(self):
        self.arq_fonte = None
        self._mudou()

    # ---- prévia
    def _renderizar(self):
        if not self.ffmpeg:
            self.previa.setText("Não encontrei o FFmpeg: não é possível gerar a prévia.")
            return
        if self._thread and self._thread.isRunning():
            self._pendente = True
            return
        f = self.formato.currentData()
        usar_video = f == "video" and self.dims
        w, h = (self.dims if usar_video else (f if isinstance(f, tuple) else (1280, 720)))
        quadro = self.video_exemplo if (usar_video and self.fundo_previa.currentData() == "video") else None
        cor = "#303030" if self.fundo_previa.currentData() == "cinza" else "#000000"
        chave = (w, h, quadro, cor)
        self._seq += 1
        e = self.estilo_atual()
        self._margens[self._seq] = e["margem_v"]
        self.msg.setText("Atualizando a prévia…")
        self._thread = PreviaThread(self._seq, self.ffmpeg, w, h, e, chave, chave != self._chave_fundo, quadro, cor)
        self._thread.pronta.connect(self._previa_pronta)
        self._thread.start()

    def _previa_pronta(self, seq, chave, fundo, camada, erro):
        if erro:
            self.msg.setText("Erro na prévia: " + erro[:300])
        else:
            atual = seq == self._seq
            if fundo is not None:
                self._chave_fundo = chave
            self.previa.definir(fundo=fundo, camada=camada if atual else None)   # juntos: nunca formatos misturados
            if atual:
                self._m0 = self._margens.get(seq, self.altura.value() / 10)
                self._camada_h = camada.shape[0]
                self._deslocar()                           # se você mexeu na altura durante o desenho
                self._sincronizar()                        # (restaura a dica)
        if self._pendente:
            self._pendente = False
            QTimer.singleShot(0, self._renderizar)

    def _esperar(self):
        for _ in range(60):
            if self._thread and self._thread.isRunning():
                self._thread.wait(500)

    def _salvar(self):
        self.estilo_final = self.estilo_atual()
        self._esperar()
        self.accept()

    def done(self, r):
        self._timer.stop()
        self._esperar()
        super().done(r)
