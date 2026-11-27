"""Páginas novas: Ajustar legendas, Backup, Comparar pastas, Espaço em disco, Extrair áudio, Comprimir, Cortar, Juntar vídeos.
Misturadas na Janela (ver janela.py). `J` é importado na hora para evitar import circular."""
import os
import re
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget, QPlainTextEdit, QListWidgetItem,
                               QPushButton, QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .aparador import Aparador
from . import ajustar_legendas as leg, arquivos, backup, comparar, dividir, espaco, falar, legendador, manutencao, midia, sincronizar, tarefas

VIDEOS = "Vídeos (*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.flv *.wmv *.ts);;Todos (*)"
LEGENDAS = "Legendas (*.srt *.vtt);;Todos (*)"
CHIP = ("QPushButton { background: #171335; border: 1px solid #2f2a63; border-radius: 8px; padding: 3px 6px; color: #cfcbff; font-size: 12px; }"
        "QPushButton:hover { background: #241d52; border-color: #5b3fe0; color: #ffffff; }")
LIMITE_LINHAS = 3000                                  # por grupo na tela de comparar


def fmt(n):
    return arquivos.E.format_size(n)


class _DicaInicio(QObject):
    """Mostra no rótulo da página Início o que a ferramenta sob o mouse faz."""

    def __init__(self, rotulo):
        super().__init__()
        self.rotulo = rotulo

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Enter:
            self.rotulo.setText(obj.property("descricao"))
        return False


class SeletorArquivo(QWidget):
    def __init__(self, J, dica, filtro, titulo="Escolher arquivo"):
        super().__init__()
        self.setObjectName("transp")
        self.filtro, self.titulo = filtro, titulo
        self.campo = J.campo_texto(dica)
        b = QPushButton("Escolher…")
        b.clicked.connect(self._escolher)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.campo, 1)
        lay.addWidget(b)

    def _escolher(self):
        p, _ = QFileDialog.getOpenFileName(self, self.titulo, str(Path(self.arquivo()).parent) if self.arquivo() else str(Path.home()), self.filtro)
        if p:
            self.campo.setText(p)

    def arquivo(self):
        return self.campo.text().strip().strip('"')


class ListaArquivos(QWidget):
    """Lista ordenada de arquivos (a ordem é a ordem da junção)."""

    def __init__(self, filtro, titulo):
        super().__init__()
        self.setObjectName("transp")
        self.filtro, self.titulo = filtro, titulo
        self.lista = QListWidget()
        self.lista.setMinimumHeight(110)
        self.lista.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.b = {t: QPushButton(t) for t in ("Adicionar…", "Remover", "↑", "↓")}
        self.b["Adicionar…"].clicked.connect(self._add)
        self.b["Remover"].clicked.connect(lambda: [self.lista.takeItem(self.lista.row(i)) for i in self.lista.selectedItems()])
        self.b["↑"].clicked.connect(lambda: self._mover(-1))
        self.b["↓"].clicked.connect(lambda: self._mover(1))
        col = QVBoxLayout()
        for b in self.b.values():
            col.addWidget(b)
        col.addStretch(1)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.lista, 1)
        lay.addLayout(col)

    def _add(self):
        ps, _ = QFileDialog.getOpenFileNames(self, self.titulo, str(Path.home()), self.filtro)
        self.definir(self.paths() + ps)

    def _mover(self, d):
        r = self.lista.currentRow()
        if 0 <= r + d < self.lista.count():
            self.lista.insertItem(r + d, self.lista.takeItem(r))
            self.lista.setCurrentRow(r + d)

    def paths(self):
        return [self.lista.item(i).data(Qt.UserRole) for i in range(self.lista.count())]

    def definir(self, paths):
        self.lista.clear()
        for p in paths:
            it = QListWidgetItem(os.path.basename(p) + "   —   " + os.path.dirname(p))
            it.setData(Qt.UserRole, p)
            self.lista.addItem(it)


class TabelaQuebra(QTableWidget):
    """Tabela que NUNCA corta texto: o que não cabe pula para a linha de baixo e a altura da linha cresce."""

    def __init__(self, *a):
        super().__init__(*a)
        self.setWordWrap(True)
        self.setTextElideMode(Qt.ElideNone)
        self._ajuste = QTimer(self)
        self._ajuste.setSingleShot(True)
        self._ajuste.setInterval(0)
        self._ajuste.timeout.connect(self._ajustar_linhas)
        self.horizontalHeader().sectionResized.connect(lambda *_: self._ajuste.start())      # coluna mudou de largura → refaz as quebras

    def _ajustar_linhas(self):
        """Altura de cada linha = texto quebrado na largura REAL da coluna. O sizeHint do Qt ignora o padding do estilo e corta a última linha, então sobra folga aqui."""
        fm, minimo = self.fontMetrics(), self.verticalHeader().defaultSectionSize()
        for r in range(self.rowCount()):
            h = 0
            for c in range(self.columnCount()):
                it = self.item(r, c)
                if it is None or not it.text():
                    continue
                extra = 34 if it.flags() & Qt.ItemIsUserCheckable else 0     # caixinha de marcar ocupa espaço na coluna
                caixa = QRect(0, 0, max(20, self.columnWidth(c) - 22 - extra), 100000)
                h = max(h, fm.boundingRect(caixa, Qt.TextWordWrap | Qt.AlignLeft, it.text()).height())
            self.setRowHeight(r, max(minimo, h + 18))

    _QUEBRAS = re.compile(r"(?<=[\\/_.\-])(?=\S)")

    def setItem(self, r, c, item):
        t = item.text()
        if any(len(p) > 25 for p in t.split()):    # palavra gigante (caminho): o Qt só quebra em espaço, então abrimos pontos de quebra invisíveis
            item.setText(self._QUEBRAS.sub("\u200b", t))
        super().setItem(r, c, item)
        self._ajuste.start()                      # um ajuste só, mesmo com milhares de células

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._ajuste.start()                      # largura mudou → quebras mudam


class PaginasExtra:
    """Mixin da Janela."""

    # ───────────── ajustar legendas ─────────────
    def _pag_legendas(self):
        from . import janela as J
        self.l_modo = J.combo([("Atrasar ou adiantar", "deslocar"), ("Converter SRT ↔ VTT", "converter"),
                               ("Juntar (uma depois da outra)", "juntar"), ("Dividir em duas", "dividir"),
                               ("Gravar a legenda no vídeo", "gravar"), ("Sincronizar com o vídeo (automático)", "sincronizar")])
        self.l_video = SeletorArquivo(J, "Escolha o vídeo ou arraste para a janela", VIDEOS, "Escolher vídeo")
        self.l_arq = SeletorArquivo(J, "Escolha a legenda (.srt ou .vtt) ou arraste para a janela", LEGENDAS, "Escolher legenda")
        self.l_lista = ListaArquivos(LEGENDAS, "Escolher legendas")
        self.l_seg = J.spin_decimal(-36000, 36000, 0.1, 1.0, "Positivo = a legenda aparece mais tarde. Negativo = mais cedo.")
        self.l_gap = J.spin_decimal(0, 3600, 0.5, 0.0, "Pausa entre uma legenda e a próxima")
        self.l_corte = J.spin_decimal(0, 360000, 1, 60.0, "Segundo em que a legenda é cortada")
        self.l_fmt = J.combo([("Igual ao original", ""), ("SRT", "srt"), ("VTT", "vtt")])
        self.l_maxoff = J.spin_decimal(5, 600, 5, 60.0, "O quanto a legenda pode estar fora de hora. Menor = mais seguro; maior = acha erros grandes.")
        self.l_fps = QCheckBox("Corrigir também a velocidade (legenda feita para outro FPS)")
        self._limpar_erro_ao_editar(self.l_arq.campo, self.l_video.campo)
        g = self._grupo("Legenda", [("Modo", self.l_modo), ("Vídeo", self.l_video), ("Arquivo", self.l_arq), ("Arquivos", self.l_lista),
                                    ("Deslocar (segundos)", self.l_seg), ("Pausa entre elas (s)", self.l_gap),
                                    ("Dividir no segundo", self.l_corte), ("Erro máximo (s)", self.l_maxoff), ("", self.l_fps), ("Salvar como", self.l_fmt)])
        self._l_form = g.layout()
        self.l_modo.currentIndexChanged.connect(lambda *_: self._l_modo_mudou())
        self._l_modo_mudou()
        acao = self._linha_acao(self._botao("Ajustar", self._iniciar_legendas),
                                "O original nunca é alterado: o resultado sai ao lado dele, como 'nome.ajustado.srt' "
                                "(ou 'nome (legendado).mp4' ao gravar no vídeo — recodifica, demora).")
        self.pilha.addWidget(J.Pagina("Ajustar legendas", "Atrasar/adiantar (à mão ou sincronizando sozinho com o vídeo), converter SRT↔VTT, juntar, dividir e gravar no vídeo.", g,
                                      rodape=acao, icone="legenda"))

    def _l_modo_mudou(self):
        m = self.l_modo.currentData()
        for w, quando in ((self.l_arq, ("deslocar", "converter", "dividir", "gravar", "sincronizar")), (self.l_video, ("gravar", "sincronizar")), (self.l_lista, ("juntar",)), (self.l_seg, ("deslocar",)),
                          (self.l_gap, ("juntar",)), (self.l_corte, ("dividir",)), (self.l_maxoff, ("sincronizar",)), (self.l_fps, ("sincronizar",)),
                          (self.l_fmt, ("deslocar", "converter", "juntar", "dividir"))):
            self._l_form.setRowVisible(w, m in quando)

    def _iniciar_legendas(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        modo, formato = self.l_modo.currentData(), self.l_fmt.currentData()
        if modo == "juntar":
            origens = self.l_lista.paths()
            if len(origens) < 2:
                return self._status("Adicione pelo menos 2 legendas para juntar.", "erro")
        else:
            origens = [self.l_arq.arquivo()]
            if not os.path.isfile(origens[0]):
                return self._marcar_erro(self.l_arq.campo, f"O arquivo '{origens[0]}' não existe.")
        seg, gap, corte = self.l_seg.value(), self.l_gap.value(), self.l_corte.value()
        if modo in ("gravar", "sincronizar"):
            video = self.l_video.arquivo()
            if not os.path.isfile(video):
                return self._marcar_erro(self.l_video.campo, f"O vídeo '{video}' não existe.")
            if modo == "gravar":
                return self._rodar(tarefas.Funcao(lambda t: self._gravar_legenda(t, video, origens[0])), str(Path(video).parent))
            maxoff, fps = self.l_maxoff.value(), self.l_fps.isChecked()
            return self._rodar(tarefas.Funcao(lambda t: self._sincronizar_legenda(t, video, origens[0], maxoff, fps)), str(Path(origens[0]).parent))

        def fn(t):
            lidas = [leg.ler_arquivo(o) for o in origens]
            fmt0 = formato or lidas[0][1]
            if modo == "converter" and not formato:
                fmt0 = "vtt" if lidas[0][1] == "srt" else "srt"
            if modo == "deslocar":
                falas, sumiram = leg.deslocar(lidas[0][0], seg)
                if not falas:
                    raise ValueError("Depois do ajuste não sobraria nenhuma legenda.")
                saidas, msg = [(falas, ".ajustado")], f"Legenda {'atrasada' if seg > 0 else 'adiantada'} {abs(seg):g} s" + (f" ({sumiram} ficaram antes do 0 e saíram)" if sumiram else "")
            elif modo == "converter":
                saidas, msg = [(lidas[0][0], ".convertido")], "Legenda convertida"
            elif modo == "juntar":
                saidas, msg = [(leg.juntar([l[0] for l in lidas], gap), ".juntado")], f"{len(lidas)} legendas juntadas"
            else:
                a, b = leg.dividir(lidas[0][0], corte)
                if not a or not b:
                    raise ValueError("Esse ponto deixaria uma das partes vazia. Escolha outro segundo.")
                saidas, msg = [(a, ".parte1"), (b, ".parte2")], "Legenda dividida em 2 partes"
            feitos = []
            for falas, suf in saidas:
                novo = leg.nome_livre(origens[0], suf, fmt0)
                leg.salvar(novo, falas, fmt0)
                feitos.append(novo)
            return msg + ".", feitos
        self._rodar(tarefas.Funcao(fn), str(Path(origens[0]).parent))

    @staticmethod
    def _sincronizar_legenda(t, video, srt, maxoff, corrigir_fps):
        """Acerta a hora da legenda pela fala do vídeo: 'nome.sincronizado.srt' ao lado do original, sem sobrescrever."""
        V = legendador.V
        ff = V.achar_ffmpeg()
        dur = V.info_video(ff, video)
        maxoff = max(5, min(maxoff, dur / 3)) if dur else maxoff              # vídeo curto + limite alto = achado falso
        falas, _ = leg.ler_arquivo(srt)
        if not falas:
            raise ValueError("A legenda está vazia.")
        saida = leg.nome_livre(srt, ".sincronizado", "srt")
        t.prog("Ouvindo o áudio do vídeo e comparando com a legenda…", -1)
        off, esc = sincronizar.sincronizar(video, srt, saida, ff, maxoff, corrigir_fps, lambda: t.cancelada, lambda l: t.log.emit(l))
        if abs(off) >= maxoff - 0.5:
            t.log.emit(f"Atenção: o deslocamento ({off:+.1f} s) bateu no limite de {maxoff:g} s. Confira o resultado.")
        msg = "A legenda já estava no tempo certo." if abs(off) < 0.05 and abs(esc - 1) < 0.0005 else (
            f"Legenda {'atrasada' if off > 0 else 'adiantada'} {abs(off):.2f} s" + (f" e velocidade ×{esc:.4f}" if abs(esc - 1) >= 0.0005 else ""))
        return msg + f". Salva como '{os.path.basename(saida)}'.", [saida]

    @staticmethod
    def _gravar_legenda(t, video, srt):
        """Queima a legenda na imagem: 'nome (legendado).mp4' ao lado do vídeo, sem sobrescrever. O .vtt vira .srt num temporário."""
        import tempfile
        from .duplicadas import Cancelado
        V = legendador.V
        ff = V.achar_ffmpeg()
        dur = V.info_video(ff, video)
        falas, _ = leg.ler_arquivo(srt)
        if not falas:
            raise ValueError("A legenda está vazia.")
        saida = leg.nome_livre(video, " (legendado)", "mp4")
        pasta = str(Path(video).parent)
        with tempfile.TemporaryDirectory(dir=pasta, prefix="_leg_") as tmp:
            srt_tmp = os.path.join(tmp, "legenda.srt")
            leg.salvar(srt_tmp, falas, "srt")

            def prog(texto, frac):
                if t.cancelada:
                    raise Cancelado()
                t.prog(texto, frac)
            try:
                V.embutir_fixa(ff, video, srt_tmp, saida, dur, prog)
            except BaseException:
                if os.path.exists(saida):
                    os.remove(saida)
                raise
        return f"Legenda gravada em '{os.path.basename(saida)}'.", [saida]

    # ───────────── backup incremental ─────────────
    def _pag_backup(self):
        from . import janela as J
        self.bk_a = J.SeletorPasta("Pasta original", "")
        self.bk_b = J.SeletorPasta("Pasta do backup", "")
        for s, d in ((self.bk_a, "Pasta que você quer proteger (A)"), (self.bk_b, "Pasta onde fica a cópia (B), ex.: HD externo")):
            s.campo.setText("")
            s.campo.setPlaceholderText(d)
        self._limpar_erro_ao_editar(self.bk_a.campo, self.bk_b.campo)
        self._bk_plano = None
        for s in (self.bk_a, self.bk_b):
            s.campo.textChanged.connect(lambda *_: self._bk_zerar())
        self.bk_resumo = QLabel("Primeiro clique em “Ver o que será copiado”. Nada é copiado antes de você confirmar.")
        self.bk_resumo.setObjectName("dica")
        self.bk_resumo.setWordWrap(True)
        g = self._grupo("Pastas", [("Original (A)", self.bk_a), ("Backup (B)", self.bk_b)])
        g.layout().addRow("", self.bk_resumo)
        self.b_bk_ver = self._botao("Ver o que será copiado", self._bk_analisar, principal=False)
        self.b_bk_fazer = QPushButton("Fazer backup")
        self.b_bk_fazer.setObjectName("principal")
        self.b_bk_fazer.setEnabled(False)
        self.b_bk_fazer.clicked.connect(self._bk_fazer)
        acao = self._linha_acao(self.b_bk_ver, "Só copia o que é novo ou mudou. Nada é apagado em B; a versão antiga de um arquivo "
                                               f"que mudou vai para {backup.VERSOES}.")
        self._anexar(acao, self.b_bk_fazer)
        self.pilha.addWidget(J.Pagina("Backup incremental", "Mantém a pasta B como cópia da A, copiando só o que mudou.", g,
                                      rodape=acao, icone="backup"))

    @staticmethod
    def _anexar(rodape, botao):
        """Põe um 2º botão ao lado do botão da linha de ação."""
        h = rodape.findChild(QWidget, "acao").layout()
        h.addWidget(botao)

    def _bk_zerar(self):
        self._bk_plano = None
        self.bk_resumo.setText("Primeiro clique em “Ver o que será copiado”. Nada é copiado antes de você confirmar.")
        self._atualizar_acoes()

    def _bk_pastas(self):
        a, b = self.bk_a.pasta(), self.bk_b.pasta()
        for s, p in ((self.bk_a, a), (self.bk_b, b)):
            if not p or not os.path.isdir(p):
                return self._marcar_erro(s.campo, f"A pasta '{p}' não existe. Escolha uma pasta existente.")
        try:
            backup.validar(a, b)
        except ValueError as e:
            return self._marcar_erro(self.bk_b.campo, str(e))
        return a, b

    def _bk_analisar(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        ab = self._bk_pastas()
        if not ab:
            return

        def fn(t):
            t.resultado = p = backup.planejar(*ab, lambda: t.cancelada)
            for e in p.erros[:50]:
                t.log.emit(e)
            return (f"{len(p.novos)} novos e {len(p.mudados)} alterados ({fmt(p.bytes)}); {p.iguais} já estão em dia."), []
        self._rodar(tarefas.Funcao(fn, self._bk_planejado), None)

    def _bk_planejado(self, plano):
        self._bk_plano = plano
        self.bk_resumo.setText(f"Novos: {len(plano.novos)} · Alterados: {len(plano.mudados)} · Já em dia: {plano.iguais} · "
                               f"Só em B (ficam como estão): {plano.so_em_b} · A copiar: {fmt(plano.bytes)}"
                               + ("  —  Nada a fazer." if plano.vazio else ""))
        self._atualizar_acoes()

    def _bk_fazer(self):
        from . import janela as J
        p = self._bk_plano
        if self.tarefa or not p or p.vazio:
            return
        if not J.confirmar(self, "Fazer o backup?", f"{len(p.novos)} novos e {len(p.mudados)} alterados ({fmt(p.bytes)}) serão copiados para:\n{p.b}\n\n"
                           "Nada em B será apagado.", ok="Fazer backup"):
            return

        def fn(t):
            novos, atual, erros, feito = backup.executar(p, lambda: t.cancelada, t.prog)
            for e in erros[:50]:
                t.log.emit(e)
            msg = f"Backup feito: {novos} novos, {atual} atualizados ({fmt(feito)})"
            if erros:
                msg += f". {len(erros)} falharam (veja Detalhes)"
            if erros and not (novos or atual):
                raise tarefas.ArquivosErro(msg)
            return msg + ".", []
        self._rodar(tarefas.Funcao(fn, lambda _: self._bk_zerar()), p.b)

    # ───────────── comparar pastas ─────────────
    def _pag_comparar(self):
        from . import janela as J
        self.cp_a, self.cp_b = J.SeletorPasta("Pasta A", ""), J.SeletorPasta("Pasta B", "")
        for s in (self.cp_a, self.cp_b):
            s.campo.setText("")
            s.campo.setPlaceholderText("Escolha uma pasta existente")
        self.cp_cont = QCheckBox("Comparar o conteúdo byte a byte (mais lento; desmarcado só compara tamanho e data)")
        self.cp_cont.setChecked(True)
        self._limpar_erro_ao_editar(self.cp_a.campo, self.cp_b.campo)
        g = self._grupo("Pastas", [("Pasta A", self.cp_a), ("Pasta B", self.cp_b)])
        g.layout().addRow("", self.cp_cont)
        self.cp_arvore = QTreeWidget()
        self.cp_arvore.setHeaderLabels(["Arquivo", "Tamanho em A", "Tamanho em B"])
        self.cp_arvore.setMinimumHeight(300)
        self.cp_arvore.setColumnWidth(0, 420)
        self.cp_resumo = QLabel("A comparação só lê: nada é alterado.")
        self.cp_resumo.setObjectName("dica")
        self.cp_resumo.setWordWrap(True)
        r = QGroupBox("Resultado")
        rv = QVBoxLayout(r)
        rv.addWidget(self.cp_arvore)
        rv.addWidget(self.cp_resumo)
        acao = self._linha_acao(self._botao("Comparar", self._iniciar_comparar), "Arquivos são comparados pelo caminho relativo (subpastas contam).")
        self.pilha.addWidget(J.Pagina("Comparar pastas", "O que só existe em A, só em B e o que tem o mesmo caminho mas conteúdo diferente.",
                                      g, r, rodape=acao, icone="comparar"))

    def _iniciar_comparar(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        a, b = self._validar_pasta(self.cp_a), None
        if not a:
            return
        b = self._validar_pasta(self.cp_b)
        if not b:
            return
        cont = self.cp_cont.isChecked()
        self.cp_arvore.clear()

        def fn(t):
            t.resultado = r = comparar.comparar(a, b, lambda: t.cancelada, t.prog, cont)
            for e in r.erros[:50]:
                t.log.emit(e)
            return (f"{len(r.so_a)} só em A, {len(r.so_b)} só em B, {len(r.diferentes)} diferentes, {r.iguais} iguais."), []
        self._rodar(tarefas.Funcao(fn, self._cp_mostrar), None)

    def _cp_mostrar(self, r):
        arv = self.cp_arvore
        arv.clear()
        negrito = arv.font()
        negrito.setBold(True)
        grupos = [(f"Só em A ({len(r.so_a)})", [(x, fmt(t), "") for x, t in r.so_a]),
                  (f"Só em B ({len(r.so_b)})", [(x, "", fmt(t)) for x, t in r.so_b]),
                  (f"Conteúdo diferente ({len(r.diferentes)})", [(d.rel, fmt(d.tam_a), fmt(d.tam_b)) for d in r.diferentes])]
        for titulo, linhas in grupos:
            topo = QTreeWidgetItem(arv, [titulo])
            topo.setFont(0, negrito)
            for linha in linhas[:LIMITE_LINHAS]:
                QTreeWidgetItem(topo, list(linha))
            if len(linhas) > LIMITE_LINHAS:
                QTreeWidgetItem(topo, [f"… e mais {len(linhas) - LIMITE_LINHAS} (mostrando os primeiros {LIMITE_LINHAS})"])
            topo.setExpanded(bool(linhas) and len(linhas) <= 200)
        self.cp_resumo.setText(f"Iguais: {r.iguais} ({fmt(r.bytes_iguais)}). " + ("As pastas são idênticas." if not (r.so_a or r.so_b or r.diferentes) else ""))

    # ───────────── espaço em disco ─────────────
    def _pag_espaco(self):
        from . import janela as J
        self.e_pasta = J.SeletorPasta("Pasta para medir", str(Path.home()))
        self._limpar_erro_ao_editar(self.e_pasta.campo)
        g = self._grupo("Pasta", [("Pasta", self.e_pasta)])
        self._e_dados = None
        self.e_total = QLabel("Escolha uma pasta e clique em Medir.")
        self.e_total.setObjectName("paginaTitulo")
        self.e_arvore = QTreeWidget()
        self.e_arvore.setHeaderLabels(["Pasta", "Tamanho", "% do pai", "Arquivos soltos"])
        self.e_arvore.setMinimumHeight(320)
        self.e_arvore.setColumnWidth(0, 360)
        self.e_arvore.itemExpanded.connect(self._e_expandiu)
        self.e_arvore.setSelectionMode(QAbstractItemView.ExtendedSelection)
        b_n, b_r = QPushButton("Abrir mais um nível"), QPushButton("Recolher tudo")
        b_n.clicked.connect(self._e_um_nivel)
        b_r.clicked.connect(self.e_arvore.collapseAll)
        self.b_e_n = b_n
        linha = QHBoxLayout()
        linha.addWidget(b_n)
        linha.addWidget(b_r)
        linha.addStretch(1)
        self.b_e_del = QPushButton("Excluir selecionados…")
        self.b_e_del.setObjectName("perigo")
        self.b_e_del.setEnabled(False)
        self.b_e_del.clicked.connect(self._e_excluir)
        linha.addWidget(self.b_e_del)
        self.e_maiores = TabelaQuebra(0, 2)
        self.e_maiores.setHorizontalHeaderLabels(["Maiores arquivos", "Tamanho"])
        self.e_maiores.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.e_maiores.horizontalHeader().setStretchLastSection(False)
        self.e_maiores.horizontalHeader().setSectionResizeMode(0, self.e_maiores.horizontalHeader().ResizeMode.Stretch)
        self.e_maiores.setMinimumHeight(200)
        self.e_maiores.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.e_maiores.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.e_arvore.itemSelectionChanged.connect(self._atualizar_acoes)
        self.e_maiores.itemSelectionChanged.connect(self._atualizar_acoes)
        r = QGroupBox("Por pasta (seta = subpastas; selecione para excluir)")
        rv = QVBoxLayout(r)
        for w in (self.e_total, self.e_arvore):
            rv.addWidget(w)
        rv.addLayout(linha)
        r2 = QGroupBox("Os 30 maiores arquivos (selecione para excluir)")
        QVBoxLayout(r2).addWidget(self.e_maiores)
        acao = self._linha_acao(self._botao("Medir", self._iniciar_espaco), "Só lê. O tamanho é a soma dos arquivos (o Explorer pode mostrar "
                                                                          "‘tamanho em disco’, um pouco maior).")
        self.pilha.addWidget(J.Pagina("Espaço em disco", "Quanto cada pasta e subpasta ocupa, para achar o que está pesando.", g, r, r2,
                                      rodape=acao, icone="disco"))

    def _iniciar_espaco(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        raiz = self._validar_pasta(self.e_pasta)
        if not raiz:
            return
        self.e_arvore.clear()

        def fn(t):
            t.resultado = r = espaco.analisar(raiz, lambda: t.cancelada, t.prog)
            for e in r.erros[:50]:
                t.log.emit(e)
            return f"{fmt(r.total.get(raiz, 0))} em {arquivos.plural(r.arquivos, 'arquivo', 'arquivos')}.", []
        self._rodar(tarefas.Funcao(fn, self._e_mostrar), raiz)

    def _e_linha(self, pai, caminho, nome, total_pai):
        d = self._e_dados
        t = d.total.get(caminho, 0)
        it = QTreeWidgetItem(pai, [nome, fmt(t), f"{t * 100 / total_pai:.0f}%" if total_pai else "", str(d.n_arq.get(caminho, 0))])
        it.setData(0, Qt.UserRole, caminho)
        for c in (1, 2, 3):
            it.setTextAlignment(c, Qt.AlignRight | Qt.AlignVCenter)
        if d.filhos.get(caminho):
            QTreeWidgetItem(it, ["…"])                    # só para aparecer a seta; os filhos vêm ao abrir
        return it

    def _e_mostrar(self, d):
        self._e_dados = d
        arv = self.e_arvore
        arv.clear()
        raiz = d.raiz
        self.e_total.setText(f"{fmt(d.total.get(raiz, 0))} no total — {arquivos.plural(d.arquivos, 'arquivo', 'arquivos')}")
        topo = self._e_linha(arv, raiz, os.path.basename(raiz.rstrip("/\\")) or raiz, d.total.get(raiz, 0))
        topo.setExpanded(True)
        self.e_maiores.setRowCount(0)
        for tam, cam in d.maiores[:30]:
            r = self.e_maiores.rowCount()
            self.e_maiores.insertRow(r)
            self.e_maiores.setItem(r, 0, QTableWidgetItem(os.path.relpath(cam, raiz)))
            self.e_maiores.item(r, 0).setData(Qt.UserRole, cam)
            self.e_maiores.setItem(r, 1, QTableWidgetItem(fmt(tam)))
            self.e_maiores.item(r, 1).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def _e_expandiu(self, it):
        if it.childCount() == 1 and it.child(0).text(0) == "…":
            it.takeChild(0)
            caminho = it.data(0, Qt.UserRole)
            t = self._e_dados.total.get(caminho, 0)
            for sub, _ in self._e_dados.subpastas(caminho):
                self._e_linha(it, sub, os.path.basename(sub), t)

    def _e_selecionados(self):
        """Pastas e arquivos marcados (sem a pasta medida em si, e sem o que já está dentro de outro marcado)."""
        if not self._e_dados:
            return []
        raiz = self._e_dados.raiz
        ps = {it.data(0, Qt.UserRole) for it in self.e_arvore.selectedItems()}
        ps |= {self.e_maiores.item(i.row(), 0).data(Qt.UserRole) for i in self.e_maiores.selectedIndexes()}
        ps = {p for p in ps if p and os.path.normcase(p) != os.path.normcase(raiz)}
        return sorted(p for p in ps if not any(q != p and p.startswith(q.rstrip(os.sep) + os.sep) for q in ps))

    def _e_excluir(self):
        ps = self._e_selecionados()
        if self.tarefa or not ps:
            return
        t = tarefas.Arquivos("delete", ps)                 # mesma exclusão da tela Excluir: recusa pastas do sistema e pede confirmação
        t.ao_fim = lambda _: self._iniciar_espaco()        # mede de novo para mostrar o espaço liberado
        self._rodar(t, None)

    def _e_um_nivel(self):
        def folhas(it):
            if it.isExpanded():
                return [f for i in range(it.childCount()) for f in folhas(it.child(i))]
            return [it]
        for i in range(self.e_arvore.topLevelItemCount()):
            for f in folhas(self.e_arvore.topLevelItem(i)):
                f.childCount() and f.setExpanded(True)

    # ───────────── mídia ─────────────
    def _pag_midia(self):
        from . import janela as J
        self.m_info = {}
        for chave in ("audio", "comprimir", "cortar"):
            s = SeletorArquivo(J, "Arraste um vídeo para a janela ou clique em Escolher…", VIDEOS, "Escolher vídeo")
            self._limpar_erro_ao_editar(s.campo)
            s.campo.editingFinished.connect(lambda c=chave: self._m_info(c))
            s.campo.textChanged.connect(lambda *_, c=chave: self._m_info(c))
            r = QLabel("")
            r.setObjectName("dica")
            r.setWordWrap(True)
            self.m_info[chave] = (s, r)
        # extrair áudio
        s, r = self.m_info["audio"]
        self.m_afmt = J.combo([("MP3 (serve em tudo)", "mp3"), ("M4A (AAC)", "m4a"), ("WAV (sem perda, arquivo grande)", "wav"), ("OPUS (pequeno, boa qualidade)", "opus")])
        g = self._grupo("Vídeo", [("Vídeo", s), ("Formato", self.m_afmt)])
        g.layout().addRow("", r)
        self.pilha.addWidget(J.Pagina("Extrair áudio", "Tira só o som de um vídeo.", g,
                                      rodape=self._linha_acao(self._botao("Extrair áudio", self._m_audio), "O vídeo não é alterado; o áudio sai ao lado dele."), icone="audio"))
        # comprimir
        s, r = self.m_info["comprimir"]
        self.m_nivel = J.combo([("Leve — pouca perda (CRF 23)", "leve"), ("Médio — bom equilíbrio (CRF 28)", "médio"), ("Forte — arquivo bem menor, máx. 720p (CRF 32)", "forte")], "médio")
        g = self._grupo("Vídeo", [("Vídeo", s), ("Compressão", self.m_nivel)])
        g.layout().addRow("", r)
        self.pilha.addWidget(J.Pagina("Comprimir vídeo", "Reduz o tamanho do arquivo (H.264 + AAC, MP4).", g,
                                      rodape=self._linha_acao(self._botao("Comprimir", self._m_comprimir), "Recodifica, então demora (depende do vídeo e do computador). O original fica intacto."), icone="comprimir"))
        # cortar
        s, r = self.m_info["cortar"]
        self.m_modo = J.combo([("Manter só este trecho", "manter"), ("Remover este trecho (junta o resto)", "remover")])
        self.m_ini, self.m_fim = J.campo_texto("0:30  ou  90  ou  1:02:10"), J.campo_texto("vazio = até o fim")
        self.m_ini.setText("0")
        self._limpar_erro_ao_editar(self.m_ini, self.m_fim)
        self.m_apar = Aparador(self.m_ini, self.m_fim)
        g = self._grupo("Vídeo", [("Vídeo", s), ("O que fazer", self.m_modo), ("Prévia", self.m_apar), ("Início", self.m_ini), ("Fim", self.m_fim)])
        g.layout().addRow("", r)
        self.pilha.addWidget(J.Pagina("Cortar trecho", "Fica só com um pedaço do vídeo, ou tira um pedaço do meio. Corte exato no quadro.", g,
                                      rodape=self._linha_acao(self._botao("Cortar", self._m_cortar), "Tempo em segundos (90), minutos:segundos (1:30) ou h:m:s (1:02:10)."), icone="cortar"))
        # juntar
        self.m_lista = ListaArquivos(VIDEOS, "Escolher vídeos")
        g = self._grupo("Vídeos, na ordem da junção", [("", self.m_lista)])
        self.pilha.addWidget(J.Pagina("Juntar vídeos", "Une vários vídeos num só, na ordem da lista.", g,
                                      rodape=self._linha_acao(self._botao("Juntar", self._m_juntar), "Todos ficam com a resolução e o FPS do primeiro (com barras pretas, sem esticar). "
                                                                                                   "Recodifica, então demora."), icone="juntar"))

    # Para onde cada ferramenta vai e o que faz: a página Início monta a lista a partir de AREAS + esta tabela.
    DESCRICOES = {
        0: "Cola um link e já sai a legenda, sem guardar o vídeo.", 1: "Baixa vídeo de um link.", 2: "Gera legenda (ou dublagem) de um vídeo ou áudio seu.",
        3: "Confere e instala o que o programa precisa.", 4: "Copia ou move arquivos com conferência.", 5: "Manda para a lixeira ou apaga de vez.",
        6: "Acha arquivos repetidos.", 7: "Muda o nome de vários arquivos de uma vez.", 8: "Ferramentas para texto.",
        9: "Atrasa, adianta, sincroniza ou grava a legenda no vídeo.", 10: "Cópia de segurança só do que mudou.", 11: "Mostra a diferença entre duas pastas.",
        12: "Vê o que ocupa espaço no disco.", 13: "Tira o áudio de um vídeo.", 14: "Diminui o tamanho do vídeo.", 15: "Corta um pedaço do vídeo.",
        16: "Une vários vídeos num só.", 17: "Vários trabalhos de vídeo, um depois do outro.", 19: "Divide arquivo grande em partes e junta de volta.",
        20: "Programas e tarefas que abrem com o Windows.", 21: "Programas com versão nova.", 22: "Resumo da saúde do PC.", 23: "Testa a memória RAM.",
        24: "Conserta o Windows Update.", 25: "Procura e repara arquivos do Windows.", 26: "Procura erros no disco.", 27: "Apaga temporários e cache.",
        28: "Cache de rede e SSD.", 29: "Pontos de restauração e drivers.", 30: "Separa os arquivos de uma pasta por tipo ou data.",
        31: "Lista o que o programa mexeu e desfaz.", 32: "Relatório da bateria.", 33: "Acha pastas e arquivos vazios e atalhos quebrados.", 34: "A voz lê um texto e salva o áudio.", 35: "Acha chaves e senhas esquecidas antes de publicar.", 36: "O que ficou sem commit e sem enviar nos projetos.", 37: "Apaga node_modules, .venv e caches de projetos parados.", 38: "Busca palavras dentro de PDF, Word, Excel e texto.", 39: "Fale e vire texto, tudo local.", 40: "Livro vira um áudio por capítulo.", 41: "Resumo de textos com IA local (Ollama).", 42: "Cobre dados sensíveis de um print com tarja ou borrão.",
    }

    def _pag_inicio(self):
        """Mapa compacto: uma linha por grupo (área | grupo | botões das ferramentas). Passar o mouse mostra o que a ferramenta faz."""
        from . import janela as J
        self.i_info = QLabel("Passe o mouse sobre uma ferramenta para ver o que ela faz. Clique para abrir.")
        self.i_info.setObjectName("dica")
        self.i_info.setWordWrap(True)
        self.i_info.setMinimumHeight(40)
        self._dica_inicio = _DicaInicio(self.i_info)
        grade = QGridLayout()
        grade.setHorizontalSpacing(8)
        grade.setVerticalSpacing(5)
        linha = 0
        for area, grupos in J.AREAS:
            if area == "Início":
                continue
            for k, (gnome, ferrs) in enumerate(grupos):
                if k == 0:
                    t = QLabel(area)
                    t.setStyleSheet("font-weight: 700; color: #c9bcff;")
                    grade.addWidget(t, linha, 0, Qt.AlignVCenter | Qt.AlignLeft)
                if gnome:
                    g = QLabel(gnome)
                    g.setObjectName("dica")
                    grade.addWidget(g, linha, 1, Qt.AlignVCenter | Qt.AlignLeft)
                caixa = QHBoxLayout()
                caixa.setSpacing(4)
                for nome, _, pg in ferrs:
                    b = QPushButton(nome)
                    b.setStyleSheet(CHIP)
                    b.setFixedWidth(b.fontMetrics().horizontalAdvance(nome) + 18)
                    b.setCursor(Qt.PointingHandCursor)
                    b.clicked.connect(lambda _=False, pg=pg: self.menu.setCurrentRow(pg))
                    b.installEventFilter(self._dica_inicio)
                    b.setProperty("descricao", f"{nome}: {self.DESCRICOES.get(pg, '')}")
                    caixa.addWidget(b)
                caixa.addStretch(1)
                grade.addLayout(caixa, linha, 2)
                linha += 1
        grade.setColumnMinimumWidth(0, 78)
        grade.setColumnMinimumWidth(1, 124)
        grade.setColumnStretch(2, 1)
        quadro = QWidget()
        quadro.setObjectName("transp")
        quadro.setLayout(grade)
        self.pilha.addWidget(J.Pagina("Início", "Onde fica cada ferramenta: a área na barra lateral, o grupo e a ferramenta nas abas de cima.",
                                      self.i_info, quadro, icone="casa"))

    # ───────────── texto → áudio ─────────────
    def _pag_falar(self):
        from . import janela as J
        self.f_texto = QPlainTextEdit()
        self.f_texto.setPlaceholderText("Cole ou digite o texto que a voz vai ler, ou use Abrir…")
        self.f_texto.setMinimumHeight(220)
        self.f_contagem = QLabel("")
        self.f_contagem.setObjectName("dica")
        self.f_texto.textChanged.connect(lambda: self.f_contagem.setText(f"{len(self.f_texto.toPlainText()):,} letras".replace(",", ".")))
        b_abrir = QPushButton("Abrir texto…")
        b_abrir.clicked.connect(lambda: self._f_abrir())
        linha = QHBoxLayout()
        linha.addWidget(b_abrir)
        linha.addWidget(self.f_contagem, 1)
        caixa = QWidget()
        caixa.setObjectName("transp")
        v = QVBoxLayout(caixa)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.f_texto)
        v.addLayout(linha)
        self.f_motor = J.combo(falar.MOTORES, "edge")
        self.f_idioma = J.combo(J.IDIOMAS, "pt-BR")
        self.f_genero = J.combo([("Feminina", "f"), ("Masculina", "m")])
        self.f_fmt = J.combo([("MP3", "mp3"), ("M4A", "m4a"), ("WAV", "wav"), ("OPUS", "opus")], "mp3")
        self.f_pasta = J.SeletorPasta("Salvar em", self._pasta_padrao())
        self._limpar_erro_ao_editar(self.f_pasta.campo)
        g1 = self._grupo("Texto", [("", caixa)])
        self.f_aviso = QLabel("Edge manda o texto para a Microsoft pela internet. Para texto privado, use Piper ou Kokoro (ficam no seu computador).")
        self.f_aviso.setObjectName("dica")
        self.f_aviso.setWordWrap(True)
        self.f_motor.currentIndexChanged.connect(lambda _=0: self.f_aviso.setVisible(self.f_motor.currentData() == "edge"))
        g2 = self._grupo("Voz", [("Motor", self.f_motor), ("", self.f_aviso), ("Idioma", self.f_idioma), ("Voz", self.f_genero), ("Formato", self.f_fmt), ("Salvar em", self.f_pasta)])
        acao = self._linha_acao(self._botao("Gerar áudio", self._f_gerar), "O arquivo se chama “fala” e nunca sobrescreve outro. “Ouvir” toca sem salvar.")
        self._anexar(acao, self._botao("Ouvir", lambda: self._f_gerar(True), principal=False))
        self._anexar(acao, self._botao("Parar áudio", self._f_parar, principal=False))
        self.pilha.addWidget(J.Pagina("Texto → Áudio", "A voz lê o texto e salva um arquivo de áudio. Edge precisa de internet; Piper e Kokoro rodam no seu computador.", g1, g2,
                                      rodape=acao, icone="audio"))

    def _f_abrir(self, caminho=None):
        if not caminho:
            caminho, _ = QFileDialog.getOpenFileName(self, "Abrir texto", str(Path.home()), "Texto (*.txt *.md *.srt);;Todos os arquivos (*)")
        if not caminho:
            return
        try:
            dados = Path(caminho).read_bytes()[:5_000_000]
        except OSError as e:
            return self._status(f"Não foi possível abrir: {e.strerror or e}", "erro")
        try:
            self.f_texto.setPlainText(dados.decode("utf-8-sig"))
        except UnicodeDecodeError:
            self.f_texto.setPlainText(dados.decode("cp1252", errors="replace"))

    def _f_gerar(self, ouvir=False):
        """ouvir=True: gera num arquivo temporário e toca, sem salvar na sua pasta."""
        from . import janela as J
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        texto = self.f_texto.toPlainText().strip()
        if not any(ch.isalnum() for ch in texto):
            self.f_texto.setFocus()
            return self._status("Escreva ou abra um texto para a voz ler.", "erro")
        pasta = tempfile.mkdtemp(prefix="_ouvir_") if ouvir else self.f_pasta.pasta()
        if not ouvir and not os.path.isdir(pasta):
            return self._marcar_erro(self.f_pasta.campo, "Escolha uma pasta existente para salvar.")
        motor, idioma, genero, fmt = self.f_motor.currentData(), self.f_idioma.currentData(), self.f_genero.currentData(), "mp3" if ouvir else self.f_fmt.currentData()
        falta = falar.modelos_faltando(motor, idioma)
        if falta and not J.confirmar(self, "Baixar a voz?", "Na primeira vez este motor baixa:\n" + "\n".join(f"• {n} (~{mb} MB)" for n, mb in falta)
                                     + "\n\nPrecisa de internet. Baixar agora?", "Baixar e gerar"):
            return
        saida = midia.nome_livre(os.path.join(pasta, "fala"), "", fmt)

        def fn(t):
            falar.falar(texto, idioma, motor, genero, saida, fmt, t.prog, lambda: t.cancelada)
            t.resultado = saida
            return (f"Tocando… ({len(texto)} letras)" if ouvir else f"Áudio salvo: {os.path.basename(saida)}"), ([] if ouvir else [saida])
        self._rodar(tarefas.Funcao(fn, self._f_tocar if ouvir else None), None if ouvir else pasta)

    def _f_tocar(self, caminho):
        from PySide6.QtWidgets import QApplication
        if not caminho or QApplication.platformName() == "offscreen":      # shortcut: sem tela real o QtMultimedia derruba o processo
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        if not hasattr(self, "_f_player"):
            self._f_player, self._f_saida = QMediaPlayer(self), QAudioOutput(self)
            self._f_player.setAudioOutput(self._f_saida)
        self._f_player.setSource(QUrl.fromLocalFile(caminho))
        self._f_player.play()

    def _f_parar(self):
        if hasattr(self, "_f_player"):
            self._f_player.stop()

    def _pag_dividir(self):
        from . import janela as J
        self.dv_modo = J.combo([("Dividir um arquivo em partes", "dividir"), ("Juntar as partes de volta", "juntar")])
        self.dv_arq = SeletorArquivo(J, "Arraste o arquivo para a janela ou clique em Escolher…", "Todos (*)", "Escolher arquivo")
        self.dv_num = J.spin_decimal(0.01, 99999, 1, 24.0, "Tamanho máximo de cada parte")
        self.dv_num.setFixedWidth(110)
        self.dv_un = J.combo([("MB", "MB"), ("GB", "GB"), ("KB", "KB")])
        tam = QWidget()
        tam.setObjectName("transp")
        h = QHBoxLayout(tam)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.dv_num)
        h.addWidget(self.dv_un)
        h.addStretch(1)
        self.dv_info = QLabel("")
        self.dv_info.setObjectName("dica")
        self.dv_info.setWordWrap(True)
        self._limpar_erro_ao_editar(self.dv_arq.campo)
        g = self._grupo("Arquivo", [("Modo", self.dv_modo), ("Arquivo", self.dv_arq), ("Tamanho de cada parte", tam), ("", self.dv_info)])
        self._dv_form = g.layout()
        for sinal in (self.dv_modo.currentIndexChanged, self.dv_un.currentIndexChanged, self.dv_num.valueChanged, self.dv_arq.campo.textChanged):
            sinal.connect(lambda *_: self._dv_atualizar())
        self._dv_atualizar()
        acao = self._linha_acao(self._botao("Executar", self._iniciar_dividir),
                                "Dividir cria as partes numa pasta ao lado do arquivo. Juntar: escolha qualquer parte, as outras são achadas na mesma pasta. O original nunca é alterado.")
        self.pilha.addWidget(J.Pagina("Dividir e juntar", "Parte um arquivo grande em pedaços do tamanho que você escolher (KB, MB ou GB) e junta de volta, conferindo com SHA-256.",
                                      g, rodape=acao, icone="dividir"))

    def _dv_atualizar(self):
        dividindo = self.dv_modo.currentData() == "dividir"
        self._dv_form.setRowVisible(self.dv_num.parentWidget(), dividindo)
        p = self.dv_arq.arquivo()
        if not os.path.isfile(p):
            return self.dv_info.setText("")
        if dividindo:
            t, parte = os.path.getsize(p), dividir.em_bytes(self.dv_num.value(), self.dv_un.currentData())
            n = dividir.quantas(t, parte)
            self.dv_info.setText(f"Arquivo: {fmt(t)}. " + (f"Vai gerar {n} partes de até {fmt(parte)}." if n > 1 else "Já cabe numa parte só: escolha um tamanho menor."))
        else:
            try:
                nome, partes = dividir.achar_partes(p)
                self.dv_info.setText(f"{len(partes)} partes achadas de '{nome}', {fmt(sum(os.path.getsize(x) for x in partes))} no total.")
            except ValueError as e:
                self.dv_info.setText(str(e))

    def _iniciar_dividir(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        p = self.dv_arq.arquivo()
        if not os.path.isfile(p):
            return self._marcar_erro(self.dv_arq.campo, f"O arquivo '{p}' não existe.")
        if self.dv_modo.currentData() == "juntar":
            def fn(t):
                saida, ok = dividir.juntar(p, None, t.prog, lambda: t.cancelada)
                return f"Juntado: {os.path.basename(saida)}. " + ("SHA-256 conferido: igual ao original." if ok else "Sem arquivo .sha256.txt, então não deu para conferir."), [saida]
            return self._rodar(tarefas.Funcao(fn), str(Path(p).parent))
        parte = dividir.em_bytes(self.dv_num.value(), self.dv_un.currentData())

        def fn(t):
            pasta, partes, _ = dividir.dividir(p, parte, None, t.prog, lambda: t.cancelada)
            return f"{len(partes)} partes criadas e conferidas (SHA-256). Pasta: {pasta}", partes
        self._rodar(tarefas.Funcao(fn), dividir.pasta_padrao(p))

    # ───────── Manutenção (Windows) ─────────
    @staticmethod
    def _tabela(cols, larguras_stretch):
        t = TabelaQuebra(0, len(cols))
        t.setHorizontalHeaderLabels(cols)
        cab = t.horizontalHeader()
        for c in range(len(cols)):
            cab.setSectionResizeMode(c, cab.ResizeMode.Stretch if c in larguras_stretch else cab.ResizeMode.ResizeToContents)
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setMinimumHeight(300)
        return t

    def _pag_manutencao(self):
        from . import janela as J
        # 20 · Programas de inicialização
        self.mi_tab = self._tabela(["Programa", "Quem", "Situação", "Permissão", "Comando"], {4})
        ajuda = QLabel("Programas que abrem sozinhos quando o Windows liga. Desativar não apaga nada: dá para ativar de novo aqui. "
                       "Os de <b>Todos</b> (todos os usuários) pedem a permissão de administrador na hora; os do seu usuário, não.")
        ajuda.setObjectName("dica")
        ajuda.setWordWrap(True)
        r = QGroupBox("Abrem com o Windows")
        rv = QVBoxLayout(r)
        rv.addWidget(ajuda)
        rv.addWidget(self._botao("Atualizar lista", self._mi_listar, principal=False))
        rv.addWidget(self.mi_tab)
        acao = self._linha_acao(self._botao("Ligar / desligar o selecionado", self._mi_mudar), "Escolha uma linha. Ativo vira Desativado e vice-versa.")
        tudo = QWidget()
        tv = QVBoxLayout(tudo)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.addWidget(r)
        tv.addWidget(self._grupo_tarefas_inicio())
        self.pilha.addWidget(J.Pagina("Inicialização", "Veja e controle o que abre junto com o Windows. Desativar o que você não usa deixa o PC ligar mais rápido.", tudo,
                                      rodape=acao, icone="inicio"))
        # 21 · Apps desatualizados
        self.mw_tab = self._tabela(["", "Programa", "Id", "Versão atual", "Nova versão"], {1})
        self.mw_tab.setSelectionMode(QAbstractItemView.NoSelection)
        r = QGroupBox("Com versão nova")
        rv = QVBoxLayout(r)
        a2 = QLabel("Usa o <b>winget</b> do próprio Windows. Marque o que quer atualizar. Se algum programa precisar de administrador, o winget pede a permissão sozinho.")
        a2.setObjectName("dica")
        a2.setWordWrap(True)
        rv.addWidget(a2)
        h = QHBoxLayout()
        h.addWidget(self._botao("Procurar atualizações", self._mw_procurar, principal=False))
        h.addWidget(self._botao("Atualizar todos", lambda: self._mw_atualizar(True), principal=False))
        h.addStretch(1)
        rv.addLayout(h)
        rv.addWidget(self.mw_tab)
        acao = self._linha_acao(self._botao("Atualizar os marcados", lambda: self._mw_atualizar(False)), "Atualizar pode fechar o programa se ele estiver aberto.")
        self.pilha.addWidget(J.Pagina("Apps desatualizados", "Quais programas instalados têm versão nova, e atualiza com um clique.", r, rodape=acao, icone="atualizar"))
        # 22 · Relatório de saúde
        self.mr_txt = QPlainTextEdit()
        self.mr_txt.setReadOnly(True)
        self.mr_txt.setPlaceholderText("O relatório aparece aqui e também é salvo em Documentos.")
        self.mr_txt.setMinimumHeight(380)
        r = QGroupBox("Relatório")
        QVBoxLayout(r).addWidget(self.mr_txt)
        acao = self._linha_acao(self._botao("Gerar relatório", self._mr_gerar), "Só lê. Junta disco, memória, antivírus, atualizações e erros recentes num arquivo de texto.")
        self.pilha.addWidget(J.Pagina("Relatório de saúde", "Um retrato do computador em um arquivo: bom para guardar e comparar antes e depois de mexer.", r, rodape=acao, icone="saude"))
        # 23 · Teste de memória
        self.mm_modo = J.combo([("Agendar o teste de memória", "agendar"), ("Cancelar o agendamento", "cancelar")])
        g = self._grupo("Teste de memória (RAM)", [("O que fazer", self.mm_modo)])
        d = QLabel("O teste roda <b>antes</b> do Windows abrir, no próximo reinício (uns 10 a 20 minutos). O PC reinicia sozinho no fim e o resultado aparece "
                   "como notificação (ou no Visualizador de Eventos). Útil se o PC trava ou dá tela azul. <b>Pede a permissão de administrador.</b>")
        d.setObjectName("dica")
        d.setWordWrap(True)
        g.layout().addRow("", d)
        acao = self._linha_acao(self._botao("Executar", self._mm_executar), "Não reinicia o computador agora: só deixa agendado.")
        self.pilha.addWidget(J.Pagina("Teste de memória", "Agenda o diagnóstico de memória do Windows para o próximo reinício.", g, rodape=acao, icone="memoria"))
        # 24 · Reparar Windows Update
        d = QLabel("Quando o Windows Update trava, falha ou fica preso em 0%: para os serviços do Update, <b>renomeia</b> (não apaga) as pastas "
                   "<code>SoftwareDistribution</code> e <code>catroot2</code> e liga os serviços de novo. O Windows recria as pastas sozinho. As antigas ficam como "
                   "<code>.bak_data</code> e podem ser apagadas depois. <b>Pede a permissão de administrador.</b> Depois, reinicie o PC.")
        d.setObjectName("dica")
        d.setWordWrap(True)
        g = self._grupo("O que será feito", [("", d)])
        acao = self._linha_acao(self._botao("Reparar Windows Update", self._mu_reparar), "Pode levar alguns minutos. Não desligue o PC durante o reparo.")
        self.pilha.addWidget(J.Pagina("Reparar Windows Update", "Limpa o que costuma travar o Windows Update, sem apagar nada de vez.", g, rodape=acao, icone="reparo"))

    def _adm(self, acao, args, depois=None):
        """Roda uma ação de manutenção (pede administrador se precisar). Cancelar funciona: para o programa e toda a árvore dele."""
        self._rodar(tarefas.Funcao(lambda t: (manutencao.com_permissao(acao, args, t.prog, lambda: t.cancelada), []), depois), None)

    @staticmethod
    def _discos():
        import string
        return [(f"{c}:", c) for c in string.ascii_uppercase if os.path.exists(c + ":\\")] or [("C:", "C")]

    def _pag_manutencao2(self):
        from . import janela as J
        # 25 · Verificar o Windows (SFC / DISM)
        self.mv_modo = J.combo([("1. Verificar e reparar arquivos do sistema (SFC)", "sfc"), ("2. Checagem rápida da imagem (DISM)", "CheckHealth"),
                                ("3. Varredura completa da imagem (DISM)", "ScanHealth"), ("4. Reparar a imagem do Windows (DISM)", "RestoreHealth")])
        g = self._grupo("Verificação", [("O que fazer", self.mv_modo)])
        d = QLabel("Use quando o Windows trava, dá tela azul ou programas do sistema falham. Ordem comum: <b>4</b> (repara a base, usa a internet) e depois <b>1</b>. "
                   "O SFC demora de 10 a 30 minutos e o 4 pode parecer parado em 62%: é normal. Dá para cancelar a qualquer hora. <b>Pede administrador.</b>")
        d.setObjectName("dica")
        d.setWordWrap(True)
        g.layout().addRow("", d)
        acao = self._linha_acao(self._botao("Executar", self._mv_executar), "Cancelar para o programa na hora; nada fica pela metade.")
        self.pilha.addWidget(J.Pagina("Verificar o Windows", "SFC e DISM: acham e consertam arquivos do sistema corrompidos.", g, rodape=acao, icone="reparo"))
        # 26 · Verificar disco
        self.mk_letra = J.combo(self._discos())
        self.mk_modo = J.combo([("Só verificar, sem alterar nada", "verificar"), ("Agendar reparo para o próximo reinício", "agendar")])
        g = self._grupo("Disco", [("Unidade", self.mk_letra), ("O que fazer", self.mk_modo)])
        d = QLabel("<b>Só verificar</b> lê o disco e mostra o resultado (não corrige). <b>Agendar</b> marca a unidade para o CHKDSK rodar antes de o Windows abrir no próximo "
                   "reinício; pode demorar bastante em HD grande. <b>Pede administrador.</b>")
        d.setObjectName("dica")
        d.setWordWrap(True)
        g.layout().addRow("", d)
        acao = self._linha_acao(self._botao("Executar", self._mk_executar), "Para ver a saúde física do disco, use o Relatório de saúde.")
        self.pilha.addWidget(J.Pagina("Verificar disco", "CHKDSK: procura erros no sistema de arquivos da unidade.", g, rodape=acao, icone="disco"))
        # 27 · Limpeza
        self.ml_tab = self._tabela(["", "O que será apagado", "Tamanho", "Permissão"], {1})
        self.ml_tab.setSelectionMode(QAbstractItemView.NoSelection)
        for i, (nome, adm) in manutencao.ITENS_LIMPEZA.items():
            r = self.ml_tab.rowCount()
            self.ml_tab.insertRow(r)
            box = QTableWidgetItem()
            box.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            box.setCheckState(Qt.Checked)
            box.setData(Qt.UserRole, i)
            self.ml_tab.setItem(r, 0, box)
            for c, txt in enumerate((nome, "—", "Pede administrador" if adm else "—"), 1):
                self.ml_tab.setItem(r, c, QTableWidgetItem(txt))
        r = QGroupBox("Arquivos que dá para apagar com segurança")
        rv = QVBoxLayout(r)
        a2 = QLabel("Só arquivos que o Windows e os programas recriam sozinhos. Arquivos em uso são pulados. Não toca em Documentos, Downloads nem Área de Trabalho.")
        a2.setObjectName("dica")
        a2.setWordWrap(True)
        rv.addWidget(a2)
        rv.addWidget(self._botao("Calcular tamanhos", self._ml_calcular, principal=False))
        rv.addWidget(self.ml_tab)
        acao = self._linha_acao(self._botao("Limpar os marcados", self._ml_limpar), "A Lixeira esvaziada não volta. Os outros itens o Windows recria.")
        self.pilha.addWidget(J.Pagina("Limpeza", "Libera espaço apagando temporários, miniaturas, lixeira e restos do Windows Update.", r, rodape=acao, icone="disco"))
        # 28 · Rede e SSD
        self.mo_modo = J.combo([("Reiniciar a rede (Winsock, TCP/IP, DNS)", "rede"), ("Otimizar o SSD (TRIM)", "trim")])
        self.mo_letra = J.combo(self._discos())
        g = self._grupo("Otimizar", [("O que fazer", self.mo_modo), ("Unidade (só TRIM)", self.mo_letra)])
        d = QLabel("<b>Rede</b>: resolve internet que cai ou “sem acesso”; reinicie o PC depois. <b>TRIM</b>: avisa o SSD quais blocos estão livres (só vale para SSD, em HD dá erro). "
                   "<b>Pede administrador.</b>")
        d.setObjectName("dica")
        d.setWordWrap(True)
        g.layout().addRow("", d)
        acao = self._linha_acao(self._botao("Executar", self._mo_executar), "")
        self.pilha.addWidget(J.Pagina("Rede e SSD", "Reinicia a pilha de rede ou roda o TRIM no SSD.", g, rodape=acao, icone="atualizar"))
        # 29 · Restauração e drivers
        self.mp_modo = J.combo([("Criar um ponto de restauração", "ponto"), ("Fazer backup dos drivers", "drivers")])
        g = self._grupo("Proteção", [("O que fazer", self.mp_modo)])
        d = QLabel("<b>Ponto de restauração</b>: um “salvar jogo” do Windows antes de mexer no sistema (o Windows só deixa criar 1 a cada 24 horas). "
                   "<b>Drivers</b>: copia os drivers instalados para a pasta Documentos\\drivers_AAAAMMDD, útil antes de formatar. <b>Pede administrador.</b>")
        d.setObjectName("dica")
        d.setWordWrap(True)
        g.layout().addRow("", d)
        acao = self._linha_acao(self._botao("Executar", self._mp_executar), "")
        self.pilha.addWidget(J.Pagina("Restauração e drivers", "Cria um ponto de restauração ou guarda um backup dos drivers.", g, rodape=acao, icone="backup"))

    def _mv_executar(self):
        if self._ocupado_msg():
            return
        m = self.mv_modo.currentData()
        self._adm("sfc", {}) if m == "sfc" else self._adm("dism", {"modo": m})

    def _mk_executar(self):
        if not self._ocupado_msg():
            self._adm("disco", {"letra": self.mk_letra.currentData(), "modo": self.mk_modo.currentData()})

    def _mo_executar(self):
        if self._ocupado_msg():
            return
        self._adm("rede", {}) if self.mo_modo.currentData() == "rede" else self._adm("trim", {"letra": self.mo_letra.currentData()})

    def _mp_executar(self):
        if self._ocupado_msg():
            return
        if self.mp_modo.currentData() == "ponto":
            return self._adm("ponto_restauracao", {})
        docs = Path.home() / "Documents"
        self._adm("backup_drivers", {"destino": str((docs if docs.is_dir() else Path.home()) / f"drivers_{time.strftime('%Y%m%d')}")})

    def _ml_calcular(self):
        if self._ocupado_msg():
            return

        def fn(t):
            t.resultado = {}
            ids = list(manutencao.ITENS_LIMPEZA)
            for n, i in enumerate(ids):
                t.prog(manutencao.ITENS_LIMPEZA[i][0], n / len(ids))
                t.resultado[i] = manutencao.limpeza_tamanho(i, lambda: t.cancelada)
            return f"{sum(v for v in t.resultado.values() if v > 0) / 2 ** 20:.1f} MB podem ser liberados.", []

        def mostrar(res):
            for r in range(self.ml_tab.rowCount()):
                v = (res or {}).get(self.ml_tab.item(r, 0).data(Qt.UserRole))
                self.ml_tab.item(r, 2).setText("—" if v is None or v < 0 else fmt(v))
        self._rodar(tarefas.Funcao(fn, mostrar), None)

    def _ml_limpar(self):
        if self._ocupado_msg():
            return
        ids = [self.ml_tab.item(r, 0).data(Qt.UserRole) for r in range(self.ml_tab.rowCount()) if self.ml_tab.item(r, 0).checkState() == Qt.Checked]
        if not ids:
            return self._status("Marque pelo menos um item.", "erro")

        def fn(t):
            canc = lambda: t.cancelada                                          # noqa: E731
            livre, pulados, avisos = 0, 0, []
            comuns = [i for i in ids if not manutencao.ITENS_LIMPEZA[i][1]]
            adm = [i for i in ids if manutencao.ITENS_LIMPEZA[i][1]]
            if comuns:
                l, p = manutencao.limpeza_limpar(comuns, t.prog, canc)
                livre, pulados = livre + l, pulados + p
            if adm:
                avisos.append(manutencao.com_permissao("limpar_admin", {"ids": adm}, t.prog, canc))
            return f"Limpeza feita: {fmt(livre)} liberados" + (f" ({pulados} em uso ficaram)" if pulados else "") + ("; " + "; ".join(avisos) if avisos else "") + ".", []
        self._rodar(tarefas.Funcao(fn, lambda _: self._ml_calcular()), None)

    def _ocupado_msg(self):
        if self.tarefa:
            self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
            return True

    # inicialização
    def _mi_listar(self):
        try:
            itens = manutencao.listar_inicio()
        except (ValueError, ImportError, OSError):
            return self._status("Só funciona no Windows.", "erro")
        self.mi_tab.setRowCount(0)
        for i in itens:
            r = self.mi_tab.rowCount()
            self.mi_tab.insertRow(r)
            for c, txt in enumerate((i["nome"], i["quem"], "Ativo" if i["ativo"] else "Desativado", "Pede administrador" if i["admin"] else "—", i["comando"])):
                it = QTableWidgetItem(txt)
                if not i["ativo"]:
                    it.setForeground(QColor("#8f8aa8"))
                self.mi_tab.setItem(r, c, it)
            self.mi_tab.item(r, 0).setData(Qt.UserRole, i)

    def _mi_mudar(self):
        if self._ocupado_msg():
            return
        r = self.mi_tab.currentRow()
        if r < 0:
            return self._status("Escolha uma linha da tabela.", "erro")
        i = self.mi_tab.item(r, 0).data(Qt.UserRole)
        ligar = not i["ativo"]
        acao = "inicio_hklm" if i["admin"] else "inicio_hkcu"
        self._rodar(tarefas.Funcao(lambda t: (manutencao.com_permissao(acao, {"item": i, "ligar": ligar}, t.prog, lambda: t.cancelada), []), lambda _: self._mi_listar()), None)

    # apps
    def _mw_procurar(self):
        if self._ocupado_msg():
            return

        def fn(t):
            t.prog("Procurando atualizações (pode levar um minuto)…", 0.2)
            t.resultado = lista = manutencao.winget_lista(lambda: t.cancelada)
            return (f"{len(lista)} programa(s) com versão nova." if lista else "Tudo atualizado."), []
        self._rodar(tarefas.Funcao(fn, self._mw_mostrar), None)

    def _mw_mostrar(self, lista):
        self.mw_tab.setRowCount(0)
        for a in lista or []:
            r = self.mw_tab.rowCount()
            self.mw_tab.insertRow(r)
            box = QTableWidgetItem()
            box.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            box.setCheckState(Qt.Checked)
            box.setData(Qt.UserRole, a["id"])
            self.mw_tab.setItem(r, 0, box)
            for c, k in enumerate(("nome", "id", "atual", "nova"), 1):
                self.mw_tab.setItem(r, c, QTableWidgetItem(a[k]))

    def _mw_atualizar(self, todos):
        if self._ocupado_msg():
            return
        ids = None if todos else [self.mw_tab.item(r, 0).data(Qt.UserRole) for r in range(self.mw_tab.rowCount()) if self.mw_tab.item(r, 0).checkState() == Qt.Checked]
        if ids == []:
            return self._status("Marque pelo menos um programa (ou procure as atualizações primeiro).", "erro")

        def fn(t):
            res = manutencao.winget_atualizar(ids, t.prog, lambda: t.cancelada)
            for i, ok, txt in res:
                t.log.emit(f"{i}: {'ok' if ok else 'falhou'}" + ("" if ok else f" — {txt}"))
            return f"{sum(ok for _, ok, _ in res)} de {len(res)} concluído(s). Detalhes em “Detalhes”.", []
        self._rodar(tarefas.Funcao(fn, lambda _: self._mw_procurar()), None)

    # relatório
    def _mr_gerar(self):
        if self._ocupado_msg():
            return
        docs = Path.home() / "Documents"
        pasta = str(docs if docs.is_dir() else Path.home())

        def fn(t):
            cam = manutencao.relatorio(pasta, t.prog, lambda: t.cancelada)
            t.resultado = open(cam, encoding="utf-8").read()
            return f"Relatório salvo: {os.path.basename(cam)}", [cam]
        self._rodar(tarefas.Funcao(fn, self.mr_txt.setPlainText), pasta)

    # memória e Windows Update (pedem administrador)
    def _mm_executar(self):
        if self._ocupado_msg():
            return
        acao = "memoria_agendar" if self.mm_modo.currentData() == "agendar" else "memoria_cancelar"
        self._adm(acao, {})

    def _mu_reparar(self):
        if self._ocupado_msg():
            return
        self._adm("reparar_update", {})

    def _pag_fila(self):
        from . import janela as J
        self.f_lista = ListaArquivos(VIDEOS, "Escolher vídeos")
        self.f_op = J.combo([("Comprimir — leve", ("comprimir", "leve")), ("Comprimir — médio", ("comprimir", "médio")),
                             ("Comprimir — forte (máx. 720p)", ("comprimir", "forte")), ("Extrair áudio — MP3", ("audio", "mp3")),
                             ("Extrair áudio — M4A", ("audio", "m4a")), ("Extrair áudio — WAV", ("audio", "wav")),
                             ("Extrair áudio — OPUS", ("audio", "opus"))], ("comprimir", "médio"))
        g = self._grupo("Fila", [("Vídeos", self.f_lista), ("Fazer com cada um", self.f_op)])
        acao = self._linha_acao(self._botao("Processar a fila", self._iniciar_fila),
                                "Um de cada vez, na ordem. Se um falhar, os outros continuam. Cada resultado sai ao lado do original, sem sobrescrever. "
                                "Dá para deixar o computador trabalhando sozinho.")
        self.pilha.addWidget(J.Pagina("Fila de mídia", "Vários vídeos, a mesma operação, sem ficar clicando um por um.", g, rodape=acao, icone="fila"))

    def _iniciar_fila(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        ps = [p for p in self.f_lista.paths() if os.path.isfile(p)]
        if not ps:
            return self._status("Adicione pelo menos 1 vídeo à fila.", "erro")
        op, arg = self.f_op.currentData()

        def fn(t):
            feitos, falhas = [], []
            for i, p in enumerate(ps):
                if t.cancelada:
                    raise midia.Cancelado()
                rot = f"{i + 1}/{len(ps)} {os.path.basename(p)}"
                prog = lambda x, rot=rot, i=i: t.prog(rot, (i + x) / len(ps))
                try:
                    if op == "comprimir":
                        out = midia.comprimir(p, midia.nome_livre(p, ".comprimido", "mp4"), arg, prog, lambda: t.cancelada)
                    else:
                        out = midia.extrair_audio(p, midia.nome_livre(p, "", arg), arg, prog, lambda: t.cancelada)
                    feitos.append(str(out))
                except midia.Cancelado:
                    raise
                except (midia.Erro, OSError, ValueError) as e:
                    falhas.append(p)
                    t.log.emit(f"Falhou: {p}: {str(e).splitlines()[0] if str(e) else e}")
            msg = f"Fila pronta: {len(feitos)} de {len(ps)} feitos"
            if falhas:
                msg += f". {len(falhas)} falharam (veja Detalhes)"
            if not feitos:
                raise tarefas.ArquivosErro(msg)
            return msg + ".", feitos
        self._rodar(tarefas.Funcao(fn), str(Path(ps[0]).parent))

    def _m_info(self, chave):
        s, r = self.m_info[chave]
        p = s.arquivo()
        if not os.path.isfile(p):
            if chave == "cortar" and getattr(self, "_m_cortar_arq", None):
                self._m_cortar_arq = None
                self.m_apar.limpar()
            return r.setText("")
        try:
            i = midia.info(p)
            r.setText(i.describe())
            if chave == "cortar" and getattr(self, "_m_cortar_arq", None) != p:
                self._m_cortar_arq = p
                self.m_fim.clear()
                self.m_ini.setText("0")
                self.m_apar.carregar(p, i.duration)
        except midia.Erro as e:
            r.setText(str(e).splitlines()[0])

    def _m_video(self, chave):
        s = self.m_info[chave][0]
        p = s.arquivo()
        if not os.path.isfile(p):
            return self._marcar_erro(s.campo, f"O arquivo '{p}' não existe.")
        return p

    def _m_rodar(self, origem, saida, trabalho, msg):
        """trabalho(tarefa, saida) faz o serviço; a saída só ganha nome livre (nunca sobrescreve)."""
        def fn(t):
            trabalho(t)
            return f"{msg}: {os.path.basename(saida)}", [saida]
        self._rodar(tarefas.Funcao(fn), str(Path(origem).parent))

    def _m_audio(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        p = self._m_video("audio")
        if not p:
            return
        f = self.m_afmt.currentData()
        out = midia.nome_livre(p, "", f)
        self._m_rodar(p, out, lambda t: midia.extrair_audio(p, out, f, lambda x: t.prog("Extraindo áudio", x), lambda: t.cancelada), "Áudio salvo")

    def _m_comprimir(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        p = self._m_video("comprimir")
        if not p:
            return
        n = self.m_nivel.currentData()
        out = midia.nome_livre(p, ".comprimido", "mp4")

        antes = os.path.getsize(p)

        def fn(t):
            midia.comprimir(p, out, n, lambda x: t.prog("Comprimindo", x), lambda: t.cancelada)
            dep = os.path.getsize(out)
            return f"Vídeo comprimido: {fmt(antes)} → {fmt(dep)} ({os.path.basename(out)})", [out]
        self._rodar(tarefas.Funcao(fn), str(Path(p).parent))

    def _m_cortar(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        p = self._m_video("cortar")
        if not p:
            return
        modo, ini, fim = self.m_modo.currentData(), self.m_ini.text().strip(), self.m_fim.text().strip()
        try:                                              # erra cedo, no campo certo
            midia.C.parse_time(ini or "0")
            fim and midia.C.parse_time(fim)
        except midia.Erro as e:
            return self._marcar_erro(self.m_ini if not ini or not self._tempo_ok(ini) else self.m_fim, str(e))
        out = midia.nome_livre(p, ".trecho" if modo == "manter" else ".editado", os.path.splitext(p)[1].lstrip(".").lower() if os.path.splitext(p)[1].lower() in midia.VIDEO_EXT else "mp4")
        self._m_rodar(p, out, lambda t: midia.cortar(p, out, ini or "0", fim, modo, lambda x: t.prog("Cortando", x), lambda: t.cancelada), "Vídeo salvo")

    @staticmethod
    def _tempo_ok(v):
        try:
            midia.C.parse_time(v)
            return True
        except midia.Erro:
            return False

    def _m_juntar(self):
        if self.tarefa:
            return self._status("Já há um trabalho em andamento. Espere ou cancele.", "erro")
        ps = self.m_lista.paths()
        if len(ps) < 2:
            return self._status("Adicione pelo menos 2 vídeos para juntar.", "erro")
        out = midia.nome_livre(ps[0], ".juntado", "mp4")
        self._m_rodar(ps[0], out, lambda t: midia.juntar(ps, out, lambda x: t.prog("Juntando", x), lambda: t.cancelada), "Vídeo salvo")

    # ───────────── ligação com a janela ─────────────
    def _extra_acoes(self):
        p = self._bk_plano
        self.b_bk_fazer.setEnabled(self.tarefa is None and bool(p) and not p.vazio)
        self.b_e_del.setEnabled(self.tarefa is None and bool(self._e_selecionados()))

    def _extra_drop(self, pagina, urls):
        """True se a página tratou o que foi arrastado."""
        f = urls[0]
        if pagina == 9:
            eh_leg = f.lower().endswith((".srt", ".vtt"))
            if self.l_modo.currentData() == "juntar":
                self.l_lista.definir(self.l_lista.paths() + urls)
            elif self.l_modo.currentData() in ("gravar", "sincronizar") and not eh_leg:
                self.l_video.campo.setText(f)
            else:
                self.l_arq.campo.setText(f)
        elif pagina == 10:
            (self.bk_a if not self.bk_a.pasta() else self.bk_b).campo.setText(f) if os.path.isdir(f) else None
        elif pagina == 11:
            (self.cp_a if not self.cp_a.pasta() else self.cp_b).campo.setText(f) if os.path.isdir(f) else None
        elif pagina == 12:
            os.path.isdir(f) and self.e_pasta.campo.setText(f)
        elif pagina in (13, 14, 15):
            self.m_info[{13: "audio", 14: "comprimir", 15: "cortar"}[pagina]][0].campo.setText(f)
        elif pagina == 16:
            self.m_lista.definir(self.m_lista.paths() + [u for u in urls if os.path.isfile(u)])
        elif pagina == 34:
            os.path.isfile(f) and self._f_abrir(f)
        elif pagina == 42:                                                       # Censurar print: soltar a imagem em qualquer lugar da página
            os.path.isfile(f) and self._ct_abrir_caminho(f)
        elif pagina == 38:                                                       # Buscar: pasta ou arquivo
            if os.path.exists(f):
                self.bs_pasta.campo.setText(f)
                self._bs_auto(True)
        elif pagina in (35, 36, 37) and os.path.isdir(f):
            {35: self.sg_pasta, 36: self.gt_pasta, 37: self.lx_pasta}[pagina].campo.setText(f)
            pagina == 37 and self._lx_auto(True)
        elif pagina == 19:
            os.path.isfile(f) and self.dv_arq.campo.setText(f)
        elif pagina == 17:
            self.f_lista.definir(self.f_lista.paths() + [u for u in urls if os.path.isfile(u)])
        else:
            return False
        return True
