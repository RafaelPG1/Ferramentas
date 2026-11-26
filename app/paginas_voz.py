"""Páginas: Ditado, Audiolivro, Resumo com IA local. Mixin da Janela, como paginas_extra.py."""
import os
import time
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import QCheckBox, QFileDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QTableWidgetItem, QWidget

from . import audiolivro, ditado, extrair, falar, resumo, tarefas
from .legendador import MB_WHISPER, MODELOS, linguas
from .paginas_extra import SeletorArquivo

DOCS = "Textos e documentos (*.txt *.md *.srt *.vtt *.docx *.pdf *.epub);;Todos (*)"


def _dica(texto):
    d = QLabel(texto)
    d.setObjectName("dica")
    d.setWordWrap(True)
    return d


class PaginasVoz:
    def _pag_voz(self):
        from . import janela as J

        # 39 · Ditado
        self.di_modelo = J.combo([(f"{m}  (~{MB_WHISPER[m]} MB)", m) for m in MODELOS], "small")
        self.di_idioma = J.combo([("Detectar sozinho", "")] + [(f"{n} ({c})", c) for c, (n, *_) in linguas.LINGUAS.items()], "pt-BR")
        self.di_auto = QCheckBox("Copiar o texto para a área de transferência quando terminar")
        self.di_auto.setChecked(True)
        self.di_tempo = QLabel("Parado.")
        self.di_tempo.setObjectName("dica")
        self.di_texto = QPlainTextEdit()
        self.di_texto.setPlaceholderText("O que você falar aparece aqui. Cada ditado é acrescentado no fim.")
        self.di_texto.setMinimumHeight(220)
        b_copiar = QPushButton("Copiar tudo")
        b_copiar.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.di_texto.toPlainText()))
        b_limpar = QPushButton("Limpar")
        b_limpar.clicked.connect(self.di_texto.clear)
        barra = QWidget()
        barra.setObjectName("transp")
        h = QHBoxLayout(barra)
        h.setContentsMargins(0, 0, 0, 0)
        for b in (b_copiar, b_limpar):
            h.addWidget(b)
        h.addWidget(self.di_tempo, 1)
        g = self._grupo("Ditado", [("Modelo", self.di_modelo), ("Idioma", self.di_idioma), ("", self.di_auto)])
        self.di_grav, self._di_t0 = None, 0.0
        self._di_timer = QTimer(self)
        self._di_timer.timeout.connect(lambda: self.di_tempo.setText(f"Gravando… {time.monotonic() - self._di_t0:.0f} s"))
        QShortcut(QKeySequence("F9"), self, activated=lambda: self.pilha.currentIndex() == 39 and self._di_alternar())
        self.di_botao = self._botao("Gravar (F9)", self._di_alternar)
        acao = self._linha_acao(self.di_botao, "Clique (ou F9) para começar, clique de novo para transcrever. Usa o Whisper local: o áudio não sai do computador. "
                                               "Precisa do modelo instalado (página Instalação). Funciona só com esta janela em foco.")
        self.pilha.addWidget(J.Pagina("Ditado", "Fale no microfone e o texto aparece aqui, sem mandar nada para a internet.", g, self.di_texto, barra, rodape=acao, icone="microfone"))

        # 40 · Audiolivro
        self.al_arq = SeletorArquivo(J, "Escolha um EPUB, PDF, DOCX, TXT ou MD…", "Livros e documentos (*.epub *.pdf *.docx *.txt *.md);;Todos (*)", "Escolher livro")
        self.al_odl = QCheckBox("PDF: usar o OpenDataLoader quando houver Java (melhor ordem de leitura e títulos)")
        self.al_odl.setChecked(True)
        self.al_odl.setEnabled(audiolivro.odl_disponivel())
        if not audiolivro.odl_disponivel():
            self.al_odl.setText("PDF: OpenDataLoader indisponível (precisa de Java 11+ e: pip install opendataloader-pdf). Usando o leitor padrão.")
        self.al_motor = J.combo(falar.MOTORES, "piper")
        self.al_idioma = J.combo(J.IDIOMAS, "pt-BR")
        self.al_genero = J.combo([("Feminina", "f"), ("Masculina", "m")])
        self.al_fmt = J.combo([("MP3", "mp3"), ("M4A", "m4a"), ("WAV", "wav"), ("OPUS", "opus")], "mp3")
        self.al_pasta = J.SeletorPasta("Salvar em", self._pasta_audio())
        self._limpar_erro_ao_editar(self.al_arq.campo, self.al_pasta.campo)
        self.al_caps, self.al_resumo = [], _dica("Escolha o livro e clique em “Ler capítulos”. Nada é gerado antes de você confirmar.")
        self.al_tab = self._tabela(["Capítulo", "Letras"], {0})
        g1 = self._grupo("Livro", [("Arquivo", self.al_arq), ("", self.al_odl)])
        g2 = self._grupo("Voz", [("Motor", self.al_motor), ("Idioma", self.al_idioma), ("Voz", self.al_genero), ("Formato", self.al_fmt), ("Salvar em", self.al_pasta)])
        from .paginas_dev import PaginasDev
        w = PaginasDev._coluna(g1, self.al_resumo, self.al_tab, g2)
        acao = self._linha_acao(self._botao("Ler capítulos", self._al_ler, principal=False),
                                "Cria a pasta “Audiolivro - nome” com um áudio por capítulo marcado. Se parar no meio, rode de novo: capítulos prontos são pulados. "
                                "Piper/Kokoro ficam no seu PC; Edge manda o texto para a Microsoft. PDF escaneado (imagem) não tem texto.")
        self._anexar(acao, self._botao("Gerar áudios", self._al_gerar))
        self.pilha.addWidget(J.Pagina("Audiolivro", "Transforma um livro ou documento em um áudio por capítulo.", w, rodape=acao, icone="livro"))

        # 41 · Resumo com IA
        self.rs_modelo = J.combo([("(clique em Atualizar modelos)", "")])
        self.rs_estilo = J.combo([("Resumo curto (até 5 frases)", "curto"), ("Tópicos por assunto", "topicos"), ("Decisões e pontos de ação", "acoes")], "curto")
        b_mod = QPushButton("Atualizar modelos")
        b_mod.clicked.connect(self._rs_modelos)
        linha = QWidget()
        linha.setObjectName("transp")
        h = QHBoxLayout(linha)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.rs_modelo, 1)
        h.addWidget(b_mod)
        self.rs_entrada = QPlainTextEdit()
        self.rs_entrada.setPlaceholderText("Cole o texto aqui ou use “Abrir arquivo…” (txt, md, srt, docx, pdf, epub).")
        self.rs_entrada.setMinimumHeight(180)
        self.rs_saida = QPlainTextEdit()
        self.rs_saida.setReadOnly(True)
        self.rs_saida.setPlaceholderText("O resumo aparece aqui.")
        self.rs_saida.setMinimumHeight(180)
        b_abrir, b_copiar2, b_salvar = QPushButton("Abrir arquivo…"), QPushButton("Copiar resumo"), QPushButton("Salvar resumo…")
        b_abrir.clicked.connect(self._rs_abrir)
        b_copiar2.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.rs_saida.toPlainText()))
        b_salvar.clicked.connect(self._rs_salvar)
        barra2 = QWidget()
        barra2.setObjectName("transp")
        h2 = QHBoxLayout(barra2)
        h2.setContentsMargins(0, 0, 0, 0)
        for b in (b_abrir, b_copiar2, b_salvar):
            h2.addWidget(b)
        h2.addStretch(1)
        g = self._grupo("IA local (Ollama)", [("Modelo", linha), ("Tipo", self.rs_estilo)])
        acao = self._linha_acao(self._botao("Resumir", self._rs_resumir),
                                "Usa o Ollama no seu computador (127.0.0.1): o texto não vai para a internet. Precisa instalar o Ollama e um modelo (ex.: ollama pull qwen2.5:3b). "
                                "Sem placa de vídeo é lento e o português é mediano: confira o resumo antes de confiar.")
        self.pilha.addWidget(J.Pagina("Resumo com IA", "Resume textos e transcrições com uma IA que roda só no seu computador.", g, self.rs_entrada, barra2, self.rs_saida, rodape=acao, icone="resumo"))

    @staticmethod
    def _pasta_audio():
        m = Path.home() / "Music"
        return m if m.is_dir() else Path.home()

    # ───────── Ditado ─────────
    def _di_alternar(self):
        if self.di_grav is None:
            if self._ocupado_msg():
                return
            g = ditado.Gravador()
            try:
                g.start()
            except ditado.DitadoErro as e:
                return self._status(str(e), "erro")
            self.di_grav, self._di_t0 = g, time.monotonic()
            self.di_botao.setText("Parar e transcrever (F9)")
            self._di_timer.start(500)
            self.di_tempo.setText("Gravando… 0 s")
            return
        g, self.di_grav = self.di_grav, None
        self._di_timer.stop()
        self.di_botao.setText("Gravar (F9)")
        audio = g.stop()
        modelo, idioma = self.di_modelo.currentData(), ditado.codigo_whisper(self.di_idioma.currentData())
        self.di_tempo.setText("Transcrevendo…")

        def fn(t):
            t.prog("Transcrevendo (a 1ª vez carrega o modelo)…", -1)
            t.resultado = ditado.transcrever(audio, modelo, idioma)
            return "Ditado transcrito.", []

        def mostrar(texto):
            self.di_tempo.setText("Pronto. Clique em Gravar para continuar.")
            if not texto:
                return
            atual = self.di_texto.toPlainText()
            self.di_texto.setPlainText((atual + "\n" if atual else "") + texto)
            if self.di_auto.isChecked():
                QGuiApplication.clipboard().setText(texto)
        self._rodar(tarefas.Funcao(fn, mostrar), None)

    # ───────── Audiolivro ─────────
    def _al_ler(self):
        if self._ocupado_msg():
            return
        arq = self.al_arq.arquivo()
        if not os.path.isfile(arq) or not arq.lower().endswith(audiolivro.SUPORTADOS):
            return self._marcar_erro(self.al_arq.campo, "Escolha um arquivo EPUB, PDF, DOCX, TXT ou MD.")
        usar = self.al_odl.isChecked() and self.al_odl.isEnabled()

        def fn(t):
            t.prog("Lendo o livro…", -1)
            try:
                t.resultado = caps = audiolivro.capitulos(arq, usar)
            except extrair.ExtrairErro as e:
                raise ValueError(str(e))
            return f"{len(caps)} capítulo(s).", []

        def mostrar(caps):
            self.al_caps = caps or []
            self.al_tab.setRowCount(0)
            for t, c in self.al_caps:
                i = self.al_tab.rowCount()
                self.al_tab.insertRow(i)
                it = QTableWidgetItem(t)
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                it.setCheckState(Qt.Checked)
                self.al_tab.setItem(i, 0, it)
                self.al_tab.setItem(i, 1, QTableWidgetItem(f"{len(c):,}".replace(",", ".")))
            total = sum(len(c) for _, c in self.al_caps)
            self.al_resumo.setText(f"{len(self.al_caps)} capítulo(s), {total:,} letras".replace(",", ".") + f" (~{total // 900} min de áudio). Desmarque os que não quer." )
        self._rodar(tarefas.Funcao(fn, mostrar), None)

    def _al_gerar(self):
        from . import janela as J
        if self._ocupado_msg():
            return
        escolhidos = [i for i in range(self.al_tab.rowCount()) if self.al_tab.item(i, 0).checkState() == Qt.Checked]
        if not self.al_caps or not escolhidos:
            return self._status("Clique em “Ler capítulos” e marque pelo menos um.", "erro")
        pasta_base = self.al_pasta.pasta()
        if not os.path.isdir(pasta_base):
            return self._marcar_erro(self.al_pasta.campo, "Escolha uma pasta existente para salvar.")
        motor, idioma, genero, formato = self.al_motor.currentData(), self.al_idioma.currentData(), self.al_genero.currentData(), self.al_fmt.currentData()
        falta = falar.modelos_faltando(motor, idioma)
        if falta and not J.confirmar(self, "Baixar a voz?", "Na primeira vez este motor baixa:\n" + "\n".join(f"• {n} (~{mb} MB)" for n, mb in falta)
                                     + "\n\nPrecisa de internet. Baixar agora?", "Baixar e gerar"):
            return
        caps = list(self.al_caps)
        pasta = os.path.join(pasta_base, "Audiolivro - " + os.path.splitext(os.path.basename(self.al_arq.arquivo()))[0][:60])

        def fn(t):
            criados, pulados = audiolivro.gerar(caps, escolhidos, pasta, idioma, motor, genero, formato, t.prog, lambda: t.cancelada)
            return f"{len(criados)} capítulo(s) gerado(s)" + (f", {pulados} já existia(m)." if pulados else "."), criados[-1:]
        self._rodar(tarefas.Funcao(fn), pasta)

    # ───────── Resumo ─────────
    def _rs_modelos(self):
        try:
            nomes = resumo.modelos()
        except resumo.ResumoErro as e:
            return self._status(str(e), "erro")
        self.rs_modelo.clear()
        for n in nomes or [""]:
            self.rs_modelo.addItem(n or "(nenhum modelo: rode ollama pull qwen2.5:3b)", n)
        self._status(f"{len(nomes)} modelo(s) no Ollama." if nomes else "O Ollama está ligado, mas sem modelos. Rode: ollama pull qwen2.5:3b", "ok" if nomes else "erro")

    def _rs_abrir(self):
        p, _ = QFileDialog.getOpenFileName(self, "Abrir texto", str(Path.home()), DOCS)
        if not p:
            return
        try:
            self.rs_entrada.setPlainText(extrair.texto_de(p))
        except (extrair.ExtrairErro, OSError) as e:
            self._status(f"Não consegui ler: {e}", "erro")

    def _rs_salvar(self):
        txt = self.rs_saida.toPlainText().strip()
        if not txt:
            return self._status("Não há resumo para salvar.", "erro")
        p, _ = QFileDialog.getSaveFileName(self, "Salvar resumo", str(Path.home() / "resumo.md"), "Markdown (*.md);;Texto (*.txt)")
        if p:
            Path(p).write_text(txt + "\n", encoding="utf-8")

    def _rs_resumir(self):
        if self._ocupado_msg():
            return
        texto = self.rs_entrada.toPlainText()
        if not texto.strip():
            self.rs_entrada.setFocus()
            return self._status("Cole ou abra um texto para resumir.", "erro")
        if not self.rs_modelo.currentData():
            self._rs_modelos()
            if not self.rs_modelo.currentData():
                return
        modelo, estilo = self.rs_modelo.currentData(), self.rs_estilo.currentData()

        def fn(t):
            try:
                t.resultado = resumo.resumir(texto, modelo, estilo, t.prog, lambda: t.cancelada)
            except resumo.ResumoErro as e:
                raise ValueError(str(e))
            return "Resumo pronto.", []
        self._rodar(tarefas.Funcao(fn, lambda r: self.rs_saida.setPlainText(r or "")), None)
