"""Páginas: Organizar pasta, Histórico e desfazer, Bateria — e o bloco de tarefas agendadas da Inicialização.
Mixin da Janela, como paginas_extra.py."""
import os
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QCheckBox, QGroupBox, QLabel, QTableWidgetItem, QVBoxLayout, QWidget

from . import historico, manutencao, organizar, tarefas, vazios
from .paginas_extra import fmt

LIMITE_PREVIA = 2000


def _dica(texto):
    d = QLabel(texto)
    d.setObjectName("dica")
    d.setWordWrap(True)
    return d


class PaginasArrumar:
    def _pag_arrumar(self):
        from . import janela as J
        # 30 · Organizar pasta
        down = Path.home() / "Downloads"
        self.og_pasta = J.SeletorPasta("Pasta para organizar", down if down.is_dir() else Path.home())
        self.og_modo = J.combo([("Por tipo (Vídeos, Imagens, Documentos…)", "tipo"), ("Por mês (2026-11)", "data"), ("Por tipo e depois por mês", "tipo+data")])
        self._limpar_erro_ao_editar(self.og_pasta.campo)
        self.og_plano = None
        for s in (self.og_pasta.campo.textChanged, self.og_modo.currentIndexChanged):
            s.connect(lambda *_: self._og_zerar())
        self.og_resumo = _dica("Clique em “Ver a prévia”. Nada é movido antes de você confirmar.")
        self.og_tab = self._tabela(["Arquivo", "Vai para"], {0, 1})
        g = self._grupo("Pasta", [("Pasta", self.og_pasta), ("Organizar", self.og_modo)])
        g.layout().addRow("", self.og_resumo)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(g)
        v.addWidget(self.og_tab)
        acao = self._linha_acao(self._botao("Ver a prévia", self._og_previa, principal=False),
                                "Só mexe nos arquivos soltos da pasta (subpastas ficam como estão). Downloads em andamento são ignorados. "
                                "Nunca sobrescreve e dá para desfazer em “Histórico e desfazer”.")
        self._anexar(acao, self._botao("Organizar", self._og_aplicar))
        self.pilha.addWidget(J.Pagina("Organizar pasta", "Arruma uma pasta bagunçada (como Downloads) em subpastas, com prévia e desfazer.", w, rodape=acao, icone="organizar"))
        # 31 · Histórico
        self.hi_tab = self._tabela(["Quando", "Tipo", "O que foi", "Arquivos", "Situação"], {2})
        r = QGroupBox("Últimas operações")
        rv = QVBoxLayout(r)
        rv.addWidget(_dica("Aqui ficam as operações que mudam nomes ou lugares de arquivos (renomear em lote, organizar pasta). Elas continuam aqui depois de fechar o programa. "
                           "Desfazer devolve cada arquivo ao lugar de antes; se algum sumiu ou o lugar antigo foi ocupado, ele é pulado e avisado — nada é sobrescrito."))
        rv.addWidget(self._botao("Atualizar", self._hi_listar, principal=False))
        rv.addWidget(self.hi_tab)
        acao = self._linha_acao(self._botao("Desfazer a selecionada", self._hi_desfazer), "Escolha uma operação ainda não desfeita.")
        self.pilha.addWidget(J.Pagina("Histórico e desfazer", "Veja o que o programa mexeu e volte atrás, mesmo depois de fechar e abrir de novo.", r, rodape=acao, icone="fila"))
        # 32 · Bateria
        self.bt_txt = _dica("Clique em “Gerar relatório”.")
        g = self._grupo("Bateria", [])
        g.layout().addRow(self.bt_txt)
        acao = self._linha_acao(self._botao("Gerar relatório", self._bt_gerar), "Só lê. Usa o powercfg do Windows e salva o relatório (HTML) em Documentos. Em PC sem bateria, avisa.")
        self.pilha.addWidget(J.Pagina("Bateria", "Mostra quanto da capacidade original sua bateria ainda tem.", g, rodape=acao, icone="bateria"))

        # 33 · Limpar vazios
        self.vz_pasta = J.SeletorPasta("Pasta para procurar", Path.home() / "Downloads" if (Path.home() / "Downloads").is_dir() else Path.home())
        self._limpar_erro_ao_editar(self.vz_pasta.campo)
        self.vz_tipos = {k: QCheckBox(t) for k, t in (("pastas", "Pastas vazias"), ("arquivos", "Arquivos de 0 bytes"), ("atalhos", "Atalhos quebrados (o destino não existe mais)"))}
        g = self._grupo("Onde procurar", [("Pasta", self.vz_pasta)])
        for c in self.vz_tipos.values():
            c.setChecked(True)
            g.layout().addRow("", c)
        self.vz_resumo = _dica("Clique em “Procurar”. A busca só lê; nada é apagado antes de você marcar e confirmar.")
        self.vz_tab = self._tabela(["Tipo", "Caminho"], {1})
        self.vz_tab.itemChanged.connect(lambda *_: None)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(g)
        v.addWidget(self.vz_resumo)
        v.addWidget(self.vz_tab)
        acao = self._linha_acao(self._botao("Procurar", self._vz_procurar, principal=False),
                                "Ignora .git, node_modules, .venv, nomes que começam com ponto e arquivos como __init__.py. Atalhos de rede ou da loja nunca são marcados. "
                                "Apagar não vai para a Lixeira e não tem desfazer: por isso tudo vem desmarcado.")
        self._anexar(acao, self._botao("Apagar marcados", self._vz_apagar))
        self.pilha.addWidget(J.Pagina("Limpar vazios", "Acha pastas vazias, arquivos de 0 bytes e atalhos quebrados para você apagar.", w, rodape=acao, icone="lixeira"))

    # ───────── Limpar vazios ─────────
    def _vz_procurar(self):
        if self._ocupado_msg():
            return
        tipos = [k for k, c in self.vz_tipos.items() if c.isChecked()]
        if not tipos:
            return self._status("Marque pelo menos um tipo.", "erro")
        pasta = self.vz_pasta.pasta()
        try:
            organizar.validar_pasta(pasta)
        except ValueError as e:
            return self._marcar_erro(self.vz_pasta.campo, str(e))

        def fn(t):
            t.resultado = r = vazios.procurar(pasta, lambda: t.cancelada, t.prog)
            n = sum(len(r[k]) for k in tipos)
            return f"{n} item(ns) encontrado(s).", []

        def mostrar(r):
            self.vz_tab.setRowCount(0)
            nomes = {"pastas": "Pasta vazia", "arquivos": "Arquivo 0 bytes", "atalhos": "Atalho quebrado"}
            for k in tipos:
                for p in (r or {}).get(k, []):
                    i = self.vz_tab.rowCount()
                    self.vz_tab.insertRow(i)
                    it = QTableWidgetItem(nomes[k])
                    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                    it.setCheckState(Qt.Unchecked)
                    it.setData(Qt.UserRole, (k, p))
                    self.vz_tab.setItem(i, 0, it)
                    self.vz_tab.setItem(i, 1, QTableWidgetItem(p))
            n = self.vz_tab.rowCount()
            self.vz_resumo.setText(f"{n} item(ns). Marque o que quer apagar (nada vem marcado)." if n else "Nada para limpar aqui.")
        self._rodar(tarefas.Funcao(fn, mostrar), pasta)

    def _vz_apagar(self):
        if self._ocupado_msg():
            return
        itens = [self.vz_tab.item(i, 0).data(Qt.UserRole) for i in range(self.vz_tab.rowCount()) if self.vz_tab.item(i, 0).checkState() == Qt.Checked]
        if not itens:
            return self._status("Marque na tabela o que quer apagar.", "erro")
        from .janela import confirmar
        if not confirmar(self, "Apagar", f"Apagar {len(itens)} item(ns) para sempre?\n\nNão vão para a Lixeira.", "Apagar", "Cancelar", False):
            return

        def fn(t):
            feitos, problemas = vazios.apagar(itens, lambda: t.cancelada, t.prog)
            for p in problemas[:100]:
                t.log.emit(p)
            if not feitos and problemas:
                raise ValueError(problemas[0])
            return f"{feitos} item(ns) apagado(s)." + (f" {len(problemas)} pulado(s): veja “Detalhes”." if problemas else ""), []
        self._rodar(tarefas.Funcao(fn, lambda _: self._vz_procurar()), None)

    # ───────── Organizar pasta ─────────
    def _og_zerar(self):
        self.og_plano = None
        self.og_tab.setRowCount(0)
        self.og_resumo.setText("Clique em “Ver a prévia”. Nada é movido antes de você confirmar.")

    def _og_previa(self):
        if self._ocupado_msg():
            return
        pasta = self.og_pasta.pasta()
        try:
            plano, ign = organizar.planejar(pasta, self.og_modo.currentData())
        except ValueError as e:
            return self._marcar_erro(self.og_pasta.campo, str(e))
        self.og_plano = (os.path.abspath(pasta), self.og_modo.currentData(), plano)
        self.og_tab.setRowCount(0)
        for a, b in plano[:LIMITE_PREVIA]:
            r = self.og_tab.rowCount()
            self.og_tab.insertRow(r)
            self.og_tab.setItem(r, 0, QTableWidgetItem(os.path.basename(a)))
            self.og_tab.setItem(r, 1, QTableWidgetItem(os.path.relpath(b, pasta)))
        extra = f" (mostrando os primeiros {LIMITE_PREVIA})" if len(plano) > LIMITE_PREVIA else ""
        self.og_resumo.setText(f"{len(plano)} arquivo(s) para mover{extra}; {ign} ignorado(s) (subpastas, downloads em andamento, ocultos)." if plano else
                               f"Nada para organizar aqui ({ign} item(ns) ignorado(s)).")

    def _og_aplicar(self):
        if self._ocupado_msg():
            return
        if not self.og_plano or not self.og_plano[2]:
            return self._status("Clique em “Ver a prévia” primeiro (e veja se há algo para mover).", "erro")
        pasta, modo, plano = self.og_plano
        from .janela import confirmar
        if not confirmar(self, "Organizar pasta", f"Mover {len(plano)} arquivo(s) de\n{pasta}\npara subpastas?\n\nDá para desfazer depois em “Histórico e desfazer”.", "Organizar", "Cancelar", True):
            return

        def fn(t):
            feitos, criadas, erros = organizar.aplicar(plano, t.prog, lambda: t.cancelada)
            historico.registrar("organizar", f"Organizar {pasta} ({modo})", feitos, criadas)
            for e in erros[:50]:
                t.log.emit(e)
            msg = f"{len(feitos)} arquivo(s) movido(s)." + (f" {len(erros)} problema(s): veja “Detalhes”." if erros else "")
            if not feitos and erros:
                raise ValueError(msg)
            return msg, []
        self._rodar(tarefas.Funcao(fn, lambda _: (self._og_zerar(), self._hi_listar())), pasta)

    # ───────── Histórico ─────────
    def _hi_listar(self):
        self.hi_tab.setRowCount(0)
        for o in historico.listar():
            r = self.hi_tab.rowCount()
            self.hi_tab.insertRow(r)
            sit = "Desfeita" if o["desfeito"] else "Pode desfazer"
            for c, txt in enumerate((o["quando"], o["tipo"].capitalize(), o["titulo"], str(o["total"]), sit)):
                it = QTableWidgetItem(txt)
                if o["desfeito"]:
                    it.setForeground(QColor("#8f8aa8"))
                self.hi_tab.setItem(r, c, it)
            self.hi_tab.item(r, 0).setData(Qt.UserRole, o)

    def _hi_desfazer(self):
        if self._ocupado_msg():
            return
        r = self.hi_tab.currentRow()
        if r < 0:
            return self._status("Escolha uma operação da tabela.", "erro")
        o = self.hi_tab.item(r, 0).data(Qt.UserRole)
        if o["desfeito"]:
            return self._status("Essa operação já foi desfeita.", "erro")
        from .janela import confirmar
        if not confirmar(self, "Desfazer", f"Desfazer “{o['titulo']}” ({o['total']} arquivo(s))?", "Desfazer", "Cancelar", True):
            return

        def fn(t):
            t.prog("Desfazendo…", -1)
            feitos, problemas = historico.desfazer(o["id"])
            for p in problemas[:100]:
                t.log.emit(p)
            if not feitos and problemas:
                raise ValueError(f"Nada foi desfeito. {problemas[0]}")
            return f"{feitos} arquivo(s) voltaram ao lugar." + (f" {len(problemas)} pulado(s): veja “Detalhes”." if problemas else ""), []
        self._rodar(tarefas.Funcao(fn, lambda _: self._hi_listar()), None)

    # ───────── Bateria ─────────
    def _bt_gerar(self):
        if self._ocupado_msg():
            return
        docs = Path.home() / "Documents"
        pasta = str(docs if docs.is_dir() else Path.home())

        def fn(t):
            t.prog("Gerando o relatório de bateria…", -1)
            arq, saude, txt = manutencao.bateria(pasta, lambda: t.cancelada)
            t.resultado = txt + f"\nRelatório completo: {arq}"
            return txt, [arq]
        self._rodar(tarefas.Funcao(fn, lambda txt: self.bt_txt.setText(txt or "")), pasta)

    # ───────── Inicialização: tarefas agendadas ─────────
    def _grupo_tarefas_inicio(self):
        self.ti_tab = self._tabela(["Tarefa", "Situação", "Comando"], {2})
        r = QGroupBox("Tarefas agendadas que rodam ao ligar ou entrar no Windows")
        rv = QVBoxLayout(r)
        rv.addWidget(_dica("Além da lista acima, alguns programas se escondem no Agendador de Tarefas. As da Microsoft não aparecem. Desativar não apaga: dá para ativar de novo. Pede a permissão de administrador."))
        rv.addWidget(self._botao("Atualizar tarefas agendadas", self._ti_listar, principal=False))
        rv.addWidget(self.ti_tab)
        rv.addWidget(self._botao("Ligar / desligar a tarefa selecionada", self._ti_mudar, principal=False))
        return r

    def _ti_listar(self):
        if self._ocupado_msg():
            return

        def fn(t):
            t.prog("Lendo o Agendador de Tarefas…", -1)
            t.resultado = lista = manutencao.tarefas_inicio(lambda: t.cancelada)
            return f"{len(lista)} tarefa(s) de inicialização.", []

        def mostrar(lista):
            self.ti_tab.setRowCount(0)
            for x in lista or []:
                r = self.ti_tab.rowCount()
                self.ti_tab.insertRow(r)
                for c, txt in enumerate((x["caminho"] + x["nome"], "Ativa" if x["ativo"] else "Desativada", x["comando"])):
                    it = QTableWidgetItem(txt)
                    if not x["ativo"]:
                        it.setForeground(QColor("#8f8aa8"))
                    self.ti_tab.setItem(r, c, it)
                self.ti_tab.item(r, 0).setData(Qt.UserRole, x)
        self._rodar(tarefas.Funcao(fn, mostrar), None)

    def _ti_mudar(self):
        if self._ocupado_msg():
            return
        r = self.ti_tab.currentRow()
        if r < 0:
            return self._status("Escolha uma tarefa da tabela.", "erro")
        x = self.ti_tab.item(r, 0).data(Qt.UserRole)
        self._adm("tarefa_inicio", {"nome": x["nome"], "caminho": x["caminho"], "ligar": not x["ativo"]}, lambda _: self._ti_listar())
