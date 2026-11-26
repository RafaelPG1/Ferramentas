"""Interface: clica, digita, redimensiona, arrasta, cancela e fecha a janela de verdade (QTest), com motores FALSOS."""
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QSettings, QTimer, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QLineEdit, QPushButton, QSpinBox, QWidget

from app import baixador, janela as J, legendador, tarefas

RAIZ = Path(__file__).resolve().parents[1]


def esperar(cond, limite=10):
    t0 = time.time()
    while not cond() and time.time() - t0 < limite:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()
    assert cond(), "demorou demais"


class ExFalso:                                   # imita a Execucao para o botão Cancelar
    def __init__(self):
        self.cancelado = False

    def cancelar(self):
        self.cancelado = True

    def matar(self):
        self.cancelado = True


ESTADO_OK = {"pacotes": [], "ffmpeg": True, "modelos": [{"id": "whisper", "nome": "Whisper", "mb": 484, "ok": True}]}


@pytest.fixture
def jan(qapp, monkeypatch, tmp_path):
    for nome in ("question", "warning", "information"):       # nenhum diálogo pode travar o teste
        monkeypatch.setattr(J.QMessageBox, nome, staticmethod(lambda *a, **k: J.QMessageBox.Yes))
    monkeypatch.setattr(J, "confirmar", lambda *a, **k: True)           # as confirmações não travam o teste
    monkeypatch.setattr(legendador, "estado", lambda m, i: ESTADO_OK)
    monkeypatch.setattr(legendador, "a_baixar", lambda ui: [])
    monkeypatch.setattr(baixador, "componentes", lambda: {k: "ok" for k in ("motor", "node", "ytdlp", "ffmpeg")})
    j = J.Janela(QSettings(str(tmp_path / "t.ini"), QSettings.IniFormat))
    j.pasta = tmp_path
    j.show()
    qapp.processEvents()
    yield j
    j.tarefa and j.tarefa.encerrar(3000)
    j.close()
    j.deleteLater()
    qapp.processEvents()


def baixar_falso(monkeypatch, tempo=0.0, falha=None, espera_cancelar=False):
    iniciou = threading.Event()

    def f(url, pasta, formato, qualidade, on_ev, registrar):
        ex = ExFalso()
        registrar(ex)
        iniciou.set()
        on_ev({"event": "info", "title": "Video X"})
        on_ev({"event": "progress", "percent": 40})
        while espera_cancelar and not ex.cancelado:
            time.sleep(0.01)
        if ex.cancelado:
            raise baixador.BaixadorErro("Cancelado. Nada foi salvo na pasta de destino.")
        time.sleep(tempo)
        if falha:
            raise baixador.BaixadorErro(falha)
        return Path(pasta) / "v.mp4"
    monkeypatch.setattr(baixador, "baixar", f)
    return iniciou


# ───────────── navegação ─────────────
def test_menu_so_com_areas_e_abas_das_ferramentas(jan):
    assert [jan.menu.item(p).text() for p in (18, 1, 4, 20, 36, 8, 3)] == ["Início", "Vídeo", "Arquivos", "Manutenção", "Dev", "Texto", "Sistema"] and jan.menu.count() == 7
    jan.menu.setCurrentRow(1)                                         # Vídeo: grupos Baixar | Legendar
    assert [b.text() for b in jan.abas.botoes] == ["Baixar", "Legendar", "Editar"]
    jan.abas.botoes[1].click()                                        # Legendar: mostra as 2 ferramentas dele
    assert jan.menu.currentRow() == 2 and [b.text() for b in jan.abas.botoes][3:] == ["Legendar arquivo", "Link → Legenda", "Ajustar legendas"]
    jan.abas.botoes[4].click()
    assert jan.pilha.currentIndex() == 0
    jan.menu.item(4).setSelected(True)
    jan.menu.setCurrentRow(4)                                         # Arquivos: Copiar/mover/excluir juntos, e Organizar
    assert [b.text() for b in jan.abas.botoes] == ["Copiar, mover e excluir", "Organizar", "Arrumar", "Buscar", "Copiar e mover", "Excluir", "Backup incremental"]
    jan.menu.setCurrentRow(3)                                         # Sistema: uma ferramenta só, sem abas
    assert jan.abas.isHidden() and jan.pilha.currentIndex() == 3
    QTest.mouseClick(jan.menu.viewport(), Qt.LeftButton, pos=jan.menu.visualItemRect(jan.menu.item(1)).center())
    assert jan.menu.currentRow() == 0                                 # volta na última ferramenta usada da área
    for i, pagina in enumerate(jan.menu.ordem[:6]):                   # Ctrl+1... seguem a ordem das páginas
        QTest.keyClick(jan, getattr(Qt, f"Key_{i + 1}"), Qt.ControlModifier)
        assert jan.pilha.currentIndex() == pagina and jan.menu.currentRow() == pagina


def test_instalacao_verifica_sozinha_e_mostra_estado(jan):
    jan.menu.setCurrentRow(3)
    esperar(lambda: "Tudo instalado" in jan.i_bx.text())
    assert "✔ Whisper" in jan.i_lg.text() and jan.i_bx.property("tipo") == "ok" and jan.i_pk.property("tipo") == "ok"
    assert jan.b_verificar.isEnabled()


def test_instalacao_mostra_o_que_falta(jan, monkeypatch):
    monkeypatch.setattr(baixador, "componentes", lambda: {"motor": "ok", "node": "ok", "ytdlp": "ausente", "ffmpeg": "ok"})
    monkeypatch.setattr(legendador, "estado", lambda m, i: {"pacotes": ["piper-tts"], "ffmpeg": False,
                                                             "modelos": [{"id": "nllb", "nome": "NLLB", "mb": 620, "ok": False}]})
    jan.menu.setCurrentRow(3)
    esperar(lambda: "yt-dlp" in jan.i_bx.text())
    assert "piper-tts" in jan.i_pk.text() and "FFmpeg" in jan.i_pk.text() and jan.i_pk.property("tipo") == "erro"
    assert "✖ NLLB" in jan.i_lg.text() and "620" in jan.i_lg.text()


def test_verificar_duas_vezes_seguidas_nao_quebra(jan):
    jan._verificar()
    jan._verificar()
    esperar(lambda: not jan._verificando)


# ───────────── campos por modo ─────────────
def test_campos_por_modo(jan):
    p = jan.l_painel

    def vis(w):
        return w.isVisibleTo(p)
    p.modo.setCurrentIndex(p.modo.findData("legendar"))
    assert vis(p.conteudo) and vis(p.tipo) and vis(p.b_estilo) and not vis(p.leg_dub) and not vis(p.voz) and not vis(p.chk_falantes)
    assert p.conteudo.currentData() == "traduzida" and p.conteudo.findData("ambas") < 0
    p.modo.setCurrentIndex(p.modo.findData("transcrever"))
    assert vis(p.chk_falantes) and not vis(p.tipo) and not vis(p.b_estilo) and p.conteudo.currentData() == "original"
    p.modo.setCurrentIndex(p.modo.findData("dublar"))
    assert vis(p.voz) and vis(p.vel_max) and vis(p.b_testar) and vis(p.leg_dub) and not vis(p.tipo) and p.conteudo.currentData() == "nenhuma"
    p.leg_dub.setCurrentIndex(p.leg_dub.findData("traduzida"))
    assert vis(p.tipo) and vis(p.b_estilo)
    p.tipo.setCurrentIndex(p.tipo.findData("solta"))
    assert not vis(p.b_estilo)


def test_modo_privado_trava_o_que_usa_internet(jan):
    p = jan.l_painel
    p.modo.setCurrentIndex(p.modo.findData("dublar"))
    p.chk_priv.setChecked(False)
    p.voz.setCurrentIndex(p.voz.findData("edge"))
    p.asr.setCurrentIndex(p.asr.findData("groq"))
    assert p.asr.isEnabled() and p.opcoes()["voz"] == "edge" and p.opcoes()["asr"] == "groq"
    p.chk_priv.setChecked(True)
    assert p.voz.currentData() == "piper" and p.asr.currentData() == "local" and not p.asr.isEnabled()
    assert not p.voz.model().item(p.voz.findData("edge")).isEnabled() and p.chk_offline.isEnabled()
    p.chk_priv.setChecked(False)
    assert not p.chk_offline.isChecked() and not p.chk_offline.isEnabled()


def test_modo_privado_dublagem_so_idiomas_com_voz(jan):
    p = jan.l_painel
    p.modo.setCurrentIndex(p.modo.findData("dublar"))
    codigos = [p.destino.itemData(i) for i in range(p.destino.count())]
    assert codigos and all(c in legendador.VOZES_PIPER for c in codigos)
    p.chk_priv.setChecked(False)
    assert p.destino.count() == len(J.IDIOMAS)


def test_aviso_da_chave_groq(jan, monkeypatch):
    p = jan.l_painel
    p.chk_priv.setChecked(False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    p.asr.setCurrentIndex(p.asr.findData("groq"))
    p._atualizar()
    assert p.aviso_asr.isVisibleTo(p) and "não está definida" in p.aviso_asr.text() and p.aviso_asr.property("tipo") == "erro"
    monkeypatch.setenv("GROQ_API_KEY", "segredo123")
    p._atualizar()
    assert "encontrada" in p.aviso_asr.text() and "segredo123" not in p.aviso_asr.text()


def test_groq_sem_chave_nao_inicia(jan, monkeypatch, tmp_path):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    jan.a_arquivo.setText(str(video))
    jan.a_pasta.campo.setText(str(tmp_path))
    jan.a_painel.chk_priv.setChecked(False)
    jan.a_painel.asr.setCurrentIndex(jan.a_painel.asr.findData("groq"))
    jan._iniciar_arquivo()
    assert jan.tarefa is None and "GROQ_API_KEY" in jan.rotulo.text() and jan.rotulo.property("tipo") == "erro"


def test_falantes_so_com_a_caixa_marcada(jan):
    p = jan.a_painel
    p.modo.setCurrentIndex(p.modo.findData("transcrever"))
    assert not p.n_falantes.isEnabled() and p.opcoes()["num_falantes"] == 0
    p.chk_falantes.setChecked(True)
    p.n_falantes.setValue(3)
    assert p.n_falantes.isEnabled() and p.opcoes()["falantes"] and p.opcoes()["num_falantes"] == 3
    p.modo.setCurrentIndex(p.modo.findData("legendar"))
    assert p.opcoes()["falantes"] is False                               # legendar ignora falantes


def test_videos_longos_opcoes_chegam_como_funcoes_lidas_na_hora(jan):
    p = jan.a_painel
    o = p.opcoes()
    assert o["parte_min"] == 60 and o["passo_a_passo"]() is False and o["juntar_auto"]() is False
    p.chk_passo.setChecked(True)
    p.chk_juntar.setChecked(True)
    assert o["passo_a_passo"]() is True and o["juntar_auto"]() is True     # mudar com o trabalho rodando vale na hora
    p.parte_min.setValue(0)
    assert p.opcoes()["parte_min"] == 0


def test_todas_as_opcoes_viram_argumentos_do_motor(jan, tmp_path):
    p = jan.a_painel
    p.modo.setCurrentIndex(p.modo.findData("dublar"))
    p.nomes.setText("Sung Jin-woo")
    p.chk_rapido.setChecked(True)
    p.chk_refazer.setChecked(True)
    p.chk_manter.setChecked(True)
    p.se_existir.setCurrentIndex(p.se_existir.findData("pular"))
    a = legendador.argumentos(p.opcoes(), tmp_path)
    assert a["nomes"] == "Sung Jin-woo" and a["rapido"] and a["refazer"] and a["manter_arquivos"] and a["se_existir"] == "pular"


def test_janela_de_estilo_abre_e_fecha(jan):
    d = legendador.G.EstiloLegendaDialog(jan, jan.l_painel.estilo, None)
    d.show()
    QApplication.processEvents()
    d.reject()
    d.deleteLater()


def test_janela_de_teste_de_voz_abre_com_o_painel_como_pai(jan, monkeypatch):
    monkeypatch.setattr(legendador.G.QDialog, "exec", lambda self: self.close() or 0)
    jan.l_painel._testar_voz()                                           # usa destino/genero/chk_priv do painel


def test_estilo_so_vale_para_legenda_gravada(jan):
    p = jan.l_painel
    p.tipo.setCurrentIndex(p.tipo.findData("solta"))
    assert not p.b_estilo.isEnabled()
    p.tipo.setCurrentIndex(p.tipo.findData("fixa"))
    assert p.b_estilo.isEnabled()


# ───────────── validação sem caixa de diálogo ─────────────
@pytest.mark.parametrize("pagina,campo,botao", [(0, "l_url", "_iniciar_link"), (1, "b_url", "_iniciar_baixar")])
def test_link_invalido_marca_o_campo_e_nao_inicia(jan, pagina, campo, botao):
    jan.menu.setCurrentRow(pagina)
    w = getattr(jan, campo)
    getattr(jan, botao)()
    assert w.property("erro") is True and jan.tarefa is None and jan.rotulo.property("tipo") == "erro"
    assert "link" in jan.rotulo.text().lower()
    QTest.keyClicks(w, "h")                                              # digitar limpa o erro
    assert w.property("erro") is False


def test_pasta_inexistente(jan, tmp_path):
    jan.b_url.setText("https://exemplo.com/v")
    jan.b_pasta.campo.setText(str(tmp_path / "nao_existe"))
    jan._iniciar_baixar()
    assert jan.b_pasta.campo.property("erro") is True and jan.tarefa is None and "não existe" in jan.rotulo.text()


def test_arquivo_inexistente_e_extensao_invalida(jan, tmp_path):
    jan.menu.setCurrentRow(2)
    jan.a_pasta.campo.setText(str(tmp_path))
    jan._iniciar_arquivo()
    assert jan.a_arquivo.property("erro") is True and jan.tarefa is None
    txt = tmp_path / "nota.txt"
    txt.write_text("oi")
    jan.a_arquivo.setText(str(txt))
    jan._iniciar_arquivo()
    assert jan.tarefa is None and "aceito" in jan.rotulo.text()


# ───────────── execução ─────────────
def test_baixar_sucesso_de_ponta_a_ponta(jan, monkeypatch, tmp_path):
    baixar_falso(monkeypatch, tempo=0.2)
    jan.menu.setCurrentRow(1)
    jan.b_pasta.campo.setText(str(tmp_path))
    jan.b_url.setText("https://exemplo.com/v")
    QTest.keyClick(jan.b_url, Qt.Key_Return)                             # Enter no campo inicia
    assert jan.tarefa is not None and not jan._botoes[0].isEnabled() and jan.b_cancelar.isEnabled()
    esperar(lambda: jan.tarefa is None)
    assert "Pronto" in jan.rotulo.text() and jan.rotulo.property("tipo") == "ok"
    assert jan.barra.maximum() == 100 and jan.barra.value() == 100
    assert "Encontrei: Video X" in jan.log.toPlainText() and "v.mp4" in jan.log.toPlainText()
    assert jan.b_abrir.isEnabled() and all(b.isEnabled() for b in jan._botoes if b is not jan.b_verificar) and not jan.b_cancelar.isEnabled()


def test_barra_ocupada_ate_o_primeiro_percentual(jan, monkeypatch, tmp_path):
    iniciou = baixar_falso(monkeypatch, espera_cancelar=True)
    jan.b_pasta.campo.setText(str(tmp_path))
    jan.b_url.setText("https://exemplo.com/v")
    jan._iniciar_baixar()
    assert jan.barra.maximum() == 0                                      # "ocupado" antes do 1º percentual
    esperar(lambda: jan.barra.maximum() == 100 and jan.barra.value() == 40)
    assert "40%" in jan.rotulo.text()
    jan._cancelar()
    esperar(lambda: jan.tarefa is None)


def test_falha_aparece_na_barra_de_status_sem_dialogo(jan, monkeypatch, tmp_path):
    baixar_falso(monkeypatch, falha="O site recusou o download (https://x.com/segredo?token=1).")
    jan.b_pasta.campo.setText(str(tmp_path))
    jan.b_url.setText("https://exemplo.com/v")
    jan._iniciar_baixar()
    esperar(lambda: jan.tarefa is None)
    assert jan.rotulo.property("tipo") == "erro" and "Falhou" in jan.rotulo.text()
    assert "segredo" not in jan.log.toPlainText() and "<link>" in jan.log.toPlainText()    # link nunca no log
    assert not jan.b_abrir.isEnabled() and jan.barra.value() == 0 and jan._botoes[0].isEnabled()


def test_cancelar_de_verdade(jan, monkeypatch, tmp_path):
    iniciou = baixar_falso(monkeypatch, espera_cancelar=True)
    jan.b_pasta.campo.setText(str(tmp_path))
    jan.b_url.setText("https://exemplo.com/v")
    jan._iniciar_baixar()
    esperar(iniciou.is_set)
    QTest.mouseClick(jan.b_cancelar, Qt.LeftButton)
    assert not jan.b_cancelar.isEnabled() and "Cancelando" in jan.rotulo.text()
    esperar(lambda: jan.tarefa is None)
    assert jan.rotulo.text() == "Cancelado." and jan.rotulo.property("tipo") == "" and jan._botoes[0].isEnabled()


def test_segundo_trabalho_enquanto_roda_e_recusado(jan, monkeypatch, tmp_path):
    iniciou = baixar_falso(monkeypatch, espera_cancelar=True)
    jan.b_pasta.campo.setText(str(tmp_path))
    jan.b_url.setText("https://exemplo.com/v")
    jan._iniciar_baixar()
    primeira = jan.tarefa
    esperar(iniciou.is_set)
    QTest.keyClick(jan.b_url, Qt.Key_Return)                             # Enter com trabalho rodando
    jan._iniciar_link()
    assert jan.tarefa is primeira and "andamento" in jan.rotulo.text()
    jan._cancelar()
    esperar(lambda: jan.tarefa is None)


def test_fechar_a_janela_com_trabalho_rodando(jan, monkeypatch, tmp_path):
    iniciou = baixar_falso(monkeypatch, espera_cancelar=True)
    jan.b_pasta.campo.setText(str(tmp_path))
    jan.b_url.setText("https://exemplo.com/v")
    jan._iniciar_baixar()
    esperar(iniciou.is_set)
    t = jan.tarefa
    assert jan.close()                                                   # (a pergunta "cancelar e sair?" respondida Sim)
    assert not t.isRunning()


def test_fechar_recusado_mantem_o_trabalho(jan, monkeypatch, tmp_path):
    iniciou = baixar_falso(monkeypatch, espera_cancelar=True)
    jan.b_pasta.campo.setText(str(tmp_path))
    jan.b_url.setText("https://exemplo.com/v")
    jan._iniciar_baixar()
    esperar(iniciou.is_set)
    monkeypatch.setattr(J, "confirmar", lambda *a, **k: False)
    assert not jan.close() and jan.tarefa is not None
    jan._cancelar()
    esperar(lambda: jan.tarefa is None)


def _legendar_falso(monkeypatch, chamadas):
    monkeypatch.setattr(tarefas.Tarefa, "_legendar", lambda self, arqs, ui, saida, prefixo="": chamadas.append((arqs, ui, saida))
                        or [Path(saida) / "a.srt"])


def test_online_pede_confirmacao_do_que_sai(jan, monkeypatch, tmp_path):
    chamadas, perguntas = [], []
    _legendar_falso(monkeypatch, chamadas)
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    jan.menu.setCurrentRow(2)
    jan.a_arquivo.setText(str(video))
    jan.a_pasta.campo.setText(str(tmp_path))
    jan.a_painel.chk_priv.setChecked(False)
    monkeypatch.setattr(J, "confirmar", lambda *a, **k: perguntas.append(a[2]) or False)
    jan._iniciar_arquivo()
    assert jan.tarefa is None and not chamadas and "Google" in perguntas[0]      # Não = nada acontece
    monkeypatch.setattr(J, "confirmar", lambda *a, **k: True)
    jan._iniciar_arquivo()
    esperar(lambda: jan.tarefa is None)
    assert chamadas[0][1]["privado"] is False and chamadas[0][0] == [str(video)]


def test_privado_nao_pergunta_sobre_internet_mas_avisa_download(jan, monkeypatch, tmp_path):
    chamadas, perguntas = [], []
    _legendar_falso(monkeypatch, chamadas)
    monkeypatch.setattr(legendador, "a_baixar", lambda ui: [{"nome": "Whisper small", "mb": 484}])
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    jan.a_arquivo.setText(str(video))
    jan.a_pasta.campo.setText(str(tmp_path))
    monkeypatch.setattr(J, "confirmar", lambda *a, **k: perguntas.append(a[2]) or True)
    jan._iniciar_arquivo()
    esperar(lambda: jan.tarefa is None)
    assert len(perguntas) == 1 and "484" in perguntas[0] and "Nenhum dado seu" in perguntas[0] and chamadas


def test_recusar_o_download_nao_inicia(jan, monkeypatch, tmp_path):
    chamadas = []
    _legendar_falso(monkeypatch, chamadas)
    monkeypatch.setattr(legendador, "a_baixar", lambda ui: [{"nome": "Whisper small", "mb": 484}])
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    jan.a_arquivo.setText(str(video))
    jan.a_pasta.campo.setText(str(tmp_path))
    monkeypatch.setattr(J, "confirmar", lambda *a, **k: False)
    jan._iniciar_arquivo()
    assert jan.tarefa is None and not chamadas


def test_pipeline_pela_interface(jan, monkeypatch, tmp_path):
    baixar_falso(monkeypatch)
    chamadas = []
    _legendar_falso(monkeypatch, chamadas)
    jan.l_pasta.campo.setText(str(tmp_path))
    jan.l_url.setText("https://exemplo.com/v")
    p = jan.l_painel
    p.modo.setCurrentIndex(p.modo.findData("transcrever"))
    QTest.mouseClick(jan._botoes[0], Qt.LeftButton)
    esperar(lambda: jan.tarefa is None)
    assert chamadas[0][1]["modo"] == "transcrever" and chamadas[0][0] == [tmp_path / "v.mp4"]
    assert "Pronto" in jan.rotulo.text() and jan.b_abrir.isEnabled()


def test_instalar_modelos_confirma_e_reverifica(jan, monkeypatch):
    estado = {"pacotes": [], "ffmpeg": True, "modelos": [{"id": "whisper", "nome": "Whisper small", "mb": 484, "ok": False}]}
    monkeypatch.setattr(legendador, "estado", lambda m, i: estado)
    feito = []
    monkeypatch.setattr(legendador, "instalar", lambda m, i, aviso, parar: feito.append((m, i)))
    jan._ja_verificou = True
    jan._instalar_modelos()
    esperar(lambda: jan.tarefa is None and feito)
    assert feito == [("small", "pt-BR")] and "Modelos instalados" in jan.rotulo.text()
    esperar(lambda: not jan._verificando)


def test_instalar_modelos_sem_nada_a_baixar(jan):
    jan._instalar_modelos()
    assert jan.tarefa is None and "tudo já está instalado" in jan.rotulo.text()


def test_instalar_modelos_com_pacote_faltando_orienta(jan, monkeypatch):
    monkeypatch.setattr(legendador, "estado", lambda m, i: {"pacotes": ["faster-whisper"], "ffmpeg": True, "modelos": []})
    jan._instalar_modelos()
    assert jan.tarefa is None and "--instalar" in jan.rotulo.text() and jan.rotulo.property("tipo") == "erro"


# ───────────── perguntas do vídeo longo ─────────────
def _clicar_no_modal(texto, tentativas=50):
    def f():
        w = QApplication.activeModalWidget()
        b = next((b for b in w.findChildren(QPushButton) if b.text().startswith(texto)), None) if w else None
        if b:
            b.click()
        elif tentativas:
            _clicar_no_modal(texto, tentativas - 1)
    QTimer.singleShot(100, f)


class Receptor:
    def __init__(self):
        self.r = []

    def responder_parte(self, v):
        self.r.append(("parte", v))

    def responder(self, v):
        self.r.append(("sim", v))


def test_pergunta_de_parte_devolve_cada_resposta(jan):
    info = {"k": 2, "n": 3, "video": "v.mp4", "minutos": 60, "pasta_cortes": "/c", "pasta_resultados": "/r", "prontas": [1, 2]}
    jan._perg.trabalho = rec = Receptor()
    for botao, esperado in (("Processar esta", "sim"), ("Pular", "pular"), ("Processar todas", "todas"), ("Só juntar", "juntar"), ("Parar", "parar")):
        _clicar_no_modal(botao)
        jan._perg.parte(info)
        assert rec.r[-1] == ("parte", esperado)


def test_pergunta_de_juntar_e_marcar_juntar_sempre(jan):
    jan._perg.trabalho = rec = Receptor()
    jan._perg.chk_juntar = jan.a_painel.chk_juntar
    _clicar_no_modal("Juntar agora")
    jan._perg.juntar({"n": 3, "video": "v.mp4", "pasta": "/p"})
    assert rec.r[-1] == ("sim", True)
    _clicar_no_modal("Não juntar")
    jan._perg.juntar({"n": 3, "video": "v.mp4", "pasta": "/p"})
    assert rec.r[-1] == ("sim", False)


def test_pergunta_de_apagar_padrao_e_manter(jan):
    jan._perg.trabalho = rec = Receptor()
    _clicar_no_modal("Apagar")
    jan._perg.apagar({"ks": [1, 2], "video": "v.mp4", "bytes": 5 * 1024 ** 2})
    assert rec.r[-1] == ("sim", True)
    _clicar_no_modal("Manter")
    jan._perg.apagar({"ks": [1, 2], "video": "v.mp4", "bytes": 5 * 1024 ** 2})
    assert rec.r[-1] == ("sim", False)


def test_pergunta_do_motor_chega_ate_a_janela_e_volta(jan, monkeypatch, tmp_path):
    """Caminho inteiro: thread do trabalho emite a pergunta -> caixa na janela -> resposta volta para a thread."""
    resposta = []

    def legendar(self, arqs, ui, saida, prefixo=""):
        trab = self._t = legendador.G.Trabalho([], {})
        trab.pergunta_parte.connect(lambda d: self.pergunta_parte.emit(d))
        trab.perguntar_parte({"k": 1, "n": 2, "video": "v", "minutos": 1, "pasta_cortes": "/c", "pasta_resultados": "/r", "prontas": []}) \
            if False else None
        resposta.append(trab.perguntar_parte({"k": 1, "n": 2, "video": "v", "minutos": 1, "pasta_cortes": "/c",
                                              "pasta_resultados": "/r", "prontas": []}))
        return []
    monkeypatch.setattr(tarefas.Tarefa, "_legendar", legendar)
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    jan.a_arquivo.setText(str(video))
    jan.a_pasta.campo.setText(str(tmp_path))
    _clicar_no_modal("Pular")
    jan._iniciar_arquivo()
    esperar(lambda: jan.tarefa is None)
    assert resposta == ["pular"]


# ───────────── arrastar e soltar ─────────────
def test_arrastar_arquivo_vai_para_a_aba_certa(jan, tmp_path):
    video = tmp_path / "x.mp4"
    video.write_bytes(b"x")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(video))])
    ev = QDropEvent(QPointF(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    jan.dragEnterEvent(ev)
    assert ev.isAccepted()
    jan.dropEvent(ev)                                                    # (o Qt só entrega o drop real com o mouse; chama direto)
    assert jan.a_arquivo.text() == str(video) and jan.pilha.currentIndex() == 2


def test_campos_de_texto_nao_engolem_o_arrasto(jan):
    assert all(not e.acceptDrops() for e in jan.findChildren(QLineEdit))


# ───────────── layout: nada espremido, nada cortado ─────────────
TAMANHOS = [(800, 560), (900, 640), (1365, 720), (1920, 1080)]


@pytest.mark.parametrize("w,h", TAMANHOS)
def test_nada_espremido_nem_cortado(jan, qapp, w, h):
    jan.resize(w, h)
    for modo in ("legendar", "transcrever", "dublar"):
        for p in (jan.l_painel, jan.a_painel):
            p.modo.setCurrentIndex(p.modo.findData(modo))
        for i in range(4):
            jan.menu.setCurrentRow(i)
            for _ in range(3):                                           # o Qt reorganiza em rodadas; o laço real roda sem parar
                qapp.processEvents()
            pag = jan.pilha.currentWidget()
            ruins = []
            for c in pag.findChildren(QWidget):
                if c.isVisibleTo(pag) and not c.objectName().startswith("qt_") and isinstance(c, (QComboBox, QLineEdit, QPushButton, QCheckBox, QSpinBox, QDoubleSpinBox)):
                    m = c.minimumSizeHint()      # mínimo fixado de propósito vale mais que a dica do Qt
                    mh, mw = c.minimumHeight() or m.height(), c.minimumWidth() or m.width()
                    if c.height() < mh - 1 or c.width() < mw - 1:
                        ruins.append((type(c).__name__, c.objectName(), c.size().toTuple(), m.toTuple()))
            assert not ruins, f"{w}x{h} página {i} modo {modo}: {ruins}"
            assert pag.rolagem.horizontalScrollBar().maximum() == 0, f"{w}x{h} página {i}: conteúdo mais largo que a janela"


def test_painel_de_atividade_sempre_visivel(jan, qapp):
    for w, h in TAMANHOS:
        jan.resize(w, h)
        qapp.processEvents()
        jan._status("Trabalhando…")
        jan.b_detalhes.setChecked(True)
        qapp.processEvents()
        assert jan.log.isVisible() and jan.b_cancelar.isVisible() and jan.b_cancelar.mapTo(jan, jan.b_cancelar.rect().bottomRight()).y() <= h
        jan.b_detalhes.setChecked(False)


# ───────────── main.py ─────────────
def test_main_py_abre_a_interface_e_fecha_com_codigo_0():
    import os
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "ESTUDIO_FECHAR_EM_MS": "700"}
    r = subprocess.run([sys.executable, str(RAIZ / "main.py")], capture_output=True, text=True, timeout=60, env=env,
                       cwd=str(RAIZ.parent))                              # rodar de OUTRA pasta também funciona
    assert r.returncode == 0, r.stderr[-500:]


def test_botao_principal_sempre_visivel_sem_rolar(jan, qapp):
    """O bug do print: em janela baixa o botão de ação sumia. Agora fica num rodapé fixo, fora da rolagem."""
    jan.resize(800, 560)
    for i, nome in ((0, "Baixar e processar"), (1, "Baixar"), (2, "Processar")):
        jan.menu.setCurrentRow(i)
        qapp.processEvents()
        b = next(b for b in jan.pilha.currentWidget().findChildren(QPushButton) if b.text() == nome)
        assert b.isVisible() and jan.pilha.currentWidget().rect().contains(b.mapTo(jan.pilha.currentWidget(), QPoint(5, 5)))
        assert b.mapTo(jan.pilha.currentWidget(), QPoint(0, 0)).y() > jan.pilha.currentWidget().rolagem.geometry().bottom() - 5


# ───────────── roda do mouse e barra de baixo ─────────────
def test_roda_do_mouse_nao_muda_lista_nem_numero(jan, qapp):
    from PySide6.QtGui import QWheelEvent
    jan.resize(900, 500)
    jan.menu.setCurrentRow(0)
    qapp.processEvents()
    for campo in (jan.l_painel.destino, jan.l_painel.parte_min):
        antes = campo.currentIndex() if hasattr(campo, "currentIndex") else campo.value()
        ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
        qapp.sendEvent(campo, ev)
        assert (campo.currentIndex() if hasattr(campo, "currentIndex") else campo.value()) == antes


def test_detalhes_escondidos_ate_pedir_e_abrem_sozinhos_na_falha(jan, qapp):
    assert not jan.log.isVisible()
    jan.log.appendPlainText("algo")
    jan._status("Falhou — x", "erro")
    assert not jan.b_detalhes.isChecked() and jan.ponto.property("tipo") == "erro"     # erro de validação não abre o log
    jan.b_detalhes.setChecked(True)
    jan.b_detalhes.setChecked(False)
    jan._status("Pronto.")
    assert jan.ponto.property("tipo") == ""


def test_bloqueio_ligado_com_modelo_faltando_nao_inicia(jan, monkeypatch, tmp_path):
    monkeypatch.setattr(legendador, "a_baixar", lambda ui: [{"nome": "Whisper small", "mb": 484}])
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    jan.a_arquivo.setText(str(video))
    jan.a_pasta.campo.setText(str(tmp_path))
    jan.a_painel.chk_offline.setChecked(True)
    jan._iniciar_arquivo()
    assert jan.tarefa is None and "Whisper small" in jan.rotulo.text() and jan.rotulo.property("tipo") == "erro"


def test_links_em_lote_na_tela(jan, tmp_path, monkeypatch):
    pedidos = []
    monkeypatch.setattr(jan, "_rodar", lambda t, pasta=None: pedidos.append(t.args[0]))
    jan.menu.setCurrentRow(1)
    jan.b_pasta.campo.setText(str(tmp_path))
    jan.b_url.setText("https://a.com/1\n\n  https://b.com/2  \nhttps://a.com/1\n")
    jan._iniciar_baixar()
    assert pedidos == [["https://a.com/1", "https://b.com/2"]]                  # linha em branco e repetido saem
    jan.tarefa = None
    jan.b_url.setText("https://a.com/1\nnao-e-link")
    jan._iniciar_baixar()
    assert jan.b_url.property("erro") is True and "Linha 2" in jan.rotulo.text() and len(pedidos) == 1
    from PySide6.QtTest import QTest
    jan.b_url.setText("https://a.com/1")
    jan.b_url.moveCursor(jan.b_url.textCursor().MoveOperation.End)
    QTest.keyClick(jan.b_url, Qt.Key_Return, Qt.ShiftModifier)                      # Shift+Enter = nova linha, não inicia
    assert jan.b_url.text() == "https://a.com/1\n" and len(pedidos) == 1


def test_legendar_varios_arquivos_e_pasta(jan, tmp_path):
    (tmp_path / "pasta").mkdir()
    for n in ("a.mp4", "b.mkv", "nota.txt"):
        (tmp_path / "pasta" / n).write_bytes(b"x")
    jan._a_definir([str(tmp_path / "pasta")])
    assert [Path(p).name for p in jan._a_arquivos()] == ["a.mp4", "b.mkv"] and jan.a_arquivo.text().startswith("2 arquivos: a.mp4, b.mkv")
    jan._a_definir([str(tmp_path / "pasta" / "a.mp4")])
    assert jan._a_arquivos() == [str(tmp_path / "pasta" / "a.mp4")] and jan._a_paths == []
    jan.a_arquivo.setText("digitado.mp4")                                           # texto livre vale como um caminho
    assert jan._a_arquivos() == ["digitado.mp4"]


def test_painel_legenda_apagar_original(jan):
    p = jan.l_painel
    assert p.chk_apagar.isChecked() and p.opcoes()["apagar_original"] is True      # Link→Legenda: padrão ligado
    assert jan.a_painel.chk_apagar.isChecked() is False                              # Legendar arquivo: o original é seu, padrão desligado
    p.modo.setCurrentIndex(p.modo.findData("transcrever"))
    assert p.opcoes()["apagar_original"] is False                                  # só vale no modo Legendar
