"""Prévia do vídeo com faixa de dois puxadores (início e fim) para a tela Cortar trecho."""
from PySide6.QtCore import QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import midia

ROXO, FUNDO, MARCA = QColor("#6d4aff"), QColor("#2a2550"), QColor("#ffffff")


def relogio(s):
    return midia.C.format_clock(s)


class FaixaTempo(QWidget):
    """Barra com 2 puxadores (início/fim) e a posição de reprodução. Clicar fora dos puxadores muda a posição."""
    mudou = Signal(str, float)          # 'ini' | 'fim', segundos
    buscou = Signal(float)

    def __init__(self):
        super().__init__()
        self.dur, self.ini, self.fim, self.pos, self._arrasta = 0.0, 0.0, 0.0, 0.0, None
        self.setMinimumHeight(40)
        self.setCursor(Qt.PointingHandCursor)

    def definir(self, dur=None, ini=None, fim=None, pos=None):
        self.dur = self.dur if dur is None else dur
        self.ini = self.ini if ini is None else min(max(0.0, ini), self.dur)
        self.fim = self.fim if fim is None else min(max(0.0, fim), self.dur)
        self.pos = min(max(self.pos if pos is None else pos, self.ini), self.fim)     # a linha branca fica sempre dentro do trecho
        self.update()

    def _x(self, s):
        return 10 + (self.width() - 20) * (s / self.dur if self.dur else 0)

    def _s(self, x):
        return max(0.0, min(self.dur, (x - 10) / max(1, self.width() - 20) * self.dur))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = self.height() / 2
        p.setPen(Qt.NoPen)
        p.setBrush(FUNDO)
        p.drawRoundedRect(QRectF(10, y - 4, self.width() - 20, 8), 4, 4)
        p.setBrush(ROXO)
        p.drawRoundedRect(QRectF(self._x(self.ini), y - 4, max(0, self._x(self.fim) - self._x(self.ini)), 8), 4, 4)
        p.setPen(QPen(MARCA, 2))
        p.drawLine(int(self._x(self.pos)), 4, int(self._x(self.pos)), self.height() - 4)
        p.setPen(QPen(MARCA, 1))
        for s in (self.ini, self.fim):
            p.setBrush(ROXO)
            p.drawRoundedRect(QRectF(self._x(s) - 6, y - 12, 12, 24), 4, 4)

    def mousePressEvent(self, e):
        if not self.dur:
            return
        x = e.position().x()
        di, df = abs(x - self._x(self.ini)), abs(x - self._x(self.fim))
        if min(di, df) <= 10:
            self._arrasta = "ini" if di <= df else "fim"
            self.mouseMoveEvent(e)
        else:                                          # clicar ou arrastar em qualquer outro ponto leva a linha branca até lá
            self._arrasta = "pos"
            self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if not self._arrasta or not self.dur:
            return
        s = self._s(e.position().x())
        if self._arrasta == "pos":
            self.definir(pos=s)
            self.buscou.emit(self.pos)
            return
        if self._arrasta == "ini":
            self.ini = min(s, self.fim)
        else:
            self.fim = max(s, self.ini)
        self.update()
        self.mudou.emit(self._arrasta, self.ini if self._arrasta == "ini" else self.fim)

    def mouseReleaseEvent(self, _):
        self._arrasta = None


class Aparador(QWidget):
    """Vídeo + faixa + campos Início/Fim. Os campos (`ini`, `fim`) são do formulário da página; o vídeo é só prévia."""

    def __init__(self, ini, fim):
        super().__init__()
        self.setObjectName("transp")
        self.ini, self.fim, self.dur, self.player = ini, fim, 0.0, None
        self.faixa = FaixaTempo()
        self.tela = None
        self.aviso = QLabel("Escolha um vídeo para ver a prévia.")
        self.aviso.setObjectName("dica")
        self.aviso.setAlignment(Qt.AlignCenter)
        self.aviso.setMinimumHeight(60)
        self.b_play = QPushButton("▶ Tocar")
        self.b_play.setEnabled(False)
        self.b_play.clicked.connect(self._tocar)
        self.b_marca_ini, self.b_marca_fim = QPushButton("Início aqui"), QPushButton("Fim aqui")
        self.b_marca_ini.clicked.connect(lambda: self._marcar("ini"))
        self.b_marca_fim.clicked.connect(lambda: self._marcar("fim"))
        self.tempo = QLabel("00:00")
        self.tempo.setObjectName("dica")
        linha = QHBoxLayout()
        for w in (self.b_play, self.tempo):
            linha.addWidget(w)
        linha.addStretch(1)
        linha.addWidget(self.b_marca_ini)
        linha.addWidget(self.b_marca_fim)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.addWidget(self.aviso)
        self.lay.addWidget(self.faixa)
        self.lay.addLayout(linha)
        self.faixa.mudou.connect(self._puxou)
        self.faixa.buscou.connect(self._ir)
        ini.textChanged.connect(lambda *_: self._digitou())
        fim.textChanged.connect(lambda *_: self._digitou())

    # carregar -------------------------------------------------------------
    def carregar(self, caminho, duracao):
        self.dur = duracao
        self.faixa.definir(duracao, self._ler(self.ini, 0.0), self._ler(self.fim, duracao), 0.0)
        self.b_play.setEnabled(False)
        try:
            if QApplication.platformName() == "offscreen":     # shortcut: sem tela real o QtMultimedia derruba o processo (visto nos testes); a prévia só roda numa tela de verdade
                raise RuntimeError("sem tela")
            if self.player is None:
                from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
                from PySide6.QtMultimediaWidgets import QVideoWidget
                self.tela = QVideoWidget()
                self.tela.setMinimumHeight(220)
                self.player = QMediaPlayer(self)
                self.player.setAudioOutput(QAudioOutput(self))
                self.player.setVideoOutput(self.tela)
                self.player.positionChanged.connect(self._andou)
                self.lay.insertWidget(0, self.tela)
            self.aviso.hide()
            self.tela.show()
            self.player.setSource(QUrl.fromLocalFile(caminho))
            self.player.pause()
            self.b_play.setEnabled(True)
        except Exception:                                  # sem suporte a vídeo no sistema: a faixa e os campos continuam valendo
            self.aviso.setText("Prévia indisponível neste computador. Use a faixa ou digite os tempos.")
            self.aviso.show()
            self.tela and self.tela.hide()

    def limpar(self):
        self.dur = 0.0
        self.player and self.player.stop()
        self.faixa.definir(0.0, 0.0, 0.0, 0.0)
        self.aviso.setText("Escolha um vídeo para ver a prévia.")
        self.aviso.show()
        self.tela and self.tela.hide()

    # campos <-> faixa -----------------------------------------------------
    @staticmethod
    def _ler(campo, padrao):
        try:
            t = campo.text().strip()
            return midia.C.parse_time(t) if t else padrao
        except midia.Erro:
            return padrao

    def _digitou(self):
        if self.dur:
            self.faixa.definir(ini=self._ler(self.ini, 0.0), fim=self._ler(self.fim, self.dur))

    def _escrever(self, campo, s):
        campo.blockSignals(True)
        campo.setText(relogio(s))
        campo.blockSignals(False)

    def _puxou(self, qual, s):
        self._escrever(self.ini if qual == "ini" else self.fim, s)
        self._ir(s)

    def _marcar(self, qual):
        s = self.faixa.pos
        s = min(s, self.faixa.fim) if qual == "ini" else max(s, self.faixa.ini)
        self.faixa.definir(**{qual: s})
        self._escrever(self.ini if qual == "ini" else self.fim, s)

    # reprodução -----------------------------------------------------------
    def _ir(self, s):
        self.faixa.definir(pos=s)
        self.tempo.setText(relogio(s))
        self.player and self.player.setPosition(int(s * 1000))

    def _andou(self, ms):
        s = ms / 1000
        if s < self.faixa.ini - 0.05 and self.player.playbackState() == self.player.PlaybackState.PlayingState:
            return self.player.setPosition(int(self.faixa.ini * 1000))
        self.faixa.definir(pos=s)
        self.tempo.setText(relogio(s))
        if self.player.playbackState() == self.player.PlaybackState.PlayingState and s >= self.faixa.fim > 0:
            self.player.pause()                                # só toca dentro do trecho: no fim do trecho, para
            self.b_play.setText("▶ Tocar")

    def _tocar(self):
        if not self.player:
            return
        if self.player.playbackState() == self.player.PlaybackState.PlayingState:
            self.player.pause()
            self.b_play.setText("▶ Tocar")
            return
        if not (self.faixa.ini <= self.faixa.pos < self.faixa.fim - 0.05):   # linha no fim do trecho: recomeça do início dele
            self.faixa.definir(pos=self.faixa.ini)
        self.player.setPosition(int(self.faixa.pos * 1000))
        self.player.play()
        self.b_play.setText("⏸ Pausar")
