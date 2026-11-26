"""Trabalhos em segundo plano (QThread) para a interface não travar. Um de cada vez; todos podem ser cancelados."""
import shutil
import threading
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from . import arquivos, baixador, duplicadas, legendador, midia
from .baixador import BaixadorErro
from .legendador import LegendadorErro

ArquivosErro = arquivos.TransferError
ERROS = (BaixadorErro, LegendadorErro, ArquivosErro, midia.Erro, ValueError, OSError)


class Tarefa(QThread):
    log = Signal(str)
    progresso = Signal(str, int)            # rótulo, 0-100
    pronto = Signal(bool, str, list)        # ok, mensagem, arquivos (str)
    pergunta_juntar = Signal(dict)          # vídeo longo: "juntar as partes agora?"
    pergunta_parte = Signal(dict)           # passo a passo: "processar a parte k?"
    pergunta_apagar = Signal(dict)          # depois de juntar: "apagar as partes usadas?"
    conflito = Signal(object)               # Fluxo: arquivo já existe no destino
    erro_arquivo = Signal(object)           # Fluxo: um arquivo falhou (tentar de novo / pular / cancelar)
    confirmar_exclusao = Signal(object)     # Fluxo: "excluir mesmo?"

    def __init__(self):
        super().__init__()
        self._ex, self._t, self._w, self.cancelada = None, None, None, False

    def registrar(self, ex):
        self._ex = ex
        if self.cancelada:                  # o cancelamento chegou antes de o motor existir
            ex.cancelar()

    def cancelar(self):
        self.cancelada = True
        if self._ex:
            self._ex.cancelar()
        if self._t:
            self._t.cancelar()
        if self._w:
            self._w.cancel()

    def encerrar(self, espera=10000):
        """Para o trabalho e espera a thread acabar (ao fechar a janela). Devolve False se ela não parou (o legendador só
        confere o cancelamento entre as etapas; quem chama então encerra o programa à força)."""
        self.cancelar()
        if not self.wait(espera) and self._ex:
            self._ex.matar()
            self.wait(5000)
        return not self.isRunning()

    # respostas às perguntas do legendador (chamadas pela janela, na thread da interface)
    def responder(self, sim):
        self._t and self._t.responder(sim)

    def responder_parte(self, resposta):
        self._t and self._t.responder_parte(resposta)

    def responder_arquivos(self, resposta):          # conflito de nome, erro de arquivo, confirmação de exclusão
        self._w and self._w.provide_answer(resposta)

    def executar(self):                     # devolve (mensagem, [arquivos])
        raise NotImplementedError

    def run(self):
        try:
            msg, arquivos = self.executar()
            self.pronto.emit(True, msg, [str(a) for a in arquivos])
        except legendador.Cancelado:
            self.pronto.emit(False, "Cancelado.", [])
        except ERROS as e:
            self.pronto.emit(False, baixador.limpar(e, 600), [])
        except Exception as e:              # inesperado: mensagem curta, sem a pilha inteira
            self.pronto.emit(False, f"Erro inesperado ({type(e).__name__}): {e}", [])

    # eventos do motor de download -> sinais
    def _ev_baixar(self, rotulo="Baixando"):
        def f(ev):
            k = ev.get("event")
            if k == "info":
                self.log.emit(f"Encontrei: {str(ev.get('title', ''))[:120]}")
            elif k == "progress" and isinstance(ev.get("percent"), (int, float)):
                self.progresso.emit(rotulo, int(max(0, min(100, ev["percent"]))))
        return f

    def _legendar(self, arquivos, ui, saida, prefixo=""):
        """Roda o legendador (gui.Trabalho, que é só uma QThread: chamo o run() dele nesta mesma thread) para
        `arquivos` e devolve os arquivos novos da pasta de saída. Levanta LegendadorErro se algo falhou ou foi cancelado."""
        t0 = time.time() - 2
        t = self._t = legendador.G.Trabalho([(str(a), None) for a in arquivos], legendador.argumentos(ui, saida))
        est = {"i": 1, "n": len(arquivos), "fim": ([], [], False)}

        def etapa(rotulo, frac):
            pct = ((est["i"] - 1) + frac) / est["n"]
            self.progresso.emit(f"{prefixo}[{est['i']}/{est['n']}] {rotulo}", int(max(0, min(100, pct * 100))))

        def arquivo(i, n, nome):
            est["i"], est["n"] = i, n

        # funções comuns (não métodos de QObject): o Qt as chama na thread que emite, e daqui os sinais da Tarefa
        # levam tudo para a thread da interface
        t.log.connect(lambda s: self.log.emit(s))
        t.etapa.connect(etapa)
        t.arquivo.connect(arquivo)
        t.terminou.connect(lambda ok, falhas, canc: est.update(fim=(ok, falhas, canc)))
        t.pergunta_juntar.connect(lambda d: self.pergunta_juntar.emit(d))
        t.pergunta_parte.connect(lambda d: self.pergunta_parte.emit(d))
        t.pergunta_apagar.connect(lambda d: self.pergunta_apagar.emit(d))
        if self.cancelada:
            t.cancelar()
        t.run()
        ok, falhas, cancelado = est["fim"]
        if cancelado or self.cancelada:
            raise legendador.Cancelado()
        if falhas:
            raise LegendadorErro(" | ".join(falhas))
        novos = [p for p in Path(saida).rglob("*") if p.is_file() and p.stat().st_mtime >= t0]
        return sorted(novos)[:200]


def _lista(x):
    return [x] if isinstance(x, (str, Path)) else list(x)


class _Lote:
    """Resultado de um lote: o que deu certo, o que falhou. Falhar em um item não para os outros."""
    def __init__(self):
        self.ok, self.falhas, self.arquivos = 0, [], []

    def resumo(self, total, o_que):
        txt = f"{o_que}: {self.ok} de {total}"
        return txt + (". Falharam: " + " | ".join(self.falhas) if self.falhas else "")


class Baixar(Tarefa):
    def __init__(self, url, pasta, formato, qualidade):          # `url`: um link ou uma lista de links
        super().__init__()
        self.args = (_lista(url), pasta, formato, qualidade)

    def executar(self):
        urls, pasta, formato, qualidade = self.args
        if len(urls) == 1:
            arq = baixador.baixar(urls[0], pasta, formato, qualidade, self._ev_baixar(), self.registrar)
            return f"Baixado: {arq}", [arq]
        lote = _Lote()
        for i, u in enumerate(urls, 1):
            if self.cancelada:
                raise legendador.Cancelado()
            self.log.emit(f"[{i}/{len(urls)}] {u}")
            try:
                lote.arquivos.append(baixador.baixar(u, pasta, formato, qualidade, self._ev_baixar(f"[{i}/{len(urls)}] Baixando"), self.registrar))
                lote.ok += 1
            except BaixadorErro as e:
                if self.cancelada:
                    raise legendador.Cancelado() from None
                lote.falhas.append(f"{u} ({baixador.limpar(e, 160)})")
                self.log.emit(f"Falhou: {u}\n  {baixador.limpar(e, 300)}")
        if not lote.ok:
            raise BaixadorErro("Nenhum link foi baixado. " + " | ".join(lote.falhas))
        return lote.resumo(len(urls), "Baixados"), lote.arquivos


def _duracao(arq):
    for ff in (baixador.FFPROBE, shutil.which("ffprobe")):
        if ff and Path(ff).exists():
            d = baixador.verificacao.duracao_ffprobe(Path(ff), Path(arq))
            if d:
                return d
    return None


class _Legendando(Tarefa):
    """Base de quem legenda: _legendar_um() legenda UM arquivo e, se pedido, apaga o original sem legenda com segurança."""

    def _apagar_original(self, original, novos, ui):
        """Só apaga se: modo Legendar + opção ligada + existe OUTRO vídeo novo, com tamanho > 0 e a mesma duração (±2 s) do original.
        Qualquer dúvida mantém o original. Devolve True se apagou."""
        if not ui.get("apagar_original") or ui.get("modo") != "legendar":
            return False
        o = Path(original)
        try:
            vids = [Path(n) for n in novos if Path(n).suffix.lower() in legendador.G.EXT_VIDEO and Path(n).resolve() != o.resolve() and Path(n).stat().st_size > 0]
        except OSError:
            vids = []
        if not vids:
            self.log.emit(f"Mantive {o.name}: não achei o vídeo legendado novo.")
            return False
        d0, d1 = _duracao(o), _duracao(vids[0])
        if not d0 or not d1 or abs(d0 - d1) > 2.0:
            self.log.emit(f"Mantive {o.name}: não consegui confirmar que o vídeo legendado ({vids[0].name}) tem a mesma duração.")
            return False
        try:
            o.unlink()
        except OSError as e:
            self.log.emit(f"Mantive {o.name}: não deu para apagar ({e}).")
            return False
        self.log.emit(f"Apaguei o vídeo sem legenda: {o.name}")
        return True

    def _legendar_um(self, arquivo, ui, saida, prefixo=""):
        arqs = self._legendar([arquivo], ui, saida, prefixo)
        apagou = self._apagar_original(arquivo, arqs, ui)
        return arqs, apagou


class Legendar(_Legendando):
    def __init__(self, arquivo, saida, ui):                       # `arquivo`: um caminho ou uma lista
        super().__init__()
        self.arquivos, self.saida, self.ui = _lista(arquivo), saida, ui

    def executar(self):
        n = len(self.arquivos)
        if n == 1 and not self.ui.get("apagar_original"):
            arqs = self._legendar(self.arquivos, self.ui, self.saida)
            return f"Pronto: {len(arqs)} arquivo(s) em {self.saida}", arqs
        lote, apagados = _Lote(), 0
        for i, f in enumerate(self.arquivos, 1):
            if self.cancelada:
                raise legendador.Cancelado()
            self.log.emit(f"[{i}/{n}] {f}")
            try:
                arqs, apagou = self._legendar_um(f, self.ui, self.saida, f"({i}/{n}) " if n > 1 else "")
            except LegendadorErro as e:
                if self.cancelada:
                    raise legendador.Cancelado() from None
                lote.falhas.append(f"{Path(f).name} ({baixador.limpar(e, 160)})")
                self.log.emit(f"Falhou: {f}\n  {baixador.limpar(e, 300)}")
                continue
            lote.ok += 1
            apagados += apagou
            lote.arquivos += [a for a in arqs if a not in lote.arquivos]
        if not lote.ok:
            raise LegendadorErro(" | ".join(lote.falhas))
        msg = lote.resumo(n, "Prontos") if n > 1 else f"Pronto: {len(lote.arquivos)} arquivo(s) em {self.saida}"
        return msg + (f". Apagados (sem legenda): {apagados}" if apagados else ""), lote.arquivos


class LinkParaLegenda(_Legendando):
    """Pipeline: baixa o(s) link(s) para a pasta de saída e em seguida legenda/transcreve/dubla cada arquivo baixado."""

    def __init__(self, url, pasta, formato, qualidade, ui):      # `url`: um link ou uma lista
        super().__init__()
        self.urls, self.pasta, self.formato, self.qualidade, self.ui = _lista(url), pasta, formato, qualidade, ui

    def executar(self):
        legendador.argumentos(self.ui, self.pasta)           # opções erradas falham ANTES de gastar o download
        n, lote, apagados, n_arqs = len(self.urls), _Lote(), 0, 0
        for i, url in enumerate(self.urls, 1):
            if self.cancelada:
                raise legendador.Cancelado()
            pre = f"({i}/{n}) " if n > 1 else ""
            self.log.emit(f"{pre}Etapa 1 de 2: baixando o vídeo")
            try:
                video = baixador.baixar(url, self.pasta, self.formato, self.qualidade, self._ev_baixar(pre + "1/2 Baixando"), self.registrar)
            except BaixadorErro as e:
                if self.cancelada or n == 1:
                    raise
                lote.falhas.append(f"{url} ({baixador.limpar(e, 160)})")
                self.log.emit(f"Falhou: {url}\n  {baixador.limpar(e, 300)}")
                continue
            if self.cancelada:
                raise BaixadorErro("Cancelado depois do download. O vídeo baixado ficou em " + str(video))
            self.log.emit(f"Vídeo salvo em {video}\nEtapa 2 de 2: {self.ui['modo']}")
            try:
                arqs, apagou = self._legendar_um(video, self.ui, self.pasta, pre + "2/2 ")
            except LegendadorErro as e:
                if self.cancelada or n == 1:
                    raise
                lote.falhas.append(f"{url} (baixou, mas não legendou: {baixador.limpar(e, 160)})")
                self.log.emit(f"Falhou ao legendar {video}\n  {baixador.limpar(e, 300)}")
                lote.arquivos.append(video)
                continue
            lote.ok += 1
            apagados += apagou
            n_arqs = len(arqs) - apagou
            lote.arquivos += ([] if apagou else [video]) + [a for a in arqs if a != video and a not in lote.arquivos]
        if not lote.ok:
            raise BaixadorErro("Nenhum link foi processado. " + " | ".join(lote.falhas))
        extra = f" Vídeos sem legenda apagados: {apagados}." if apagados else ""
        if n == 1:
            return (f"Pronto: vídeo + {n_arqs} arquivo(s) em {self.pasta}" if not apagados else f"Pronto: {n_arqs} arquivo(s) em {self.pasta}.{extra}"), lote.arquivos
        return lote.resumo(n, "Processados") + "." + extra, lote.arquivos


class InstalarBaixador(Tarefa):
    def executar(self):
        baixador.instalar(lambda m: self.log.emit(baixador.limpar(m)), lambda: self.cancelada)
        return "Baixador de vídeos instalado (hash conferido).", []


class InstalarModelos(Tarefa):
    def __init__(self, modelo, idioma):
        super().__init__()
        self.modelo, self.idioma = modelo, idioma

    def executar(self):
        legendador.instalar(self.modelo, self.idioma, self.log.emit, lambda: self.cancelada)
        return "Modelos instalados.", []


class Arquivos(Tarefa):
    """Copiar, mover ou excluir (habilidade Fluxo). O worker original roda nesta thread; ele pergunta e espera a resposta."""

    def __init__(self, modo, origens, destino=None, verificar=True):
        super().__init__()
        self.modo, self.origens, self.destino, self.verificar = arquivos.Mode(modo), list(origens), destino, verificar
        self.detalhes = ""

    def executar(self):
        w = self._w = arquivos.TransferWorker(self.modo, self.origens, self.destino, self.verificar)
        res = []
        w.progress.connect(lambda p: self.progresso.emit(arquivos.texto_progresso(p, self.modo), int(p.fraction * 100)))
        w.conflict_asked.connect(lambda i: self.conflito.emit(i))
        w.error_asked.connect(lambda i: self.erro_arquivo.emit(i))
        w.delete_asked.connect(lambda i: self.confirmar_exclusao.emit(i))
        w.finished.connect(res.append)
        if self.cancelada:
            w.cancel()
        w.run()
        r = res[0]
        self.detalhes = arquivos.detalhes(r)
        if self.detalhes:
            self.log.emit(self.detalhes)
        if r.fatal:
            raise ArquivosErro(r.fatal)
        if r.cancelled:
            raise legendador.Cancelado()
        return arquivos.resumo(r), []


class Analise(QThread):
    """Só LÊ: diz o que uma exclusão removeria (nunca apaga). `token` descarta respostas antigas."""
    resultado = Signal(int, object, str)

    def __init__(self, caminhos, token):
        super().__init__()
        self.cancelar_ev = threading.Event()
        self._w = arquivos.ScanWorker(caminhos, token, self.cancelar_ev)

    def run(self):
        self._w.result.connect(lambda t, s, m: self.resultado.emit(t, s, m))
        self._w.run()

    def cancelar(self):
        self.cancelar_ev.set()


class Duplicadas(Tarefa):
    """Procura arquivos idênticos (só lê). O resultado fica em `self.resultado` para a janela ler em `_fim`."""

    def __init__(self, raiz, subpastas=True, nomes=True):
        super().__init__()
        self.raiz, self.subpastas, self.nomes, self.resultado = raiz, subpastas, nomes, None

    def executar(self):
        try:
            self.resultado = r = duplicadas.procurar(self.raiz, lambda: self.cancelada,
                                                     lambda t, f: self.progresso.emit(t, int(f * 100)), self.subpastas, self.nomes)
        except duplicadas.Cancelado:
            raise legendador.Cancelado()
        for e in r.erros[:50]:
            self.log.emit(e)
        sobra = sum(g.sobra for g in r.grupos)
        return (f"{len(r.grupos)} grupos de arquivos repetidos; {arquivos.E.format_size(sobra)} de cópias exatas "
                f"({r.varridos} arquivos examinados)." if r.grupos else f"Nenhum arquivo repetido entre {r.varridos} examinados."), []


class RemoverDuplicadas(Tarefa):
    def __init__(self, grupos, marcados, modo, raiz):
        super().__init__()
        self.grupos, self.marcados, self.modo, self.raiz, self.resultado = grupos, set(marcados), modo, raiz, None

    def executar(self):
        self.resultado = r = duplicadas.remover(self.grupos, self.marcados, self.modo, self.raiz, lambda: self.cancelada,
                                                lambda t, f: self.progresso.emit(t, int(f * 100)))
        for p, motivo in r.falhas:
            self.log.emit(f"Não foi possível: {p} ({motivo})")
        if r.cancelado:
            self.log.emit(f"Cancelado depois de {len(r.feitos)} arquivo(s).")
            raise legendador.Cancelado()
        quem = "movidos para a quarentena" if self.modo == "quarentena" else "excluídos"
        msg = f"{arquivos.plural(len(r.feitos), 'arquivo', 'arquivos')} {quem} ({arquivos.E.format_size(r.liberado)})"
        if r.pasta and r.feitos:
            msg += f" em {r.pasta}"
        if r.falhas:
            msg += f". {len(r.falhas)} falharam (veja Detalhes)"
        if r.falhas and not r.feitos:
            raise ArquivosErro(msg)
        return msg + ".", []


class Funcao(Tarefa):
    """Roda `fn(tarefa) -> (mensagem, [arquivos])` em segundo plano. `fn` consulta `tarefa.cancelada`, chama `tarefa.prog(texto, 0..1)`
    e pode guardar algo em `tarefa.resultado`; `ao_fim(resultado)` é chamado pela janela quando acaba bem."""

    def __init__(self, fn, ao_fim=None):
        super().__init__()
        self.fn, self.ao_fim, self.resultado = fn, ao_fim, None

    def prog(self, texto, frac):
        self.progresso.emit(texto, -1 if frac < 0 else int(min(1.0, frac) * 100))        # frac < 0: sem porcentagem (barra "ocupada")

    def executar(self):
        try:
            return self.fn(self)
        except duplicadas.Cancelado:
            raise legendador.Cancelado()
