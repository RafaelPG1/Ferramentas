"""Adaptador do legendador: opções -> argumentos do motor, o que sai do computador, o que falta instalar, e o motor REAL
rodando de ponta a ponta (com FFmpeg de verdade; só a transcrição, que precisa do modelo, é trocada por uma falsa)."""
import subprocess
import threading
from pathlib import Path

import pytest

from app import legendador as L, tarefas


def ui(**kw):
    base = dict(modo="legendar", idioma="pt-BR", origem="auto", modelo="small", conteudo="traduzida", privado=True)
    return {**base, **kw}


# ───────────── argumentos ─────────────
def test_legendar_grava_a_legenda_traduzida(tmp_path):
    a = L.argumentos(ui(), tmp_path)
    assert a["modo"] == "legendar" and a["legenda"] == "traduzida" and a["transcricao"] == "nenhuma"
    assert a["saida"] == str(tmp_path) and a["saida_direta"] is True and a["idioma_explicito"] is True
    assert a["parte_min"] == 60 and a["passo_a_passo"] is False           # padrões do motor para o que a tela não pergunta


def test_dublar_com_legenda_e_falantes(tmp_path):
    a = L.argumentos(ui(modo="dublar", conteudo="nenhuma", legenda_dublada="original", falantes=True, num_falantes=2,
                        voz="kokoro", genero="m", vel_max=1.2, original_volume=0.1), tmp_path)
    assert a["com_legenda"] and a["legenda"] == "original" and a["transcricao"] == "nenhuma"
    assert a["falantes"] and a["num_falantes"] == 2 and a["voz"] == "kokoro" and a["genero"] == "m" and a["vel_max"] == 1.2


def test_legendar_ignora_falantes_e_transcrever_usa_o_conteudo(tmp_path):
    assert L.argumentos(ui(falantes=True), tmp_path)["falantes"] is False
    a = L.argumentos(ui(modo="transcrever", conteudo="ambas"), tmp_path)
    assert a["transcricao"] == "ambas"


def test_modo_privado_forca_tudo_local(tmp_path):
    a = L.argumentos(ui(modo="dublar", conteudo="nenhuma", privado=True, asr="groq", tradutor="google", voz="edge"), tmp_path)
    assert (a["asr"], a["tradutor"], a["voz"]) == ("local", "local", "piper")
    b = L.argumentos(ui(modo="dublar", conteudo="nenhuma", privado=False, asr="groq", tradutor="google", voz="edge"), tmp_path)
    assert (b["asr"], b["tradutor"], b["voz"]) == ("groq", "google", "edge")


@pytest.mark.parametrize("campo", [dict(modo="cantar"), dict(modelo="gigante"), dict(idioma="xx"), dict(origem="xx"),
                                   dict(modo="legendar", conteudo="ambas"), dict(vel_max=3.0), dict(original_volume=2)])
def test_opcao_invalida_vira_erro_claro(tmp_path, campo):
    with pytest.raises(L.LegendadorErro):
        L.argumentos(ui(**campo), tmp_path)


def test_arquivo_so_midia_conhecida():
    assert L.validar_arquivo("a.MP4")
    with pytest.raises(L.LegendadorErro):
        L.validar_arquivo("a.txt")


# ───────────── privacidade ─────────────
def test_envia_lista_o_que_sai_do_computador():
    assert L.envia(ui(privado=True, modo="dublar", asr="groq")) == []
    assert len(L.envia(ui(privado=False))) == 1                                         # tradução (Google)
    assert L.envia(ui(privado=False, conteudo="original")) == []                        # sem traduzir, nada sai
    s = L.envia(ui(privado=False, modo="dublar", asr="groq"))
    assert len(s) == 3 and any("ÁUDIO" in x for x in s)
    assert L.envia(ui(privado=False, modo="dublar", tradutor="local", voz="piper")) == []


def test_nuvem_exige_a_variavel_da_chave_sem_ler_o_valor(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(L.LegendadorErro, match="GROQ_API_KEY"):
        L.validar_nuvem(ui(privado=False, asr="groq"))
    L.validar_nuvem(ui(privado=True, asr="groq"))                                       # privado nunca usa a nuvem
    L.validar_nuvem(ui(privado=False, asr="local"))
    monkeypatch.setenv("GROQ_API_KEY", "x")
    L.validar_nuvem(ui(privado=False, asr="groq"))


def test_offline_liga_e_desliga(monkeypatch):
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    import os
    L.offline(True)
    assert os.environ["HF_HUB_OFFLINE"] == "1" and os.environ["LEGENDADOR_OFFLINE"] == "1"
    L.offline(False)
    assert "HF_HUB_OFFLINE" not in os.environ and "LEGENDADOR_OFFLINE" not in os.environ


# ───────────── o que falta instalar ─────────────
@pytest.fixture
def raiz(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "RAIZ", tmp_path)
    return tmp_path


def test_modelos_ausentes_e_presentes(raiz):
    assert [m["ok"] for m in L.modelos("small", "pt-BR")] == [False, False, False]
    assert [m["id"] for m in L.modelos("small", "zh")] == ["whisper", "nllb"] + (["piper"] if "zh" in L.VOZES_PIPER else [])
    from faster_whisper.utils import _MODELS
    snap = raiz / "modelos" / "whisper" / ("models--" + _MODELS["small"].replace("/", "--")) / "snapshots" / "abc"
    snap.mkdir(parents=True)
    (snap / "model.bin").write_bytes(b"x")
    piper = raiz / "modelos" / "piper"
    piper.mkdir(parents=True)
    (piper / (L.VOZES_PIPER["pt-BR"] + ".onnx")).write_bytes(b"x")
    assert {m["id"]: m["ok"] for m in L.modelos("small", "pt-BR")} == {"whisper": True, "nllb": False, "piper": True}


def test_a_baixar_conforme_as_opcoes(raiz):
    nomes = lambda u: [i["nome"] for i in L.a_baixar(u)]            # noqa: E731
    assert len(nomes(ui(conteudo="original"))) == 1                          # só o Whisper
    assert len(nomes(ui())) == 2                                             # + tradução local
    assert nomes(ui(privado=False, conteudo="original", asr="groq")) == []   # nuvem: nada local
    d = nomes(ui(modo="dublar", conteudo="nenhuma", voz="kokoro", falantes=True))
    assert "Voz Kokoro" in d and "Separação de falantes" in d
    assert "Separação de falantes" not in nomes(ui(falantes=True))           # legendar ignora falantes


def test_instalar_baixa_so_o_que_falta_e_junta_as_falhas(raiz, monkeypatch):
    monkeypatch.setattr(L, "pacotes_faltando", lambda: [])
    avisos = []
    with pytest.raises(L.LegendadorErro, match="Não baixou"):                # sem rede aqui: tem que falhar com mensagem
        monkeypatch.setattr(L, "modelos", lambda m, i: [{"id": "piper", "nome": "Voz X", "mb": 1, "ok": False},
                                                        {"id": "nllb", "nome": "Y", "mb": 1, "ok": True}])
        monkeypatch.setitem(__import__("sys").modules, "vozes", type("V", (), {"MotorPiper": lambda *a: (_ for _ in ()).throw(OSError("sem rede"))}))
        L.instalar("small", "pt-BR", avisos.append)
    assert avisos == ["Baixando Voz X (~1 MB)…"]                              # Y já estava instalado: não tentou


def test_instalar_pode_ser_cancelado(raiz, monkeypatch):
    monkeypatch.setattr(L, "pacotes_faltando", lambda: [])
    with pytest.raises(L.Cancelado):
        L.instalar("small", "pt-BR", lambda m: None, parar=lambda: True)


def test_instalar_recusa_se_faltam_pacotes(monkeypatch):
    monkeypatch.setattr(L, "pacotes_faltando", lambda: ["faster-whisper"])
    with pytest.raises(L.LegendadorErro, match="--instalar"):
        L.instalar("small", "pt-BR", lambda m: None)


# ───────────── o motor REAL de ponta a ponta ─────────────
@pytest.fixture
def audio(tmp_path):
    ff = L.V.achar_ffmpeg()
    arq = tmp_path / "ola.wav"
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=3", str(arq)], check=True)
    return arq


def _com_transcricao_falsa(monkeypatch, esperar=None):
    original = L.M.executar

    def falso(audio_, duracao, modelo, idioma, pasta, prog, threads=None):
        prog("Transcrevendo", 0.5)
        if esperar:
            esperar.wait(10)
            prog("Transcrevendo", 0.9)                                         # o cancelamento é conferido aqui
        return "en", 0.99, [{"ini": 0.0, "fim": 1.5, "texto": "Hello world"}, {"ini": 1.5, "fim": 3.0, "texto": "Second line"}]
    monkeypatch.setattr(L.M, "executar", lambda args, **kw: original(args, transcritor=falso, **kw))


def test_transcrever_gera_o_txt_de_verdade(qapp, tmp_path, audio, monkeypatch):
    _com_transcricao_falsa(monkeypatch)
    saida = tmp_path / "saida"
    saida.mkdir()
    t = tarefas.Legendar(str(audio), str(saida), ui(modo="transcrever", conteudo="original", origem="en", privado=True))
    msgs = []
    t.progresso.connect(lambda r, p: msgs.append((r, p)))
    msg, arqs = t.executar()
    assert [Path(a).suffix for a in arqs] == [".txt"], arqs
    txt = next(a for a in arqs if Path(a).suffix == ".txt")
    assert "Hello world" in Path(txt).read_text("utf-8")
    assert msgs and msgs[-1][0].startswith("[1/1]")


def test_cancelar_para_o_motor_real_sem_erro(qapp, tmp_path, audio, monkeypatch):
    solto = threading.Event()
    _com_transcricao_falsa(monkeypatch, esperar=solto)
    saida = tmp_path / "saida"
    saida.mkdir()
    t = tarefas.Legendar(str(audio), str(saida), ui(modo="transcrever", conteudo="original", origem="en"))
    res = []
    t.pronto.connect(lambda ok, msg, arqs: res.append((ok, msg)))
    t.start()
    while not t._t:
        pass
    t.cancelar()
    solto.set()
    assert t.wait(15000)
    qapp.processEvents()
    assert res == [(False, "Cancelado.")] and not list(saida.glob("*.txt"))


def test_video_inexistente_falha_com_mensagem(qapp, tmp_path):
    t = tarefas.Legendar(str(tmp_path / "nao_existe.mp4"), str(tmp_path), ui(modo="transcrever", conteudo="original"))
    with pytest.raises(L.LegendadorErro, match="não encontrado"):
        t.executar()


def test_bloqueio_de_internet_corta_a_rede_e_restaura(monkeypatch):
    import socket
    original = socket.socket.connect
    L.offline(True)
    try:
        with pytest.raises(OSError, match="Rede bloqueada"):
            socket.create_connection(("93.184.216.34", 80), timeout=1)
        with pytest.raises(OSError, match="Rede bloqueada"):
            socket.getaddrinfo("example.com", 80)
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        c = socket.create_connection(srv.getsockname(), timeout=2)        # a máquina local continua acessível
        c.close()
        srv.close()
    finally:
        L.offline(False)
    assert socket.socket.connect is original
    socket.getaddrinfo("localhost", 80)
