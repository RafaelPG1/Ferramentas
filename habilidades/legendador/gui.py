"""Interface gráfica (PySide6) do Legendador/Dublador. Usa o mesmo motor do main.py, sem alterá-lo.

Uso:  python gui.py
"""
import os
import string
import sys
import threading
from argparse import Namespace
from pathlib import Path

from PySide6.QtCore import QObject, QSize, QThread, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontDatabase, QImage, QPainter, QPen, QPixmap,
                           QPolygonF)
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QFontComboBox, QSlider, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSpinBox, QSplitter,
                               QVBoxLayout, QWidget)

import json
import tempfile

import numpy as np

import linguas
import legendador_main as M   # renomeado: main.py é o ponto de entrada do projeto
import video as V
from vozes import KOKORO_LINGUA, VOZES_PIPER

EXT_VIDEO = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".flv", ".wmv", ".ts", ".mpg", ".mpeg"}
EXT_AUDIO = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"}
EXTENSOES = EXT_VIDEO | EXT_AUDIO

# pastas que não valem a pena varrer na busca no computador inteiro
IGNORAR = {"windows", "program files", "program files (x86)", "programdata", "$recycle.bin",
           "system volume information", "appdata", "node_modules", ".git", ".venv", "venv", "__pycache__",
           "proc", "sys", "dev", "run", "snap"}


ESTILO = """
* { font-family: "Segoe UI", "Inter", sans-serif; font-size: 13px; }
QWidget { background: #14161b; color: #e6e8ec; }
QGroupBox { background: #1b1e25; border: 1px solid #2a2f39; border-radius: 10px; margin-top: 14px; padding: 14px 12px 12px 12px; }
QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 6px; color: #8ea2c9; font-weight: 600; background: #14161b; }
QLabel { background: transparent; }
QLineEdit, QComboBox, QDoubleSpinBox { background: #232831; border: 1px solid #323846; border-radius: 6px; padding: 4px 8px; min-height: 26px; }
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border: 1px solid #4f8cff; }
QComboBox:disabled, QLineEdit:disabled, QDoubleSpinBox:disabled { color: #6b7280; background: #1c2027; }
QComboBox QAbstractItemView { background: #232831; border: 1px solid #323846; selection-background-color: #2f5fc4; }
QListWidget, QPlainTextEdit { background: #1b1e25; border: 1px solid #2a2f39; border-radius: 8px; padding: 4px; }
QListWidget::item { padding: 5px 4px; border-radius: 4px; }
QListWidget::item:selected { background: #26324d; color: #ffffff; }
QListWidget::item:hover { background: #222736; }
QPushButton { background: #262b36; border: 1px solid #343b49; border-radius: 6px; padding: 6px 14px; min-height: 22px; }
QPushButton:hover { background: #2f3644; }
QPushButton:pressed { background: #212632; }
QPushButton:disabled { color: #5b6270; background: #1c2027; border-color: #262b34; }
QPushButton#iniciar { background: #3b78f0; border: 1px solid #5b90f5; color: white; font-weight: 700; padding: 9px 34px; font-size: 14px; }
QPushButton#iniciar:hover { background: #4f8cff; }
QPushButton#iniciar:disabled { background: #25314d; border-color: #25314d; color: #77839e; }
QCheckBox { spacing: 8px; background: transparent; min-height: 24px; }
QProgressBar { background: #1b1e25; border: 1px solid #2a2f39; border-radius: 7px; text-align: center; min-height: 20px; color: #ffffff; }
QProgressBar::chunk { background: #3b78f0; border-radius: 6px; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #353c4b; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QSplitter::handle { background: transparent; width: 10px; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url(@SETA@); width: 14px; height: 14px; }
QComboBox::down-arrow:disabled { image: url(@SETA_OFF@); }
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 0; border: none; }
QCheckBox::indicator { width: 18px; height: 18px; border: 1px solid #4a5263; border-radius: 5px; background: #232831; }
QCheckBox::indicator:hover { border-color: #4f8cff; }
QCheckBox::indicator:checked { background: #3b78f0; border-color: #5b90f5; image: url(@CHECK@); }
QCheckBox::indicator:disabled { background: #1c2027; border-color: #2c313a; }
QCheckBox:disabled { color: #6b7280; }
QToolTip { background: #232831; color: #e6e8ec; border: 1px solid #323846; }
"""



def _gerar_icones():
    """Gera seta e check em PNG numa pasta temporária (o QSS só aceita imagens de arquivo)."""
    import tempfile
    d = Path(tempfile.gettempdir()) / "legendador_ui"
    d.mkdir(exist_ok=True)

    def pix(nome, desenho):
        p = QPixmap(32, 32)
        p.fill(Qt.transparent)
        q = QPainter(p)
        q.setRenderHint(QPainter.Antialiasing)
        desenho(q)
        q.end()
        p.save(str(d / nome))
        return (d / nome).as_posix()

    def seta(cor):
        def f(q):
            q.setPen(QPen(QColor(cor), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            q.drawPolyline(QPolygonF([QPointF(8, 12), QPointF(16, 21), QPointF(24, 12)]))
        return f

    def check(q):
        q.setPen(QPen(QColor("white"), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        q.drawPolyline(QPolygonF([QPointF(7, 17), QPointF(14, 24), QPointF(26, 9)]))

    return {"SETA": pix("seta.png", seta("#aab4c8")), "SETA_OFF": pix("seta_off.png", seta("#555c6a")),
            "CHECK": pix("check.png", check)}


class Cancelado(Exception):
    pass


# ----------------------------------------------------------------------------- busca de vídeos
class BuscaThread(QThread):
    achou = Signal(list)       # lote de caminhos
    status = Signal(str)
    terminou = Signal(int)

    def __init__(self, raizes, incluir_audio):
        super().__init__()
        self.raizes = raizes
        self.exts = EXTENSOES if incluir_audio else EXT_VIDEO
        self._parar = False

    def parar(self):
        self._parar = True

    def run(self):
        total, lote = 0, []
        for raiz in self.raizes:
            for pasta, subs, arquivos in os.walk(raiz, onerror=lambda e: None):
                if self._parar:
                    break
                subs[:] = [d for d in subs if d.lower() not in IGNORAR and not d.startswith("$")]
                self.status.emit(f"Procurando em: {pasta}")
                for nome in arquivos:
                    if os.path.splitext(nome)[1].lower() in self.exts:
                        lote.append(os.path.join(pasta, nome))
                        total += 1
                if len(lote) >= 20:
                    self.achou.emit(lote)
                    lote = []
        if lote:
            self.achou.emit(lote)
        self.terminou.emit(total)


def raizes_do_computador():
    if sys.platform == "win32":
        return [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
    return [str(Path.home())]


# ----------------------------------------------------------------------------- execução
class Saida:
    """Substitui sys.stdout durante o processamento e manda as linhas para a janela."""

    def __init__(self, emitir):
        self.emitir, self.buf = emitir, ""

    def write(self, s):
        self.buf += s.replace("\r", "")
        while "\n" in self.buf:
            linha, self.buf = self.buf.split("\n", 1)
            if linha.strip():
                self.emitir(linha)
        return len(s)

    def flush(self):
        pass


class Trabalho(QThread):
    log = Signal(str)
    etapa = Signal(str, float)     # rótulo, fração do arquivo atual
    arquivo = Signal(int, int, str)
    terminou = Signal(list, list, bool)  # ok, falhas, cancelado
    pergunta_juntar = Signal(dict)       # vídeo longo em partes: "juntar agora?" (responder() devolve a resposta)
    pergunta_parte = Signal(dict)        # passo a passo: "processar a parte k agora?" (responder_parte() responde)
    pergunta_apagar = Signal(dict)       # passo a passo, após juntar: "apagar as partes usadas?" (responder() responde)

    def __init__(self, arquivos, opcoes):
        super().__init__()
        self.arquivos, self.opcoes = arquivos, opcoes
        self._cancelar = False
        self._evento, self._resposta = threading.Event(), False

    def confirmar_juntar(self, info):
        """Chamada pelo motor (nesta thread): mostra a pergunta na janela e espera a resposta."""
        self._evento.clear()
        self._resposta = False
        self.pergunta_juntar.emit(info)
        while not self._evento.wait(0.3):
            if self._cancelar:
                raise Cancelado()
        return self._resposta

    def perguntar_parte(self, info):
        """Passo a passo (chamada pelo motor, nesta thread): devolve 'sim' | 'pular' | 'todas' | 'parar'."""
        self._evento.clear()
        self._resposta = "parar"
        self.pergunta_parte.emit(info)
        while not self._evento.wait(0.3):
            if self._cancelar:
                raise Cancelado()
        return self._resposta

    def apagar_partes(self, info):
        """Passo a passo, depois de juntar: apagar os cortes/resultados das partes usadas? (True/False)"""
        self._evento.clear()
        self._resposta = False
        self.pergunta_apagar.emit(info)
        while not self._evento.wait(0.3):
            if self._cancelar:
                raise Cancelado()
        return self._resposta

    def responder_parte(self, resposta):
        self._resposta = resposta
        self._evento.set()

    def responder(self, juntar):
        self._resposta = bool(juntar)
        self._evento.set()

    def cancelar(self):
        self._cancelar = True

    def run(self):
        ok, falhas, cancelado = [], [], False
        ja_entregues = set()         # nomes criados NESTA execução: dois vídeos de mesmo nome nunca se sobrescrevem
        trabalho = self

        class Progresso:                       # substitui main.Progresso (usada dentro de executar)
            def __call__(self, rotulo, frac):
                if trabalho._cancelar:
                    raise Cancelado()
                trabalho.etapa.emit(rotulo, float(frac))

            def fim(self):
                pass

        original_prog, original_out = M.Progresso, sys.stdout
        M.Progresso = Progresso
        sys.stdout = Saida(self.log.emit)
        try:
            for i, (caminho, dest) in enumerate(self.arquivos, 1):
                if self._cancelar:
                    cancelado = True
                    break
                self.arquivo.emit(i, len(self.arquivos), Path(caminho).name)
                self.log.emit(f"\n===== [{i}/{len(self.arquivos)}] {caminho} =====")
                args = Namespace(**{**self.opcoes, "saida": dest or self.opcoes["saida"], "ja_entregues": ja_entregues,
                                        "confirmar_juntar": self.confirmar_juntar,
                                        "perguntar_parte": self.perguntar_parte,
                                        "apagar_partes": self.apagar_partes},
                                 video=caminho)
                try:
                    M.executar(args)
                    ok.append(caminho)
                except Cancelado:
                    cancelado = True
                    break
                except M.ERROS as e:
                    self.log.emit(f"ERRO: {e}")
                    falhas.append(f"{Path(caminho).name}: {e}")
                except Exception as e:  # inclui cancelamento "embrulhado" por algum try/except do motor
                    if self._cancelar:
                        cancelado = True
                        break
                    import traceback
                    self.log.emit(f"ERRO inesperado: {type(e).__name__}: {e}\n{traceback.format_exc()}")
                    falhas.append(f"{Path(caminho).name}: {type(e).__name__}: {e}")
        finally:
            sys.stdout, M.Progresso = original_out, original_prog
        self.terminou.emit(ok, falhas, cancelado)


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



# ----------------------------------------------------------------------------- janela
# ----------------------------------------------------------------------------- teste de voz
class Tarefa(QThread):
    """Roda uma função em segundo plano (para a janela não travar) e devolve o resultado ou a mensagem de erro."""
    ok = Signal(object)
    erro = Signal(str)

    def __init__(self, funcao):
        super().__init__()
        self.funcao = funcao

    def run(self):
        try:
            self.ok.emit(self.funcao())
        except Exception as e:
            self.erro.emit(str(e) or type(e).__name__)


class TesteVozDialog(QDialog):
    """Digite um texto e ouça como ficam as vozes (Edge online e Piper local) ANTES de dublar."""

    def __init__(self, parent, destino="pt-BR", genero="f", local=True):
        super().__init__(parent)
        import vozes
        self.vozes, self.janela, self.local = vozes, parent, local
        self._player = self._saida = self._tarefa = None
        self.setWindowTitle("Testar voz")
        self.setMinimumSize(400, 260)           # dá para diminuir bastante; o conteúdo rola
        tela = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        self.resize(min(640, tela.width() - 80), min(720, tela.height() - 120))
        self.texto = QPlainTextEdit(vozes.TEXTO_TESTE)
        self.texto.setFixedHeight(110)
        self.idioma = QComboBox()
        for cod, v in linguas.LINGUAS.items():
            self.idioma.addItem(v[0], cod)
        self.idioma.setCurrentIndex(max(0, self.idioma.findData(destino)))
        self.genero = QComboBox()
        self.genero.addItem("Feminina", "f")
        self.genero.addItem("Masculina", "m")
        self.genero.setCurrentIndex(0 if genero == "f" else 1)
        self.status = QLabel("Escolha uma voz e clique em Ouvir.")
        self.status.setWordWrap(True)

        # Edge
        self.voz_edge = QComboBox()
        self.voz_edge.setEditable(True)
        self.b_listar = QPushButton("Buscar mais vozes do Edge (online)")
        self.b_listar.clicked.connect(self._listar_edge)
        self.b_edge = QPushButton("▶  Ouvir com o Edge")
        self.b_edge.clicked.connect(lambda: self._ouvir("edge"))
        self.b_usar_edge = QPushButton("Usar esta voz na dublagem")
        self.b_usar_edge.clicked.connect(lambda: self._usar("edge"))
        l_edge = QVBoxLayout()
        l_edge.addWidget(QLabel("Online, mais natural. O TEXTO é enviado à Microsoft (o vídeo, não)."))
        l_edge.addWidget(self.voz_edge)
        l_edge.addWidget(self.b_listar)
        l_edge.addLayout(self._linha(self.b_edge, self.b_usar_edge))
        g_edge = QGroupBox("Edge (online)")
        g_edge.setLayout(l_edge)

        # Piper
        self.voz_piper = QLineEdit()
        self.b_piper = QPushButton("▶  Ouvir com o Piper")
        self.b_piper.clicked.connect(lambda: self._ouvir("piper"))
        self.b_usar_piper = QPushButton("Usar esta voz na dublagem")
        self.b_usar_piper.clicked.connect(lambda: self._usar("piper"))
        l_piper = QVBoxLayout()
        l_piper.addWidget(QLabel("100% no seu computador, mais robótica. Na 1ª vez baixa a voz (~60 MB)."))
        l_piper.addWidget(self.voz_piper)
        l_piper.addLayout(self._linha(self.b_piper, self.b_usar_piper))
        g_piper = QGroupBox("Piper (local)")
        g_piper.setLayout(l_piper)

        # Kokoro
        self.voz_kokoro = QComboBox()
        self.voz_kokoro.setEditable(True)
        self.b_kokoro = QPushButton("▶  Ouvir com o Kokoro")
        self.b_kokoro.clicked.connect(lambda: self._ouvir("kokoro"))
        self.b_usar_kokoro = QPushButton("Usar esta voz na dublagem")
        self.b_usar_kokoro.clicked.connect(lambda: self._usar("kokoro"))
        l_kokoro = QVBoxLayout()
        l_kokoro.addWidget(QLabel("100% no seu computador, mais natural que o Piper, porém mais lenta. "
                                  "Na 1ª vez baixa ~120 MB."))
        l_kokoro.addWidget(self.voz_kokoro)
        l_kokoro.addLayout(self._linha(self.b_kokoro, self.b_usar_kokoro))
        g_kokoro = QGroupBox("Kokoro (local)")
        g_kokoro.setLayout(l_kokoro)

        f = QFormLayout()
        f.addRow("Idioma:", self.idioma)
        f.addRow("Gênero (Edge):", self.genero)
        corpo = QWidget()                      # tudo rola dentro de uma área com barra de rolagem
        raiz = QVBoxLayout(corpo)
        raiz.setContentsMargins(0, 0, 8, 0)
        raiz.addWidget(QLabel("Texto que a voz vai falar (pode editar):"))
        raiz.addWidget(self.texto)
        raiz.addLayout(f)
        raiz.addWidget(g_edge)
        raiz.addWidget(g_piper)
        raiz.addWidget(g_kokoro)
        raiz.addWidget(self.status)
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setWidget(corpo)
        b_fechar = QPushButton("Fechar")
        b_fechar.clicked.connect(self.close)
        externo = QVBoxLayout(self)
        externo.addWidget(rolagem, 1)
        externo.addLayout(self._linha(b_fechar))
        self.idioma.currentIndexChanged.connect(self._idioma_mudou)
        self.genero.currentIndexChanged.connect(self._idioma_mudou)
        self._idioma_mudou()
        if local:
            for w in (self.voz_edge, self.b_listar, self.b_edge, self.b_usar_edge):
                w.setEnabled(False)
            g_edge.setToolTip("Desligue o \"Modo 100% local\" para testar o Edge: ele envia o texto à Microsoft.")
            self.status.setText("Modo 100% local ligado: só o Piper e o Kokoro podem ser testados. (Para ouvir o Edge, desligue "
                                "\"Modo 100% local\" na janela principal.)")

    @staticmethod
    def _linha(*widgets):
        h = QHBoxLayout()
        for w in widgets:
            h.addWidget(w)
        return h

    def _cod(self):
        return self.idioma.currentData()

    def _idioma_mudou(self, *_):
        cod = self._cod()
        edge = self.vozes.VOZES_EDGE.get(cod)
        self.voz_edge.clear()
        if edge:
            self.voz_edge.addItems(list(edge))
            self.voz_edge.setCurrentIndex(0 if self.genero.currentData() == "f" else 1)
        self.voz_kokoro.clear()
        if cod in self.vozes.VOZES_KOKORO:
            self.voz_kokoro.addItems(list(dict.fromkeys(self.vozes.VOZES_KOKORO[cod])))
            self.voz_kokoro.setCurrentIndex(0 if self.genero.currentData() == "f" else
                                            self.voz_kokoro.count() - 1)
        self.b_kokoro.setEnabled(cod in self.vozes.VOZES_KOKORO)
        self.voz_piper.setText(self.vozes.VOZES_PIPER.get(cod, ""))
        self.voz_piper.setPlaceholderText("sem voz Piper padrão para este idioma: digite o nome de uma voz Piper")

    def _ocupado(self, sim, msg=None):
        for b in (self.b_edge, self.b_piper, self.b_kokoro, self.b_listar):
            ok = not sim and not (self.local and b in (self.b_edge, self.b_listar))
            if b is self.b_kokoro:
                ok = ok and self._cod() in self.vozes.VOZES_KOKORO
            b.setEnabled(ok)
        if msg:
            self.status.setText(msg)

    def _ouvir(self, motor):
        texto, cod = self.texto.toPlainText(), self._cod()
        nome = {"edge": self._nome_edge, "piper": lambda: self.voz_piper.text().strip(),
                "kokoro": lambda: self.voz_kokoro.currentText().strip()}[motor]() or None
        genero = self.genero.currentData()
        v = self.vozes
        self._ocupado(True, "Gerando a voz… (na primeira vez com o Piper/Kokoro ele baixa a voz; pode demorar um pouco)")
        self._tarefa = Tarefa(lambda: v.testar_voz(texto, cod, motor, genero, nome, M.RAIZ / "modelos",
                                                   M.RAIZ / "trabalho" / "teste_voz"))
        self._tarefa.ok.connect(self._pronto)
        self._tarefa.erro.connect(lambda msg: self._ocupado(False, "Não deu: " + msg))
        self._tarefa.start()

    def _pronto(self, res):
        arquivo, motor, voz = res
        self._ocupado(False, f"Tocando: {motor} — voz {voz}")
        self._tocar(str(arquivo))

    def _tocar(self, caminho):
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            if self._player is None:
                self._player, self._saida = QMediaPlayer(self), QAudioOutput(self)
                self._player.setAudioOutput(self._saida)
            self._player.stop()
            self._player.setSource(QUrl.fromLocalFile(caminho))
            self._player.play()
        except Exception:
            QDesktopServices.openUrl(QUrl.fromLocalFile(caminho))       # sem player embutido: abre no padrão do Windows

    def _listar_edge(self):
        v, cod = self.vozes, self._cod()
        self._ocupado(True, "Buscando as vozes do Edge…")
        self._tarefa = Tarefa(lambda: v.listar_vozes_edge(cod))
        self._tarefa.ok.connect(self._vozes_listadas)
        self._tarefa.erro.connect(lambda msg: self._ocupado(False, "Não deu: " + msg))
        self._tarefa.start()

    def _vozes_listadas(self, lista):
        atual = self.voz_edge.currentText()
        self.voz_edge.clear()
        for nome, gen in lista:
            self.voz_edge.addItem(nome + ("  (feminina)" if gen == "Female" else "  (masculina)"), nome)
        self._ocupado(False, f"{len(lista)} voz(es) do Edge para este idioma. Escolha uma e clique em Ouvir.")
        if atual:
            self.voz_edge.setCurrentIndex(max(0, self.voz_edge.findData(atual)))

    def _nome_edge(self):
        """Nome da voz Edge escolhida (da lista ou digitada)."""
        texto = self.voz_edge.currentText().strip()
        i = self.voz_edge.currentIndex()
        if i >= 0 and texto == self.voz_edge.itemText(i) and self.voz_edge.itemData(i):
            return self.voz_edge.itemData(i)
        return texto.split()[0] if texto else ""

    def _usar(self, motor):
        j = self.janela
        i = j.destino.findData(self._cod())
        if i >= 0:
            j.destino.setCurrentIndex(i)
        if motor == "edge":
            if j.chk_priv.isChecked():
                return
            j.voz.setCurrentIndex(j.voz.findData("edge"))
            j.voz_nome.setText(self._nome_edge())
        elif motor == "kokoro":
            j.voz.setCurrentIndex(j.voz.findData("kokoro"))
            j.voz_nome.setText(self.voz_kokoro.currentText().strip())
        else:
            j.voz.setCurrentIndex(j.voz.findData("piper"))
            j.voz_nome.setText(self.voz_piper.text().strip())
        j.genero.setCurrentIndex(0 if self.genero.currentData() == "f" else 1)
        self.status.setText("Pronto: essa voz já está selecionada na janela principal (campo \"Nome da voz\").")

    def done(self, r):
        if self._player is not None:
            self._player.stop()
        if self._tarefa is not None and self._tarefa.isRunning():
            self._tarefa.wait(3000)
        super().done(r)


class Janela(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Legendador / Dublador")
        self.resize(1180, 780)
        self.setMinimumSize(900, 600)
        self.setAcceptDrops(True)
        self.busca = None
        self.trabalho = None
        self.caminhos = set()
        self.estilo = carregar_estilo_salvo()
        self._montar()
        self._privacidade_mudou()

    # ---- construção
    def _montar(self):
        # lista de vídeos
        self.lista = QListWidget()
        self.lista.setSelectionMode(QListWidget.ExtendedSelection)
        self.filtro = QLineEdit(placeholderText="Filtrar a lista por nome…")
        self.filtro.textChanged.connect(self._filtrar)
        self.contagem = QLabel("0 arquivos")
        self.status_busca = QLabel("")
        self.status_busca.setStyleSheet("color: #7b8496;")
        self.status_busca.setTextInteractionFlags(Qt.NoTextInteraction)

        def botao(texto, slot):
            b = QPushButton(texto)
            b.clicked.connect(slot)
            return b

        self.b_arquivos = botao("Adicionar arquivos…", self._add_arquivos)
        self.b_pasta = botao("Buscar em uma pasta…", self._buscar_pasta)
        self.b_tudo = botao("Buscar no computador todo", self._buscar_tudo)
        self.b_parar_busca = botao("Parar busca", self._parar_busca)
        self.b_parar_busca.setEnabled(False)
        self.chk_audio = QCheckBox("Incluir arquivos de áudio")
        self.chk_marcar = botao("Marcar todos", lambda: self._marcar(True))
        self.chk_desmarcar = botao("Desmarcar todos", lambda: self._marcar(False))
        self.b_remover = botao("Remover selecionados", self._remover)

        l1 = QHBoxLayout()
        l1.addWidget(self.b_arquivos)
        l1.addWidget(self.b_pasta)
        l1.addWidget(self.b_tudo)
        l2 = QHBoxLayout()
        l2.addWidget(self.b_parar_busca)
        l2.addWidget(self.chk_audio)
        l2.addStretch()
        self.b_dest = botao("Pasta de saída dos selecionados…", self._definir_destino)
        self.b_dest_limpar = botao("Voltar ao padrão", self._limpar_destino)
        l4 = QHBoxLayout()
        l4.addWidget(self.b_dest, 2)
        l4.addWidget(self.b_dest_limpar, 1)
        self.lista.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista.customContextMenuRequested.connect(self._menu_lista)
        l3 = QHBoxLayout()
        l3.addWidget(self.chk_marcar)
        l3.addWidget(self.chk_desmarcar)
        l3.addWidget(self.b_remover)
        esq = QVBoxLayout()
        esq.addLayout(l1)
        esq.addLayout(l2)
        esq.addWidget(self.status_busca)
        esq.addWidget(self.filtro)
        esq.addWidget(self.lista, 1)
        esq.addLayout(l3)
        esq.addLayout(l4)
        esq.addWidget(self.contagem)
        w_esq = QGroupBox("Vídeos  ·  arraste arquivos ou pastas para cá")
        w_esq.setLayout(esq)

        # opções
        self.modo = QComboBox()
        for rot, val in (("Dublar vídeo", "dublar"), ("Somente transcrever", "transcrever"),
                         ("Legendar vídeo", "legendar")):
            self.modo.addItem(rot, val)
        self.lbl_conteudo = QLabel("Transcrição:")
        self.tipo_legenda = QComboBox()
        self.tipo_legenda.addItem("Gravada na imagem, embaixo (MP4)", "fixa")
        self.tipo_legenda.addItem("Faixa que o player liga/desliga (MKV, rápido)", "solta")
        self.tipo_legenda.setToolTip("Gravada: faz parte da imagem e aparece em qualquer player; re-codifica o vídeo "
                                     "(mais lento).\nFaixa: não mexe na imagem, é rápida, mas o player precisa "
                                     "suportar legendas.")
        self.lbl_tipo = QLabel("Tipo da legenda:")
        self.lbl_estilo = QLabel("Aparência:")
        self.b_estilo = QPushButton()
        self.b_estilo.setToolTip("Fonte, tamanho, cores, fundo e posição da legenda gravada na imagem, com prévia.\n"
                                 "Só vale para legenda GRAVADA NA IMAGEM (na faixa do MKV quem desenha é o player).")
        self.b_estilo.clicked.connect(self._abrir_estilo)
        self.tipo_legenda.currentIndexChanged.connect(self._atualizar_estados)
        self.lbl_legenda_dub = QLabel("Legenda no vídeo:")
        self.legenda_dub = QComboBox()
        for rot, val in (("Sem legenda", "nenhuma"), ("Traduzida (mesmo idioma da dublagem)", "traduzida"),
                         ("Original (idioma falado)", "original")):
            self.legenda_dub.addItem(rot, val)
        self.legenda_dub.setToolTip("Grava a legenda no MESMO vídeo dublado (sai um arquivo só: dublado e legendado).")
        self.legenda_dub.currentIndexChanged.connect(self._atualizar_estados)
        self.se_existir = QComboBox()
        for rot, val in (("Criar outro: nome (2), (3)…", "numerar"), ("Substituir o existente", "substituir"),
                         ("Pular (nem processar)", "pular")):
            self.se_existir.addItem(rot, val)
        self.se_existir.setToolTip("O que fazer quando já existe um arquivo com o mesmo nome na pasta de saída.\n"
                                   "Criar outro (padrão): nada é apagado; todos os arquivos daquele vídeo ganham o "
                                   "mesmo número.\nSubstituir: apaga o antigo.\nPular: se o resultado já existe, não "
                                   "gasta tempo refazendo.\nDois vídeos de mesmo nome na mesma execução nunca se "
                                   "sobrescrevem.")
        self.conteudo = QComboBox()      # preenchido em _modo_mudou (em "Dublar" ganha a opção "Nenhuma")
        self.conteudo.setToolTip("Original  →  video.txt\n"
                                 "Traduzida  →  video.<idioma>.txt\n"
                                 "Juntas  →  video.bilingue.txt (cada frase seguida da sua tradução)")
        self.conteudo.currentIndexChanged.connect(self._atualizar_estados)
        self.destino = QComboBox()
        for cod, v in linguas.LINGUAS.items():
            self.destino.addItem(f"{v[0]} ({cod})", cod)
        self.destino.setCurrentIndex(max(0, self.destino.findData("pt-BR")))
        self.origem = QComboBox()
        self.origem.addItem("Detectar automaticamente", "auto")
        for cod, v in linguas.LINGUAS.items():
            self.origem.addItem(f"{v[0]} ({cod})", cod)
        self.modelo = QComboBox()
        self.modelo.addItems(["turbo", "small", "base", "tiny", "medium", "large-v3"])
        self.asr = QComboBox()
        for rot, val in (("Local (faster-whisper no PC)", "local"),
                         ("Nuvem Groq large-v3 (rápido e preciso; envia o ÁUDIO)", "groq"),
                         ("Nuvem Groq turbo (mais barato)", "groq-turbo")):
            self.asr.addItem(rot, val)
        self.asr.setToolTip("Nuvem: precisa da variável de ambiente GROQ_API_KEY (chave grátis em console.groq.com).\n"
                            "No plano gratuito: ~8 h de áudio por dia. Não funciona com o Modo 100% local.")
        self.nomes = QLineEdit()
        self.nomes.setPlaceholderText("Sung Jin-woo, Cha Hae-in, ...  (ajuda a transcrever os nomes certo)")
        self.tradutor = QComboBox()
        for rot, val in (("Automático (Google → local)", "auto"), ("Somente Google (online)", "google"),
                         ("Somente local (NLLB, offline)", "local")):
            self.tradutor.addItem(rot, val)
        self.voz = QComboBox()
        for rot, val in (("Automático (Edge → Piper)", "auto"), ("Somente Edge (online)", "edge"),
                         ("Somente Piper (local, rápida, mais robótica)", "piper"),
                         ("Somente Kokoro (local, mais natural, mais lenta)", "kokoro")):
            self.voz.addItem(rot, val)
        self.genero = QComboBox()
        self.genero.addItem("Feminina", "f")
        self.genero.addItem("Masculina", "m")
        self.voz_nome = QLineEdit(placeholderText="opcional; vários, separados por vírgula (1 por falante)")
        self.vel_max = QDoubleSpinBox()
        self.vel_max.setRange(1.0, 2.0)
        self.vel_max.setSingleStep(0.1)
        self.vel_max.setValue(1.5)
        self.vol_orig = QDoubleSpinBox()
        self.vol_orig.setRange(0.0, 1.0)
        self.vol_orig.setSingleStep(0.05)
        self.vol_orig.setValue(0.0)
        self.chk_falantes = QCheckBox("Separar falantes (uma voz para cada pessoa)")
        self.chk_falantes.setToolTip(
            "Identifica quem está falando, 100% no seu computador (sherpa-onnx, CPU).\n"
            "• Dublagem: cada pessoa recebe uma voz diferente.\n"
            "• Transcrição: as linhas ganham 'Falante 1:', 'Falante 2:'...\n"
            "Na primeira vez baixa ~46 MB de modelos (do GitHub; nada seu é enviado).\n"
            "Desligado = uma voz só, como antes.")
        self.spin_falantes = QSpinBox()
        self.spin_falantes.setRange(0, 12)
        self.spin_falantes.setSpecialValueText("Automático")
        self.spin_falantes.setToolTip("Se você SABE quantas pessoas falam (ex.: 2), informe: costuma acertar mais.")
        self.spin_falantes.setEnabled(False)
        self.chk_falantes.toggled.connect(self.spin_falantes.setEnabled)
        self.chk_manter = QCheckBox("Manter também o .srt (e o .wav na dublagem)")
        self.chk_refazer = QCheckBox("Refazer transcrição")
        self.chk_juntar = QCheckBox("Vídeos longos: juntar as partes automaticamente (sem perguntar)")
        self.chk_juntar.setToolTip(
            "Vídeos muito longos são divididos em partes de ~1 h. Cada parte pronta fica numa pasta para você poder "
            "assistir.\nDesmarcado: ao terminar todas as partes o programa PERGUNTA se pode juntar.\n"
            "Marcado: junta direto, sem perguntar.\nVocê pode ligar/desligar a qualquer hora, até com o processo rodando.")
        self.chk_passo = QCheckBox("Vídeos longos: cortar primeiro e perguntar parte por parte")
        self.chk_passo.setToolTip(
            "Vídeo longo (mais de ~1h20): o programa CORTA tudo primeiro na pasta \"cortes\" (dentro da pasta de "
            "saída)\ne, antes de cada parte, pergunta se pode processar. Os resultados vão para a pasta "
            "\"traducao\". Nada é apagado.\nDá para parar a qualquer momento e continuar depois: o que já está "
            "pronto não é refeito.")
        self._passo = False
        self.chk_rapido = QCheckBox("Modo rápido (Whisper small, busca gulosa; um pouco menos preciso)")
        self.chk_rapido.setToolTip("Usa o modelo small no lugar do turbo (se o turbo estiver escolhido), sem tempo por "
                                   "palavra (exceto com separar falantes).\nBem mais rápido; erra um pouco mais em nomes.")
        self.chk_passo.toggled.connect(lambda v: setattr(self, "_passo", bool(v)))
        self._juntar_auto = False
        self.chk_juntar.toggled.connect(lambda v: setattr(self, "_juntar_auto", bool(v)))
        self.saida = QLineEdit(str(M.RAIZ / "saida"))
        self.saida.setToolTip("Os resultados vão direto nesta pasta (sem subpasta com o nome do vídeo).\n"
                              "Para um vídeo específico ir para outra pasta, selecione-o na lista e use\n"
                              "'Pasta de saída dos selecionados…'.")
        b_saida = botao("…", self._escolher_saida)
        b_saida.setFixedWidth(44)
        b_saida.setStyleSheet("padding: 6px 0;")
        l_saida = QHBoxLayout()
        l_saida.addWidget(self.saida)
        l_saida.addWidget(b_saida)

        def grupo(titulo, linhas, extras=()):
            f = QFormLayout()
            f.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            f.setHorizontalSpacing(14)
            f.setVerticalSpacing(10)
            f.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
            for rot, w in linhas:
                f.addRow(rot, w)
            for w in extras:
                f.addRow(w)
            g = QGroupBox(titulo)
            g.setLayout(f)
            return g

        g_basico = grupo("O que fazer", [("Ação:", self.modo), (self.lbl_conteudo, self.conteudo), (self.lbl_legenda_dub, self.legenda_dub),
                                         (self.lbl_tipo, self.tipo_legenda), (self.lbl_estilo, self.b_estilo),
                                         ("Idioma de destino:", self.destino), ("Idioma falado:", self.origem),
                                         ("Salvar em:", l_saida), ("Se já existir:", self.se_existir)])
        self.g_falantes = g_falantes = grupo("Falantes", [("Quantos:", self.spin_falantes)])
        g_falantes.layout().insertRow(0, self.chk_falantes)      # a caixa de ligar fica acima do número
        self.g_voz = grupo("Dublagem", [("Voz:", self.voz), ("Gênero:", self.genero), ("Nome da voz:", self.voz_nome),
                                        ("Velocidade máx.:", self.vel_max), ("Volume do original:", self.vol_orig)])
        g_av = grupo("Avançado", [("Transcrição:", self.asr), ("Modelo Whisper (local):", self.modelo),
                                  ("Nomes próprios:", self.nomes), ("Tradutor:", self.tradutor)],
                     [self.chk_manter, self.chk_refazer, self.chk_rapido, self.chk_passo, self.chk_juntar])

        # privacidade
        self.chk_priv = QCheckBox("Modo 100% local (nada sai do PC)")
        self.chk_priv.setChecked(True)
        self.chk_priv.toggled.connect(self._privacidade_mudou)
        self.chk_offline = QCheckBox("Bloquear downloads (modelos já baixados)")
        self.chk_offline.setToolTip("Define HF_HUB_OFFLINE=1: qualquer tentativa de baixar modelo falha em vez de "
                                    "acessar a internet.")
        self.aviso_priv = QLabel()
        self.aviso_priv.setWordWrap(True)
        v_priv = QVBoxLayout()
        v_priv.addWidget(self.chk_priv)
        v_priv.addWidget(self.chk_offline)
        v_priv.addWidget(self.aviso_priv)
        w_priv = QGroupBox("Privacidade")
        w_priv.setLayout(v_priv)

        dir_ = QVBoxLayout()
        dir_.setContentsMargins(0, 0, 6, 0)
        dir_.setSpacing(8)
        dir_.addWidget(w_priv)
        dir_.addWidget(g_basico)
        dir_.addWidget(g_falantes)
        dir_.addWidget(self.g_voz)
        dir_.addWidget(g_av)
        dir_.addStretch(1)
        conteudo = QWidget()
        conteudo.setLayout(dir_)
        w_dir = QScrollArea()
        w_dir.setWidgetResizable(True)
        w_dir.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w_dir.setWidget(conteudo)
        w_dir.setMinimumWidth(430)

        split = QSplitter()
        split.addWidget(w_esq)
        split.addWidget(w_dir)
        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 4)
        split.setSizes([640, 520])
        split.setChildrenCollapsible(False)

        # rodapé
        self.barra = QProgressBar()
        self.barra.setRange(0, 1000)
        self.rotulo = QLabel("Pronto.")
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(5000)
        self.log.setFixedHeight(90)
        self.log.setStyleSheet("font-family: Consolas, monospace; font-size: 12px; color: #b8c0d0;")
        self.b_iniciar = botao("Iniciar", self._iniciar)
        self.b_iniciar.setObjectName("iniciar")
        self.b_cancelar = botao("Cancelar", self._cancelar)
        self.b_cancelar.setEnabled(False)
        self.b_abrir = botao("Abrir pasta de saída", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(self._pasta_saida())))
        self.b_testar_voz = botao("Testar voz…", self._abrir_teste_voz)
        rod = QHBoxLayout()
        rod.addWidget(self.b_iniciar)
        rod.addWidget(self.b_cancelar)
        rod.addWidget(self.b_abrir)
        rod.addWidget(self.b_testar_voz)
        rod.addStretch()

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(16, 12, 16, 16)
        raiz.setSpacing(10)
        raiz.addWidget(split, 1)
        raiz.addWidget(self.rotulo)
        raiz.addWidget(self.barra)
        raiz.addWidget(self.log)
        raiz.addLayout(rod)

        self.modo.currentIndexChanged.connect(self._modo_mudou)
        self.voz_nome.textChanged.connect(self._atualizar_destinos)
        self.voz.currentIndexChanged.connect(lambda *_: self._atualizar_destinos())
        self._modo_mudou()

    # ---- privacidade / modo
    def _privacidade_mudou(self):
        priv = self.chk_priv.isChecked()
        self.asr.setEnabled(not priv)
        if priv:
            self.asr.setCurrentIndex(0)
            self.tradutor.setCurrentIndex(self.tradutor.findData("local"))
            if self.voz.currentData() not in ("piper", "kokoro"):
                self.voz.setCurrentIndex(self.voz.findData("piper"))
            self.aviso_priv.setText(
                "Transcrição, tradução (NLLB) e voz (Piper ou Kokoro) rodam na sua máquina. Na primeira vez, os modelos são "
                "baixados (nenhum dado seu vai junto). Depois disso você pode marcar o bloqueio de downloads. "
                "Na dublagem local só aparecem os idiomas que têm voz Piper (ou Kokoro, se escolhido).")
            self.aviso_priv.setStyleSheet("color: #5fc67a;")
        else:
            self.aviso_priv.setText(
                "ATENÇÃO: Google Tradutor e Edge TTS (Microsoft) recebem o TEXTO falado no vídeo. "
                "O vídeo e o áudio em si nunca são enviados.")
            self.aviso_priv.setStyleSheet("color: #ff7b72;")
        for i in range(self.voz.count()):                      # no modo local: só as opções que não usam a internet
            item = self.voz.model().item(i)
            if item is not None:
                item.setEnabled(not priv or self.voz.itemData(i) in ("piper", "kokoro"))
        self.chk_offline.setEnabled(priv)
        if not priv:
            self.chk_offline.setChecked(False)
        self._modo_mudou()

    def _precisa_traduzir(self):
        m = self.modo.currentData()
        if m == "dublar":
            return True
        return self.conteudo.currentData() in ("traduzida", "ambas")

    def _modo_mudou(self):
        m = self.modo.currentData()
        self.g_voz.setVisible(m == "dublar")
        self.g_falantes.setEnabled(m != "legendar")        # separar falantes não serve para legendar
        self.lbl_conteudo.setText("Legenda:" if m == "legendar" else "Transcrição:")
        itens = [("Original (idioma do vídeo)", "original"), ("Traduzida (idioma de destino)", "traduzida")]
        if m != "legendar":
            itens.append(("Original + traduzida, juntas", "ambas"))
        if m == "dublar":
            itens.insert(0, ("Nenhuma", "nenhuma"))
        # ao trocar de ação volta ao padrão (dublar: sem transcrição extra; legendar: traduzida); mexer só na
        # privacidade não reseta
        mudou = m != getattr(self, "_modo_anterior", None)
        atual = None if mudou else self.conteudo.currentData()
        self._modo_anterior = m
        self.conteudo.blockSignals(True)
        self.conteudo.clear()
        for rot, val in itens:
            self.conteudo.addItem(rot, val)
        i = self.conteudo.findData(atual) if atual else -1
        if i < 0:
            i = self.conteudo.findData("traduzida") if m == "legendar" else 0
        self.conteudo.setCurrentIndex(max(i, 0))
        self.conteudo.blockSignals(False)
        self._atualizar_estados()

    def _resumo_estilo(self):
        e = self.estilo
        extra = ("fundo " + e["cor_fundo"]) if e["fundo"] else "sem fundo"
        self.b_estilo.setText(f"Estilo da legenda…   {e['fonte']} · {e['tamanho']}% · {e['cor_texto']} · {extra}")

    def _abrir_estilo(self):
        sel = self.lista.selectedItems()
        marcados = self._marcados()
        exemplo = (sel[0].data(Qt.UserRole) if sel else (marcados[0][0] if marcados else
                                                         (self.lista.item(0).data(Qt.UserRole) if self.lista.count() else None)))
        dlg = EstiloLegendaDialog(self, self.estilo, exemplo)
        if dlg.exec() == QDialog.Accepted and dlg.estilo_final:
            self.estilo = dlg.estilo_final
            try:
                salvar_estilo(self.estilo)
            except OSError as e:
                QMessageBox.warning(self, "Estilo", f"Usei o estilo, mas não consegui salvá-lo em {ARQ_ESTILO}: {e}")
            self._resumo_estilo()
        dlg.deleteLater()

    def _atualizar_estados(self):
        m = self.modo.currentData()
        self.lbl_legenda_dub.setVisible(m == "dublar")
        self.legenda_dub.setVisible(m == "dublar")
        com_tipo = m == "legendar" or (m == "dublar" and self.legenda_dub.currentData() != "nenhuma")
        self.lbl_tipo.setVisible(com_tipo)
        self.tipo_legenda.setVisible(com_tipo)
        com_estilo = com_tipo and self.tipo_legenda.currentData() == "fixa"
        self.lbl_estilo.setVisible(com_estilo)
        self.b_estilo.setVisible(com_estilo)
        self._resumo_estilo()
        trad = self._precisa_traduzir()
        self.destino.setEnabled(trad)
        self.tradutor.setEnabled(trad and not self.chk_priv.isChecked())
        self._atualizar_destinos()

    def _atualizar_destinos(self):
        """No modo local só existem vozes Piper para alguns idiomas: não adianta oferecer os outros
        (a dublagem só falharia no fim, depois de transcrever e traduzir)."""
        restringe = (self.chk_priv.isChecked() and self.modo.currentData() == "dublar"
                     and not self.voz_nome.text().strip())
        atual = self.destino.currentData()
        self.destino.blockSignals(True)
        self.destino.clear()
        for cod, v in linguas.LINGUAS.items():
            if not restringe or cod in VOZES_PIPER or (self.voz.currentData() == "kokoro" and cod in KOKORO_LINGUA):
                self.destino.addItem(f"{v[0]} ({cod})", cod)
        i = self.destino.findData(atual)
        self.destino.setCurrentIndex(i if i >= 0 else 0)
        self.destino.blockSignals(False)

    # ---- lista
    def _adicionar(self, caminhos):
        novos = 0
        for c in caminhos:
            c = os.path.normpath(c)
            if c in self.caminhos or os.path.splitext(c)[1].lower() not in EXTENSOES:
                continue
            self.caminhos.add(c)
            it = QListWidgetItem(c)
            it.setData(Qt.UserRole, c)          # caminho do vídeo
            it.setData(Qt.UserRole + 1, None)   # pasta de saída própria (None = usa a padrão)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            try:
                it.setToolTip(f"{os.path.getsize(c) / 1024 ** 2:.1f} MB")
            except OSError:
                pass
            self.lista.addItem(it)
            novos += 1
        self._atualizar_contagem()
        return novos

    def _atualizar_contagem(self):
        marcados = len(self._marcados())
        self.contagem.setText(f"{self.lista.count()} arquivo(s) na lista, {marcados} marcado(s)")

    def _marcados(self):
        return [(self.lista.item(i).data(Qt.UserRole), self.lista.item(i).data(Qt.UserRole + 1))
                for i in range(self.lista.count()) if self.lista.item(i).checkState() == Qt.Checked]

    def _marcar(self, estado):
        for i in range(self.lista.count()):
            it = self.lista.item(i)
            if not it.isHidden():
                it.setCheckState(Qt.Checked if estado else Qt.Unchecked)
        self._atualizar_contagem()

    def _remover(self):
        for it in self.lista.selectedItems():
            self.caminhos.discard(it.data(Qt.UserRole))
            self.lista.takeItem(self.lista.row(it))
        self._atualizar_contagem()

    def _set_destino(self, it, dest):
        it.setData(Qt.UserRole + 1, dest)
        p = it.data(Qt.UserRole)
        it.setText(p if not dest else f"{p}\n      →  {dest}")

    def _definir_destino(self):
        sel = self.lista.selectedItems()
        if not sel:
            QMessageBox.information(self, "Pasta de saída",
                                    "Selecione na lista (clique, ou Ctrl/Shift para vários) os vídeos que devem "
                                    "ir para uma pasta específica.")
            return
        pasta = QFileDialog.getExistingDirectory(self, f"Pasta de saída para {len(sel)} arquivo(s)",
                                                 self.saida.text())
        if pasta:
            for it in sel:
                self._set_destino(it, os.path.normpath(pasta))

    def _limpar_destino(self):
        for it in self.lista.selectedItems():
            self._set_destino(it, None)

    def _menu_lista(self, pos):
        if not self.lista.selectedItems():
            return
        m = QMenu(self)
        m.addAction("Pasta de saída dos selecionados…", self._definir_destino)
        m.addAction("Voltar à pasta padrão", self._limpar_destino)
        m.exec(self.lista.mapToGlobal(pos))

    def _filtrar(self, texto):
        t = texto.lower()
        for i in range(self.lista.count()):
            it = self.lista.item(i)
            it.setHidden(t not in it.text().lower())

    def _add_arquivos(self):
        padrao = " ".join(f"*{e}" for e in sorted(EXTENSOES))
        arqs, _ = QFileDialog.getOpenFileNames(self, "Escolher vídeos", str(Path.home()),
                                               f"Mídia ({padrao});;Todos (*)")
        self._adicionar(arqs)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        arqs, pastas = [], []
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            (pastas if os.path.isdir(p) else arqs).append(p)
        self._adicionar(arqs)
        if pastas:
            self._iniciar_busca(pastas)

    # ---- busca
    def _buscar_pasta(self):
        pasta = QFileDialog.getExistingDirectory(self, "Buscar vídeos nesta pasta (inclui subpastas)",
                                                 str(Path.home()))
        if pasta:
            self._iniciar_busca([pasta])

    def _buscar_tudo(self):
        r = QMessageBox.question(self, "Buscar no computador todo",
                                 "Vou varrer todos os discos (pulando pastas do sistema). Pode demorar. Continuar?")
        if r == QMessageBox.Yes:
            self._iniciar_busca(raizes_do_computador())

    def _iniciar_busca(self, raizes):
        if self.busca and self.busca.isRunning():
            QMessageBox.information(self, "Busca", "Já há uma busca em andamento.")
            return
        self.busca = BuscaThread(raizes, self.chk_audio.isChecked())
        self.busca.achou.connect(self._adicionar)
        self.busca.status.connect(lambda s: self.status_busca.setText(s[:140]))
        self.busca.terminou.connect(self._busca_fim)
        self.b_parar_busca.setEnabled(True)
        self.busca.start()

    def _parar_busca(self):
        if self.busca:
            self.busca.parar()

    def _busca_fim(self, total):
        self.b_parar_busca.setEnabled(False)
        self.status_busca.setText(f"Busca concluída: {total} arquivo(s) encontrados.")

    # ---- execução
    def _escolher_saida(self):
        p = QFileDialog.getExistingDirectory(self, "Pasta de saída", self.saida.text())
        if p:
            self.saida.setText(p)

    def _pasta_saida(self):
        p = Path(self.saida.text())
        p.mkdir(parents=True, exist_ok=True)
        return str(p)

    def _opcoes(self):
        priv = self.chk_priv.isChecked()
        return dict(
            modo=self.modo.currentData(), idioma=self.destino.currentData(), idioma_explicito=True,
            origem=self.origem.currentData(), modelo=self.modelo.currentText(),
            tradutor="local" if priv else self.tradutor.currentData(),
            asr="local" if priv else self.asr.currentData(),
            nomes=self.nomes.text().strip(),
            voz=("piper" if priv and self.voz.currentData() not in ("piper", "kokoro") else self.voz.currentData()), genero=self.genero.currentData(),
            voz_nome=self.voz_nome.text().strip() or None, vel_max=self.vel_max.value(),
            original_volume=self.vol_orig.value(), embutir=False, embutir_solta=False,
            falantes=self.chk_falantes.isChecked() and self.modo.currentData() != "legendar",
            num_falantes=self.spin_falantes.value(),
            saida_direta=True, formato_transcricao="txt",
            transcricao="nenhuma" if self.modo.currentData() == "legendar" else self.conteudo.currentData(),
            legenda=(self.conteudo.currentData() if self.modo.currentData() == "legendar"
                     else (self.legenda_dub.currentData() if self.legenda_dub.currentData() != "nenhuma"
                           else "traduzida")),
            com_legenda=self.modo.currentData() == "dublar" and self.legenda_dub.currentData() != "nenhuma",
            se_existir=self.se_existir.currentData(), estilo_legenda=self.estilo,
            legenda_tipo=self.tipo_legenda.currentData(),
            manter_arquivos=self.chk_manter.isChecked(),
            rapido=self.chk_rapido.isChecked(),
            passo_a_passo=lambda: self._passo,
            juntar_auto=lambda: self._juntar_auto,          # lido na hora de juntar: pode mudar durante o processo
            refazer=self.chk_refazer.isChecked(), saida=self.saida.text(), glossario=str(M.RAIZ / "glossario.txt"),
            threads=None)

    def _aplicar_offline(self):
        ligar = self.chk_priv.isChecked() and self.chk_offline.isChecked()
        for k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "LEGENDADOR_OFFLINE"):
            if ligar:
                os.environ[k] = "1"
            else:
                os.environ.pop(k, None)
        try:  # se huggingface_hub já foi importado, a constante já foi lida: atualiza também
            import huggingface_hub.constants as c
            c.HF_HUB_OFFLINE = ligar
        except Exception:
            pass

    def _iniciar(self):
        arqs = self._marcados()
        if not arqs:
            QMessageBox.warning(self, "Nada a fazer", "Marque pelo menos um arquivo na lista.")
            return
        if not self.chk_priv.isChecked() and self._precisa_traduzir():
            r = QMessageBox.question(self, "Modo online",
                                     "O texto falado nos vídeos será enviado ao Google (tradução) e/ou à "
                                     "Microsoft (voz). Continuar?")
            if r != QMessageBox.Yes:
                return
        self._aplicar_offline()
        self.log.clear()
        self.barra.setValue(0)
        self._alternar(True)
        self.trabalho = Trabalho(arqs, self._opcoes())
        self.trabalho.log.connect(self.log.appendPlainText)
        self.trabalho.etapa.connect(self._etapa)
        self.trabalho.arquivo.connect(self._arquivo)
        self.trabalho.terminou.connect(self._fim)
        self.trabalho.pergunta_juntar.connect(self._perguntar_juntar)
        self.trabalho.pergunta_parte.connect(self._perguntar_parte)
        self.trabalho.pergunta_apagar.connect(self._perguntar_apagar)
        self._i, self._n = 1, len(arqs)
        self.trabalho.start()

    def _abrir_teste_voz(self):
        self._aplicar_offline()
        d = TesteVozDialog(self, self.destino.currentData() or "pt-BR", self.genero.currentData(),
                           self.chk_priv.isChecked())
        d.exec()

    def _perguntar_parte(self, info):
        """Passo a passo: pergunta se pode processar a parte k."""
        caixa = QMessageBox(self)
        caixa.setWindowTitle(f"Parte {info['k']} de {info['n']}")
        caixa.setIcon(QMessageBox.Question)
        caixa.setText(f"Processar a parte {info['k']} de {info['n']} de \"{info['video']}\" (~{info['minutos']:.0f} min)?")
        caixa.setInformativeText(f"Cortes em:\n{info['pasta_cortes']}\n\nResultados em:\n{info['pasta_resultados']}\n\n"
                                 f"Se você fechar esta janela, o processo para aqui e dá para continuar depois.")
        b_parar = caixa.addButton("Parar aqui", QMessageBox.ActionRole)
        b_pasta = caixa.addButton("Abrir a pasta dos cortes", QMessageBox.ActionRole)
        b_juntar = None
        if len(info.get("prontas", [])) > 1:
            b_juntar = caixa.addButton(f"Só juntar as já prontas ({', '.join(map(str, info['prontas']))})",
                                       QMessageBox.ActionRole)
        b_pular = caixa.addButton("Pular esta parte", QMessageBox.ActionRole)
        b_todas = caixa.addButton("Processar todas as restantes", QMessageBox.ActionRole)
        b_sim = caixa.addButton("Processar esta parte", QMessageBox.ActionRole)
        caixa.setEscapeButton(b_parar)
        caixa.setDefaultButton(b_sim)
        while True:
            caixa.exec()
            clicado = caixa.clickedButton()
            if clicado is b_pasta:
                QDesktopServices.openUrl(QUrl.fromLocalFile(info["pasta_cortes"]))
                continue
            break
        resposta = ("sim" if clicado is b_sim else "pular" if clicado is b_pular else
                    "todas" if clicado is b_todas else "juntar" if (b_juntar and clicado is b_juntar) else "parar")
        if self.trabalho:
            self.trabalho.responder_parte(resposta)

    def _perguntar_apagar(self, info):
        """Depois de juntar (passo a passo): pergunta se apaga as partes que entraram na junção."""
        caixa = QMessageBox(self)
        caixa.setWindowTitle("Apagar as partes usadas?")
        caixa.setIcon(QMessageBox.Question)
        caixa.setText(f"Juntei as partes {', '.join(map(str, info['ks']))} de \"{info['video']}\".")
        caixa.setInformativeText(
            f"Apagar os cortes e os resultados dessas partes? Libera ~{info['bytes'] / 1024 ** 2:.0f} MB. "
            f"O arquivo juntado NÃO é apagado.\nSe você rodar de novo depois, essas partes serão refeitas.\n"
            f"(Se fechar esta janela, nada é apagado.)")
        b_manter = caixa.addButton("Manter", QMessageBox.ActionRole)
        b_apagar = caixa.addButton("Apagar as partes", QMessageBox.ActionRole)
        caixa.setEscapeButton(b_manter)
        caixa.setDefaultButton(b_manter)
        caixa.exec()
        if self.trabalho:
            self.trabalho.responder(caixa.clickedButton() is b_apagar)

    def _perguntar_juntar(self, info):
        """Vídeo longo em partes: todas prontas; pergunta se pode juntar (dá para assistir às partes antes)."""
        caixa = QMessageBox(self)
        caixa.setWindowTitle("Partes prontas")
        caixa.setIcon(QMessageBox.Question)
        caixa.setText(f"As {info['n']} partes de \"{info['video']}\" estão prontas.")
        caixa.setInformativeText(f"Elas estão em:\n{info['pasta']}\n\nAbra a pasta e assista às partes se quiser. "
                                 f"Juntar agora em um arquivo só?\n(Se você fechar esta janela, as partes ficam como "
                                 f"estão, sem juntar.)")
        b_nao = caixa.addButton("Não juntar (deixar as partes)", QMessageBox.ActionRole)
        b_pasta = caixa.addButton("Abrir a pasta das partes", QMessageBox.ActionRole)
        b_juntar = caixa.addButton("Juntar agora", QMessageBox.ActionRole)
        caixa.setEscapeButton(b_nao)
        marca = QCheckBox("Nas próximas vezes, juntar automaticamente (sem perguntar)")
        caixa.setCheckBox(marca)
        caixa.setDefaultButton(b_juntar)
        resposta = False
        while True:
            caixa.exec()
            clicado = caixa.clickedButton()
            if clicado is b_pasta:
                QDesktopServices.openUrl(QUrl.fromLocalFile(info["pasta"]))
                continue
            resposta = clicado is b_juntar
            break
        if marca.isChecked():
            self.chk_juntar.setChecked(True)
        if self.trabalho:
            self.trabalho.responder(resposta)

    def _alternar(self, rodando):
        self.b_iniciar.setEnabled(not rodando)
        self.b_cancelar.setEnabled(rodando)

    def _arquivo(self, i, n, nome):
        self._i, self._n = i, n
        self.rotulo.setText(f"[{i}/{n}] {nome}")

    def _etapa(self, rotulo, frac):
        total = ((self._i - 1) + frac) / self._n
        self.barra.setValue(int(total * 1000))
        self.barra.setFormat(f"{rotulo}: {int(frac * 100)}%  (total {int(total * 100)}%)")

    def _cancelar(self):
        if self.trabalho:
            self.trabalho.cancelar()
            self.rotulo.setText("Cancelando… (termina o passo atual)")

    def _fim(self, ok, falhas, cancelado):
        self._alternar(False)
        if cancelado:
            self.rotulo.setText("Cancelado.")
        else:
            self.barra.setValue(1000)
            self.rotulo.setText(f"Concluído: {len(ok)} com sucesso, {len(falhas)} com erro.")
        if falhas and not cancelado:
            QMessageBox.warning(self, "Alguns arquivos falharam", "\n\n".join(falhas) + "\n\nDetalhes no log da janela.")

    def closeEvent(self, e):
        for t in (self.busca, self.trabalho):
            if t and t.isRunning():
                if hasattr(t, "parar"):
                    t.parar()
                else:
                    t.cancelar()
                t.wait(3000)
        e.accept()


def principal():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    estilo = ESTILO
    for k, v in _gerar_icones().items():
        estilo = estilo.replace(f"@{k}@", v)
    app.setStyleSheet(estilo)
    j = Janela()
    j.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    principal()
