"""Adaptador do baixador: validação de entrada e fluxo de download com um motor FALSO (sem rede, sem yt-dlp)."""
import json
import sys
from pathlib import Path

import pytest

from app import baixador
from app.proc import Execucao

FALSO = r'''
import json, sys
req = json.loads(sys.stdin.readline())
print(json.dumps({"event": "info", "title": "Video de teste"}), flush=True)
print(json.dumps({"event": "progress", "percent": 50}), flush=True)
arq = req["stageDir"] + "/video.mp4"
open(arq, "wb").write(b"x" * 100)
print(json.dumps({"event": "result", "filePath": arq}), flush=True)
'''


@pytest.mark.parametrize("url", ["", "   ", "ftp://a.com/x", "http://localhost/x", "https://a.com/x y",
                                 "https://user:senha@a.com/x", "javascript:alert(1)", "https://a.com/" + "x" * 3000])
def test_url_invalida(url):
    with pytest.raises(baixador.BaixadorErro):
        baixador.url_valida(url)


def test_url_valida():
    assert baixador.url_valida("  https://exemplo.com/v?id=1 ") == "https://exemplo.com/v?id=1"


def test_qualidade():
    assert [baixador.qualidade_id(q) for q in ("melhor", "", "720", "1080p")] == ["best", "best", "h720", "h1080"]
    with pytest.raises(baixador.BaixadorErro):
        baixador.qualidade_id("alta")


def test_limpar_esconde_url():
    assert "exemplo.com" not in baixador.limpar("falhou em https://exemplo.com/x?token=1 ok")


@pytest.fixture
def motor_falso(tmp_path, monkeypatch):
    script = tmp_path / "falso.py"
    script.write_text(FALSO)
    monkeypatch.setattr(baixador, "STAGE", tmp_path / "stage")
    monkeypatch.setattr(baixador, "componentes", lambda: {k: "ok" for k in ("motor", "node", "ytdlp", "ffmpeg")})
    monkeypatch.setattr(baixador, "achar_node", lambda: Path("node"))
    monkeypatch.setattr(baixador.verificacao, "conferir", lambda a, f: (True, "VERIFICADO"))
    monkeypatch.setattr(baixador, "_motor", lambda req, node: Execucao(
        [sys.executable, str(script)], tmp_path, None, json.dumps(req)))
    return tmp_path


def test_baixa_move_para_pasta_e_limpa_stage(motor_falso):
    destino = motor_falso / "saida"
    destino.mkdir()
    eventos = []
    arq = baixador.baixar("https://exemplo.com/v", destino, "mp4", "melhor", eventos.append)
    assert arq == destino / "video.mp4" and arq.stat().st_size == 100
    assert [e["event"] for e in eventos] == ["info", "progress", "result"]
    assert not any((motor_falso / "stage").iterdir())                 # pasta de trabalho apagada


def test_nunca_sobrescreve(motor_falso):
    destino = motor_falso / "saida"
    destino.mkdir()
    (destino / "video.mp4").write_bytes(b"original")
    arq = baixador.baixar("https://exemplo.com/v", destino)
    assert arq.name == "video (2).mp4"
    assert (destino / "video.mp4").read_bytes() == b"original"


def test_pasta_inexistente_nao_e_criada(motor_falso):
    with pytest.raises(baixador.BaixadorErro, match="não existe"):
        baixador.baixar("https://exemplo.com/v", motor_falso / "nao_existe")
    assert not (motor_falso / "nao_existe").exists()


def test_falta_instalar_e_avisado(motor_falso, monkeypatch):
    monkeypatch.setattr(baixador, "componentes", lambda: {"motor": "ok", "node": "ok", "ytdlp": "ausente", "ffmpeg": "ok"})
    with pytest.raises(baixador.BaixadorErro, match="yt-dlp"):
        baixador.baixar("https://exemplo.com/v", motor_falso)


def test_arquivo_reprovado_na_conferencia(motor_falso, monkeypatch):
    monkeypatch.setattr(baixador.verificacao, "conferir", lambda a, f: (False, "FALHOU: vazio"))
    with pytest.raises(baixador.BaixadorErro, match="FALHOU"):
        baixador.baixar("https://exemplo.com/v", motor_falso)
