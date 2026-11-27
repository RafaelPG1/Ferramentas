"""Janela principal (PySide6).

Estrutura: barra lateral (áreas + painel de atividade que some sozinho) | páginas (cada uma com rolagem, nunca espremem os campos).
Erros de preenchimento aparecem no próprio campo (borda vermelha) e na barra de status, sem caixa de diálogo.
Só há diálogo para confirmar algo que gasta rede/dados (instalar, modo online) ou ao fechar com trabalho rodando.
"""
import html
import os
import sys
import time
import threading
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, QObject, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QTextCursor, QColor, QDesktopServices, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractSpinBox, QHeaderView, QListWidgetItem, QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import ambiente, historico, baixador, duplicadas, legendador, renomear, tarefas
from .baixador import BaixadorErro
from . import arquivos, icones
from . import texto as txt
from .paginas_arrumar import PaginasArrumar
from .paginas_dev import PaginasDev
from .paginas_voz import PaginasVoz
from .paginas_extra import PaginasExtra, TabelaQuebra
from .legendador import MB_WHISPER, MODELOS, LegendadorErro, linguas

SETA = (Path(__file__).parent / "assets" / "seta.png").as_posix()

QSS = """
* { font-family: "Segoe UI", "Inter", sans-serif; font-size: 13px; }
QWidget { background: #0d0b1f; color: #e9e7ff; }
QLabel, QCheckBox, QWidget#transp { background: transparent; }
QLabel#titulo { font-size: 17px; font-weight: 700; }
QLabel#marcaSub { color: #8e8bb5; font-size: 11px; }
QWidget#acao { background: #15122f; border: 1px solid #2b2656; border-radius: 14px; }
QWidget#rodape { background: transparent; }
QLabel#sub, QLabel#dica { color: #8e8bb5; }
QLabel#paginaTitulo { font-size: 24px; font-weight: 700; }
QLabel[tipo="erro"] { color: #ff8a9a; }
QLabel#status[tipo="ocupado"] { color: #ffffff; }
QLabel[tipo="ok"] { color: #6fe0ae; }
QListWidget#menu { background: transparent; border: 0; outline: 0; padding: 8px 12px; }
QListWidget#menu::item { padding: 12px 14px; margin: 3px 0; color: #b9b5e0; border-radius: 12px; }
QListWidget#menu::item:hover { background: #1a1638; color: #ffffff; }
QListWidget#menu::item:selected { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #5b3fe0, stop:1 #7a4ff0); color: #ffffff; }
QPushButton#aba { background: transparent; border: 1px solid transparent; color: #a9a5d0; border-radius: 10px; padding: 7px 16px; font-weight: 600; }
QPushButton#aba:hover { background: #1a1638; color: #ffffff; }
QPushButton#aba[nivel="grupo"] { font-size: 14px; padding: 8px 18px; }
QPushButton#aba[nivel="ferramenta"] { font-size: 12px; padding: 5px 14px; }
QPushButton#aba:checked { background: #241d52; border: 1px solid #5b3fe0; color: #ffffff; }
QPushButton#aba[perigo="true"] { color: #ff9ab0; }
QPushButton#aba[perigo="true"]:checked { background: #3a1830; border-color: #e2557a; color: #ffd0da; }
QPushButton#perigo { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #c0304f, stop:1 #e2557a); border: 1px solid #f08aa3; color: white; font-weight: 700; padding: 10px 26px; font-size: 14px; border-radius: 12px; }
QPushButton#perigo:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #d33c5c, stop:1 #f0658a); }
QPushButton#perigo:disabled { background: #2a1830; border-color: #3d2442; color: #7d6a8a; }
QGroupBox#risco { border: 1px solid #5a2440; }
QGroupBox#risco::title { color: #ff9ab0; }
QGroupBox { background: #131029; border: 1px solid #2b2656; border-radius: 14px; margin-top: 18px; padding: 20px 16px 14px 16px; }
QGroupBox::title { subcontrol-origin: margin; left: 18px; padding: 0 8px; color: #d6d0ff; font-weight: 700; font-size: 14px; background: #0d0b1f; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #4a4380; border-radius: 5px; background: #0f0d24; }
QCheckBox::indicator:checked { background: #7c5cff; border-color: #a58bff; }
QCheckBox::indicator:disabled { background: #14112b; border-color: #2a2550; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: #0f0d24; border: 1px solid #2b2656; border-radius: 10px; padding: 4px 12px; min-height: 28px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border: 1px solid #8a6bff; }
QSpinBox, QDoubleSpinBox { padding: 2px 8px; }
QSpinBox QLineEdit, QDoubleSpinBox QLineEdit { border: 0; padding: 0 6px; min-height: 0; background: transparent; }
/* sem setas visíveis; com NoButtons + QSS o campo de digitar ficava com 1 pixel de largura */
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 0px; border: 0; }
QLineEdit[erro="true"], QComboBox[erro="true"] { border: 1px solid #ff5d73; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled { color: #6c6890; background: #120f28; }
QComboBox::drop-down { border: 0; width: 26px; background: transparent; }
QComboBox::down-arrow { image: url(__SETA__); width: 12px; height: 8px; }
QComboBox QAbstractItemView { background: #171335; border: 1px solid #3a3270; selection-background-color: #5b3fe0; outline: 0; }
QPlainTextEdit { background: #0a0819; border: 1px solid #2b2656; border-radius: 10px; padding: 4px; font-family: Consolas, monospace; font-size: 12px; }
QPushButton { background: #1b1740; border: 1px solid #332c6a; border-radius: 10px; padding: 6px 16px; min-height: 24px; }
QPushButton:hover { background: #26205a; border-color: #4a41a0; }
QPushButton:pressed { background: #1a1640; }
QPushButton:focus { border: 1px solid #8a6bff; }
QPushButton:disabled { color: #625e88; background: #131029; border-color: #221e48; }
QPushButton#principal { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #5b3fe0, stop:1 #9b5cf6); border: 1px solid #a58bff; color: white; font-weight: 700; padding: 10px 30px; font-size: 14px; border-radius: 12px; }
QPushButton#principal:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #6c50f0, stop:1 #ad70ff); }
QPushButton#principal:disabled { background: #1c1840; border-color: #2b2656; color: #6f6a99; }
QProgressBar { background: #1a1640; border: 0; border-radius: 3px; min-height: 6px; max-height: 6px; }
QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #6d4aff, stop:1 #c26bff); border-radius: 3px; }
QWidget#atividade { background: #110f26; border: 1px solid #2b2656; border-radius: 14px; }
QWidget#atividade QPushButton { padding: 6px 8px; }
QLabel#ponto { min-width: 10px; max-width: 10px; min-height: 10px; max-height: 10px; border-radius: 5px; background: #4b4780; }
QLabel#ponto[tipo="ok"] { background: #4cd39a; }
QLabel#ponto[tipo="erro"] { background: #ff6b81; }
QLabel#ponto[tipo="ocupado"] { background: #a06bff; }
QLabel#status { font-size: 13px; }
QPushButton#fantasma { background: transparent; border: 1px solid transparent; color: #9a96c8; padding: 4px 10px; }
QPushButton#fantasma:hover { background: #1a1638; color: #ffffff; }
QPushButton#cancelar:enabled { color: #ffb3bf; border-color: #7a2f45; background: #34152a; }
QPushButton#cancelar:enabled:hover { background: #4a1a35; }
QTreeWidget, QTableWidget { background: #0a0819; border: 1px solid #2b2656; border-radius: 10px; color: #e9e7ff; alternate-background-color: #100d26; gridline-color: #1c1840; }
QTreeWidget::indicator { width: 16px; height: 16px; border: 1px solid #4a4380; border-radius: 5px; background: #0f0d24; }
QTreeWidget::indicator:checked { background: #7c5cff; border-color: #a58bff; }
QTreeWidget::item, QTableWidget::item { padding: 3px 4px; }
QTreeWidget::item:selected, QTableWidget::item:selected { background: #2b2270; color: #ffffff; }
QHeaderView::section { background: #15122f; color: #b9b5e0; border: 0; border-right: 1px solid #231f48; padding: 6px 8px; font-weight: 600; }
QPlainTextEdit#links { font-family: inherit; font-size: 13px; }
QPlainTextEdit#detalhes { background: #0a0819; border: 1px solid #231f48; border-radius: 8px; font-size: 12px; color: #b9b5e0; }
QSplitter::handle:vertical { background: transparent; height: 6px; }
QScrollArea { border: 0; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: #2f2a63; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #43397f; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: #171335; color: #e9e7ff; border: 1px solid #3a3270; padding: 4px; }
"""

QUALIDADES = [("Melhor disponível", "melhor"), ("1080p", "1080"), ("720p", "720"), ("480p", "480")]
IDIOMAS = [(f"{n} ({c})", c) for c, (n, *_) in linguas.LINGUAS.items()]
PAGINAS = ["Link → Legenda", "Baixar", "Legendar arquivo", "Instalação", "Copiar e mover", "Excluir", "Duplicadas", "Renomear em lote", "Texto",
           "Ajustar legendas", "Backup incremental", "Comparar pastas", "Espaço em disco", "Extrair áudio", "Comprimir vídeo", "Cortar trecho", "Juntar vídeos", "Fila de mídia", "Início", "Dividir e juntar",
           "Inicialização", "Apps desatualizados", "Relatório de saúde", "Teste de memória", "Reparar Windows Update",
           "Verificar o Windows", "Verificar disco", "Limpeza", "Rede e SSD", "Restauração e drivers",
           "Organizar pasta", "Histórico e desfazer", "Bateria", "Limpar vazios", "Texto → Áudio",
           "Caçar segredos", "Painel Git", "Lixo de projetos", "Buscar nos arquivos", "Ditado", "Audiolivro", "Resumo com IA", "Censurar print"]   # na ordem das páginas
# Barra lateral: áreas -> grupos -> ferramentas (nome, ícone, índice da página). Para juntar uma habilidade nova:
# crie a página, acrescente o nome em PAGINAS e uma linha aqui. grupo None = sem subtítulo.
AREAS = [
    ("Início", [(None, [("Início", "casa", 18)])]),
    ("Vídeo", [("Baixar", [("Baixar vídeo", "baixar", 1)]),
               ("Legendar", [("Legendar arquivo", "arquivo", 2), ("Link → Legenda", "link", 0), ("Ajustar legendas", "legenda", 9)]),
               ("Editar", [("Extrair áudio", "audio", 13), ("Comprimir", "comprimir", 14), ("Cortar trecho", "cortar", 15), ("Juntar vídeos", "juntar", 16), ("Fila de mídia", "fila", 17)])]),
    ("Arquivos", [("Copiar, mover e excluir", [("Copiar e mover", "copiar", 4), ("Excluir", "lixeira", 5), ("Backup incremental", "backup", 10)]),
                  ("Organizar", [("Duplicadas", "duplicadas", 6), ("Renomear em lote", "renomear", 7),
                              ("Comparar pastas", "comparar", 11), ("Espaço em disco", "disco", 12), ("Dividir e juntar", "dividir", 19)]),
                  ("Arrumar", [("Organizar pasta", "organizar", 30), ("Histórico e desfazer", "fila", 31), ("Limpar vazios", "lixeira", 33)]),
                  ("Buscar", [("Buscar nos arquivos", "busca", 38)])]),
    ("Manutenção", [("Desempenho", [("Inicialização", "inicio", 20), ("Apps desatualizados", "atualizar", 21), ("Limpeza", "disco", 27), ("Rede e SSD", "atualizar", 28)]),
                    ("Diagnóstico", [("Bateria", "bateria", 32), ("Relatório de saúde", "saude", 22), ("Teste de memória", "memoria", 23), ("Verificar disco", "disco", 26)]),
                    ("Reparo", [("Verificar o Windows", "reparo", 25), ("Reparar Windows Update", "reparo", 24)]),
                    ("Proteção", [("Restauração e drivers", "backup", 29)])]),
    ("Dev", [("Projetos", [("Painel Git", "git", 36), ("Lixo de projetos", "lixeira", 37)]),
                         ("Segurança", [("Caçar segredos", "cadeado", 35), ("Censurar print", "cadeado", 42)])]),
    ("Texto", [(None, [("Texto", "texto", 8), ("Texto → Áudio", "audio", 34), ("Ditado", "microfone", 39), ("Audiolivro", "livro", 40), ("Resumo com IA", "resumo", 41)])]),
    ("Sistema", [(None, [("Instalação", "instalar", 3)])]),
]


def estilo():
    return QSS.replace("__SETA__", SETA)


def repolir(w):
    w.style().unpolish(w)
    w.style().polish(w)


def combo(itens, atual=None):
    c = QComboBox()
    c.setMaxVisibleItems(14)
    c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)   # deixa o combo encolher em janela estreita
    c.setMinimumContentsLength(10)
    c.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    for rotulo, valor in itens:
        c.addItem(rotulo, valor)
    if atual is not None:
        c.setCurrentIndex(max(0, c.findData(atual)))
    return c


def campo_texto(dica=""):
    e = QLineEdit()
    e.setPlaceholderText(dica)
    e.setAcceptDrops(False)           # senão o campo "engole" o arquivo arrastado e a janela nunca o recebe
    e.setClearButtonEnabled(True)
    return e


class CampoLinks(QPlainTextEdit):
    """Um link por linha (vale colar uma lista). Enter inicia; Shift+Enter cria outra linha. Mesma interface do QLineEdit que ele substituiu."""
    returnPressed = Signal()

    def __init__(self, dica):
        super().__init__()
        self.setPlaceholderText(dica)
        self.setAcceptDrops(False)
        self.setTabChangesFocus(True)
        self.setFixedHeight(84)
        self.setObjectName("links")

    def text(self):
        return self.toPlainText()

    def setText(self, t):
        self.setPlainText(t)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.modifiers() & Qt.ShiftModifier:
            return self.returnPressed.emit()
        super().keyPressEvent(e)


def formulario():
    f = QFormLayout()
    f.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
    f.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
    f.setRowWrapPolicy(QFormLayout.WrapLongRows)                  # janela estreita: o rótulo sobe para cima do campo
    f.setHorizontalSpacing(14)
    f.setVerticalSpacing(10)
    return f


class MenuAreas(QListWidget):
    """Barra lateral SÓ com as áreas. Ao escolher uma, as ferramentas dela aparecem em abas (ver Abas). Mantém a interface
    de uma lista de páginas (setCurrentRow, currentRow, currentRowChanged) usando o ÍNDICE DA PÁGINA."""
    currentRowChanged = Signal(int)

    def __init__(self, areas):
        super().__init__()
        self.setObjectName("menu")
        self.setIconSize(QSize(22, 22))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.areas, self.ordem, self._atual, self._ultima = areas, [], -1, {}
        self._area_de = {}
        for i, (nome, grupos) in enumerate(areas):
            tools = [t for _, fs in grupos for t in fs]
            self.addItem(QListWidgetItem(icones.icone_de_menu(tools[0][1]), nome))
            for _, _, pg in tools:
                self._area_de[pg] = i
                self.ordem.append(pg)
        self.itemClicked.connect(lambda it: self.setCurrentRow(self._ultima.get(self.row(it), self._primeira(self.row(it)))))

    def _primeira(self, area):
        return self.areas[area][1][0][1][0][2]

    def area_atual(self):
        return self._area_de.get(self._atual, 0)

    def setCurrentRow(self, pagina):
        if pagina not in self._area_de:
            return
        area = self._area_de[pagina]
        self._ultima[area] = pagina
        self.blockSignals(True)
        super().setCurrentRow(area)
        self.blockSignals(False)
        mudou, self._atual = pagina != self._atual, pagina
        self.paginaMudou.emit(area, pagina)
        if mudou:
            self.currentRowChanged.emit(pagina)

    paginaMudou = Signal(int, int)                              # (área, página): as abas se redesenham

    def currentRow(self):
        return self._atual

    def item(self, pagina):
        return super().item(self._area_de[pagina])


class Abas(QWidget):
    """Faixa de abas no alto da área: 1ª linha = grupos (Baixar | Legendar), 2ª = ferramentas do grupo, só se houver mais de
    uma. Área com uma só ferramenta não mostra faixa nenhuma."""
    escolheu = Signal(int)

    def __init__(self, areas):
        super().__init__()
        self.setObjectName("transp")
        self.areas = areas
        self._v = QVBoxLayout(self)
        self._v.setContentsMargins(24, 14, 24, 0)
        self._v.setSpacing(8)
        self._l1, self._l2 = QHBoxLayout(), QHBoxLayout()
        for l in (self._l1, self._l2):
            l.setSpacing(8)
            self._v.addLayout(l)
        self.botoes = []

    def _limpar(self, lay):
        while lay.count():
            w = lay.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()

    def _aba(self, lay, texto, pagina, ativa, nivel, perigo=False):
        b = QPushButton(texto)
        b.setCheckable(True)
        b.setChecked(ativa)
        b.setCursor(Qt.PointingHandCursor)
        b.setObjectName("aba")
        b.setProperty("nivel", nivel)
        b.setProperty("perigo", perigo)
        b.clicked.connect(lambda _=False, p=pagina: self.escolheu.emit(p))
        lay.addWidget(b)
        self.botoes.append(b)

    def mostrar(self, area, pagina):
        self._limpar(self._l1)
        self._limpar(self._l2)
        self.botoes = []
        grupos = self.areas[area][1]
        gi = next(i for i, (_, fs) in enumerate(grupos) if any(f[2] == pagina for f in fs))
        if len(grupos) > 1:
            for i, (nome, fs) in enumerate(grupos):
                self._aba(self._l1, nome, fs[0][2], i == gi, "grupo")
        ferr = grupos[gi][1]
        if len(ferr) > 1:
            for nome, _, pg in ferr:
                self._aba(self._l2, nome, pg, pg == pagina, "ferramenta", nome == "Excluir")
        for l in (self._l1, self._l2):
            l.addStretch(1)
        self.setVisible(bool(self.botoes))


class SeletorOrigens(QWidget):
    """O que copiar/mover/excluir: uma pasta, vários arquivos, ou o que for arrastado para a janela."""
    mudou = Signal()

    def __init__(self, dica):
        super().__init__()
        self.setObjectName("transp")
        self._paths = []
        self.campo = campo_texto(dica)
        self.campo.setReadOnly(True)
        self.b_pasta, self.b_arquivos = QPushButton("Pasta…"), QPushButton("Arquivos…")
        self.b_pasta.clicked.connect(self._pasta)
        self.b_arquivos.clicked.connect(self._arquivos)
        self.campo.textChanged.connect(lambda t: not t and self._paths and self.definir([]))   # o "x" do campo limpa tudo
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.campo, 1)
        lay.addWidget(self.b_pasta)
        lay.addWidget(self.b_arquivos)

    def paths(self):
        return list(self._paths)

    def definir(self, paths):
        novos = list(dict.fromkeys(os.path.normpath(str(p)) for p in paths if p))
        if novos == self._paths and self.campo.text() == arquivos.resumo_origens(novos):
            return
        self._paths = novos
        self.campo.setText(arquivos.resumo_origens(novos))
        self.campo.setToolTip("\n".join(novos))
        self.mudou.emit()

    def _pasta(self):
        p = QFileDialog.getExistingDirectory(self, "Escolher pasta")
        if p:
            self.definir([p])

    def _arquivos(self):
        ps, _ = QFileDialog.getOpenFileNames(self, "Escolher arquivos")
        if ps:
            self.definir(ps)


class SeletorPasta(QWidget):
    escolhida = Signal(str)                              # só quando a pessoa escolhe pelo botão “Escolher…”

    def __init__(self, titulo, inicial):
        super().__init__()
        self.setObjectName("transp")
        self.titulo = titulo
        self.campo = campo_texto("Escolha uma pasta existente")
        self.campo.setText(str(inicial))
        self.botao = QPushButton("Escolher…")
        self.botao.clicked.connect(self._escolher)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.campo, 1)
        lay.addWidget(self.botao)

    def _escolher(self):
        p = QFileDialog.getExistingDirectory(self, self.titulo, self.campo.text() or str(Path.home()))
        if p:
            self.campo.setText(p)
            self.escolhida.emit(p)

    def pasta(self):
        return self.campo.text().strip().strip('"')


class Ponte(QObject):
    """Leva o resultado de uma thread comum para a thread da interface (o Qt enfileira o sinal sozinho)."""
    pronto = Signal(dict)


def spin_decimal(minimo, maximo, passo, valor, dica):
    s = QDoubleSpinBox()
    s.setRange(minimo, maximo)
    s.setSingleStep(passo)
    s.setValue(valor)
    s.setDecimals(2)
    s.setFixedSize(80, 34)
    s.setToolTip(dica)
    return s


def linha_de(*widgets):
    w = QWidget()
    w.setObjectName("transp")
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    for x in widgets:
        h.addWidget(x)
    h.addStretch(1)
    return w


class Perguntas(QWidget):
    """As três perguntas do vídeo longo (juntar, parte a parte, apagar partes). As caixas são as da própria habilidade
    (gui.Janela._perguntar_*), que só precisam de um QWidget com `trabalho` (quem recebe a resposta) e `chk_juntar`."""
    juntar = legendador.G.Janela._perguntar_juntar
    parte = legendador.G.Janela._perguntar_parte
    apagar = legendador.G.Janela._perguntar_apagar

    def __init__(self, pai):
        super().__init__(pai)
        self.trabalho = self.chk_juntar = None
        self.hide()


class PainelLegenda(QWidget):
    """Opções do legendador (duas caixas: o essencial e o avançado). `opcoes()` devolve o dicionário que o adaptador
    (legendador.argumentos) converte para os argumentos do motor. Os nomes destino, voz, voz_nome, genero e chk_priv são
    usados pela janela de teste de voz da habilidade."""

    def __init__(self):
        super().__init__()
        self.setObjectName("transp")
        self.exemplo = lambda: None                 # a página diz qual vídeo usar de exemplo na janela de estilo
        self.estilo = legendador.G.carregar_estilo_salvo()
        self._passo = self._juntar_auto = False     # lidos pela thread de trabalho (um bool simples é seguro de ler)
        self.modo = combo([("Legendar (grava a legenda no vídeo)", "legendar"), ("Transcrever (texto e .srt)", "transcrever"),
                           ("Dublar (voz em outro idioma)", "dublar")])
        self.destino = combo(IDIOMAS, "pt-BR")
        self.origem = combo([("Detectar sozinho", "auto")] + IDIOMAS)
        self.modelo = combo([(f"{m}  (~{MB_WHISPER[m]} MB)", m) for m in MODELOS], "small")
        self.modelo.setToolTip("Modelo de transcrição. Sem placa de vídeo, 'small' é o equilíbrio; 'turbo' é melhor e bem mais lento.")
        self.conteudo = combo([])
        self.leg_dub = combo([("Sem legenda", "nenhuma"), ("Traduzida", "traduzida"), ("Original", "original")])
        self.tipo = combo([("Gravada na imagem (MP4, mais lento)", "fixa"), ("Faixa ligável/desligável (MKV, rápido)", "solta")])
        self.b_estilo = QPushButton("Estilo da legenda…")
        self.b_estilo.clicked.connect(self._abrir_estilo)
        self.voz = combo([("Automático (Edge online → Piper local)", "auto"), ("Edge (online, natural)", "edge"),
                          ("Piper (local, rápida, mais robótica)", "piper"), ("Kokoro (local, mais natural, mais lenta)", "kokoro")], "piper")
        self.genero = combo([("Feminina", "f"), ("Masculina", "m")])
        self.voz_nome = campo_texto("opcional; vários, separados por vírgula (1 por falante)")
        self.vel_max = spin_decimal(1.0, 2.0, 0.1, 1.5, "Aceleração máxima da voz para caber no tempo da fala (1.0 a 2.0).")
        self.vol_orig = spin_decimal(0.0, 1.0, 0.05, 0.0, "Volume do áudio original ao fundo (0 = silenciado, 0.15 = baixinho).")
        self.b_testar = QPushButton("Testar voz…")
        self.b_testar.clicked.connect(self._testar_voz)
        self.chk_priv = QCheckBox("Modo privado: nada sai deste computador")
        self.chk_priv.setChecked(True)
        self.chk_offline = QCheckBox("Bloquear a internet")
        self.chk_offline.setToolTip("Só depois de instalar os modelos. Corta qualquer conexão com a internet deste programa durante o trabalho.")
        self.aviso = QLabel("")
        self.aviso.setWordWrap(True)

        self.asr = combo([("Local (faster-whisper neste computador)", "local"), ("Nuvem Groq large-v3 (rápido; envia o ÁUDIO)", "groq"),
                          ("Nuvem Groq turbo (mais barato; envia o ÁUDIO)", "groq-turbo")])
        self.aviso_asr = QLabel("")
        self.aviso_asr.setWordWrap(True)
        self.aviso_asr.setObjectName("dica")
        self.tradutor = combo([("Automático (Google → local)", "auto"), ("Só Google (online)", "google"), ("Só local (NLLB, offline)", "local")])
        self.nomes = campo_texto("Sung Jin-woo, Cha Hae-in…  (ajuda a escrever os nomes certo)")
        self.chk_rapido = QCheckBox("Modo rápido (menos preciso)")
        self.chk_rapido.setToolTip("Usa o modelo small no lugar do turbo, busca gulosa e sem tempo por palavra.")
        self.chk_falantes = QCheckBox("Separar as pessoas que falam")
        self.n_falantes = QSpinBox()
        self.n_falantes.setRange(0, 12)
        self.n_falantes.setSpecialValueText("auto")
        self.n_falantes.setFixedSize(70, 34)
        self.n_falantes.setToolTip("Quantas pessoas falam. 'auto' (0) = descobrir sozinho.")
        self.chk_refazer = QCheckBox("Refazer a transcrição")
        self.chk_refazer.setToolTip("Ignora a transcrição já salva deste vídeo e transcreve de novo.")
        self.chk_apagar = QCheckBox("Apagar o vídeo original (sem legenda) depois de legendar")
        self.chk_apagar.setToolTip("Só apaga depois de conferir que o vídeo legendado existe e tem a mesma duração. Apagado de vez, não vai para a Lixeira.")
        self.chk_manter = QCheckBox("Manter também o .srt e o .wav")
        self.se_existir = combo([("Criar outro: nome (2), (3)…", "numerar"), ("Substituir o existente", "substituir"),
                                 ("Pular (nem processar)", "pular")])
        self.parte_min = QSpinBox()
        self.parte_min.setRange(0, 240)
        self.parte_min.setValue(60)
        self.parte_min.setSpecialValueText("nunca")
        self.parte_min.setSuffix(" min")
        self.parte_min.setFixedSize(90, 34)
        self.parte_min.setToolTip("Vídeos muito longos são divididos em partes iguais deste tamanho e juntados no fim. "
                                  "'nunca' (0) = não dividir.")
        self.chk_passo = QCheckBox("Cortar e perguntar parte por parte")
        self.chk_juntar = QCheckBox("Juntar as partes sem perguntar")
        self.chk_passo.setToolTip("Vídeo longo: corta tudo primeiro e, antes de cada parte, pergunta se pode processar. "
                                  "Dá para parar e continuar depois; o que já está pronto não é refeito.")
        self.chk_juntar.setToolTip("Vídeo longo: ao terminar as partes, junta direto. Desmarcado, o programa pergunta antes. "
                                   "Pode mudar a qualquer hora, até com o trabalho rodando.")
        self.chk_passo.toggled.connect(lambda v: setattr(self, "_passo", bool(v)))
        self.chk_juntar.toggled.connect(lambda v: setattr(self, "_juntar_auto", bool(v)))
        self.linha_falantes = linha_de(self.chk_falantes, self.n_falantes)

        f = self.form = formulario()
        g1 = QGroupBox("O que fazer com o vídeo")
        g1.setLayout(f)
        f.addRow("Ação", self.modo)
        f.addRow("Idioma de destino", self.destino)
        f.addRow("Idioma do vídeo", self.origem)
        f.addRow("Modelo", self.modelo)
        f.addRow("Legenda", self.conteudo)
        f.addRow("Legenda no dublado", self.leg_dub)
        f.addRow("Tipo de legenda", self.tipo)
        f.addRow("Aparência", linha_de(self.b_estilo))
        f.addRow("", self.chk_apagar)
        f.addRow("Voz", self.voz)
        f.addRow("Gênero da voz", self.genero)
        f.addRow("Nome da voz", self.voz_nome)
        f.addRow("Velocidade máx.", linha_de(self.vel_max))
        f.addRow("Original ao fundo", linha_de(self.vol_orig))
        f.addRow("", linha_de(self.b_testar))
        f.addRow("", self.chk_priv)
        f.addRow("", self.chk_offline)
        f.addRow(self.aviso)
        self._linhas_voz = (self.voz, self.genero, self.voz_nome, self.vel_max.parentWidget(), self.vol_orig.parentWidget(),
                            self.b_testar.parentWidget())

        f2 = self.form2 = formulario()
        g2 = QGroupBox("Avançado")
        g2.setLayout(f2)
        f2.addRow("Transcrição", self.asr)
        f2.addRow("", self.aviso_asr)
        f2.addRow("Tradução", self.tradutor)
        f2.addRow("Nomes e termos", self.nomes)
        f2.addRow("", self.chk_rapido)
        f2.addRow("", self.linha_falantes)
        f2.addRow("", self.chk_refazer)
        f2.addRow("", self.chk_manter)
        f2.addRow("Se o arquivo existir", self.se_existir)
        f2.addRow("Vídeo longo: partes de", linha_de(self.parte_min))
        f2.addRow("", self.chk_passo)
        f2.addRow("", self.chk_juntar)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        v.addWidget(g1)
        v.addWidget(g2)
        self._modo_anterior, self._priv_antes = None, True
        for s in (self.modo.currentIndexChanged, self.tipo.currentIndexChanged, self.leg_dub.currentIndexChanged,
                  self.conteudo.currentIndexChanged, self.chk_priv.toggled, self.chk_falantes.toggled,
                  self.asr.currentIndexChanged, self.voz.currentIndexChanged, self.voz_nome.textChanged):
            s.connect(self._atualizar)
        self._atualizar()

    # ───────────── o que aparece e o que fica ligado ─────────────
    def _repovoar_conteudo(self, m):
        """Ao trocar a ação, volta ao padrão dela (legendar: traduzida; transcrever: original; dublar: nenhuma)."""
        itens = [("Original (idioma do vídeo)", "original"), ("Traduzida (idioma de destino)", "traduzida")]
        if m != "legendar":
            itens.append(("Original + traduzida, juntas", "ambas"))
        if m == "dublar":
            itens.insert(0, ("Nenhuma", "nenhuma"))
        padrao = {"legendar": "traduzida", "transcrever": "original", "dublar": "nenhuma"}[m]
        self.conteudo.blockSignals(True)
        self.conteudo.clear()
        for rot, val in itens:
            self.conteudo.addItem(rot, val)
        self.conteudo.setCurrentIndex(self.conteudo.findData(padrao))
        self.conteudo.blockSignals(False)
        self.form.labelForField(self.conteudo).setText("Legenda" if m == "legendar" else "Texto (.txt)")

    def _repovoar_destinos(self, restringe):
        """Modo privado + dublagem: só os idiomas que têm voz local (senão só falharia no fim)."""
        atual = self.destino.currentData()
        self.destino.blockSignals(True)
        self.destino.clear()
        for rotulo, cod in IDIOMAS:
            if not restringe or legendador.vozes_do_idioma(cod, self.voz.currentData() == "kokoro"):
                self.destino.addItem(rotulo, cod)
        self.destino.setCurrentIndex(max(0, self.destino.findData(atual)))
        self.destino.blockSignals(False)

    def _atualizar(self, *_):
        m, priv = self.modo.currentData(), self.chk_priv.isChecked()
        if m != self._modo_anterior:
            self._repovoar_conteudo(m)
            self._modo_anterior = m
        if priv and self.voz.currentData() not in ("piper", "kokoro"):
            self.voz.setCurrentIndex(self.voz.findData("piper"))
        for i in range(self.voz.count()):                      # modo privado: só as vozes que não usam a internet
            item = self.voz.model().item(i)
            if item is not None:
                item.setEnabled(not priv or self.voz.itemData(i) in ("piper", "kokoro"))
        self._repovoar_destinos(priv and m == "dublar" and not self.voz_nome.text().strip())
        usa_legenda = m == "legendar" or (m == "dublar" and self.leg_dub.currentData() != "nenhuma")
        traduz = legendador.precisa_traduzir(self.opcoes())
        for alvo, v in ((self.leg_dub, m == "dublar"), (self.tipo, usa_legenda),
                        (self.b_estilo.parentWidget(), usa_legenda and self.tipo.currentData() == "fixa")):
            self.form.setRowVisible(alvo, v)
        for w in self._linhas_voz:
            self.form.setRowVisible(w, m == "dublar")
        self.form2.setRowVisible(self.linha_falantes, m != "legendar")
        self.form2.setRowVisible(self.chk_manter, m == "dublar")
        self.form.setRowVisible(self.chk_apagar, m == "legendar")
        self.form.setRowVisible(self.chk_offline, priv)
        self.n_falantes.setEnabled(self.chk_falantes.isChecked())
        self.asr.setEnabled(not priv)
        self.tradutor.setEnabled(traduz and not priv)
        if priv:
            self.asr.setCurrentIndex(0)
            self.tradutor.setCurrentIndex(self.tradutor.findData("local"))
        elif self._priv_antes:                    # saiu do modo privado: o tradutor "local" imposto volta ao automático
            self.tradutor.setCurrentIndex(0)
        self._priv_antes = priv
        self.chk_offline.setEnabled(priv)
        if not priv:
            self.chk_offline.setChecked(False)
        nuvem = self.asr.currentData() != "local" and not priv
        self.form2.setRowVisible(self.aviso_asr, nuvem)
        if nuvem:
            tem = bool(os.environ.get("GROQ_API_KEY", "").strip())
            self.aviso_asr.setText("A chave GROQ_API_KEY foi encontrada. O ÁUDIO do vídeo será enviado ao Groq." if tem else
                                   "A variável GROQ_API_KEY não está definida: sem ela a transcrição na nuvem não roda.")
            self.aviso_asr.setProperty("tipo", "ok" if tem else "erro")
            repolir(self.aviso_asr)
        self.b_estilo.setEnabled(self.tipo.currentData() == "fixa")
        self._resumo_estilo()
        self.aviso.setProperty("tipo", "ok" if priv else "erro")
        self.aviso.setText("Transcrição, tradução e voz rodam aqui. Na primeira vez os modelos são baixados (nada seu vai junto)."
                           if priv else "ATENÇÃO: Google Tradutor e a voz da Microsoft recebem o TEXTO falado no vídeo; "
                                        "o vídeo e o áudio em si não (a não ser com a transcrição na nuvem).")
        repolir(self.aviso)

    def _resumo_estilo(self):
        e = self.estilo
        extra = f"fundo {e['cor_fundo']}" if e.get("fundo") else "sem fundo"
        self.b_estilo.setText(f"Estilo da legenda…   {e.get('fonte', '')} · {e.get('tamanho', '')}% · {e.get('cor_texto', '')} · {extra}")

    def _abrir_estilo(self):
        ex = self.exemplo()
        dlg = legendador.G.EstiloLegendaDialog(self, self.estilo, ex if ex and Path(ex).is_file() else None)
        if dlg.exec() == QDialog.Accepted and dlg.estilo_final:
            self.estilo = dlg.estilo_final
            try:
                legendador.G.salvar_estilo(self.estilo)
            except OSError as e:
                QMessageBox.warning(self, "Estilo", f"Usei o estilo, mas não consegui salvá-lo: {e}")
            self._resumo_estilo()
        dlg.deleteLater()

    def _testar_voz(self):
        legendador.offline(self.chk_priv.isChecked() and self.chk_offline.isChecked())
        d = legendador.G.TesteVozDialog(self, self.destino.currentData() or "pt-BR", self.genero.currentData(),
                                        self.chk_priv.isChecked())
        d.exec()
        d.deleteLater()

    def opcoes(self):
        return dict(modo=self.modo.currentData(), idioma=self.destino.currentData(), origem=self.origem.currentData(),
                    modelo=self.modelo.currentData(), conteudo=self.conteudo.currentData(),
                    legenda_dublada=self.leg_dub.currentData(), legenda_tipo=self.tipo.currentData(), estilo=self.estilo,
                    voz=self.voz.currentData(), genero=self.genero.currentData(), voz_nome=self.voz_nome.text().strip(),
                    vel_max=self.vel_max.value(), original_volume=self.vol_orig.value(), privado=self.chk_priv.isChecked(),
                    offline=self.chk_priv.isChecked() and self.chk_offline.isChecked(), asr=self.asr.currentData(),
                    tradutor=self.tradutor.currentData(), nomes=self.nomes.text(), rapido=self.chk_rapido.isChecked(),
                    falantes=self.chk_falantes.isChecked() and self.modo.currentData() != "legendar",
                    num_falantes=self.n_falantes.value() if self.chk_falantes.isChecked() else 0,
                    refazer=self.chk_refazer.isChecked(), apagar_original=self.chk_apagar.isChecked() and self.modo.currentData() == "legendar", manter_arquivos=self.chk_manter.isChecked(),
                    se_existir=self.se_existir.currentData(), parte_min=self.parte_min.value(),
                    passo_a_passo=lambda: self._passo, juntar_auto=lambda: self._juntar_auto)


def perguntar(pai, titulo, texto, botoes, padrao=0, caixa=None):
    """Caixa de decisão. `botoes` = [(rótulo, valor)] da ESQUERDA para a DIREITA: o PRIMEIRO é o de cancelar (Esc e fechar
    valem ele) e o de confirmar fica por último, à direita. `padrao` = índice do botão que o Enter aciona."""
    m = QMessageBox(pai)
    m.setIcon(QMessageBox.Warning)
    m.setWindowTitle(titulo)
    m.setText(texto)
    mapa = {}
    for i, (rot, valor) in enumerate(botoes):
        b = m.addButton(rot, QMessageBox.ActionRole)                  # mesmo papel em todos: o Qt mantém a ordem de inclusão
        mapa[b] = valor
        if i == padrao:
            m.setDefaultButton(b)
    m.setEscapeButton(list(mapa)[0])
    cx = QCheckBox(caixa) if caixa else None
    if cx:
        m.setCheckBox(cx)
    m.exec()
    return mapa.get(m.clickedButton(), botoes[0][1]), bool(cx and cx.isChecked())


def confirmar(pai, titulo, texto, ok="Continuar", cancelar="Cancelar", padrao_ok=False):
    """Pergunta sim/não: (Cancelar | ok), cancelar à esquerda. Por padrão o Enter aciona Cancelar."""
    return perguntar(pai, titulo, texto, [(cancelar, False), (ok, True)], 1 if padrao_ok else 0)[0]


class SemRoda(QObject):
    """A roda do mouse sobre uma lista (combo) ou caixa numérica NÃO muda o valor: ela rola a página, como em qualquer
    formulário. Evita trocar uma opção sem querer ao passar a página."""

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Wheel and isinstance(obj, (QComboBox, QAbstractSpinBox)):
            w = obj.parentWidget()
            while w and not isinstance(w, QScrollArea):
                w = w.parentWidget()
            if w:
                QApplication.sendEvent(w.verticalScrollBar(), e)
            return True
        return False


class Miolo(QWidget):
    """Conteúdo da página. QFormLayout com linhas que quebram não informa a altura mínima certa para a rolagem, e os campos
    eram espremidos; aqui a altura mínima passa a ser a que o layout realmente precisa na largura atual."""

    def _ajustar(self):
        h = self.layout().totalHeightForWidth(self.width())
        if h > 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)

    def event(self, e):
        r = super().event(e)
        if e.type() in (QEvent.LayoutRequest, QEvent.Resize):
            self._ajustar()
        return r


class Pagina(QWidget):
    """Conteúdo com largura máxima, centralizado e COM rolagem (em janela baixa nada é espremido).
    O botão principal fica num rodapé fixo, sempre à vista, fora da rolagem."""

    def __init__(self, titulo, subtitulo, *itens, rodape=None, icone=None):
        super().__init__()
        self.rolagem = QScrollArea()
        self.rolagem.setWidgetResizable(True)
        self.rolagem.setFrameShape(QFrame.NoFrame)
        self.rolagem.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        miolo = Miolo()
        miolo.setMaximumWidth(860)
        lay = QVBoxLayout(miolo)
        lay.setContentsMargins(28, 22, 28, 22)
        lay.setSpacing(14)
        t = QLabel(titulo)
        t.setObjectName("paginaTitulo")
        s = QLabel(subtitulo)
        s.setObjectName("sub")
        s.setWordWrap(True)
        cab = QHBoxLayout()
        cab.setSpacing(16)
        if icone:
            ic = QLabel()
            ic.setPixmap(icones.cartao(icone, 56))
            ic.setFixedSize(56, 56)
            cab.addWidget(ic, 0, Qt.AlignVCenter)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        textos.addWidget(t)
        textos.addWidget(s)
        cab.addLayout(textos, 1)
        lay.addLayout(cab)
        for i in itens:
            lay.addWidget(i) if isinstance(i, QWidget) else lay.addLayout(i)
        lay.addStretch(1)
        fundo = QWidget()
        h = QHBoxLayout(fundo)
        h.setContentsMargins(0, 0, 0, 0)
        h.addStretch(1)
        h.addWidget(miolo, 100)
        h.addStretch(1)
        self.rolagem.setWidget(fundo)
        self.miolo = miolo
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.rolagem, 1)
        if rodape is not None:
            v.addWidget(rodape)


class Janela(PaginasDev, PaginasVoz, PaginasArrumar, PaginasExtra, QMainWindow):
    def __init__(self, cfg=None):
        super().__init__()
        self.setWindowTitle("Ferramentas")
        self.cfg = cfg or QSettings("Ferramentas", "app")           # `cfg` existe para os testes não mexerem nos seus dados
        self.tarefa = None
        self._botoes = []                    # desligados enquanto há um trabalho rodando
        self._pasta_resultado = None
        self._verificando = False
        self._ja_verificou = False
        self._ponte = Ponte(self)
        self._sem_roda = SemRoda(self)
        self._perg = Perguntas(self)
        self._pasta_destino = None
        self.forcar_saida = False               # True se o legendador não parou ao fechar: o programa encerra à força
        self._ponte.pronto.connect(self._mostrar_estado)
        inicial = self.cfg.value("pasta", str(self._pasta_padrao()))
        if not Path(str(inicial)).is_dir():
            inicial = str(self._pasta_padrao())

        self.setAcceptDrops(True)
        self.menu = MenuAreas(AREAS)
        self.menu.setFixedWidth(230)
        logo = QLabel()
        logo.setPixmap(icones.logo(40))
        logo.setFixedSize(40, 40)
        marca = QLabel("Ferramentas")
        marca.setObjectName("titulo")
        sub_marca = QLabel("Suas habilidades\nem um só lugar")
        sub_marca.setObjectName("marcaSub")
        textos = QVBoxLayout()
        textos.setSpacing(0)
        textos.addWidget(marca)
        textos.addWidget(sub_marca)
        cab = QHBoxLayout()
        cab.setContentsMargins(18, 20, 12, 14)
        cab.setSpacing(10)
        cab.addWidget(logo)
        cab.addLayout(textos, 1)
        lateral = QWidget()
        lateral.setObjectName("transp")
        lateral.setFixedWidth(230)
        lateral.setContentsMargins(0, 0, 0, 0)
        lv = QVBoxLayout(lateral)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(0)
        lv.addLayout(cab)
        lv.addWidget(self.menu, 1)

        self.pilha = QStackedWidget()
        self._pag_link(inicial)
        self._pag_baixar(inicial)
        self._pag_arquivo(inicial)
        self._pag_instalacao()
        self._pag_copiar(inicial)
        self._pag_excluir()
        self._pag_duplicadas(inicial)
        self._pag_renomear()
        self._pag_texto()
        self._pag_legendas()
        self._pag_backup()
        self._pag_comparar()
        self._pag_espaco()
        self._pag_midia()
        self._pag_fila()
        self._pag_inicio()
        self._pag_dividir()
        self._pag_manutencao()
        self._pag_manutencao2()
        self._pag_arrumar()
        self._pag_falar()
        self._pag_dev()
        self._pag_voz()
        self._pag_censurar()

        self.abas = Abas(AREAS)
        self.abas.escolheu.connect(self.menu.setCurrentRow)
        self.menu.paginaMudou.connect(self.abas.mostrar)
        centro = QWidget()
        centro.setObjectName("transp")
        cv = QVBoxLayout(centro)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        cv.addWidget(self.abas)
        cv.addWidget(self.pilha, 1)
        caixa = QWidget()                                        # progresso fica na barra lateral e some sozinho quando ocioso
        caixa.setObjectName("transp")
        cx = QVBoxLayout(caixa)
        cx.setContentsMargins(12, 0, 12, 12)
        cx.addWidget(self._painel_atividade())
        lv.addWidget(caixa)

        raiz = QWidget()
        h = QHBoxLayout(raiz)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(lateral)
        h.addWidget(centro, 1)
        self.setCentralWidget(raiz)

        for c in [*self.findChildren(QComboBox), *self.findChildren(QAbstractSpinBox)]:   # só nestes campos (no programa todo seria lento)
            c.installEventFilter(self._sem_roda)
            c.lineEdit() and c.lineEdit().setTextMargins(8, 0, 4, 0) if isinstance(c, QAbstractSpinBox) else None   # o texto não encosta na borda
        self.menu.currentRowChanged.connect(self._ir)
        for n, pagina in enumerate(self.menu.ordem[:9]):          # Ctrl+1... na ordem em que aparecem na barra
            QShortcut(QKeySequence(f"Ctrl+{n + 1}"), self, activated=lambda p=pagina: self.menu.setCurrentRow(p))
        self.menu.setCurrentRow(self.menu.ordem[0])

        tela = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        self.setMinimumSize(min(800, tela.width()), min(560, tela.height()))
        self.resize(min(1080, tela.width() - 60), min(800, tela.height() - 80))

    # ───────────── montagem ─────────────
    @staticmethod
    def _pasta_padrao():
        for nome in ("Videos", "Vídeos", "Downloads"):
            p = Path.home() / nome
            if p.is_dir():
                return p
        return Path.home()

    def _painel_atividade(self):
        painel = QWidget()
        painel.setObjectName("atividade")
        v = QVBoxLayout(painel)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(8)
        self.ponto = QLabel()
        self.ponto.setObjectName("ponto")
        self.rotulo = QLabel("Pronto.")
        self.rotulo.setObjectName("status")
        self.rotulo.setWordWrap(True)
        self.b_detalhes = QPushButton("Detalhes ▸")
        self.b_detalhes.setObjectName("fantasma")
        self.b_detalhes.setCheckable(True)
        self.b_detalhes.toggled.connect(self._mostrar_detalhes)
        self.b_abrir = QPushButton("Abrir pasta")
        self.b_abrir.setEnabled(False)
        self.b_abrir.clicked.connect(self._abrir_pasta)
        self.b_cancelar = QPushButton("Cancelar")
        self.b_cancelar.setObjectName("cancelar")
        self.b_cancelar.setEnabled(False)
        self.b_cancelar.clicked.connect(self._cancelar)
        topo = QHBoxLayout()
        topo.setSpacing(8)
        topo.addWidget(self.ponto, 0, Qt.AlignTop)
        topo.addWidget(self.rotulo, 1)
        self.barra = QProgressBar()
        self.barra.setRange(0, 100)
        self.barra.setTextVisible(False)
        botoes = QHBoxLayout()
        botoes.setSpacing(6)
        botoes.addWidget(self.b_cancelar)
        botoes.addWidget(self.b_abrir)
        self.log = QPlainTextEdit()
        self.log.setObjectName("detalhes")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)
        self.log.setPlaceholderText("O andamento aparece aqui.")
        self._dlg_log = QDialog(self)                       # o log é largo demais para a barra lateral: abre numa janela solta
        self._dlg_log.setWindowTitle("Detalhes")
        self._dlg_log.resize(680, 380)
        QVBoxLayout(self._dlg_log).addWidget(self.log)
        self._dlg_log.finished.connect(lambda *_: self.b_detalhes.setChecked(False))
        v.addLayout(topo)
        v.addWidget(self.barra)
        v.addLayout(botoes)
        v.addWidget(self.b_detalhes)
        self._t_esconder = QTimer(self)
        self._t_esconder.setSingleShot(True)
        self._t_esconder.timeout.connect(self._esconder_painel)
        painel.hide()
        self._painel = painel
        return painel

    def _agendar_esconder(self, erro=False):
        """Fora de trabalho, o painel some depois de um tempo (mais tempo se falhou, para dar tempo de ler)."""
        self._t_esconder.stop()
        if self.tarefa is None:
            self._t_esconder.start(25000 if erro else 12000)

    def _esconder_painel(self):
        if self.tarefa is None and not self.b_detalhes.isChecked():
            self._painel.hide()

    def _mostrar_detalhes(self, sim):
        self.b_detalhes.setText("Detalhes ▾" if sim else "Detalhes ▸")
        self._dlg_log.setVisible(sim)

    def _botao(self, texto, acao, principal=True):
        b = QPushButton(texto)
        if principal:
            b.setObjectName("principal")
            b.setDefault(False)
        b.clicked.connect(acao)
        self._botoes.append(b)
        return b

    @staticmethod
    def _linha_acao(botao, dica=""):
        rodape = QWidget()
        rodape.setObjectName("rodape")
        externo = QHBoxLayout(rodape)
        externo.setContentsMargins(0, 4, 0, 12)
        miolo = QWidget()
        miolo.setObjectName("acao")
        miolo.setMaximumWidth(804)
        h = QHBoxLayout(miolo)
        h.setContentsMargins(18, 10, 12, 10)
        d = QLabel(dica)
        d.setObjectName("dica")
        d.setWordWrap(True)
        h.addWidget(d, 1)
        h.addWidget(botao)
        externo.addStretch(1)
        externo.addWidget(miolo, 100)
        externo.addStretch(1)
        return rodape

    @staticmethod
    def _grupo(titulo, linhas):
        g = QGroupBox(titulo)
        f = formulario()
        g.setLayout(f)
        for rot, w in linhas:
            f.addRow(rot, w)
        return g

    def _limpar_erro_ao_editar(self, *campos):
        for c in campos:
            c.textChanged.connect(lambda _=None, c=c: self._tirar_erro(c))

    def _pag_link(self, inicial):
        self.l_url = CampoLinks("https://…  (um link por linha; Enter inicia, Shift+Enter cria outra linha)")
        self.l_pasta = SeletorPasta("Pasta de saída", inicial)
        self.l_formato = combo([("MP4", "mp4"), ("MKV", "mkv")])
        self.l_qual = combo(QUALIDADES)
        self.l_painel = PainelLegenda()
        self.l_painel.chk_apagar.setChecked(True)          # o vídeo baixado só serve de matéria-prima: por padrão sobra só o legendado
        self._limpar_erro_ao_editar(self.l_url, self.l_pasta.campo)
        self.l_url.returnPressed.connect(self._iniciar_link)
        g = self._grupo("Vídeo de origem", [("Links", self.l_url), ("Salvar em", self.l_pasta),
                                            ("Formato", self.l_formato), ("Qualidade", self.l_qual)])
        acao = self._linha_acao(self._botao("Baixar e processar", self._iniciar_link),
                                "Baixa o vídeo para a pasta e depois processa o arquivo baixado.")
        self.pilha.addWidget(Pagina("Link → Legenda", "Cole um ou vários links (um por linha), escolha o que fazer e pronto.", g, self.l_painel, rodape=acao, icone="link"))

    def _pag_baixar(self, inicial):
        self.b_url = CampoLinks("https://…  (um link por linha; Enter inicia, Shift+Enter cria outra linha)")
        self.b_pasta = SeletorPasta("Pasta de destino", inicial)
        self.b_formato = combo([("MP4 (vídeo)", "mp4"), ("MKV (vídeo)", "mkv"), ("MP3 (só áudio)", "mp3"),
                                ("M4A (só áudio)", "m4a"), ("OPUS (só áudio)", "opus")])
        self.b_qual = combo(QUALIDADES)
        self._limpar_erro_ao_editar(self.b_url, self.b_pasta.campo)
        self.b_url.returnPressed.connect(self._iniciar_baixar)
        g = self._grupo("Download", [("Links", self.b_url), ("Salvar em", self.b_pasta), ("Formato", self.b_formato),
                                     ("Qualidade", self.b_qual)])
        acao = self._linha_acao(self._botao("Baixar", self._iniciar_baixar),
                                "Playlist, transmissão ao vivo e vídeo com DRM são recusados.")
        self.pilha.addWidget(Pagina("Baixar", "Só baixa o vídeo (ou o áudio) de um ou vários links, um por linha.", g, rodape=acao, icone="baixar"))

    def _pag_arquivo(self, inicial):
        self.a_arquivo = campo_texto("Arraste vídeos/áudios (ou uma pasta) para a janela ou clique em Escolher… (vários de uma vez)")
        self._a_paths, self._a_resumo = [], ""
        b = QPushButton("Escolher…")
        b.clicked.connect(self._escolher_arquivo)
        linha = QWidget()
        linha.setObjectName("transp")
        h = QHBoxLayout(linha)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.a_arquivo, 1)
        h.addWidget(b)
        self.a_pasta = SeletorPasta("Pasta de saída", inicial)
        self.a_painel = PainelLegenda()
        self.a_painel.exemplo = lambda: (self._a_arquivos() or [""])[0]
        self._limpar_erro_ao_editar(self.a_arquivo, self.a_pasta.campo)
        self.a_arquivo.returnPressed.connect(self._iniciar_arquivo)
        self.a_arquivo.textChanged.connect(lambda *_: self._a_audio_so_transcreve())
        g = self._grupo("Arquivo", [("Vídeos/áudios", linha), ("Salvar em", self.a_pasta)])
        acao = self._linha_acao(self._botao("Processar", self._iniciar_arquivo),
                                "Nada é sobrescrito: se já existir, o novo sai como 'nome (2)'.")
        self.pilha.addWidget(Pagina("Legendar arquivo", "Vídeo ou áudio (MP3, WAV, M4A…). Áudio aceita Transcrever e Dublar; Legendar precisa de imagem.", g, self.a_painel, rodape=acao, icone="arquivo"))

    def _pag_copiar(self, inicial):
        self.c_orig = SeletorOrigens("Escolha uma pasta ou arquivos, ou arraste para a janela")
        self.c_dest = SeletorPasta("Pasta de destino", "")
        self.c_dest.campo.setText("")
        self.c_dest.campo.setPlaceholderText("Pasta onde os itens serão colocados")
        self.c_acao = combo([("Copiar (a origem fica)", "copy"), ("Mover (a origem é removida depois de conferir)", "move")])
        self.c_verif = QCheckBox("Conferir cada arquivo copiado (recomendado)")
        self.c_verif.setChecked(True)
        self.c_verif.setToolTip("Relê o arquivo gravado e compara por hash. Ao mover entre discos a conferência é sempre feita.")
        self._limpar_erro_ao_editar(self.c_orig.campo, self.c_dest.campo)
        g = self._grupo("Origem e destino", [("O que", self.c_orig), ("Para onde", self.c_dest), ("Ação", self.c_acao)])
        g.layout().addRow("", self.c_verif)
        self.b_transferir = self._botao("Copiar", self._iniciar_transferir)
        self.c_acao.currentIndexChanged.connect(
            lambda *_: self.b_transferir.setText("Mover" if self.c_acao.currentData() == "move" else "Copiar"))
        acao = self._linha_acao(self.b_transferir, "Cada arquivo é gravado num temporário, conferido e só então ganha o nome final. "
                                                   "Mover só apaga a origem depois disso.")
        self.pilha.addWidget(Pagina("Copiar e mover", "Pastas e arquivos, com conferência de integridade.", g,
                                    rodape=acao, icone="copiar"))

    def _pag_excluir(self):
        self.x_orig = SeletorOrigens("Escolha o que excluir, ou arraste para a janela")
        self.x_resumo = QLabel("Escolher não apaga nada: o programa só analisa e mostra o que seria excluído.")
        self.x_resumo.setObjectName("dica")
        self.x_resumo.setWordWrap(True)
        self._analise_ok, self._token, self._analises = False, 0, []
        self.x_orig.mudou.connect(self._analisar)
        g = self._grupo("Zona de risco: excluir", [("O que", self.x_orig)])
        g.setObjectName("risco")
        g.layout().addRow("", self.x_resumo)
        self.b_excluir = QPushButton("Excluir definitivamente…")
        self.b_excluir.setObjectName("perigo")
        self.b_excluir.setEnabled(False)
        self.b_excluir.clicked.connect(self._iniciar_excluir)
        acao = self._linha_acao(self.b_excluir, "Definitivo: não vai para a Lixeira. Pastas do sistema e a sua pasta de usuário "
                                                "são recusadas. Antes de apagar há uma confirmação final.")
        self.pilha.addWidget(Pagina("Excluir", "Em 3 passos: escolher, analisar e só então confirmar.", g,
                                    rodape=acao, icone="lixeira"))

    # ───────────── duplicadas ─────────────
    def _pag_duplicadas(self, inicial):
        self.d_pasta = SeletorPasta("Pasta para procurar", inicial)
        self.d_sub = QCheckBox("Incluir subpastas")
        self.d_sub.setChecked(True)
        self.d_nomes = QCheckBox("Também achar nomes parecidos (ex.: “1.Música”, “MUSICA”, “Música - Cópia (2)”), mesmo com conteúdo diferente")
        self.d_nomes.setChecked(True)
        self._limpar_erro_ao_editar(self.d_pasta.campo)
        g = self._grupo("Onde procurar", [("Pasta", self.d_pasta)])
        g.layout().addRow("", self.d_sub)
        g.layout().addRow("", self.d_nomes)
        self._d_grupos, self._d_tam, self._dup_raiz = [], {}, ""
        self.d_arvore = QTreeWidget()
        self.d_arvore.setHeaderLabels(["Arquivo", "Pasta", "Tamanho", "Modificado", "Conteúdo"])
        self.d_arvore.setMinimumHeight(300)
        self.d_arvore.setUniformRowHeights(True)
        self.d_arvore.setColumnWidth(0, 250)
        self.d_arvore.setColumnWidth(0, 230)
        self.d_arvore.setColumnWidth(1, 170)
        self.d_arvore.setColumnWidth(2, 80)
        self.d_arvore.setColumnWidth(3, 130)
        self.d_arvore.itemChanged.connect(lambda *_: self._dup_marcou())
        self.d_resumo = QLabel("A busca só lê: nada é movido nem apagado até você marcar arquivos e confirmar.")
        self.d_resumo.setObjectName("dica")
        self.d_resumo.setWordWrap(True)
        b_marcar, b_limpar, b_mostrar = (QPushButton(t) for t in ("Marcar todos, exceto o ★", "Desmarcar tudo", "Mostrar na pasta"))
        self.b_marcar = b_marcar
        b_marcar.clicked.connect(lambda: self._dup_marcar_copias(True))
        b_limpar.clicked.connect(lambda: self._dup_marcar_copias(False))
        b_mostrar.clicked.connect(self._dup_mostrar_pasta)
        self.b_quar = QPushButton("Mover marcados para a quarentena")
        self.b_quar.setObjectName("principal")
        self.b_quar.clicked.connect(lambda: self._dup_remover("quarentena"))
        self.b_dexcluir = QPushButton("Excluir marcados…")
        self.b_dexcluir.setObjectName("perigo")
        self.b_dexcluir.clicked.connect(lambda: self._dup_remover("excluir"))
        self.b_quar.setEnabled(False)
        self.b_dexcluir.setEnabled(False)
        l1, l2 = QHBoxLayout(), QHBoxLayout()
        for b in (b_marcar, b_limpar, b_mostrar):
            l1.addWidget(b)
        l1.addStretch(1)
        l2.addStretch(1)
        l2.addWidget(self.b_quar)
        l2.addWidget(self.b_dexcluir)
        r = QGroupBox("Resultado: o ★ é o que a ferramenta sugere manter (nome limpo e o mais antigo)")
        rv = QVBoxLayout(r)
        for w in (self.d_arvore, self.d_resumo):
            rv.addWidget(w)
        rv.addLayout(l1)
        rv.addLayout(l2)
        self.b_procurar = self._botao("Procurar duplicadas", self._iniciar_duplicadas)
        acao = self._linha_acao(self.b_procurar, "Cópia exata = mesmo conteúdo (SHA-256). Nome parecido é só palpite: confira. "
                                                 "Ignora .git, node_modules e .venv.")
        self.pilha.addWidget(Pagina("Duplicadas", "Acha arquivos repetidos de qualquer tipo (mesmo conteúdo ou nome parecido). Nada muda sem a sua confirmação.",
                                    g, r, rodape=acao, icone="duplicadas"))

    def _iniciar_duplicadas(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        raiz = self._validar_pasta(self.d_pasta)
        if not raiz:
            return
        self._dup_raiz = raiz
        self._dup_mostrar([])
        self._rodar(tarefas.Duplicadas(raiz, self.d_sub.isChecked(), self.d_nomes.isChecked()), raiz)

    def _dup_mostrar(self, grupos):
        self._d_grupos = grupos = grupos[:1000]                     # os 1000 que mais repetem espaço
        self._d_tam = {a.path: a.size for g in grupos for a in g.arquivos}
        arv, fmt = self.d_arvore, arquivos.E.format_size
        arv.blockSignals(True)
        arv.clear()
        negrito = QFont(arv.font())
        negrito.setBold(True)
        for g in grupos:
            outros = len(g.arquivos) - 1 - g.n_iguais
            topo = QTreeWidgetItem(arv, [f"Grupo {g.id}: {len(g.arquivos)} arquivos"
                                         + (f" · {g.n_iguais} cópia(s) exata(s) do ★ ({fmt(g.sobra)})" if g.n_iguais else "")
                                         + (f" · {outros} só com nome parecido" if outros else "")])
            topo.setFlags(Qt.ItemIsEnabled)
            topo.setFont(0, negrito)
            topo.setFirstColumnSpanned(True)
            for i, a in enumerate(g.arquivos):
                it = QTreeWidgetItem(topo, [("★ " if i == 0 else "") + os.path.basename(a.path), os.path.dirname(a.path),
                                            fmt(a.size), time.strftime("%d/%m/%Y %H:%M", time.localtime(a.mtime_ns / 1e9)),
                                            "manter" if i == 0 else "idêntico ao ★" if g.iguais(a) else "DIFERENTE do ★"])
                if i and not g.iguais(a):
                    it.setForeground(4, QColor("#ffb86b"))
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                it.setCheckState(0, Qt.Unchecked)
                it.setData(0, Qt.UserRole, a.path)
                it.setToolTip(0, a.path)
            topo.setExpanded(True)
        arv.blockSignals(False)
        self._dup_marcou()

    def _dup_itens(self):
        arv = self.d_arvore
        for i in range(arv.topLevelItemCount()):
            topo = arv.topLevelItem(i)
            yield from (topo.child(j) for j in range(topo.childCount()))

    def _dup_marcados(self):
        return {it.data(0, Qt.UserRole) for it in self._dup_itens() if it.checkState(0) == Qt.Checked}

    def _dup_marcou(self):
        marc = self._dup_marcados()
        if self._d_grupos:
            extra = f" Mostrando os 1000 maiores grupos." if len(self._d_grupos) >= 1000 else ""
            self.d_resumo.setText((f"{len(marc)} marcados — liberam {arquivos.E.format_size(sum(self._d_tam[p] for p in marc))}."
                                   if marc else "Marque o que quer remover (pelo menos um de cada grupo fica).") + extra)
        self._atualizar_acoes()

    def _dup_marcar_copias(self, marcar=True):
        """Marca só as cópias EXATAS do ★. Quem tem só o nome parecido (conteúdo diferente) fica por sua conta."""
        arv = self.d_arvore
        arv.blockSignals(True)
        for i in range(arv.topLevelItemCount()):
            topo = arv.topLevelItem(i)
            g = self._d_grupos[i]
            for j in range(topo.childCount()):
                topo.child(j).setCheckState(0, Qt.Checked if marcar and j > 0 and g.iguais(g.arquivos[j]) else Qt.Unchecked)
        arv.blockSignals(False)
        self._dup_marcou()
        if marcar and self._d_grupos and not self._dup_marcados():
            self._status("Nenhuma cópia exata para marcar: os arquivos têm só o nome parecido, com conteúdo diferente. "
                         "Se quiser remover algum, marque à mão.", "erro")

    def _dup_mostrar_pasta(self):
        it = self.d_arvore.currentItem()
        p = it.data(0, Qt.UserRole) if it else None
        if p:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(p)))

    def _dup_remover(self, modo):
        if self.tarefa:
            return
        marc = self._dup_marcados()
        if not marc:
            return
        try:
            duplicadas.validar(self._d_grupos, marc)
        except ValueError as e:
            return self._status(str(e), "erro")
        n, tam = arquivos.plural(len(marc), "arquivo", "arquivos"), arquivos.E.format_size(sum(self._d_tam[p] for p in marc))
        dif = duplicadas.sem_copia_exata(self._d_grupos, marc)
        aviso = (f"\n\nATENÇÃO: {arquivos.plural(dif, 'arquivo marcado tem', 'arquivos marcados têm')} conteúdo DIFERENTE do que fica "
                 "(só o nome é parecido). Confira antes.") if dif else ""
        if modo == "quarentena":
            if not confirmar(self, "Mover para a quarentena?", f"{n} ({tam}) vão para a pasta “{duplicadas.QUARENTENA}” dentro de "
                             f"“{self._dup_raiz}”.\n\nDá para devolver: o manifesto anota de onde cada um saiu.{aviso}", "Mover", padrao_ok=True):
                return
        else:
            ok, _ = self._perguntar(f"Excluir {n}?", f"{n} ({tam}) serão apagados DEFINITIVAMENTE, sem passar pela Lixeira.\n\n"
                                    "Cada arquivo é conferido de novo antes de apagar, e pelo menos um de cada grupo é mantido." + aviso,
                                    [("Cancelar", False), ("Excluir", True)], 0)
            if not ok:
                return
        self._rodar(tarefas.RemoverDuplicadas(self._d_grupos, marc, modo, self._dup_raiz), self._dup_raiz)

    def _dup_aplicou(self, acao):
        feitos = set(acao.feitos)
        restam = []
        for g in self._d_grupos:
            g.arquivos = [a for a in g.arquivos if a.path not in feitos]
            if len(g.arquivos) > 1:
                restam.append(g)
        self._dup_mostrar(restam)

    # ───────────── renomear em lote ─────────────
    def _r_marcadores(self):
        """Botões que inserem {marcador} no 'Trocar por' + a lista do que cada um faz, com exemplo."""
        w = QWidget()
        w.setObjectName("transp")
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        fila = QHBoxLayout()
        for m in ("{n}", "{nome}", "{data}", "{hora}", "{foto}"):
            b = QPushButton(m)
            b.setToolTip("Insere " + m + " no campo “Trocar por”")
            b.clicked.connect(lambda _=False, m=m: (self.r_trocar.insert(m), self.r_trocar.setFocus()))
            fila.addWidget(b)
        fila.addStretch(1)
        v.addLayout(fila)
        txt = QLabel("<br>".join(f"<b>{m}</b> — {d}.<br>&nbsp;&nbsp;&nbsp;Ex.: {ex}" for m, d, ex in renomear.MARCADORES))
        txt.setObjectName("dica")
        txt.setWordWrap(True)
        txt.setTextFormat(Qt.RichText)
        v.addWidget(txt)
        return w

    def _pag_renomear(self):
        self.r_orig = SeletorOrigens("Escolha os arquivos (ou uma pasta), ou arraste para a janela")
        self.r_procurar = campo_texto("Texto a procurar no nome (vazio = trocar o nome inteiro)")
        self.r_trocar = campo_texto("Trocar por… ex.: Viagem {n}  ou  {data} {nome}  (veja os marcadores abaixo)")
        self.r_trocar.setToolTip("Com “Procurar” preenchido, só esse trecho muda. Com “Procurar” vazio, este texto vira o nome inteiro.\n"
                                 "Marcadores entre chaves {…} viram valores. Veja a lista logo abaixo.   Ex.: Viagem {n}  →  Viagem 1, Viagem 2…")
        self.r_inicio, self.r_digitos = QSpinBox(), QSpinBox()
        self.r_inicio.setRange(0, 999999)
        self.r_inicio.setValue(1)
        for sp in (self.r_inicio, self.r_digitos):
            sp.setFixedSize(90, 34)
        self.r_digitos.setRange(1, 8)
        self.r_digitos.setToolTip("Quantos dígitos tem o número: com 3, o 7 vira 007.")
        self.r_caixa = combo([("Não mudar", ""), ("minúsculas", "min"), ("MAIÚSCULAS", "mai"), ("Cada Palavra Assim", "titulo")])
        self.r_ext = QCheckBox("Extensão em minúsculas (.JPG vira .jpg)")
        self.r_ajuda = QLabel("Procurar “teste” e trocar por “muito” muda só esse trecho. Deixando Procurar vazio, “Trocar por” vira o nome "
                              "todo: “Viagem {n}” dá Viagem 1, Viagem 2… ({nome} = nome atual). "
                              "Se escolher uma pasta, renomeia os arquivos dentro dela (sem as subpastas).")
        self.r_ajuda.setObjectName("dica")
        self.r_ajuda.setWordWrap(True)
        self._r_arqs, self._r_plano, self._r_desfazer = [], [], []
        g1 = self._grupo("O que renomear", [("Arquivos", self.r_orig)])
        g2 = self._grupo("Como renomear", [("Procurar", self.r_procurar), ("Trocar por", self.r_trocar),
                                           ("Número inicial", self.r_inicio),
                                           ("Dígitos", self.r_digitos), ("Letras", self.r_caixa)])
        g2.layout().addRow("", self.r_ext)
        g2.layout().addRow("", self.r_ajuda)
        g2.layout().addRow("Marcadores", self._r_marcadores())
        self.r_tab = TabelaQuebra(0, 3)
        self.r_tab.setHorizontalHeaderLabels(["Nome atual", "Novo nome", "Situação"])
        self.r_tab.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.r_tab.verticalHeader().setVisible(False)
        self.r_tab.setEditTriggers(QTableWidget.NoEditTriggers)
        self.r_tab.setSelectionMode(QTableWidget.NoSelection)
        self.r_tab.setMinimumHeight(220)
        self.r_resumo = QLabel("Escolha os arquivos para ver a prévia. Nada muda até você clicar em Renomear.")
        self.r_resumo.setObjectName("dica")
        self.r_resumo.setWordWrap(True)
        self.b_desfazer_ren = QPushButton("Desfazer o último")
        self.b_desfazer_ren.setToolTip("Só vale até fechar o programa: o histórico não é guardado em disco.")
        self.b_desfazer_ren.clicked.connect(self._r_desfazer_ultimo)
        self.b_desfazer_ren.setEnabled(False)
        g3 = QGroupBox("Prévia (o que vai acontecer)")
        v3 = QVBoxLayout(g3)
        v3.addWidget(self.r_tab)
        v3.addWidget(self.r_resumo)
        lb = QHBoxLayout()
        lb.addWidget(self.b_desfazer_ren)
        lb.addStretch(1)
        v3.addLayout(lb)
        self.b_renomear = QPushButton("Renomear")
        self.b_renomear.setObjectName("principal")
        self.b_renomear.setEnabled(False)
        self.b_renomear.clicked.connect(self._r_aplicar)
        acao = self._linha_acao(self.b_renomear, "Tudo ou nada: se um nome der problema, nada é renomeado. "
                                                 "Se uma troca falhar no meio, o que já mudou volta ao que era.")
        self.r_orig.mudou.connect(self._r_lista)
        for c in (self.r_procurar, self.r_trocar):
            c.textChanged.connect(lambda *_: self._r_prever())
        for c in (self.r_inicio, self.r_digitos):
            c.valueChanged.connect(lambda *_: self._r_prever())
        self.r_caixa.currentIndexChanged.connect(lambda *_: self._r_prever())
        self.r_ext.toggled.connect(lambda *_: self._r_prever())
        self.pilha.addWidget(Pagina("Renomear em lote", "Veja a prévia de todos os nomes antes de mudar qualquer um.",
                                    g1, g2, g3, rodape=acao, icone="renomear"))

    def _r_lista(self):
        self._r_arqs = renomear.listar(self.r_orig.paths())
        self._r_prever()

    def _r_prever(self):
        regra = renomear.Regra(self.r_procurar.text(), self.r_trocar.text(), self.r_inicio.value(), self.r_digitos.value(),
                                self.r_caixa.currentData() or "", self.r_ext.isChecked())
        self._r_plano = plano = renomear.planejar(self._r_arqs, regra)
        mostrar = plano[:500]
        self.r_tab.setRowCount(len(mostrar))
        for i, it in enumerate(mostrar):
            estado = it.erro or ("vai mudar" if it.muda else "igual")
            for c, t in enumerate((os.path.basename(it.origem), it.novo, estado)):
                cel = QTableWidgetItem(t)
                if it.erro:
                    cel.setForeground(QColor("#ff8a9a"))
                elif not it.muda:
                    cel.setForeground(QColor("#6f6a99"))
                self.r_tab.setItem(i, c, cel)
        mudam, erros = sum(i.muda for i in plano), sum(bool(i.erro) for i in plano)
        mais = f" (a tabela mostra os 500 primeiros)" if len(plano) > 500 else ""
        self.r_resumo.setText(
            "Escolha os arquivos para ver a prévia. Nada muda até você clicar em Renomear." if not plano else
            f"{erros} com problema (em vermelho). Nada será renomeado até resolver.{mais}" if erros else
            f"Nenhum nome mudaria com essas opções.{mais}" if not mudam else
            f"{mudam} de {len(plano)} arquivos serão renomeados.{mais}")
        self._tom_texto(self.r_resumo, "erro" if erros else "")
        self._atualizar_acoes()

    @staticmethod
    def _tom_texto(rotulo, tipo):
        rotulo.setProperty("tipo", tipo)
        rotulo.setObjectName("dica" if not tipo else "")
        repolir(rotulo)

    def _r_depois(self, mapa):
        self.r_orig.definir([mapa.get(p, p) for p in self.r_orig.paths()])
        self._r_lista()

    def _r_aplicar(self):
        plano = [i for i in self._r_plano if i.muda]
        if self.tarefa or not plano or any(i.erro for i in self._r_plano):
            return
        pares = [(i.origem, i.destino) for i in plano]
        try:
            renomear.aplicar(pares)
        except OSError as e:
            return self._status(f"Nada foi renomeado: {e}", "erro")
        self._r_desfazer = pares
        self._r_hist = historico.registrar("renomear", f"Renomear {len(pares)} arquivo(s) em {os.path.dirname(pares[0][0])}", pares)
        for a, b in pares[:200]:
            self.log.appendPlainText(f"{os.path.basename(a)}  →  {os.path.basename(b)}")
        self._status(f"{arquivos.plural(len(pares), 'arquivo renomeado', 'arquivos renomeados')}. Dá para desfazer.", "ok")
        self._r_depois(dict(pares))

    def _r_desfazer_ultimo(self):
        if self.tarefa or not self._r_desfazer:
            return
        volta = [(b, a) for a, b in self._r_desfazer]
        try:
            renomear.aplicar(volta)
        except OSError as e:
            return self._status(f"Não foi possível desfazer: {e}", "erro")
        self._r_desfazer = []
        historico.marcar_desfeito(getattr(self, "_r_hist", None))
        self._status("Nomes anteriores restaurados.", "ok")
        self._r_depois(dict(volta))

    # ───────────── texto ─────────────
    def _pag_texto(self):
        self.t_ed = QPlainTextEdit()
        self.t_ed.setPlaceholderText("Cole ou digite o texto aqui, ou use Abrir…")
        self.t_ed.setMinimumHeight(260)
        self.t_ed.setStyleSheet("font-family: 'Segoe UI', sans-serif; font-size: 13px;")
        self.t_contagem = QLabel("")
        self.t_contagem.setObjectName("dica")
        b_abrir, b_salvar, b_copiar, b_desf = (QPushButton(t) for t in ("Abrir…", "Salvar como…", "Copiar tudo", "Desfazer"))
        b_abrir.clicked.connect(lambda: self._t_abrir())
        b_salvar.clicked.connect(self._t_salvar)
        b_copiar.clicked.connect(lambda: QApplication.clipboard().setText(self.t_ed.toPlainText()))
        b_desf.clicked.connect(self.t_ed.undo)
        linha = QHBoxLayout()
        for b in (b_abrir, b_salvar, b_copiar, b_desf):
            linha.addWidget(b)
        linha.addStretch(1)
        g1 = QGroupBox("Texto")
        v1 = QVBoxLayout(g1)
        v1.addWidget(self.t_ed)
        v1.addWidget(self.t_contagem)
        v1.addLayout(linha)
        self.t_ign = QCheckBox("Ignorar maiúsculas e minúsculas")
        self.t_vazias = QCheckBox("Manter as linhas em branco")
        self.t_vazias.setChecked(True)
        b_dup = QPushButton("Remover linhas repetidas")
        b_dup.clicked.connect(self._t_sem_duplicadas)
        g2 = QGroupBox("Linhas repetidas (fica a primeira de cada)")
        v2 = QVBoxLayout(g2)
        v2.addWidget(self.t_ign)
        v2.addWidget(self.t_vazias)
        v2.addWidget(b_dup, 0, Qt.AlignLeft)
        self.t_pares = QPlainTextEdit()
        self.t_pares.setPlaceholderText("Uma troca por linha:\nantigo => novo\ncolega => amigo")
        self.t_pares.setFixedHeight(96)
        self.t_ign2 = QCheckBox("Ignorar maiúsculas e minúsculas")
        b_troca = QPushButton("Trocar tudo")
        b_troca.clicked.connect(self._t_trocar)
        g3 = QGroupBox("Trocar em lote (aplicadas em ordem, de cima para baixo)")
        v3 = QVBoxLayout(g3)
        v3.addWidget(self.t_pares)
        v3.addWidget(self.t_ign2)
        v3.addWidget(b_troca, 0, Qt.AlignLeft)
        self.t_ed.textChanged.connect(self._t_contar)
        self._t_contar()
        self.pilha.addWidget(Pagina("Texto", "Contar, tirar linhas repetidas e trocar vários trechos de uma vez. Tudo local.",
                                    g1, g2, g3, icone="texto"))

    def _t_contar(self):
        c = txt.contar(self.t_ed.toPlainText())
        self.t_contagem.setText(f"{c['palavras']} palavras · {c['caracteres']} caracteres "
                                f"({c['sem_espacos']} sem espaços) · {c['linhas']} linhas")

    def _t_trocar_texto(self, novo):
        cur = self.t_ed.textCursor()
        cur.beginEditBlock()                       # um passo só no Desfazer
        cur.select(QTextCursor.Document)
        cur.insertText(novo)
        cur.endEditBlock()

    def _t_sem_duplicadas(self):
        novo, n = txt.sem_duplicadas(self.t_ed.toPlainText(), self.t_ign.isChecked(), self.t_vazias.isChecked())
        if n:
            self._t_trocar_texto(novo)
        self._status(f"{arquivos.plural(n, 'linha repetida removida', 'linhas repetidas removidas')}." if n
                     else "Nenhuma linha repetida.", "ok" if n else "")

    def _t_trocar(self):
        try:
            novo, n = txt.trocar_lote(self.t_ed.toPlainText(), self.t_pares.toPlainText(), self.t_ign2.isChecked())
        except ValueError as e:
            return self._marcar_erro(self.t_pares, str(e))
        self._tirar_erro(self.t_pares)
        if n:
            self._t_trocar_texto(novo)
        self._status(f"{arquivos.plural(n, 'troca feita', 'trocas feitas')}." if n else "Nada para trocar.", "ok" if n else "")

    def _t_abrir(self, caminho=None):
        if not caminho:
            caminho, _ = QFileDialog.getOpenFileName(self, "Abrir texto", str(Path.home()),
                                                     "Texto (*.txt *.md *.csv *.log *.srt *.json);;Todos os arquivos (*)")
        if not caminho:
            return
        try:
            if os.path.getsize(caminho) > 20 * 1024 * 1024:
                return self._status("Arquivo grande demais para esta tela (limite de 20 MB).", "erro")
            dados = Path(caminho).read_bytes()
        except OSError as e:
            return self._status(f"Não foi possível abrir: {e.strerror or e}", "erro")
        try:
            texto = dados.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = dados.decode("cp1252", errors="replace")           # arquivos antigos do Windows
        self.t_ed.setPlainText(texto)
        self._status(f"Aberto: {Path(caminho).name}")

    def _t_salvar(self):
        caminho, _ = QFileDialog.getSaveFileName(self, "Salvar texto", str(Path.home() / "texto.txt"), "Texto (*.txt);;Todos (*)")
        if not caminho:
            return
        try:
            Path(caminho).write_text(self.t_ed.toPlainText(), encoding="utf-8")
        except OSError as e:
            return self._status(f"Não foi possível salvar: {e.strerror or e}", "erro")
        self._status(f"Salvo em {caminho} (UTF-8).", "ok")

    def _pag_instalacao(self):
        self.i_pk = QLabel("")
        self.i_pk.setWordWrap(True)
        self.i_bx = QLabel("")
        self.i_bx.setWordWrap(True)
        self.i_lg = QLabel("")
        self.i_lg.setWordWrap(True)
        self.i_modelo = combo([(f"{m}  (~{MB_WHISPER[m]} MB)", m) for m in MODELOS], "small")
        self.i_idioma = combo(IDIOMAS, "pt-BR")
        for c in (self.i_modelo, self.i_idioma):
            c.currentIndexChanged.connect(lambda *_: self._verificar())
        self.b_verificar = QPushButton("Verificar de novo")
        self.b_verificar.clicked.connect(self._verificar)
        self._botoes.append(self.b_verificar)
        bi = self._botao(f"Instalar baixador (~{baixador.MB_TOTAL:.0f} MB)…", self._instalar_baixador, False)
        bm = self._botao("Instalar modelos que faltam…", self._instalar_modelos, False)
        g0 = QGroupBox("Programa  (pacotes Python e FFmpeg)")
        l0 = QVBoxLayout(g0)
        l0.addWidget(self.i_pk)
        g1 = QGroupBox("Baixador de vídeos  (Node.js, yt-dlp, FFmpeg)")
        l1 = QVBoxLayout(g1)
        l1.addWidget(self.i_bx)
        l1.addWidget(bi, 0, Qt.AlignLeft)
        g2 = self._grupo("Modelos do modo privado  (rodam neste computador)",
                         [("Modelo de transcrição", self.i_modelo), ("Idioma de destino", self.i_idioma)])
        g2.layout().addRow(self.i_lg)
        bm.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        g2.layout().addRow(bm)
        self.i_op = QLabel("")
        self.i_op.setWordWrap(True)
        self.i_op.setTextFormat(Qt.RichText)
        g3 = QGroupBox("Outras ferramentas  (opcionais)")
        l3 = QVBoxLayout(g3)
        l3.addWidget(self.i_op)
        self.i_op.setMinimumWidth(10)
        self.i_op.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)         # texto comprido quebra de linha em vez de alargar a página
        nota = QLabel("A voz Kokoro (~120 MB) e a separação de falantes (~47 MB) baixam na primeira vez que você usar; o "
                      "programa avisa o tamanho e pede confirmação antes.")
        nota.setObjectName("dica")
        nota.setWordWrap(True)
        topo = QHBoxLayout()
        topo.addStretch(1)
        topo.addWidget(self.b_verificar)
        self.pilha.addWidget(Pagina("Instalação", "Nada é baixado sem você clicar e confirmar o tamanho.", topo, g0, g1, g2, g3, nota, icone="instalar"))

    # ───────────── navegação, status, validação ─────────────
    def _ir(self, i):
        if i < 0:
            return
        self.pilha.setCurrentIndex(i)
        if i == 3 and not self._ja_verificou:
            self._verificar()

    def _status(self, texto, tipo=""):
        self.rotulo.setText(texto)
        self.rotulo.setProperty("tipo", tipo)
        self.ponto.setProperty("tipo", tipo or ("ocupado" if self.tarefa else ""))
        repolir(self.rotulo)
        repolir(self.ponto)
        self._painel.show()
        self._agendar_esconder(tipo == "erro")

    def _marcar_erro(self, campo, msg):
        campo.setProperty("erro", True)
        repolir(campo)
        campo.setFocus()
        self._status(msg, "erro")

    def _tirar_erro(self, campo):
        if campo.property("erro"):
            campo.setProperty("erro", False)
            repolir(campo)
            if self.rotulo.property("tipo") == "erro" and not self.tarefa:
                self._status("Pronto.")

    def _validar_url(self, campo):
        try:
            return baixador.url_valida(campo.text())
        except BaixadorErro as e:
            self._marcar_erro(campo, str(e))

    def _validar_urls(self, campo):
        """Uma lista de links limpos (linhas em branco e repetidos saem) ou None, marcando o erro com o número da linha."""
        linhas = [(n, l.strip()) for n, l in enumerate(campo.text().splitlines(), 1) if l.strip()]
        if not linhas:
            return self._marcar_erro(campo, "Cole o link do vídeo.")
        urls = []
        for n, l in linhas:
            try:
                u = baixador.url_valida(l)
            except BaixadorErro as e:
                return self._marcar_erro(campo, (f"Linha {n}: " if len(linhas) > 1 else "") + str(e))
            if u not in urls:
                urls.append(u)
        return urls

    def _validar_pasta(self, seletor):
        p = seletor.pasta()
        if not p or not Path(p).is_dir():
            return self._marcar_erro(seletor.campo, f"A pasta '{p}' não existe. Escolha uma pasta existente.")
        self.cfg.setValue("pasta", p)
        return p

    def _validar_opcoes(self, painel, pasta):
        """Confere as opções do painel e pede confirmação do que sai do computador ou será baixado. None = não segue."""
        ui = painel.opcoes()
        try:
            legendador.argumentos(ui, pasta)
            legendador.validar_nuvem(ui)
        except LegendadorErro as e:
            return self._status(str(e), "erro")
        saem, baixa = legendador.envia(ui), legendador.a_baixar(ui)
        if ui["offline"] and baixa:
            return self._status("Bloqueio de internet ligado, mas faltam modelos (" + ", ".join(i["nome"] for i in baixa) +
                                "). Instale na aba Instalação ou desmarque o bloqueio.", "erro")
        if saem and not confirmar(self, "Dados saem deste computador", "Estas opções enviam a serviços online:\n\n• " +
                                  "\n• ".join(saem) + "\n\nO vídeo em si nunca é enviado. Continuar?"):
            return None
        if baixa and not confirmar(self, "Primeira vez: download", "Vai baixar agora (só na primeira vez):\n\n" +
                                   "\n".join(f"• {i['nome']} — cerca de {i['mb']} MB" for i in baixa) +
                                   "\n\nNenhum dado seu vai junto. Continuar?", "Baixar", padrao_ok=True):
            return None
        legendador.offline(ui["offline"])
        self._perg.chk_juntar = painel.chk_juntar
        return ui

    # ───────────── ações ─────────────
    def _iniciar_link(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        url, pasta = self._validar_urls(self.l_url), None
        if url and (pasta := self._validar_pasta(self.l_pasta)) and (ui := self._validar_opcoes(self.l_painel, pasta)):
            self._rodar(tarefas.LinkParaLegenda(url, pasta, self.l_formato.currentData(), self.l_qual.currentData(), ui), pasta)

    def _iniciar_baixar(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        url, pasta = self._validar_urls(self.b_url), None
        if url and (pasta := self._validar_pasta(self.b_pasta)):
            self._rodar(tarefas.Baixar(url, pasta, self.b_formato.currentData(), self.b_qual.currentData()), pasta)

    def _a_arquivos(self):
        """Arquivos do campo: os vários escolhidos/arrastados (o campo mostra só um resumo) ou o caminho digitado."""
        t = self.a_arquivo.text().strip().strip('"')
        return list(self._a_paths) if self._a_paths and t == self._a_resumo else ([t] if t else [])

    def _a_definir(self, caminhos):
        """Vários arquivos (pastas viram os vídeos/áudios dentro delas) -> campo com resumo; um só -> o próprio caminho."""
        achados = []
        for c in caminhos:
            if Path(c).is_dir():
                achados += sorted(p for p in Path(c).rglob("*") if p.is_file() and p.suffix.lower() in legendador.EXT_MIDIA and ".tmp" not in p.name)[:500]
            else:
                achados.append(Path(c))
        achados = list(dict.fromkeys(str(p) for p in achados))
        if len(achados) <= 1:
            self._a_paths, self._a_resumo = [], ""
            return self.a_arquivo.setText(achados[0] if achados else "")
        nomes = ", ".join(Path(p).name for p in achados[:3]) + ("…" if len(achados) > 3 else "")
        self._a_paths, self._a_resumo = achados, f"{len(achados)} arquivos: {nomes}"
        self.a_arquivo.setText(self._a_resumo)
        self.a_arquivo.setToolTip("\n".join(achados[:200]))

    def _a_audio_so_transcreve(self):
        """Arquivo de áudio escolhido: se o modo for Legendar (precisa de imagem), muda para Transcrever sozinho. Dublar funciona com áudio."""
        if any(Path(p).suffix.lower() in legendador.G.EXT_AUDIO and Path(p).is_file() for p in self._a_arquivos()):
            if self.a_painel.modo.currentData() == "legendar":
                self.a_painel.modo.setCurrentIndex(self.a_painel.modo.findData("transcrever"))
                self._status("Arquivo de áudio: o modo foi trocado de Legendar para Transcrever.", "info")

    def _iniciar_arquivo(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        arqs = self._a_arquivos()
        faltam = [a for a in arqs if not Path(a).is_file()]
        if not arqs or faltam:
            return self._marcar_erro(self.a_arquivo, "Escolha um vídeo ou áudio que exista." if not faltam else f"Não existe: {faltam[0]}")
        pasta = self._validar_pasta(self.a_pasta)
        if not pasta:
            return
        for arq in arqs:
            try:
                legendador.validar_arquivo(arq)
            except LegendadorErro as e:
                return self._marcar_erro(self.a_arquivo, (f"{Path(arq).name}: " if len(arqs) > 1 else "") + str(e))
            if Path(arq).suffix.lower() in legendador.G.EXT_AUDIO and self.a_painel.modo.currentData() == "legendar":
                return self._status("Áudio não tem imagem para receber legenda: use Transcrever (ou Dublar).", "erro")
        ui = self._validar_opcoes(self.a_painel, pasta)
        if not ui:
            return
        if ui.get("apagar_original") and not confirmar(
                self, "Apagar os vídeos originais?", f"Depois de legendar, {'o vídeo' if len(arqs) == 1 else f'cada um dos {len(arqs)} vídeos'} SEM legenda será apagado de vez "
                "(não vai para a Lixeira), mas só depois de conferir que o vídeo legendado existe e tem a mesma duração. Se algo não bater, o original fica.", "Apagar depois de legendar"):
            return
        self._rodar(tarefas.Legendar(arqs, pasta, ui), pasta)

    def _iniciar_transferir(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        src, modo = self.c_orig.paths(), self.c_acao.currentData()
        if not src or not all(os.path.lexists(x) for x in src):
            return self._marcar_erro(self.c_orig.campo, "Escolha o que " + ("mover" if modo == "move" else "copiar") + " (itens que existam).")
        dst = self._validar_pasta(self.c_dest)
        if not dst:
            return
        try:
            arquivos.E.resolve_targets(src, dst)
        except arquivos.TransferError as e:
            return self._marcar_erro(self.c_dest.campo, str(e))
        if modo == "move" and not confirmar(
                self, "Mover para o destino?", f"{arquivos.resumo_origens(src)}\n\nserá movido para “{dst}”.\n\nCada arquivo é copiado e "
                "conferido antes de sair da origem. Se algo falhar, o original é mantido.", "Mover", padrao_ok=True):
            return
        self._rodar(tarefas.Arquivos(modo, src, dst, self.c_verif.isChecked()), dst)

    def _analisar(self):
        """Só LÊ. Roda sempre que a seleção muda; o botão vermelho só habilita com uma análise válida da seleção atual."""
        for a in self._analises:
            a.cancelar()
        self._token += 1
        self._analise_ok = False
        paths = self.x_orig.paths()
        self._tom_resumo("")
        if not paths:
            self.x_resumo.setText("Escolher não apaga nada: o programa só analisa e mostra o que seria excluído.")
        else:
            self.x_resumo.setText("Analisando…")
            t = tarefas.Analise(paths, self._token)
            t.resultado.connect(self._analise_pronta)
            t.finished.connect(lambda t=t: (self._analises.remove(t) if t in self._analises else None, t.deleteLater()))
            self._analises.append(t)
            t.start()
        self._atualizar_acoes()

    def _tom_resumo(self, tipo):
        self.x_resumo.setProperty("tipo", tipo)
        self.x_resumo.setObjectName("dica" if not tipo else "")
        repolir(self.x_resumo)

    def _analise_pronta(self, token, resumo, msg):
        if token != self._token:
            return                                        # resposta de uma seleção antiga
        if resumo is not None:
            self._analise_ok = True
            self.x_resumo.setText(arquivos.resumo_analise(resumo))
            self._tom_resumo("erro")                      # em vermelho de propósito: é o que vai sumir
        elif msg:
            self.x_resumo.setText(msg)
            self._tom_resumo("erro")
        self._atualizar_acoes()

    def _atualizar_acoes(self):
        """Botões que mexem em arquivos só ficam ativos quando faz sentido e nenhum trabalho está rodando."""
        livre = self.tarefa is None
        self.b_excluir.setEnabled(self._analise_ok and livre)
        marcados = bool(self._dup_marcados())
        self.b_quar.setEnabled(marcados and livre)
        self.b_dexcluir.setEnabled(marcados and livre)
        plano = self._r_plano
        self.b_renomear.setEnabled(livre and any(i.muda for i in plano) and not any(i.erro for i in plano))
        self.b_desfazer_ren.setEnabled(livre and bool(self._r_desfazer))
        self._extra_acoes()

    def _iniciar_excluir(self):
        if self.tarefa or not self._analise_ok:
            return
        self._rodar(tarefas.Arquivos("delete", self.x_orig.paths()), None)

    def _perguntar(self, titulo, texto, botoes, padrao=0, caixa=None):
        return perguntar(self, titulo, texto, botoes, padrao, caixa)

    def _conflito(self, info):
        if not self.tarefa:
            return
        C = arquivos.E.ConflictPolicy
        v, de_novo = self._perguntar("Já existe um arquivo com este nome", arquivos.pergunta_conflito(info),
                                     [("Cancelar operação", None), ("Pular", C.SKIP), ("Substituir", C.OVERWRITE),
                                      ("Manter ambos", C.KEEP_BOTH)], 3, "Fazer o mesmo para os próximos conflitos")
        self.tarefa.responder_arquivos(None if v is None else arquivos.E.ConflictAnswer(v, de_novo))

    def _erro_arquivo(self, info):
        if not self.tarefa:
            return
        E = arquivos.E.ErrorChoice
        botoes = [("Cancelar operação", E.CANCEL)] + ([("Pular", E.SKIP)] if info.allow_skip else []) + [("Tentar novamente", E.RETRY)]
        v, de_novo = self._perguntar(f"Não foi possível {arquivos.VERBO[info.mode]} o arquivo",
                                     f"{info.rel or '(pasta)'}\n\n{info.message}", botoes, len(botoes) - 1,
                                     "Pular também os próximos erros, sem perguntar" if info.allow_skip else None)
        self.tarefa.responder_arquivos(arquivos.E.ErrorAnswer(v, de_novo))

    def _confirmar_exclusao(self, resumo):
        if not self.tarefa:
            return
        titulo = f"Excluir “{resumo.name}”?" if resumo.items == 1 else f"Excluir {resumo.items} itens?"
        v, _ = self._perguntar(titulo, arquivos.pergunta_excluir(resumo), [("Cancelar", False), ("Excluir", True)], 0)
        self.tarefa.responder_arquivos(bool(v))

    def _escolher_arquivo(self):
        exts = " ".join("*" + e for e in sorted(legendador.EXT_MIDIA))
        ps, _ = QFileDialog.getOpenFileNames(self, "Escolher vídeos ou áudios", str(self._pasta_padrao()), f"Vídeo/áudio ({exts});;Todos (*)")
        if ps:
            self._a_definir(ps)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if not urls:
            return
        pagina = self.menu.currentRow()
        if pagina >= 9 and pagina != 18:     # 18 = Início: soltar um arquivo ali vai para Legendar arquivo
            self._extra_drop(pagina, urls)
        elif pagina == 4:
            self.c_orig.definir(urls)
        elif pagina == 5:
            self.x_orig.definir(urls)
        elif pagina == 6:
            os.path.isdir(urls[0]) and self.d_pasta.campo.setText(urls[0])
        elif pagina == 7:
            self.r_orig.definir(urls)
        elif pagina == 8:
            os.path.isfile(urls[0]) and self._t_abrir(urls[0])
        else:
            self._a_definir(urls)
            self.menu.setCurrentRow(2)
        e.acceptProposedAction()

    def _abrir_pasta(self):
        if self._pasta_resultado:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._pasta_resultado))

    # ───────────── execução ─────────────
    def _rodar(self, tarefa, pasta=None):
        self.tarefa, self._pasta_destino, self._pasta_resultado = tarefa, pasta, None
        self._perg.trabalho = tarefa
        tarefa.log.connect(self.log.appendPlainText)
        tarefa.progresso.connect(self._progresso)
        tarefa.pronto.connect(self._fim)
        tarefa.pergunta_juntar.connect(self._perg.juntar)
        tarefa.pergunta_parte.connect(self._perg.parte)
        tarefa.pergunta_apagar.connect(self._perg.apagar)
        tarefa.conflito.connect(self._conflito)
        tarefa.erro_arquivo.connect(self._erro_arquivo)
        tarefa.confirmar_exclusao.connect(self._confirmar_exclusao)
        self._ocupado(True)
        self.barra.setRange(0, 0)                    # "ocupado" até chegar o primeiro percentual
        self._status("Trabalhando…")
        self.log.clear()
        tarefa.start()

    def _ocupado(self, sim):
        for b in self._botoes:
            b.setEnabled(not sim and not (b is self.b_verificar and self._verificando))
        self.b_cancelar.setEnabled(sim)
        if sim:
            self.b_abrir.setEnabled(False)
        self._atualizar_acoes()

    def _progresso(self, rotulo, pct):
        if pct < 0:                                  # trabalho sem porcentagem (ex.: janela de console): barra "ocupada" animada
            self.barra.setRange(0, 0)
            return self._status(rotulo)
        if self.barra.maximum() == 0:
            self.barra.setRange(0, 100)
        self.barra.setValue(pct)
        self._status(f"{rotulo}  {pct}%")

    def _cancelar(self):
        if self.tarefa:
            self._status("Cancelando…")
            self.b_cancelar.setEnabled(False)
            self.tarefa.cancelar()

    def _fim(self, ok, msg, gerados):
        tarefa, pasta = self.tarefa, self._pasta_destino
        self.log.appendPlainText(("✔ " if ok else "✖ ") + msg)
        for a in gerados:
            self.log.appendPlainText("   " + a)
        cancelou = tarefa.cancelada and not ok
        self._status("Pronto — " + msg if ok else "Cancelado." if cancelou else "Falhou — " + msg,
                     "ok" if ok else "" if cancelou else "erro")
        self.rotulo.setToolTip(msg)
        self.barra.setRange(0, 100)
        self.barra.setValue(100 if ok else 0)
        self.tarefa = None
        tarefa.wait(3000)
        tarefa.deleteLater()
        self._ocupado(False)
        self._pasta_resultado = pasta if ok and pasta else None
        self.b_abrir.setEnabled(bool(self._pasta_resultado))
        self._agendar_esconder(not ok and not cancelou)
        if not ok and not cancelou:
            self.b_detalhes.setChecked(True)             # falha de um trabalho: mostra o log sem o usuário procurar
        if ok and isinstance(tarefa, (tarefas.InstalarBaixador, tarefas.InstalarModelos)):
            self._verificar()
        if ok and getattr(tarefa, "ao_fim", None):
            tarefa.ao_fim(getattr(tarefa, "resultado", None))
        if isinstance(tarefa, tarefas.Duplicadas) and ok:
            self._dup_mostrar(tarefa.resultado.grupos)
        elif isinstance(tarefa, tarefas.RemoverDuplicadas) and tarefa.resultado:
            self._dup_aplicou(tarefa.resultado)
        if isinstance(tarefa, tarefas.Arquivos):
            if tarefa.modo is arquivos.Mode.DELETE:        # o que sobrou é reanalisado
                self.x_orig.definir([x for x in self.x_orig.paths() if os.path.lexists(x)])
                self._analisar() if self.x_orig.paths() else None
            elif tarefa.modo is arquivos.Mode.MOVE:
                self.c_orig.definir([x for x in self.c_orig.paths() if os.path.lexists(x)])

    # ───────────── instalação ─────────────
    def _status_lg(self, texto, tipo):
        self.i_lg.setText(texto)
        self.i_lg.setProperty("tipo", tipo)
        repolir(self.i_lg)

    def _verificar(self):
        if self._verificando:
            return
        self._verificando, self._ja_verificou = True, True
        self.b_verificar.setEnabled(False)
        for w in (self.i_pk, self.i_bx, self.i_op):
            w.setText("Verificando…")
            w.setProperty("tipo", "")
            repolir(w)
        self._status_lg("Verificando…", "")
        modelo, idioma = self.i_modelo.currentData(), self.i_idioma.currentData()

        def trabalho():
            try:
                leg = legendador.estado(modelo, idioma)
            except Exception as e:
                leg = {"erro": str(e)}
            try:
                bx = baixador.componentes()
            except Exception as e:
                bx = {"erro": str(e)}
            try:
                amb = ambiente.verificar()
            except Exception as e:
                amb = [{"nome": "Verificação", "ok": False, "detalhe": f"erro: {e}", "usado_em": "", "resolver": ""}]
            try:
                self._ponte.pronto.emit({"legendador": leg, "baixador": bx, "ambiente": amb})
            except RuntimeError:              # janela já fechada
                pass
        threading.Thread(target=trabalho, daemon=True).start()

    def _mostrar_estado(self, est):
        self._verificando = False
        self.b_verificar.setEnabled(self.tarefa is None)
        lg, bx = est["legendador"], est["baixador"]
        self.i_op.setText("<br>".join(
            f"{'<span style=\"color:#6fe0ae\">✔</span>' if a['ok'] else '<span style=\"color:#ffb86b\">✖</span>'} <b>{html.escape(a['nome'])}</b> — {html.escape(a['detalhe'])}"
            f" <span style=\"color:#9d97c9\">({html.escape(a['usado_em'])})</span>" + (f"<br>&nbsp;&nbsp;&nbsp;&nbsp;<i>{html.escape(a['resolver'])}</i>" if a["resolver"] else "")
            for a in est.get("ambiente", [])) or "—")
        if "erro" in lg:
            falta_pk = [lg["erro"]]
        else:
            falta_pk = (["pacotes Python: " + ", ".join(lg["pacotes"]) + " (rode: python main.py --instalar)"] if lg["pacotes"] else []) + \
                       ([] if lg["ffmpeg"] else ["FFmpeg (rode: python main.py --instalar)"])
        self.i_pk.setText("✔ Pacotes Python e FFmpeg encontrados." if not falta_pk else "Falta: " + "; ".join(falta_pk))
        self.i_pk.setProperty("tipo", "ok" if not falta_pk else "erro")
        repolir(self.i_pk)
        faltam = baixador.faltas(bx) if "ytdlp" in bx else [bx.get("erro", "estado desconhecido")]
        self.i_bx.setText("✔ Tudo instalado e conferido." if not faltam else "Falta: " + "; ".join(faltam))
        self.i_bx.setProperty("tipo", "ok" if not faltam else "erro")
        repolir(self.i_bx)
        itens = lg.get("modelos", [])
        def linha(i):
            return f"{'✔' if i['ok'] else '✖'} {i['nome']} — " + ("instalado" if i["ok"] else f"falta (~{i['mb']} MB)")
        self._status_lg("\n".join(linha(i) for i in itens), "ok" if itens and all(i["ok"] for i in itens) else "")

    def _instalar_baixador(self):
        if confirmar(self, "Instalar baixador", f"Vai baixar cerca de {baixador.MB_TOTAL:.0f} MB "
                     "(Node.js portátil do nodejs.org, só se você não tiver o Node 22+; yt-dlp e FFmpeg do GitHub), "
                     "com hash conferido. Só o que ainda falta.\n\nContinuar?", "Instalar", padrao_ok=True):
            self._rodar(tarefas.InstalarBaixador())

    def _instalar_modelos(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        modelo, idioma = self.i_modelo.currentData(), self.i_idioma.currentData()
        est = legendador.estado(modelo, idioma)
        if est["pacotes"]:
            return self._status("Faltam pacotes Python: " + ", ".join(est["pacotes"]) + ". Rode: python main.py --instalar", "erro")
        faltam = [i for i in est["modelos"] if not i["ok"]]
        if not faltam:
            return self._status("Nada a baixar: tudo já está instalado.", "ok")
        linhas = "\n".join(f"• {i['nome']} — cerca de {i['mb']} MB" for i in faltam)
        if confirmar(self, "Instalar modelos", f"Vai baixar (Hugging Face e GitHub; nada seu vai junto):\n\n{linhas}\n\n"
                     f"Total: cerca de {sum(i['mb'] for i in faltam)} MB.\n\nContinuar?", "Instalar", padrao_ok=True):
            self._rodar(tarefas.InstalarModelos(modelo, idioma))

    def closeEvent(self, e):
        if self.tarefa:
            if not confirmar(self, "Sair", "Há um trabalho em andamento. Cancelar e sair?", "Cancelar e sair", "Voltar"):
                return e.ignore()
            self.forcar_saida = not self.tarefa.encerrar()
        e.accept()


def principal():
    app = QApplication(sys.argv)
    app.setStyleSheet(estilo())
    j = Janela()
    j.show()
    ms = os.environ.get("ESTUDIO_FECHAR_EM_MS")          # só para o teste automático do main.py
    if ms and ms.isdigit():
        QTimer.singleShot(int(ms), app.quit)
    codigo = app.exec()
    if j.forcar_saida:                       # o legendador não parou a tempo: não deixa a thread segurar o programa
        os._exit(codigo)
    return codigo
