"""Pipeline link -> legenda, com motores falsos (download e legendador)."""
from pathlib import Path

import pytest

from app import baixador, legendador, tarefas


def _ui(**kw):
    return {**dict(modo="transcrever", idioma="pt-BR", origem="auto", modelo="small", conteudo="original", privado=True), **kw}


def test_pipeline_baixa_depois_legenda_na_mesma_pasta(qapp, tmp_path, monkeypatch):
    chamadas = []

    def baixa(url, pasta, formato, qualidade, on_ev, registrar):
        chamadas.append(("baixar", url, Path(pasta), formato))
        return Path(pasta) / "v.mp4"

    def legenda(self, arquivos, ui, saida, prefixo=""):
        chamadas.append(("legendar", [str(a) for a in arquivos], saida, ui["modo"], prefixo))
        return [Path(saida) / "v.mp4", Path(saida) / "v.srt"]          # o motor também "vê" o vídeo baixado

    monkeypatch.setattr(baixador, "baixar", baixa)
    monkeypatch.setattr(tarefas.Tarefa, "_legendar", legenda)
    t = tarefas.LinkParaLegenda("https://a.com/v", str(tmp_path), "mp4", "melhor", _ui())
    msg, arqs = t.executar()
    assert chamadas == [("baixar", "https://a.com/v", tmp_path, "mp4"),
                        ("legendar", [str(tmp_path / "v.mp4")], str(tmp_path), "transcrever", "2/2 ")]
    assert arqs == [tmp_path / "v.mp4", tmp_path / "v.srt"]               # o vídeo não aparece duas vezes


def test_opcao_invalida_falha_antes_de_baixar(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(baixador, "baixar", lambda *a, **k: pytest.fail("não podia baixar"))
    t = tarefas.LinkParaLegenda("https://a.com/v", str(tmp_path), "mp4", "melhor", _ui(modo="cantar"))
    with pytest.raises(legendador.LegendadorErro):
        t.executar()


def test_cancelar_entre_etapas_mantem_o_video_baixado(qapp, tmp_path, monkeypatch):
    t = tarefas.LinkParaLegenda("https://a.com/v", str(tmp_path), "mp4", "melhor", _ui(modo="legendar", conteudo="traduzida"))

    def baixa(*a, **k):
        t.cancelar()
        return tmp_path / "v.mp4"

    monkeypatch.setattr(baixador, "baixar", baixa)
    monkeypatch.setattr(tarefas.Tarefa, "_legendar", lambda *a, **k: pytest.fail("não podia legendar"))
    with pytest.raises(baixador.BaixadorErro, match="ficou em"):
        t.executar()


def test_resposta_do_usuario_chega_ao_legendador(qapp):
    respostas = []
    t = tarefas.Legendar("a.mp4", ".", {})
    t._t = type("T", (), {"responder": lambda s, v: respostas.append(("juntar", v)),
                          "responder_parte": lambda s, v: respostas.append(("parte", v)), "cancelar": lambda s: None})()
    t.responder(True)
    t.responder_parte("todas")
    assert respostas == [("juntar", True), ("parte", "todas")]


def _video(p, n=10):
    p.write_bytes(b"v" * n)
    return p


def test_baixar_em_lote_um_falha_os_outros_seguem(qapp, tmp_path, monkeypatch):
    def baixa(url, pasta, formato, qualidade, on_ev, registrar):
        if "ruim" in url:
            raise baixador.BaixadorErro("indisponível")
        return Path(pasta) / (url.rsplit("/", 1)[1] + ".mp4")
    monkeypatch.setattr(baixador, "baixar", baixa)
    msg, arqs = tarefas.Baixar(["https://a.com/1", "https://a.com/ruim", "https://a.com/3"], str(tmp_path), "mp4", "melhor").executar()
    assert [a.name for a in arqs] == ["1.mp4", "3.mp4"] and msg.startswith("Baixados: 2 de 3") and "ruim" in msg and "indisponível" in msg
    with pytest.raises(baixador.BaixadorErro, match="Nenhum link"):
        tarefas.Baixar(["https://a.com/ruim", "https://b.com/ruim"], str(tmp_path), "mp4", "melhor").executar()
    msg, arqs = tarefas.Baixar("https://a.com/9", str(tmp_path), "mp4", "melhor").executar()          # um link só: igual a antes
    assert msg.startswith("Baixado: ") and len(arqs) == 1


def test_baixar_em_lote_cancelar_para_no_meio(qapp, tmp_path, monkeypatch):
    t = tarefas.Baixar(["https://a.com/1", "https://a.com/2"], str(tmp_path), "mp4", "melhor")
    vistos = []

    def baixa(url, *a, **k):
        vistos.append(url)
        t.cancelar()
        raise baixador.BaixadorErro("Cancelado. Nada foi salvo")
    monkeypatch.setattr(baixador, "baixar", baixa)
    with pytest.raises(legendador.Cancelado):
        t.executar()
    assert vistos == ["https://a.com/1"]


def test_apagar_original_so_com_o_legendado_conferido(qapp, tmp_path, monkeypatch):
    orig, leg = _video(tmp_path / "v.mp4"), _video(tmp_path / "v (2).mp4")
    t = tarefas.Legendar(str(orig), str(tmp_path), {})
    ui = _ui(modo="legendar", conteudo="traduzida", apagar_original=True)
    dur = {"v.mp4": 60.0, "v (2).mp4": 60.5}
    monkeypatch.setattr(tarefas, "_duracao", lambda p: dur.get(Path(p).name))
    assert t._apagar_original(orig, [orig, leg], dict(ui, apagar_original=False)) is False and orig.exists()          # opção desligada
    assert t._apagar_original(orig, [orig, leg], dict(ui, modo="transcrever")) is False and orig.exists()             # só vale em Legendar
    assert t._apagar_original(orig, [orig, tmp_path / "v.srt"], ui) is False and orig.exists()                         # não há vídeo novo
    dur["v (2).mp4"] = 30.0
    assert t._apagar_original(orig, [orig, leg], ui) is False and orig.exists()                                        # duração diferente
    dur["v (2).mp4"] = None
    assert t._apagar_original(orig, [orig, leg], ui) is False and orig.exists()                                        # não leu a duração
    leg.write_bytes(b"")
    dur["v (2).mp4"] = 60.0
    assert t._apagar_original(orig, [orig, leg], ui) is False and orig.exists()                                        # legendado vazio
    leg.write_bytes(b"v")
    assert t._apagar_original(orig, [orig], ui) is False and orig.exists()                                             # saída = o próprio original
    assert t._apagar_original(orig, [orig, leg], ui) is True and not orig.exists() and leg.exists()                    # tudo confere


def test_link_para_legenda_em_lote_apaga_so_os_originais_conferidos(qapp, tmp_path, monkeypatch):
    def baixa(url, pasta, formato, qualidade, on_ev, registrar):
        return _video(Path(pasta) / (url.rsplit("/", 1)[1] + ".mp4"))

    def legenda(self, arquivos, ui, saida, prefixo=""):
        v = Path(arquivos[0])
        if v.stem == "2":
            raise legendador.LegendadorErro("sem fala")
        novo = _video(v.with_name(v.stem + " (legendado).mp4"))
        return [v, novo]
    monkeypatch.setattr(baixador, "baixar", baixa)
    monkeypatch.setattr(tarefas.Tarefa, "_legendar", legenda)
    monkeypatch.setattr(tarefas, "_duracao", lambda p: 10.0)
    ui = _ui(modo="legendar", conteudo="traduzida", apagar_original=True)
    msg, arqs = tarefas.LinkParaLegenda(["https://a.com/1", "https://a.com/2", "https://a.com/3"], str(tmp_path), "mp4", "melhor", ui).executar()
    nomes = sorted(p.name for p in tmp_path.iterdir())
    assert nomes == ["1 (legendado).mp4", "2.mp4", "3 (legendado).mp4"]          # 1 e 3: só o legendado; 2 falhou ao legendar: o baixado fica
    assert msg.startswith("Processados: 2 de 3") and "apagados: 2" in msg and "sem sem" not in msg
    assert all(a.exists() for a in arqs)
    # um link, sem apagar: mensagem de sempre
    msg, _ = tarefas.LinkParaLegenda("https://a.com/9", str(tmp_path), "mp4", "melhor", _ui()).executar()
    assert msg.startswith("Pronto: vídeo + 2 arquivo(s)")


def test_legendar_arquivos_em_lote(qapp, tmp_path, monkeypatch):
    a, b = _video(tmp_path / "a.mp4"), _video(tmp_path / "b.mp4")
    vistos = []

    def legenda(self, arquivos, ui, saida, prefixo=""):
        vistos.append((Path(arquivos[0]).name, prefixo))
        if Path(arquivos[0]).name == "a.mp4":
            raise legendador.LegendadorErro("falhou")
        return [Path(arquivos[0]).with_suffix(".srt")]
    monkeypatch.setattr(tarefas.Tarefa, "_legendar", legenda)
    msg, arqs = tarefas.Legendar([str(a), str(b)], str(tmp_path), _ui()).executar()
    assert vistos == [("a.mp4", "(1/2) "), ("b.mp4", "(2/2) ")] and msg.startswith("Prontos: 1 de 2") and "a.mp4" in msg and arqs == [tmp_path / "b.srt"]
    with pytest.raises(legendador.LegendadorErro):
        tarefas.Legendar([str(a), str(a)], str(tmp_path), _ui()).executar()
