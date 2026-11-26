"""Telas Copiar/mover e Excluir (habilidade Fluxo) de verdade: clica, espera o trabalho e confere os arquivos em disco."""
import hashlib
from pathlib import Path

from app import arquivos
from tests.test_interface import esperar, jan  # noqa: F401  (jan é uma fixture)

C = arquivos.E.ConflictPolicy


def _pasta(tmp, nome, arqs):
    d = tmp / nome
    d.mkdir()
    for n, t in arqs.items():
        (d / n).write_text(t)
    return d


def _h(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _transferir(jan, origem, destino, acao):
    jan.menu.setCurrentRow(4)
    jan.c_orig.definir([origem])
    jan.c_dest.campo.setText(str(destino))
    jan.c_acao.setCurrentIndex(jan.c_acao.findData(acao))
    jan.b_transferir.click()
    esperar(lambda: jan.tarefa is None)


def test_copiar_cria_copia_igual_e_mantem_origem(jan, tmp_path):
    o, d = _pasta(tmp_path, "o", {"a.txt": "aaa", "b.txt": "bbb"}), tmp_path / "d"
    d.mkdir()
    _transferir(jan, o, d, "copy")
    assert _h(d / "o" / "a.txt") == _h(o / "a.txt") and (o / "b.txt").exists()
    assert "Pronto" in jan.rotulo.text()


def test_mover_tira_da_origem_e_limpa_a_selecao(jan, tmp_path):
    o, d = _pasta(tmp_path, "o", {"a.txt": "aaa"}), tmp_path / "d"
    d.mkdir()
    _transferir(jan, o, d, "move")
    assert (d / "o" / "a.txt").read_text() == "aaa" and not o.exists()
    assert jan.c_orig.paths() == []


def test_copiar_sem_origem_ou_destino_invalido_nao_roda(jan, tmp_path):
    jan.menu.setCurrentRow(4)
    jan.b_transferir.click()
    assert jan.tarefa is None and jan.rotulo.property("tipo") == "erro"
    jan.c_orig.definir([_pasta(tmp_path, "o", {"a": "1"})])
    jan.c_dest.campo.setText(str(tmp_path / "nao_existe"))
    jan.b_transferir.click()
    assert jan.tarefa is None and jan.rotulo.property("tipo") == "erro"


def test_conflito_pular_preserva_o_arquivo_do_destino(jan, tmp_path, monkeypatch):
    o = _pasta(tmp_path, "o", {"a.txt": "novo"})
    d = tmp_path / "d"
    (d / "o").mkdir(parents=True)
    (d / "o" / "a.txt").write_text("antigo")
    perguntas = []
    monkeypatch.setattr(jan, "_perguntar", lambda *a, **k: (perguntas.append(a[0]), (C.SKIP, False))[1])
    _transferir(jan, o, d, "copy")
    assert perguntas and (d / "o" / "a.txt").read_text() == "antigo"


def test_excluir_so_habilita_depois_da_analise_e_cancelar_nao_apaga(jan, tmp_path, monkeypatch):
    jan.menu.setCurrentRow(5)
    assert not jan.b_excluir.isEnabled()
    alvo = _pasta(tmp_path, "alvo", {"a.txt": "1", "b.txt": "2"})
    jan.x_orig.definir([alvo])
    esperar(lambda: jan.b_excluir.isEnabled())
    assert "2" in jan.x_resumo.text()
    monkeypatch.setattr(jan, "_perguntar", lambda *a, **k: (False, False))      # usuário escolhe Cancelar
    jan.b_excluir.click()
    esperar(lambda: jan.tarefa is None)
    assert (alvo / "a.txt").exists()


def test_excluir_confirmado_apaga_e_zera_a_selecao(jan, tmp_path, monkeypatch):
    alvo = _pasta(tmp_path, "alvo", {"a.txt": "1"})
    jan.menu.setCurrentRow(5)
    jan.x_orig.definir([alvo])
    esperar(lambda: jan.b_excluir.isEnabled())
    monkeypatch.setattr(jan, "_perguntar", lambda *a, **k: (True, False))
    jan.b_excluir.click()
    esperar(lambda: jan.tarefa is None)
    assert not alvo.exists() and jan.x_orig.paths() == [] and not jan.b_excluir.isEnabled()


def test_excluir_troca_de_selecao_descarta_analise_antiga(jan, tmp_path):
    a, b = _pasta(tmp_path, "a", {"x": "1"}), _pasta(tmp_path, "b", {"y": "1", "z": "2", "w": "3"})
    jan.menu.setCurrentRow(5)
    jan.x_orig.definir([a])
    jan.x_orig.definir([b])
    esperar(lambda: jan.b_excluir.isEnabled())
    esperar(lambda: "3" in jan.x_resumo.text())
    jan.x_orig.definir([])
    assert not jan.b_excluir.isEnabled()


def test_pasta_protegida_nao_habilita_excluir(jan):
    jan.menu.setCurrentRow(5)
    jan.x_orig.definir([Path.home()])
    esperar(lambda: jan.x_resumo.text() != "Analisando…", 20)
    assert not jan.b_excluir.isEnabled()
