"""Páginas: Caçar segredos, Painel Git, Lixo de projetos, Buscar nos arquivos. Mixin da Janela, como paginas_extra.py."""
import os
import re
from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QSpinBox, QTableWidgetItem, QVBoxLayout, QWidget

from . import buscar, censurar, extrair, gitpainel, lixo_dev, segredos, tarefas
from .paginas_extra import fmt

VERMELHO, AMARELO, VERDE = QColor("#ff7a7a"), QColor("#f0b429"), QColor("#5fd39a")


def _dica(texto):
    d = QLabel(texto)
    d.setObjectName("dica")
    d.setWordWrap(True)
    return d


def _abrir(caminho, pasta=False):
    alvo = os.path.dirname(caminho) if pasta else caminho
    if os.path.exists(alvo):
        QDesktopServices.openUrl(QUrl.fromLocalFile(alvo))


def _celula(texto, cor=None, dado=None):
    it = QTableWidgetItem(str(texto))
    if cor:
        it.setForeground(cor)
    if dado is not None:
        it.setData(Qt.UserRole, dado)
    return it


class PaginasDev:
    def _pasta_inicial(self):
        return Path.home() / "Documents" if (Path.home() / "Documents").is_dir() else Path.home()

    def _pag_dev(self):
        from . import janela as J

        # 35 · Caçar segredos
        self.sg_pasta = J.SeletorPasta("Pasta do projeto", self._pasta_inicial())
        self._limpar_erro_ao_editar(self.sg_pasta.campo)
        self.sg_resumo = _dica("Clique em “Procurar”. Só lê os arquivos; nada é alterado, enviado ou gravado.")
        self.sg_tab = self._tabela(["Gravidade", "Tipo", "Arquivo", "Linha", "Valor (mascarado)", "Observação"], {2, 5})
        self.sg_tab.cellDoubleClicked.connect(lambda r, c: _abrir(self.sg_tab.item(r, 0).data(Qt.UserRole), True))
        self.sg_hist = QCheckBox("Olhar também o histórico do Git (commits antigos; mais lento)")
        w = self._coluna(self._grupo("Onde procurar", [("Pasta", self.sg_pasta), ("", self.sg_hist)]), self.sg_resumo, self.sg_tab)
        acao = self._linha_acao(self._botao("Procurar segredos", self._sg_procurar),
                                "Acha chaves de API, tokens, chaves privadas, .env e senhas escritas no código. O valor nunca aparece inteiro. "
                                "Duplo clique abre a pasta do arquivo. “Ignorar este” esconde um achado que você já conferiu (guarda só um hash, não o segredo). "
                                "Pula .git, node_modules e .venv.")
        self._anexar(acao, self._botao("Ignorar este", self._sg_ignorar, principal=False))
        self._anexar(acao, self._botao("Esquecer ignorados", self._sg_esquecer, principal=False))
        self.pilha.addWidget(J.Pagina("Caçar segredos", "Procura chaves e senhas esquecidas num projeto antes de você publicar.", w, rodape=acao, icone="cadeado"))

        # 36 · Painel Git
        self.gt_pasta = J.SeletorPasta("Pasta dos projetos", self._pasta_inicial())
        self._limpar_erro_ao_editar(self.gt_pasta.campo)
        self.gt_resumo = _dica("Clique em “Verificar”. Só lê: não faz commit, push nem pull.")
        self.gt_rede = QCheckBox("Buscar atualizações no remoto antes (git fetch: usa a internet, mais lento)")
        self.gt_tab = self._tabela(["Projeto", "Branch", "Situação", "Alterados", "Novos", "Sem enviar", "Último commit", "Caminho"], {7})
        self.gt_tab.cellDoubleClicked.connect(lambda r, c: _abrir(self.gt_tab.item(r, 0).data(Qt.UserRole)))
        w = self._coluna(self._grupo("Onde procurar", [("Pasta", self.gt_pasta), ("", self.gt_rede)]), self.gt_resumo, self.gt_tab)
        acao = self._linha_acao(self._botao("Verificar repositórios", self._gt_verificar),
                                "Procura repositórios até 4 níveis abaixo. “Sem enviar” e “atrás” vêm da última vez que o Git falou com o remoto; marque a caixa para atualizar isso antes "
                                "(git fetch só baixa novidades, não mexe nos seus arquivos). Duplo clique abre a pasta.")
        self.pilha.addWidget(J.Pagina("Painel Git", "Lista o que ficou sem commit e sem enviar em todos os seus projetos.", w, rodape=acao, icone="git"))

        # 37 · Lixo de projetos
        self.lx_pasta = J.SeletorPasta("Pasta dos projetos", self._pasta_inicial())
        self._limpar_erro_ao_editar(self.lx_pasta.campo)
        self.lx_dias = QSpinBox()
        self.lx_dias.setRange(0, 3650)
        self.lx_dias.setSpecialValueText("não importa")
        self.lx_dias.setValue(0)
        self.lx_dias.setSuffix(" dias")
        self.lx_dias.setFixedWidth(130)
        self.lx_resumo = _dica("Clique em “Procurar”. Com “não importa” acha tudo; com um número de dias, só projetos sem nenhuma alteração há esse tempo.")
        self.lx_tab = self._tabela(["Tipo", "Pasta que será mandada para a Lixeira (dentro da pasta escolhida)", "Tamanho", "Para recriar"], {1})
        self.lx_ultima = None
        self.lx_pasta.escolhida.connect(lambda _p: self._lx_auto(True))
        self.lx_pasta.campo.editingFinished.connect(lambda: self._lx_auto(False))
        self.lx_tab.cellDoubleClicked.connect(lambda r, c: _abrir(self.lx_tab.item(r, 0).data(Qt.UserRole)["caminho"], True))
        w = self._coluna(self._grupo("Onde procurar", [("Pasta", self.lx_pasta), ("Projeto parado há", self.lx_dias)]), self.lx_resumo, self.lx_tab)
        acao = self._linha_acao(self._botao("Procurar", self._lx_procurar, principal=False),
                                "Acha só node_modules, ambientes Python (venv), __pycache__ e pastas de cache. Vão para a Lixeira (dá para restaurar). "
                                "Para ver o que será apagado, olhe a coluna do caminho; duplo clique abre a pasta.")
        self._anexar(acao, self._botao("Mandar marcados para a Lixeira", self._lx_apagar))
        self.pilha.addWidget(J.Pagina("Lixo de projetos", "Acha node_modules, venv, __pycache__ e caches para você mandar para a Lixeira.", w, rodape=acao, icone="lixeira"))

        # 38 · Buscar nos arquivos
        self.bs_pasta = J.SeletorPasta("Pasta", self._pasta_inicial())
        self._limpar_erro_ao_editar(self.bs_pasta.campo)
        self.bs_busca = J.campo_texto("Palavras ou frase. Procura só dentro da pasta/arquivo escolhido")
        self.bs_busca.returnPressed.connect(self._bs_buscar)
        self.bs_soltas = QCheckBox("Mostrar também arquivos que só têm as palavras soltas (não juntas)")
        self.bs_resumo = _dica("")
        self.bs_ultima = None
        self.bs_tab = self._tabela(["Arquivo", "Trecho", "Combina"], {0, 1})
        self.bs_pasta.escolhida.connect(lambda _p: self._bs_auto(True))
        self.bs_pasta.campo.editingFinished.connect(lambda: self._bs_auto(False))
        self.bs_arq = self._botao("Só um arquivo…", self._bs_arquivo, principal=False)
        self.bs_pasta.layout().addWidget(self.bs_arq)                              # ao lado de “Escolher…”
        self.bs_tab.cellDoubleClicked.connect(lambda r, c: _abrir(self.bs_tab.item(r, 0).data(Qt.UserRole)))
        g = self._grupo("Índice e busca", [("Pasta ou arquivo", self.bs_pasta), ("Buscar", self.bs_busca), ("", self.bs_soltas)])
        w = self._coluna(g, self.bs_resumo, self.bs_tab)
        acao = self._linha_acao(self._botao("Buscar", self._bs_buscar),
                                "Escolha a pasta (ou um arquivo só) e digite. O índice é atualizado sozinho: a 1ª vez demora, depois só relê o que mudou. Sem acento e sem diferença de maiúscula. "
                                "O índice guarda o TEXTO dos arquivos no seu computador; “Esquecer índice” apaga tudo. Duplo clique abre o arquivo.")
        self._anexar(acao, self._botao("Esquecer índice", self._bs_esquecer, principal=False))
        self.pilha.addWidget(J.Pagina("Buscar nos arquivos", "Acha uma palavra dentro de PDF, Word, Excel, PowerPoint, EPUB, texto e código.", w, rodape=acao, icone="busca"))
        self._bs_stats()

    # ───────── Censurar print ─────────
    def _pag_censurar(self):
        from . import janela as J
        from PySide6.QtGui import QShortcut, QKeySequence
        self.ct_origem = None
        self.ct_tela = censurar.Tela()
        self.ct_modo = J.combo(censurar.MODOS, "tarja")
        self.ct_modo.currentIndexChanged.connect(lambda _i: self.ct_tela.trocar_modo(self.ct_modo.currentData()))   # vale para as próximas áreas e para a selecionada
        self.ct_dica = _dica("Abra uma imagem ou cole um print, depois arraste o mouse sobre o que precisa sumir.")
        self.ct_tela.mudou.connect(self._ct_atualizar)
        barra = QWidget()
        h = QHBoxLayout(barra)
        h.setContentsMargins(0, 0, 0, 0)
        for rot, fn in (("Abrir imagem…", self._ct_abrir), ("Colar (Ctrl+V)", self._ct_colar), ("Desfazer (Ctrl+Z)", self.ct_tela.desfazer), ("Apagar área", self.ct_tela.apagar_selecionada), ("Limpar tudo", self.ct_tela.limpar)):
            h.addWidget(self._botao(rot, fn, principal=False))
        zoom = QWidget()
        hz = QHBoxLayout(zoom)
        hz.setContentsMargins(0, 0, 0, 0)
        centro = lambda: self.ct_tela.rect().center()
        for rot, fn in (("Zoom +", lambda: self.ct_tela.zoom_em(centro(), 1.5)), ("Zoom −", lambda: self.ct_tela.zoom_em(centro(), 1 / 1.5)), ("Ajustar à tela", self.ct_tela.ajustar)):
            hz.addWidget(self._botao(rot, fn, principal=False))
        hz.addStretch(1)
        h.addWidget(self.ct_modo, 1)
        w = self._coluna(barra, zoom, self.ct_dica, self.ct_tela)
        for tecla, fn in (("Ctrl+V", self._ct_colar), ("Ctrl+Z", self.ct_tela.desfazer)):         # só vale com o foco dentro desta página: não rouba o Ctrl+V dos campos de outras
            QShortcut(QKeySequence(tecla), w, activated=fn, context=Qt.WidgetWithChildrenShortcut)
        acao = self._linha_acao(self._botao("Salvar imagem censurada", self._ct_salvar),
                                "Tarja preta é a única que não dá para desfazer: borrar e pixelar de texto pequeno podem deixar pistas. O original NÃO é alterado; "
                                "a cópia sai em PNG novo, sem metadados. Lembre que o print original ainda tem os dados: apague-o se não precisar mais.")
        self._anexar(acao, self._botao("Copiar", self._ct_copiar, principal=False))
        self.pilha.addWidget(J.Pagina("Censurar print", "Cobre senhas, chaves, e-mails e nomes de um print antes de você compartilhar.", w, rodape=acao, icone="cadeado"))

    def _ct_atualizar(self):
        t = self.ct_tela
        if t.sel is not None:                                       # a lista de modos mostra o modo da área selecionada
            self.ct_modo.blockSignals(True)
            self.ct_modo.setCurrentIndex(max(0, self.ct_modo.findData(t.itens[t.sel][1])))
            self.ct_modo.blockSignals(False)
        n = len(self.ct_tela.itens)
        self.ct_dica.setText((f"{n} área(s). " + ("Área selecionada: arraste para mover, puxe os quadradinhos para mudar o tamanho, setas ajustam 1 px, Delete apaga. O modo da lista vale para ela."
                                                  if self.ct_tela.sel is not None else "Clique numa área para mover ou redimensionar; arraste no vazio para cobrir mais; Shift+arrastar cria por cima de outra. Ctrl+roda dá zoom; botão direito arrasta a imagem."))
                             if self.ct_tela.img is not None else "Abra uma imagem ou cole um print, depois arraste o mouse sobre o que precisa sumir.")

    def _ct_carregar(self, img, origem):
        self.ct_origem = origem
        self.ct_tela.definir(img)

    def _ct_abrir(self):
        from PySide6.QtWidgets import QFileDialog
        p, _ = QFileDialog.getOpenFileName(self, "Escolha o print", self.ct_origem or str(Path.home()), "Imagens (*.png *.jpg *.jpeg *.bmp *.webp *.gif)")
        if p:
            self._ct_abrir_caminho(p)

    def _ct_abrir_caminho(self, p):
        from PySide6.QtGui import QImage
        img = QImage(p)
        if img.isNull():
            return self._status("Não consegui abrir essa imagem.", "erro")
        self._ct_carregar(img, p)

    def _ct_colar(self):
        from PySide6.QtGui import QGuiApplication
        img = QGuiApplication.clipboard().image()
        if img.isNull():
            return self._status("Não há imagem copiada. Tire um print (Win+Shift+S) e cole aqui.", "erro")
        self._ct_carregar(img, None)

    def _ct_final(self):
        if self.ct_tela.img is None:
            self._status("Abra ou cole uma imagem primeiro.", "erro")
        elif not self.ct_tela.itens:
            self._status("Nenhuma área marcada ainda: arraste o mouse sobre o que deve sumir.", "erro")
        else:
            return self.ct_tela.resultado()

    def _ct_salvar(self):
        img = self._ct_final()
        if img is None:
            return
        try:
            destino = censurar.salvar(img, self.ct_origem)
        except OSError as e:
            return self._status(str(e), "erro")
        self._status(f"Salvo sem mexer no original: {destino}", "ok")

    def _ct_copiar(self):
        from PySide6.QtGui import QGuiApplication
        img = self._ct_final()
        if img is not None:
            QGuiApplication.clipboard().setImage(img)
            self._status("Imagem censurada copiada. É só colar onde quiser.", "ok")

    @staticmethod
    def _coluna(*partes):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        for p in partes:
            v.addWidget(p)
        return w

    def _pasta_valida(self, seletor):
        p = seletor.pasta()
        if not os.path.isdir(p):
            self._marcar_erro(seletor.campo, "Escolha uma pasta que exista.")
            return None
        return p

    # ───────── Caçar segredos ─────────
    def _sg_procurar(self):
        if self._ocupado_msg():
            return
        pasta = self._pasta_valida(self.sg_pasta)
        if not pasta:
            return

        historico_git = self.sg_hist.isChecked()

        def fn(t):
            r = segredos.varrer(pasta, lambda: t.cancelada, t.prog)
            if historico_git:
                r += segredos.varrer_historico(pasta, lambda: t.cancelada, t.prog, atuais=r)
            r, escondidos = segredos.sem_ignorados(r)
            t.resultado = (r, escondidos)
            return (f"{len(r)} possível(is) segredo(s) encontrado(s)." if r else "Nada suspeito encontrado."), []

        def mostrar(res):
            r, escondidos = res or ([], 0)
            self.sg_tab.setRowCount(0)
            for a in r:
                i = self.sg_tab.rowCount()
                self.sg_tab.insertRow(i)
                cor = {"alta": VERMELHO, "média": AMARELO}.get(a["gravidade"])
                self.sg_tab.setItem(i, 0, _celula(a["gravidade"], cor, a["arquivo"]))
                self.sg_tab.item(i, 0).setData(Qt.UserRole + 1, a)                       # achado inteiro: usado por “Ignorar este”
                self.sg_tab.setItem(i, 1, _celula(a["tipo"]))
                self.sg_tab.setItem(i, 2, _celula(os.path.relpath(a["arquivo"], pasta)))
                self.sg_tab.item(i, 2).setToolTip(a["arquivo"])
                self.sg_tab.setItem(i, 3, _celula(a["linha"] or "—"))
                self.sg_tab.setItem(i, 4, _celula(a["trecho"] or "(arquivo inteiro)"))
                self.sg_tab.setItem(i, 5, _celula(a["nota"]))
            altas = sum(a["gravidade"] == "alta" for a in r)
            ign = f" ({escondidos} ignorado(s) escondido(s))" if escondidos else ""
            self.sg_resumo.setText(f"{len(r)} achado(s), {altas} de gravidade alta{ign}. Confira cada um: pode ser exemplo ou valor de teste." if r
                                   else f"Nada suspeito{ign}. Isso não garante que o projeto esteja limpo: só procuro os padrões mais comuns.")
        self._rodar(tarefas.Funcao(fn, mostrar), pasta)

    def _sg_ignorar(self):
        i = self.sg_tab.currentRow()
        a = self.sg_tab.item(i, 0).data(Qt.UserRole + 1) if i >= 0 else None
        if not a:
            return self._status("Clique numa linha da tabela para escolher qual achado ignorar.", "erro")
        segredos.ignorar(a)
        self.sg_tab.removeRow(i)
        self._status("Achado ignorado. Ele não volta nas próximas buscas (use “Esquecer ignorados” para desfazer).", "ok")

    def _sg_esquecer(self):
        n = segredos.esquecer_ignorados()
        self._status(f"{n} achado(s) ignorado(s) esquecido(s). Procure de novo para vê-los." if n else "Não havia achados ignorados.", "ok")

    # ───────── Painel Git ─────────
    def _gt_verificar(self):
        if self._ocupado_msg():
            return
        pasta = self._pasta_valida(self.gt_pasta)
        if not pasta:
            return

        rede = self.gt_rede.isChecked()

        def fn(t):
            repos = gitpainel.achar_repos(pasta, 4, lambda: t.cancelada)
            t.resultado = []
            for i, r in enumerate(repos):
                t.prog(f"{'Atualizando' if rede else 'Lendo'} {os.path.basename(r)}", i / max(1, len(repos)))
                if rede and (erro := gitpainel.atualizar(r)):
                    t.log.emit(f"{os.path.basename(r)}: não consegui buscar atualizações ({erro})")
                t.resultado.append(gitpainel.estado(r))
            return f"{len(repos)} repositório(s).", []

        def mostrar(rs):
            rs = rs or []
            self.gt_tab.setRowCount(0)
            for r in rs:
                i = self.gt_tab.rowCount()
                self.gt_tab.insertRow(i)
                sit = gitpainel.situacao(r)
                cor = VERDE if sit == "em dia" else (VERMELHO if r["erro"] or r["conflitos"] else AMARELO)
                self.gt_tab.setItem(i, 0, _celula(r["nome"], None, r["caminho"]))
                self.gt_tab.setItem(i, 1, _celula(r["branch"]))
                self.gt_tab.setItem(i, 2, _celula(r["erro"] or sit, cor))
                for c, k in ((3, "alterados"), (4, "novos"), (5, "ahead")):
                    self.gt_tab.setItem(i, c, _celula(r[k] or ""))
                self.gt_tab.setItem(i, 6, _celula(r["ultimo"]))
                self.gt_tab.setItem(i, 7, _celula(r["caminho"]))
            pend = sum(1 for r in rs if gitpainel.situacao(r) != "em dia")
            self.gt_resumo.setText(f"{len(rs)} repositório(s), {pend} com algo pendente." if rs else "Nenhum repositório Git encontrado nessa pasta.")
            self.gt_tab.sortItems(2)
        self._rodar(tarefas.Funcao(fn, mostrar), pasta)

    # ───────── Lixo de projetos ─────────
    def _lx_auto(self, forcar):
        """Procura sozinho ao escolher a pasta (botão Escolher…) ou ao terminar de digitar uma pasta nova."""
        p = self.lx_pasta.pasta()
        if self.tarefa or not os.path.isdir(p) or (not forcar and p == self.lx_ultima):
            return
        self._lx_procurar()

    def _lx_procurar(self):
        if self._ocupado_msg():
            return
        pasta, dias = self._pasta_valida(self.lx_pasta), self.lx_dias.value()
        if not pasta:
            return
        self.lx_ultima = self.lx_pasta.pasta()

        def fn(t):
            t.resultado = r = lixo_dev.procurar(pasta, dias, lambda: t.cancelada, t.prog)
            return f"{len(r)} pasta(s) recriável(is), {fmt(sum(i['bytes'] for i in r))}.", []

        def mostrar(r):
            r = r or []
            self.lx_tab.setRowCount(0)
            for it in r:
                i = self.lx_tab.rowCount()
                self.lx_tab.insertRow(i)
                c = _celula(it["rotulo"], None, it)
                c.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                c.setCheckState(Qt.Checked)
                self.lx_tab.setItem(i, 0, c)
                rel = os.path.relpath(it["caminho"], pasta)
                self.lx_tab.setItem(i, 1, _celula(rel))
                self.lx_tab.item(i, 1).setToolTip(os.path.normpath(it["caminho"]))
                self.lx_tab.setItem(i, 2, _celula(fmt(it["bytes"])))
                self.lx_tab.setItem(i, 3, _celula(it["recriar"]))
            self.lx_resumo.setText(f"{len(r)} pasta(s), {fmt(sum(i['bytes'] for i in r))} no total. Desmarque o que quiser manter." if r else "Nada para limpar com esse tempo de parada.")
        self._rodar(tarefas.Funcao(fn, mostrar), pasta)

    def _lx_apagar(self):
        if self._ocupado_msg():
            return
        itens = [self.lx_tab.item(i, 0).data(Qt.UserRole) for i in range(self.lx_tab.rowCount()) if self.lx_tab.item(i, 0).checkState() == Qt.Checked]
        if not itens:
            return self._status("Marque na tabela o que quer mandar para a Lixeira.", "erro")
        from .janela import confirmar
        if not confirmar(self, "Mandar para a Lixeira", f"Mandar {len(itens)} pasta(s) ({fmt(sum(i['bytes'] for i in itens))}) para a Lixeira?\n\n"
                         "Dá para restaurar pela Lixeira. Para usar o projeto de novo, recrie (npm install, pip install…).", "Mandar para a Lixeira", "Cancelar", False):
            return

        def fn(t):
            lib, feitos, probs = lixo_dev.apagar(itens, lambda: t.cancelada)
            for p in probs:
                t.log.emit(p)
            return f"{feitos} pasta(s) na Lixeira, {fmt(lib)} liberados." + (f" {len(probs)} problema(s): veja Detalhes." if probs else ""), []

        def depois(_r):
            for i in reversed(range(self.lx_tab.rowCount())):
                if not os.path.exists(self.lx_tab.item(i, 0).data(Qt.UserRole)["caminho"]):
                    self.lx_tab.removeRow(i)
        self._rodar(tarefas.Funcao(fn, depois), None)

    # ───────── Buscar nos arquivos ─────────
    def _bs_stats(self):
        n = buscar.estatisticas()
        self.bs_resumo.setText(f"Índice: {n['arquivos']} arquivo(s), {fmt(n['tamanho_db'])}." if n["arquivos"] else "O índice está vazio. Ele é montado sozinho quando você escolhe a pasta ou clica em Buscar.")

    def _bs_alvo(self):
        """Pasta válida OU arquivo existente que a pessoa apontou; None se nenhum dos dois."""
        p = self.bs_pasta.pasta()
        return p if os.path.isfile(p) else self._pasta_valida(self.bs_pasta)

    def _bs_auto(self, forcar):
        """Atualiza o índice sozinho ao escolher a pasta/arquivo (botão) ou ao terminar de digitar um caminho novo."""
        p = self.bs_pasta.pasta()
        if self.tarefa or not os.path.exists(p) or (not forcar and p == self.bs_ultima):
            return
        self._bs_indexar()

    def _bs_arquivo(self):
        from PySide6.QtWidgets import QFileDialog
        ext = " ".join("*" + e for e in sorted(extrair.SUPORTADAS))
        p, _ = QFileDialog.getOpenFileName(self, "Escolha o arquivo", self.bs_pasta.campo.text() or str(Path.home()), f"Arquivos que sei ler ({ext})")
        if p:
            self.bs_pasta.campo.setText(p)
            self._bs_auto(True)

    def _bs_indexar(self, depois_busca=None):
        """Índice incremental (só relê o que mudou). Se `depois_busca` vier, mostra a busca assim que terminar."""
        if self._ocupado_msg():
            return
        alvo = self._bs_alvo()
        if not alvo:
            return
        self.bs_ultima = self.bs_pasta.pasta()
        self._bs_pendente = depois_busca

        def fn(t):
            t.resultado = r = buscar.indexar(alvo, lambda: t.cancelada, t.prog)
            for e in r["erros"][:200]:
                t.log.emit(e)
            return (f"Índice atualizado: {r['novos']} novo(s), {r['atualizados']} alterado(s), {r['removidos']} removido(s), {r['iguais']} sem mudança."
                    + (f" {len(r['erros'])} sem leitura (veja Detalhes)." if r["erros"] else "")), []

        def depois(_r):
            self._bs_stats()
            q, self._bs_pendente = self._bs_pendente, None            # busca pedida durante a indexação também sai aqui
            self._bs_indexando = None
            if q:
                self._bs_mostrar(q)
        self._bs_indexando = tarefas.Funcao(fn, depois)
        self._rodar(self._bs_indexando, alvo if os.path.isdir(alvo) else os.path.dirname(alvo))

    def _bs_buscar(self):
        q = self.bs_busca.text().strip()
        if not q:
            return self._status("Digite o que procurar.", "erro")
        if self.tarefa is not None and self.tarefa is getattr(self, "_bs_indexando", None):
            self._bs_pendente = q                  # indexando agora (ex.: acabou de escolher a pasta): busca assim que terminar
            return self._status("Indexando… a busca sai sozinha quando terminar.")
        if self._ocupado_msg():
            return
        if self._bs_alvo():
            self._bs_indexar(q)                    # atualiza o índice e já mostra o resultado
        else:
            self._bs_mostrar(q)                    # sem pasta válida: busca no que já está indexado

    def _bs_mostrar(self, q):
        alvo = self.bs_pasta.pasta()
        escopo = alvo if os.path.exists(alvo) else None                     # sempre só dentro do que está escolhido; sem caminho válido, busca em tudo que está no índice
        try:
            achados = buscar.buscar(q, escopo)
        except ValueError as e:
            return self._status(str(e), "erro")
        multi = len(re.findall(r"\w+", q)) > 1
        exatos = [a for a in achados if a["exata"]]
        ocultos = 0
        if multi and exatos and not self.bs_soltas.isChecked():            # há frase exata: as de palavras soltas só em caso de pedir
            ocultos = len(achados) - len(exatos)
            achados = exatos
        raiz = (alvo if os.path.isdir(alvo) else os.path.dirname(alvo)) if escopo else None
        self.bs_tab.setRowCount(0)
        for a in achados:
            i = self.bs_tab.rowCount()
            self.bs_tab.insertRow(i)
            cam = os.path.normpath(a["caminho"])
            try:
                rel = os.path.relpath(cam, raiz) if raiz else cam
                rel = cam if rel.startswith("..") else rel
            except ValueError:                                              # outro disco (C: x D:)
                rel = cam
            self.bs_tab.setItem(i, 0, _celula(rel + (f"  (pág. {a['pagina']})" if a.get("pagina") else ""), None, a["caminho"]))        # sem repetir a pasta que já está escolhida lá em cima
            self.bs_tab.item(i, 0).setToolTip(cam)
            self.bs_tab.setItem(i, 1, _celula(a["trecho"]))
            self.bs_tab.setItem(i, 2, _celula("" if not multi else ("frase exata" if a["exata"] else "palavras soltas")))
        self.bs_resumo.setText((f"{len(achados)} arquivo(s) com “{q}”." + (" Mostrando os 300 melhores." if len(achados) >= 300 else "")
                                + (f" Há mais {ocultos} só com as palavras soltas (marque a opção acima para ver)." if ocultos else ""))
                               if achados else "Nada encontrado nos arquivos que sei ler (PDF, Word, Excel, PowerPoint, EPUB, texto, código).")

    def _bs_esquecer(self):
        if self._ocupado_msg():
            return
        from .janela import confirmar
        if confirmar(self, "Esquecer índice", "Apagar o índice de busca? Seus arquivos não são mexidos; só a lista de textos guardada.", "Apagar índice", "Cancelar", False):
            buscar.esquecer()
            self.bs_tab.setRowCount(0)
            self._bs_stats()
