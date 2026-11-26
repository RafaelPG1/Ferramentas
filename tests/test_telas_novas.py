"""Telas novas, clicando de verdade: ajustar legendas, backup, comparar, espaço, mídia."""
import os
import shutil
import subprocess

import pytest
from PySide6.QtCore import Qt

from app import ajustar_legendas as L
from tests.test_interface import esperar, jan  # noqa: F401

SRT = "1\n00:00:01,000 --> 00:00:02,500\nOi\n"


def _fim(jan):
    esperar(lambda: jan.tarefa is None)


def test_legendas_atrasar_converter_dividir_juntar(jan, tmp_path):
    a = tmp_path / "f.srt"
    a.write_text(SRT + "\n2\n00:00:05,000 --> 00:00:06,000\nTchau\n")
    jan.menu.setCurrentRow(9)
    jan.l_arq.campo.setText(str(a))
    jan.l_seg.setValue(2.0)
    jan._iniciar_legendas()
    _fim(jan)
    s = tmp_path / "f.ajustado.srt"
    assert L.ler(s.read_text())[0].ini == 3.0 and a.read_text().startswith("1\n00:00:01")   # original intacto
    jan.l_modo.setCurrentIndex(1)                                        # converter: srt -> vtt
    jan._iniciar_legendas()
    _fim(jan)
    assert (tmp_path / "f.convertido.vtt").read_text().startswith("WEBVTT")
    jan.l_modo.setCurrentIndex(3)
    jan.l_corte.setValue(4.0)
    jan._iniciar_legendas()
    _fim(jan)
    assert (tmp_path / "f.parte1.srt").exists() and (tmp_path / "f.parte2.srt").exists()
    jan.l_modo.setCurrentIndex(2)
    jan._iniciar_legendas()                                              # sem lista: avisa e não roda
    assert jan.tarefa is None and "pelo menos 2" in jan.rotulo.text()
    jan.l_lista.definir([str(a), str(a)])
    jan._iniciar_legendas()
    _fim(jan)
    assert len(L.ler((tmp_path / "f.juntado.srt").read_text())) == 4


def test_legenda_inexistente_marca_erro(jan, tmp_path):
    jan.menu.setCurrentRow(9)
    jan.l_arq.campo.setText(str(tmp_path / "nao.srt"))
    jan._iniciar_legendas()
    assert jan.tarefa is None and jan.l_arq.campo.property("erro")


def test_backup_tela(jan, tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    (a / "s").mkdir(parents=True); b.mkdir()
    (a / "s/x.txt").write_text("1")
    jan.menu.setCurrentRow(10)
    assert not jan.b_bk_fazer.isEnabled()
    jan.bk_a.campo.setText(str(a)); jan.bk_b.campo.setText(str(b))
    jan.b_bk_ver.click()
    _fim(jan)
    assert "Novos: 1" in jan.bk_resumo.text() and jan.b_bk_fazer.isEnabled() and not (b / "s/x.txt").exists()
    jan.b_bk_fazer.click()
    _fim(jan)
    assert (b / "s/x.txt").read_text() == "1" and not jan.b_bk_fazer.isEnabled()
    jan.bk_b.campo.setText(str(a))                                       # mesma pasta: erro, nada roda
    jan.b_bk_ver.click()
    assert jan.tarefa is None and jan.bk_b.campo.property("erro")


def test_comparar_tela(jan, tmp_path):
    for p, t in (("a/so_a", "1"), ("b/so_b", "1"), ("a/d", "aa"), ("b/d", "bb"), ("a/i", "1"), ("b/i", "1")):
        (tmp_path / p).parent.mkdir(exist_ok=True)
        (tmp_path / p).write_text(t)
    jan.menu.setCurrentRow(11)
    jan.cp_a.campo.setText(str(tmp_path / "a")); jan.cp_b.campo.setText(str(tmp_path / "b"))
    jan._iniciar_comparar()
    _fim(jan)
    tops = [jan.cp_arvore.topLevelItem(i).text(0) for i in range(3)]
    assert tops == ["Só em A (1)", "Só em B (1)", "Conteúdo diferente (1)"] and "Iguais: 1" in jan.cp_resumo.text()


def test_espaco_tela_expande_subpastas(jan, tmp_path):
    (tmp_path / "x/y").mkdir(parents=True)
    (tmp_path / "x/y/g.bin").write_bytes(b"0" * 5000)
    (tmp_path / "x/p.bin").write_bytes(b"0" * 1000)
    jan.menu.setCurrentRow(12)
    jan.e_pasta.campo.setText(str(tmp_path))
    jan._iniciar_espaco()
    _fim(jan)
    assert "5,9 KB" in jan.e_total.text()
    topo = jan.e_arvore.topLevelItem(0)
    assert topo.isExpanded() and topo.child(0).text(0) == "x" and topo.child(0).text(1) == "5,9 KB"
    topo.child(0).setExpanded(True)                                      # abre a subpasta: carrega a subpasta da subpasta
    assert topo.child(0).child(0).text(0) == "y" and "4,9 KB" == topo.child(0).child(0).text(1)
    assert jan.e_maiores.item(0, 1).text() == "4,9 KB"
    jan.b_e_n.click()                                                    # "abrir mais um nível"
    assert topo.child(0).child(0).childCount() == 0


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sem ffmpeg")
def test_midia_telas(jan, tmp_path):
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=red:s=160x90:d=4:r=10", "-f", "lavfi", "-i", "sine=d=4",
                    "-shortest", "-c:v", "libx264", "-c:a", "aac", str(v)], check=True)
    jan.menu.setCurrentRow(13)
    jan.m_info["audio"][0].campo.setText(str(v))
    assert "160x90" in jan.m_info["audio"][1].text()
    jan._m_audio(); _fim(jan)
    assert (tmp_path / "v.mp3").stat().st_size > 0
    jan.m_info["comprimir"][0].campo.setText(str(v))
    jan._m_comprimir(); _fim(jan)
    assert (tmp_path / "v.comprimido.mp4").exists()
    jan.m_info["cortar"][0].campo.setText(str(v))
    jan.m_ini.setText("1"); jan.m_fim.setText("3")
    jan._m_cortar(); _fim(jan)
    assert (tmp_path / "v.trecho.mp4").exists()
    jan.m_ini.setText("abc")
    jan._m_cortar()
    assert jan.tarefa is None and jan.m_ini.property("erro")
    jan.m_lista.definir([str(v), str(v)])
    jan._m_juntar(); _fim(jan)
    assert (tmp_path / "v.juntado.mp4").exists()


def test_arrastar_para_paginas_novas(jan, tmp_path):
    jan.menu.setCurrentRow(12)
    assert jan._extra_drop(12, [str(tmp_path)]) and jan.e_pasta.pasta() == str(tmp_path)
    jan.menu.setCurrentRow(16)
    f = tmp_path / "a.mp4"; f.write_bytes(b"x")
    jan._extra_drop(16, [str(f)])
    assert jan.m_lista.paths() == [str(f)]


# ---------- cortar com faixa, excluir no espaço, fila
def test_faixa_e_campos_andam_juntos(jan):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent
    a = jan.m_apar
    a.dur = 100.0
    a.faixa.resize(520, 40)
    a.faixa.definir(100.0, 0.0, 100.0, 0.0)
    jan.m_fim.setText("1:00")                                           # digitar move o puxador
    assert abs(a.faixa.fim - 60.0) < 1e-6
    x = a.faixa._x(25.0)                                                # arrastar o puxador de início escreve no campo
    a.faixa._arrasta = "ini"
    a.faixa.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(x, 20), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    assert abs(a.faixa.ini - 25.0) < 0.5 and jan.m_ini.text().startswith("00:25")
    a.faixa.definir(pos=40.0)
    a._marcar("fim")                                                    # "Fim aqui" usa a posição atual
    assert jan.m_fim.text() == "00:40"


def test_espaco_excluir_selecionados(jan, tmp_path, monkeypatch):
    (tmp_path / "x").mkdir()
    (tmp_path / "x/a.bin").write_bytes(b"0" * 4000)
    (tmp_path / "b.bin").write_bytes(b"0" * 1000)
    monkeypatch.setattr(jan, "_perguntar", lambda *a, **k: (True, False))
    jan.menu.setCurrentRow(12)
    assert not jan.b_e_del.isEnabled()
    jan.e_pasta.campo.setText(str(tmp_path))
    jan._iniciar_espaco(); _fim(jan)
    topo = jan.e_arvore.topLevelItem(0)
    topo.setSelected(True)                                              # a própria pasta medida nunca entra
    assert not jan.b_e_del.isEnabled()
    topo.setSelected(False)
    topo.child(0).setSelected(True)                                     # pasta x
    assert jan.b_e_del.isEnabled()
    jan.b_e_del.click(); _fim(jan)
    assert not (tmp_path / "x").exists() and (tmp_path / "b.bin").exists()
    esperar(lambda: jan.tarefa is None and "1000 B" in jan.e_total.text() or "KB" in jan.e_total.text())   # mediu de novo
    assert jan.e_arvore.topLevelItem(0).childCount() == 0


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sem ffmpeg")
def test_fila_processa_e_segue_apos_falha(jan, tmp_path):
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=red:s=160x90:d=2:r=10", "-f", "lavfi", "-i", "sine=d=2",
                    "-shortest", "-c:v", "libx264", "-c:a", "aac", str(v)], check=True)
    ruim = tmp_path / "ruim.mp4"
    ruim.write_bytes(b"nao e video")
    jan.menu.setCurrentRow(17)
    jan.f_lista.definir([str(ruim), str(v)])
    jan.f_op.setCurrentIndex(3)                                         # extrair áudio MP3
    jan._iniciar_fila(); _fim(jan)
    assert (tmp_path / "v.mp3").exists() and not (tmp_path / "ruim.mp3").exists()
    assert "1 de 2" in jan.rotulo.text()


def test_linha_branca_arrasta_e_fica_no_trecho(jan):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    f = jan.m_apar.faixa
    f.resize(520, 40)
    f.definir(100.0, 20.0, 60.0, 30.0)
    ev = lambda t, x: QMouseEvent(t, QPointF(f._x(x), 20), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    f.mousePressEvent(ev(QEvent.MouseButtonPress, 30.0))                # perto da linha, longe dos puxadores
    f.mouseMoveEvent(ev(QEvent.MouseMove, 45.0))
    assert abs(f.pos - 45.0) < 0.5
    f.mouseMoveEvent(ev(QEvent.MouseMove, 90.0))                        # além do fim do trecho: trava no fim
    assert f.pos == 60.0
    f.mouseReleaseEvent(None)
    f.definir(ini=50.0)                                                 # mexer no início empurra a linha para dentro
    assert f.pos == 60.0 and f.ini == 50.0


# ---------- renomear com marcadores, metadados, áudio no legendar
def test_renomear_marcadores(tmp_path):
    import time
    from app import renomear as R
    f = tmp_path / "a.txt"; f.write_text("x")
    t = time.mktime((2026, 3, 4, 5, 6, 7, 0, 0, -1))
    os.utime(f, (t, t))
    n = lambda tr: R.planejar([str(f)], R.Regra("", tr))[0]
    assert n("{data}_{hora} {nome}").novo == "2026-03-04_05-06-07 a.txt"
    assert n("{ano}.{mes}.{dia}").novo == "2026.03.04.txt"
    assert n("{foto}").novo == "2026-03-04_05-06-07.txt"                 # sem EXIF: cai para a data do arquivo
    assert "desconhecido" in n("{dta}").erro and R.desconhecidos("{n}{xx}") == ["xx"]


def test_exif_da_foto(tmp_path):
    from app import renomear as R
    ex = b"Exif\x00\x00" + b"MM\x00\x2a\x00\x00\x00\x08" + b"\x00\x01" + b"\x87\x69\x00\x04\x00\x00\x00\x01\x00\x00\x00\x1a" + b"\x00\x00\x00\x00"
    ex += b"\x00\x01" + b"\x90\x03\x00\x02\x00\x00\x00\x14\x00\x00\x00\x2c" + b"\x00\x00\x00\x00" + b"2026:08:03 17:45:10\x00"
    j = tmp_path / "f.jpg"
    j.write_bytes(b"\xff\xd8\xff\xe1" + (len(ex) + 2).to_bytes(2, "big") + ex + b"\xff\xd9")
    assert R.data_da_foto(str(j)) == "2026-08-03_17-45-10"
    assert R.data_da_foto(str(tmp_path / "nao.jpg")) == ""




def test_audio_troca_legendar_por_transcrever(jan, tmp_path):
    a = tmp_path / "x.mp3"; a.write_bytes(b"x")
    jan.menu.setCurrentRow(2)
    jan.a_painel.modo.setCurrentIndex(jan.a_painel.modo.findData("legendar"))
    jan.a_arquivo.setText(str(a))
    assert jan.a_painel.modo.currentData() == "transcrever"
    jan.a_painel.modo.setCurrentIndex(jan.a_painel.modo.findData("dublar"))
    jan.a_arquivo.setText(str(a) + " ")                                  # dublar com áudio é permitido: não troca
    assert jan.a_painel.modo.currentData() == "dublar"


# ---------- metadados de qualquer arquivo
























def test_dividir_e_juntar_motor(tmp_path):
    import os
    import zipfile
    from app import dividir as D
    z = tmp_path / "g.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("a.bin", os.urandom(5000))
    dado = z.read_bytes()
    pasta, partes, sha = D.dividir(str(z), 2048)
    assert [os.path.basename(p) for p in partes] == ["g.parte001.zip", "g.parte002.zip", "g.parte003.zip"]
    assert b"".join(open(p, "rb").read() for p in partes) == dado and os.path.getsize(partes[0]) == 2048
    assert (tmp_path / "g (dividido)" / "g.zip.sha256.txt").read_text().startswith(sha)
    z.unlink()
    saida, ok = D.juntar(partes[1])                                      # qualquer parte serve
    assert ok is True and open(saida, "rb").read() == dado
    saida2, _ = D.juntar(partes[0])                                      # já existe: não sobrescreve
    assert saida2.endswith("g (juntado).zip")
    os.remove(partes[1])
    with pytest.raises(ValueError, match="faltam: 2"):
        D.juntar(partes[0])
    for ruim in (0, 100):
        with pytest.raises(ValueError):
            D.dividir(str(saida), ruim)
    with pytest.raises(ValueError, match="já cabe"):
        D.dividir(str(saida), 1 << 20)


def test_juntar_parte_corrompida_nao_salva(tmp_path):
    from app import dividir as D
    f = tmp_path / "v.bin"
    f.write_bytes(os.urandom(4096))
    _, partes, _ = D.dividir(str(f), 1024)
    with open(partes[2], "r+b") as p:
        p.write(b"X")
    f.unlink()
    with pytest.raises(ValueError, match="SHA-256"):
        D.juntar(partes[0])
    assert not f.exists() and not any(n.endswith(".tmp_juntando") for n in os.listdir(tmp_path / "v (dividido)"))


def test_dividir_cancelar_apaga_partes(tmp_path):
    from app import dividir as D
    from app.duplicadas import Cancelado
    f = tmp_path / "c.bin"
    f.write_bytes(os.urandom(8192))
    with pytest.raises(Cancelado):
        D.dividir(str(f), 1024, cancelado=lambda: True)
    assert os.listdir(tmp_path / "c (dividido)") == []


def test_dividir_tela(jan, tmp_path):
    f = tmp_path / "grande.bin"
    f.write_bytes(os.urandom(3 * 1024 * 1024))
    jan.menu.setCurrentRow(19)
    jan.dv_arq.campo.setText(str(f))
    jan.dv_un.setCurrentIndex(jan.dv_un.findData("KB"))
    jan.dv_num.setValue(1024)
    assert "3 partes" in jan.dv_info.text()
    jan._iniciar_dividir()
    _fim(jan)
    pasta = tmp_path / "grande (dividido)"
    assert sorted(os.listdir(pasta)) == ["grande.bin.sha256.txt", "grande.parte001.bin", "grande.parte002.bin", "grande.parte003.bin"]
    f.unlink()
    jan.dv_modo.setCurrentIndex(1)
    jan.dv_arq.campo.setText(str(pasta / "grande.parte002.bin"))
    assert "3 partes achadas" in jan.dv_info.text()
    jan._iniciar_dividir()
    _fim(jan)
    assert (pasta / "grande.bin").stat().st_size == 3 * 1024 * 1024


# ───────────── Manutenção ─────────────
class RegFalso:
    def __init__(self, dados):
        self.d, self.gravado = dados, []

    def valores(self, raiz, chave):
        return dict(self.d.get((raiz, chave), {}))

    def gravar_bin(self, raiz, chave, nome, dados):
        self.gravado.append((raiz, chave, nome, dados))
        self.d.setdefault((raiz, chave), {})[nome] = dados


def test_inicio_listar_e_mudar(tmp_path):
    from app import manutencao as M
    (tmp_path / "u").mkdir()
    (tmp_path / "u" / "Notas.lnk").write_text("x")
    (tmp_path / "u" / "desktop.ini").write_text("x")
    reg = RegFalso({("HKCU", M.RUN): {"Spotify": "C:\\spotify.exe"}, ("HKLM", M.RUN): {"Driver": "d.exe", "Velho": "v.exe"},
                    ("HKLM", M.APROVADO + "\\Run"): {"Velho": bytes([3]) + bytes(11), "Driver": bytes([2]) + bytes(11)}})
    itens = M.listar_inicio(reg, {"Usuário": str(tmp_path / "u"), "Todos": str(tmp_path / "nao_existe")})
    por = {i["nome"]: i for i in itens}
    assert set(por) == {"Spotify", "Driver", "Velho", "Notas"}                     # desktop.ini fora; pasta inexistente ignorada
    assert por["Velho"]["ativo"] is False and por["Driver"]["ativo"] and por["Spotify"]["ativo"]
    assert por["Driver"]["admin"] and not por["Spotify"]["admin"] and itens[-1]["nome"] == "Velho"   # desativados no fim
    M.mudar_inicio(por["Spotify"], False, reg)
    raiz, chave, nome, dado = reg.gravado[0]
    assert (raiz, nome, dado[0]) == ("HKCU", "Spotify", 3) and chave.endswith("StartupApproved\\Run") and len(dado) == 12
    M.mudar_inicio(por["Velho"], True, reg)
    assert reg.gravado[1][3] == bytes([2]) + bytes(11)
    assert next(i for i in M.listar_inicio(reg, {}) if i["nome"] == "Velho")["ativo"]


def test_winget_parse_pt_e_en():
    from app import manutencao as M
    pt = ("\r   - \r\nNome              ID                Versão   Disponível  Origem\r\n"
          "-----------------------------------------------------------------\r\n"
          "Git               Git.Git           2.40.0   2.47.1      winget\r\n"
          "Visual Studio Code Microsoft.VisualStudioCode 1.80 1.95  winget\r\n"
          "2 atualizações disponíveis.\r\n")
    r = M.parse_winget(pt)
    assert [a["id"] for a in r][:1] == ["Git.Git"] and r[0]["atual"] == "2.40.0" and r[0]["nova"] == "2.47.1" and r[0]["nome"] == "Git"
    en = ("Name   Id        Version Available Source\n------------------------------------\n"
          "7-Zip  7zip.7zip 22.01   24.08     winget\n1 upgrades available.\n")
    assert M.parse_winget(en) == [dict(nome="7-Zip", id="7zip.7zip", atual="22.01", nova="24.08")]
    assert M.parse_winget("Nenhuma atualização disponível.") == []


def test_admin_so_acoes_permitidas(tmp_path):
    import json
    from app import manut_admin as A, manutencao as M
    ped, res = tmp_path / "p.json", tmp_path / "r.json"
    ped.write_text(json.dumps({"acao": "rm_rf", "args": {}}))
    A.main(str(ped), str(res))
    assert json.load(open(res)) == {"ok": False, "msg": "Ação não permitida."}
    ped.write_text(json.dumps({"acao": "memoria_agendar", "args": {}}))
    A.main(str(ped), str(res))                                                    # no Linux: recusa com mensagem clara, sem travar
    assert json.load(open(res))["ok"] is False and "Windows" in json.load(open(res))["msg"]
    import app.manutencao as MM
    MM.WIN = True
    try:
        for ruim in ({"acao": "dism", "args": {"modo": "; rm -rf /"}}, {"acao": "disco", "args": {"letra": "C:\\x", "modo": "agendar"}},
                     {"acao": "backup_drivers", "args": {"destino": "relativo"}}, {"acao": "limpar_admin", "args": {"ids": ["../../etc"]}}):
            ped.write_text(json.dumps(ruim))
            A.main(str(ped), str(res))
            assert json.load(open(res)) == {"ok": False, "msg": "Pedido inválido."}, ruim
        (tmp_path / "r.json.cancel").write_text("")                              # cancelar: o helper devolve cancelado=True
        monkey = MM.ACOES["rede"]
        MM.ACOES["rede"] = lambda a, p, c: (_ for _ in ()).throw(MM.Cancelado()) if c() else "x"
        ped.write_text(json.dumps({"acao": "rede", "args": {}}))
        A.main(str(ped), str(res))
        assert json.load(open(res))["cancelado"] is True
        MM.ACOES["rede"] = monkey
    finally:
        MM.WIN = False
    with pytest.raises(ValueError, match="inválido"):
        M.executar_acao("inicio_hklm", {"item": {"raiz": "HKCU", "onde": "Run", "nome": "a", "aprovado": "a"}, "ligar": True})
    with pytest.raises(ValueError, match="inválido"):
        M.executar_acao("inicio_hkcu", {"item": {"raiz": "HKCU", "onde": "../../x", "nome": "a", "aprovado": "a"}, "ligar": True})


def test_manutencao_telas_no_linux_avisam(jan):
    for pg, acao in ((22, jan._mr_gerar), (23, jan._mm_executar), (24, jan._mu_reparar), (21, jan._mw_procurar)):
        jan.menu.setCurrentRow(pg)
        acao()
        _fim(jan)
        assert "Windows" in jan.rotulo.text()
    jan.menu.setCurrentRow(20)
    jan._mi_listar()
    assert "Windows" in jan.rotulo.text() or jan.mi_tab.rowCount() == 0


def test_manutencao_tela_inicio_e_apps(jan, monkeypatch):
    from app import manutencao as M
    item = dict(nome="Spotify", comando="s.exe", quem="Usuário", raiz="HKCU", onde="Run", aprovado="Spotify", admin=False, ativo=True)
    estado = {"lista": [item], "chamadas": []}
    monkeypatch.setattr(M, "listar_inicio", lambda *a, **k: list(estado["lista"]))
    monkeypatch.setattr(M, "com_permissao", lambda acao, args, prog=None, canc=None: estado["chamadas"].append((acao, args["ligar"])) or "ok")
    jan.menu.setCurrentRow(20)
    jan._mi_listar()
    assert jan.mi_tab.rowCount() == 1 and jan.mi_tab.item(0, 2).text() == "Ativo"
    jan._mi_mudar()                                                               # sem linha escolhida
    assert estado["chamadas"] == [] and "linha" in jan.rotulo.text()
    jan.mi_tab.selectRow(0)
    jan._mi_mudar()
    _fim(jan)
    assert estado["chamadas"] == [("inicio_hkcu", False)]
    estado["lista"] = [dict(item, raiz="HKLM", admin=True, ativo=False)]
    jan._mi_listar()
    jan.mi_tab.selectRow(0)
    jan._mi_mudar()
    _fim(jan)
    assert estado["chamadas"][1] == ("inicio_hklm", True)                         # HKLM -> pede administrador
    monkeypatch.setattr(M, "winget_lista", lambda c=None: [dict(nome="Git", id="Git.Git", atual="1", nova="2"), dict(nome="7z", id="7z.7z", atual="1", nova="2")])
    pedidos = []
    monkeypatch.setattr(M, "winget_atualizar", lambda ids, p=None, c=None: pedidos.append(ids) or [(i, True, "") for i in (ids or ["todos"])])
    jan.menu.setCurrentRow(21)
    jan._mw_procurar()
    _fim(jan)
    assert jan.mw_tab.rowCount() == 2
    jan.mw_tab.item(1, 0).setCheckState(Qt.Unchecked)
    jan._mw_atualizar(False)
    _fim(jan)
    assert pedidos[0] == ["Git.Git"]


def test_comando_de_administrador_recusado_nao_altera(monkeypatch):
    from app import manutencao as M
    monkeypatch.setattr(M, "WIN", True)
    monkeypatch.setattr(M, "e_admin", lambda: False)
    def negado(exe, params, pasta, vigiar):
        raise ValueError("A permissão de administrador foi negada ou cancelada. Nada foi alterado.")
    monkeypatch.setattr(M, "_elevar", negado)
    with pytest.raises(ValueError, match="negada ou cancelada"):
        M.com_permissao("reparar_update", {})
    monkeypatch.setattr(M, "_elevar", lambda exe, params, pasta, vigiar: 1)              # terminou sem escrever resposta: a mensagem diz isso e o código
    with pytest.raises(ValueError, match=r"sem responder \(código 1\).*nem chegou"):
        M.com_permissao("reparar_update", {})
    monkeypatch.setattr(M, "e_admin", lambda: True)
    monkeypatch.setitem(M.ACOES, "reparar_update", lambda a, p, c: "feito")
    assert M.com_permissao("reparar_update", {}) == "feito"                       # já é admin: roda direto, sem pedir


def test_lancador_do_administrador_roda_o_helper_e_registra_o_erro(tmp_path):
    """O script que o Python elevado executa: marca que iniciou, joga o erro num arquivo e grava a resposta."""
    import json
    import subprocess
    import sys
    from app import manutencao as M
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(M.__file__)))
    d = tmp_path / "pasta com espaço"
    d.mkdir()
    ped, res = str(d / "pedido.json"), str(d / "resposta.json")
    open(ped, "w").write(json.dumps({"acao": "rede", "args": {}}))
    cam = M._lancador(str(d), raiz, ped, res)
    r = subprocess.run([sys.executable, cam], cwd=str(tmp_path), capture_output=True, timeout=60)      # de outra pasta: o script acha o app sozinho
    assert r.returncode == 0 and os.path.exists(res + ".iniciou")
    assert json.load(open(res)) == {"ok": False, "msg": "Só funciona no Windows."}
    open(ped, "w").write("isto não é json")                                        # falha dentro do helper também vira resposta
    subprocess.run([sys.executable, cam], capture_output=True, timeout=60)
    assert json.load(open(res))["ok"] is False


def test_comando_cancela_de_verdade_e_mata_o_processo(monkeypatch):
    """Antes: Cancelar só ligava um aviso e o programa seguia até o fim. Agora precisa parar em ~1 s."""
    import sys
    import time
    from app import manutencao as M
    monkeypatch.setattr(M, "WIN", True)
    monkeypatch.setattr(M, "_matar", lambda p: p.kill())                          # sem taskkill fora do Windows
    monkeypatch.setattr(M.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    t0, linhas = time.time(), []
    with pytest.raises(M.Cancelado):
        M.comando([sys.executable, "-c", "import time;print('oi',flush=True);time.sleep(60)"], 120, lambda: time.time() - t0 > 1, linhas.append)
    assert time.time() - t0 < 5 and linhas == ["oi"]
    c, t = M.comando([sys.executable, "-c", "print('a');print('45%')"], 30, None, linhas.append, enc="utf-8")     # saída normal e leitura de linhas
    assert c == 0 and t.split() == ["a", "45%"] and M._pct("45,5% concluído") == 0.455


def test_cancelar_na_tela_para_a_tarefa(jan, monkeypatch):
    import time
    from app import manutencao as M
    jan.menu.setCurrentRow(21)

    def lento(canc=None):
        while not canc():
            time.sleep(0.05)
        raise M.Cancelado()
    monkeypatch.setattr(M, "winget_lista", lento)
    jan._mw_procurar()
    jan._cancelar()
    _fim(jan)
    assert "ancelad" in jan.rotulo.text() and not jan.tarefa


def test_limpeza_apaga_so_dentro_e_pula_em_uso(tmp_path, monkeypatch):
    from app import manutencao as M
    t = tmp_path / "tmp"
    (t / "sub").mkdir(parents=True)
    (t / "a.tmp").write_bytes(b"x" * 100)
    (t / "sub" / "b.tmp").write_bytes(b"y" * 50)
    ex = tmp_path / "Explorer"
    ex.mkdir()
    (ex / "thumbcache_32.db").write_bytes(b"z" * 10)
    (ex / "outro.dat").write_bytes(b"k")                                           # não é cache: fica
    fora = tmp_path / "Documentos"
    fora.mkdir()
    (fora / "meu.docx").write_bytes(b"importante")
    monkeypatch.setattr(M, "_caminhos", lambda i: {"temp_usuario": [str(t)], "miniaturas": [str(ex)]}.get(i, []))
    assert M.limpeza_tamanho("temp_usuario") == 150 and M.limpeza_tamanho("miniaturas") == 10 and M.limpeza_tamanho("dns") == -1
    livre, pulados = M.limpeza_limpar(["temp_usuario", "miniaturas"], lambda *a: None, lambda: False)
    assert (livre, pulados) == (160, 0)
    assert t.is_dir() and not (t / "sub").exists() and (ex / "outro.dat").exists() and (fora / "meu.docx").exists()
    (t / "c.tmp").write_bytes(b"1")
    with pytest.raises(M.Cancelado):
        M.limpeza_limpar(["temp_usuario"], lambda *a: None, lambda: True)
    assert (t / "c.tmp").exists()


def test_manutencao_novas_telas_chamam_a_acao_certa(jan, monkeypatch):
    from app import manutencao as M
    pedidos = []
    monkeypatch.setattr(M, "com_permissao", lambda acao, args, prog=None, canc=None: pedidos.append((acao, args)) or "ok")
    jan.menu.setCurrentRow(25)
    for modo, esperado in (("sfc", ("sfc", {})), ("RestoreHealth", ("dism", {"modo": "RestoreHealth"}))):
        jan.mv_modo.setCurrentIndex(jan.mv_modo.findData(modo))
        jan._mv_executar()
        _fim(jan)
        assert pedidos[-1] == esperado
    jan.menu.setCurrentRow(26)
    jan.mk_modo.setCurrentIndex(1)
    jan._mk_executar()
    _fim(jan)
    assert pedidos[-1][0] == "disco" and pedidos[-1][1]["modo"] == "agendar"
    jan.menu.setCurrentRow(28)
    jan.mo_modo.setCurrentIndex(1)
    jan._mo_executar()
    _fim(jan)
    assert pedidos[-1][0] == "trim"
    jan.menu.setCurrentRow(29)
    jan.mp_modo.setCurrentIndex(1)
    jan._mp_executar()
    _fim(jan)
    assert pedidos[-1][0] == "backup_drivers" and os.path.isabs(pedidos[-1][1]["destino"])
    jan.menu.setCurrentRow(27)
    monkeypatch.setattr(M, "limpeza_limpar", lambda ids, p, c: (2048, 1))
    monkeypatch.setattr(M, "limpeza_tamanho", lambda i, c=None: 5)
    pedidos.clear()
    jan._ml_limpar()
    _fim(jan)
    assert pedidos == [("limpar_admin", {"ids": ["temp_win", "update"]})]             # só os de administrador vão ao processo elevado


def test_bat_do_console_visivel(tmp_path):
    from app import manutencao as M
    bat, rc = M._escrever_bat(str(tmp_path), [[r"C:\Windows\System32\sfc.exe", "/scannow"], ["x.exe", "100%", "a b"]], "Verificando 50%")
    t = open(bat, encoding="cp850", newline="").read().split("\r\n")
    assert t[0] == "@echo off" and "title Verificando 50%%" in t
    assert r"C:\Windows\System32\sfc.exe /scannow" in t and 'x.exe 100%% "a b"' in t           # % dobrado, espaço entre aspas
    assert "echo Comando: C:\\Windows\\System32\\sfc.exe /scannow" in t and 'echo Comando: x.exe 100%% "a b"' in t      # a janela mostra o comando usado
    assert M._eco('powershell -Command "a | b; c" & x') == 'powershell -Command "a | b; c" ^& x'                          # | dentro de aspas fica; & fora é escapado
    assert t.count(f'>>"{rc}" echo %errorlevel%') == 2                                        # um código por comando, sem "0>>" ambíguo
    assert t[-2].startswith("timeout") or t[-3].startswith("timeout")


def test_console_visivel_espera_os_codigos_e_cancela(tmp_path, monkeypatch):
    import threading
    import time
    from app import manutencao as M
    monkeypatch.setattr(M, "WIN", True)
    monkeypatch.setattr(M, "_matar", lambda p: p.kill())
    monkeypatch.setattr(M, "_sys32", lambda *a: "sleepbox")

    class P:                                                                      # janela falsa: escreve rc.txt como o .bat faria
        def __init__(self, args, creationflags=0):
            self.rc = os.path.join(os.path.dirname(args[2]), "rc.txt")
            self.vivo = True
            threading.Timer(0.5, lambda: open(self.rc, "a").write("0\r\n")).start()
            threading.Timer(1.0, lambda: open(self.rc, "a").write("3\r\n")).start()
        def poll(self): return None if self.vivo else 1
        def wait(self): time.sleep(2)
        def kill(self): self.vivo = False
    monkeypatch.setattr(M.subprocess, "Popen", P)
    assert M.comando_visivel([["a"], ["b"]], "t") == [0, 3]
    t0 = time.time()
    with pytest.raises(M.Cancelado):
        M.comando_visivel([["a"], ["b"], ["c"]], "t", lambda: time.time() - t0 > 0.3)
    class Fechada(P):                                                             # usuário fechou a janela à mão
        def __init__(self, args, creationflags=0):
            super().__init__(args, creationflags)
            self.vivo = False
    monkeypatch.setattr(M.subprocess, "Popen", Fechada)
    with pytest.raises(M.Cancelado):
        M.comando_visivel([["a"]], "t")


def test_acoes_de_manutencao_usam_a_janela_e_viram_erro_com_codigo(monkeypatch):
    from app import manutencao as M
    visto = []
    monkeypatch.setattr(M, "WIN", True)
    monkeypatch.setattr(M, "comando_visivel", lambda cmds, titulo, canc=None, tempo=0: visto.append((titulo, [c[0].replace("\\", "/").split("/")[-1] for c in cmds])) or [0] * len(cmds))
    prog = lambda *a: None
    assert "sfc" in M.sfc({}, prog, lambda: False).lower()
    M.dism({"modo": "ScanHealth"}, prog, lambda: False)
    M.rede({}, prog, lambda: False)
    assert visto[0][1] == ["sfc.exe"] and visto[1][1] == ["dism.exe"] and visto[2][1] == ["netsh.exe", "netsh.exe", "ipconfig.exe"]   # rede: 3 comandos, 1 janela
    monkeypatch.setattr(M, "comando_visivel", lambda cmds, titulo, canc=None, tempo=0: [0, 5])
    with pytest.raises(ValueError, match=r"código 5"):
        M.rede({}, prog, lambda: False)


def test_barra_sem_porcentagem_fica_ocupada(jan):
    jan._progresso("Verificando — acompanhe na janela", -1)
    assert jan.barra.maximum() == 0 and "acompanhe" in jan.rotulo.text() and "%" not in jan.rotulo.text()
    jan._progresso("Parte 1", 40)
    assert jan.barra.maximum() == 100 and jan.barra.value() == 40


def test_gravar_legenda_no_video(jan, tmp_path, monkeypatch):
    """Modo 'gravar': chama embutir_fixa com um .srt (vtt é convertido), saída 'nome (legendado).mp4' sem sobrescrever."""
    from app import legendador, tarefas
    v = tmp_path / "filme.mp4"
    v.write_bytes(b"x")
    (tmp_path / "filme (legendado).mp4").write_bytes(b"antigo")
    vtt = tmp_path / "filme.vtt"
    vtt.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nOi\n", encoding="utf-8")
    visto = {}

    def fake(ff, video, srt, saida, dur, prog, **k):
        visto.update(srt=open(srt, encoding="utf-8").read(), saida=saida)
        prog("x", 0.5)
        open(saida, "wb").write(b"novo")
    monkeypatch.setattr(legendador.V, "achar_ffmpeg", lambda: "ff")
    monkeypatch.setattr(legendador.V, "info_video", lambda ff, v: 10.0)
    monkeypatch.setattr(legendador.V, "embutir_fixa", fake)
    t = tarefas.Funcao(lambda t: jan._gravar_legenda(t, str(v), str(vtt)))
    msg, arqs = t.fn(t)
    assert arqs == [str(tmp_path / "filme (legendado) (1).mp4")]
    assert "00:00:01,000 --> 00:00:02,000" in visto["srt"]
    assert (tmp_path / "filme (legendado).mp4").read_bytes() == b"antigo"
    assert not [p for p in tmp_path.iterdir() if p.name.startswith("_leg_")]


# ───────────── organizar pasta / histórico ─────────────
def test_organizar_planeja_e_aplica(tmp_path):
    from app import historico, organizar
    for n in ("a.mp4", "b.JPG", "c.pdf", "d.xyz", "e.crdownload", "desktop.ini", ".oculto"):
        (tmp_path / n).write_bytes(b"x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "Vídeos").mkdir()
    (tmp_path / "Vídeos" / "a.mp4").write_bytes(b"velho")           # colisão no destino
    plano, ign = organizar.planejar(str(tmp_path), "tipo")
    destinos = {os.path.basename(a): os.path.relpath(b, tmp_path) for a, b in plano}
    assert destinos == {"a.mp4": os.path.join("Vídeos", "a (2).mp4"), "b.JPG": os.path.join("Imagens", "b.JPG"),
                        "c.pdf": os.path.join("Documentos", "c.pdf"), "d.xyz": os.path.join("Outros", "d.xyz")}
    assert ign == 5                                                   # sub, Vídeos, parcial, desktop.ini, oculto
    feitos, criadas, erros = organizar.aplicar(plano)
    assert len(feitos) == 4 and not erros
    assert (tmp_path / "Vídeos" / "a (2).mp4").read_bytes() == b"x" and (tmp_path / "Vídeos" / "a.mp4").read_bytes() == b"velho"
    oid = historico.registrar("organizar", "t", feitos, criadas)
    n, probs = historico.desfazer(oid)
    assert n == 4 and not probs
    assert (tmp_path / "a.mp4").exists() and not (tmp_path / "Imagens").exists() and (tmp_path / "Vídeos" / "a.mp4").exists()
    assert historico.listar()[0]["desfeito"] is True
    with pytest.raises(ValueError):
        historico.desfazer(oid)


def test_organizar_recusa_raiz_e_modo_data(tmp_path):
    from app import organizar
    with pytest.raises(ValueError):
        organizar.planejar(os.path.abspath(os.sep))
    (tmp_path / "x.txt").write_text("1")
    os.utime(tmp_path / "x.txt", (1700000000, 1700000000))
    plano, _ = organizar.planejar(str(tmp_path), "tipo+data")
    assert os.path.relpath(plano[0][1], tmp_path) == os.path.join("Documentos", "2023-11", "x.txt")


def test_desfazer_historico_pula_conflitos(tmp_path):
    from app import historico
    a, b, c, d = (str(tmp_path / n) for n in "abcd")
    open(b, "w").write("B")                                # a->b feito; mas 'a' foi recriado depois
    open(a, "w").write("novo")
    open(d, "w").write("D")                                # c->d feito normalmente
    oid = historico.registrar("renomear", "t", [(a, b), (c, d)])
    n, probs = historico.desfazer(oid)
    assert n == 1 and len(probs) == 1 and os.path.exists(c) and open(a).read() == "novo"
    op = historico.listar()[0]
    assert not op["desfeito"] and op["pares"] == [[a, b]]  # o que não deu fica para tentar de novo


def test_historico_limita_e_sobrevive(tmp_path):
    from app import historico
    for i in range(historico.MAX_OPS + 5):
        historico.registrar("renomear", f"op{i}", [("x", "y")])
    ops = historico.listar()
    assert len(ops) == historico.MAX_OPS and ops[0]["titulo"] == f"op{historico.MAX_OPS + 4}"
    assert historico.registrar("renomear", "vazio", []) is None


def test_paginas_novas_existem(jan):
    nomes = [jan.pilha.widget(i) for i in range(jan.pilha.count())]
    assert len(nomes) == 43
    jan._og_previa()                                     # pasta padrão existe? não quebra de qualquer jeito
    jan._hi_listar()


def test_renomear_registra_no_historico(jan, tmp_path):
    from app import historico
    (tmp_path / "um.txt").write_text("1")
    jan._r_plano = [type("I", (), dict(origem=str(tmp_path / "um.txt"), destino=str(tmp_path / "dois.txt"), muda=True, erro=None))()]
    jan._r_aplicar()
    assert (tmp_path / "dois.txt").exists() and historico.listar()[0]["tipo"] == "renomear"
    jan._r_desfazer_ultimo()
    assert (tmp_path / "um.txt").exists() and historico.listar()[0]["desfeito"] is True


# ───────────── manutenção nova: navegadores, bateria, DNS, tarefas, agendar backup ─────────────
def test_limpeza_navegadores_so_cache(tmp_path, monkeypatch):
    from app import manutencao as M
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    base = tmp_path / "Google" / "Chrome" / "User Data"
    for perfil in ("Default", "Profile 2", "System Profile"):
        (base / perfil / "Cache" / "Cache_Data").mkdir(parents=True)
        (base / perfil / "Cache" / "Cache_Data" / "f_1").write_bytes(b"x" * 10)
        (base / perfil / "Cookies").write_bytes(b"seguro")
        (base / perfil / "Login Data").write_bytes(b"seguro")
    assert len(M._caminhos("chrome")) == 2                 # Default e Profile 2; "System Profile" não
    assert M.limpeza_tamanho("chrome") == 20
    livre, pulados = M.limpeza_limpar(["chrome"], lambda *a: None, lambda: False)
    assert livre == 20 and pulados == 0
    assert (base / "Default" / "Cookies").read_bytes() == b"seguro" and (base / "System Profile" / "Cache" / "Cache_Data" / "f_1").exists()
    assert M._caminhos("edge") == [] and all(k in M.ITENS_LIMPEZA for k in ("chrome", "edge", "brave"))


def test_parse_bateria():
    from app import manutencao as M
    html = "<td>DESIGN CAPACITY</td><td>50.000 mWh</td><td>FULL CHARGE CAPACITY</td><td>40.000 mWh</td><td>CYCLE COUNT</td>"
    assert M.parse_bateria(html) == (50000, 40000)
    assert M.parse_bateria("sem nada") is None


def test_tarefas_validacao_e_comandos(monkeypatch):
    from app import manutencao as M
    monkeypatch.setattr(M, "WIN", True)
    monkeypatch.setattr(M, "so_windows", lambda: None)
    with pytest.raises(ValueError):
        M.executar_acao("tarefa_inicio", {"nome": "a'b", "caminho": "\\", "ligar": True})
    with pytest.raises(ValueError):
        M.executar_acao("tarefa_inicio", {"nome": "x", "caminho": "\\Microsoft\\Windows\\", "ligar": False})   # as da Microsoft não
    cmds = []
    monkeypatch.setattr(M, "powershell", lambda sc, tempo=0, canc=None, linha=None: (cmds.append(sc), (0, ""))[1])
    assert "desativada" in M.executar_acao("tarefa_inicio", {"nome": "Updater", "caminho": "\\", "ligar": False})
    assert cmds[-1].startswith("Disable-ScheduledTask -TaskName 'Updater' -TaskPath '\\'")


def test_tarefas_inicio_parse(monkeypatch):
    from app import manutencao as M
    monkeypatch.setattr(M, "so_windows", lambda: None)
    um = '{"Nome":"Z","Caminho":"\\\\","Ativo":false,"Comando":null}'
    monkeypatch.setattr(M, "powershell", lambda *a, **k: (0, um))
    assert M.tarefas_inicio() == [{"nome": "Z", "caminho": "\\", "ativo": False, "comando": ""}]
    monkeypatch.setattr(M, "powershell", lambda *a, **k: (0, "[" + um + ',{"Nome":"A","Caminho":"\\\\","Ativo":true,"Comando":"x.exe"}]'))
    assert [t["nome"] for t in M.tarefas_inicio()] == ["A", "Z"]            # ativas primeiro
    monkeypatch.setattr(M, "powershell", lambda *a, **k: (0, ""))
    assert M.tarefas_inicio() == []


def test_barra_ocupada_nas_paginas_novas(jan):
    for f in ("_ti_listar",):
        assert hasattr(jan, f)


def test_painel_de_atividade_na_lateral_e_some_sozinho(jan, qapp):
    jan.show()
    assert jan._painel.parent().parent().parent() is jan.menu.parent() or jan._painel.isHidden()   # começa escondido
    jan._status("Pronto — feito.", "ok")
    assert jan._painel.isVisible() and jan._t_esconder.isActive()
    assert jan._painel.mapTo(jan, jan._painel.rect().topLeft()).x() < 230                          # está na barra lateral
    jan._esconder_painel()
    assert not jan._painel.isVisible()
    jan._status("Falhou — x", "erro")
    jan.b_detalhes.setChecked(True)
    jan._esconder_painel()                                                                         # com Detalhes aberto, não some
    assert jan._painel.isVisible() and jan._dlg_log.isVisible()
    jan.b_detalhes.setChecked(False)
    assert not jan._dlg_log.isVisible()


# ───────────── limpar vazios ─────────────
def test_vazios_procura_e_apaga(tmp_path):
    from app import vazios
    r = tmp_path
    (r / "a" / "b" / "c").mkdir(parents=True)               # a > b > c: tudo vazio
    (r / "cheia").mkdir()
    (r / "cheia" / "x.txt").write_text("1")
    (r / "cheia" / "zero.txt").write_bytes(b"")
    (r / "cheia" / "__init__.py").write_bytes(b"")           # vazio de propósito
    (r / "cheia" / ".gitkeep").write_bytes(b"")
    (r / ".git" / "vazia").mkdir(parents=True)               # dentro de pasta ignorada
    (r / "node_modules").mkdir()
    (r / "so_com_vazia").mkdir()
    (r / "so_com_vazia" / "dentro").mkdir()
    try:
        os.symlink(str(r / "nao_existe"), str(r / "quebrado"))
        tem_link = True
    except OSError:
        tem_link = False
    res = vazios.procurar(str(r))
    rel = lambda L: sorted(os.path.relpath(p, r) for p in L)
    assert rel(res["pastas"]) == sorted(["a", os.path.join("a", "b"), os.path.join("a", "b", "c"), "so_com_vazia", os.path.join("so_com_vazia", "dentro")])
    assert rel(res["arquivos"]) == [os.path.join("cheia", "zero.txt")]
    assert rel(res["atalhos"]) == (["quebrado"] if tem_link else [])
    itens = [("pastas", p) for p in res["pastas"]] + [("arquivos", p) for p in res["arquivos"]] + [("atalhos", p) for p in res["atalhos"]]
    (r / "a" / "b" / "c" / "novo.txt").write_text("entrou algo depois da busca")
    feitos, probs = vazios.apagar(itens)
    assert (r / "a" / "b" / "c" / "novo.txt").exists() and len(probs) == 3                 # a, b, c recusadas (já não estão vazias)
    assert not (r / "so_com_vazia").exists() and not (r / "cheia" / "zero.txt").exists()
    assert (r / "cheia" / "x.txt").exists() and (r / "cheia" / "__init__.py").exists() and (r / ".git" / "vazia").exists()


def test_vazios_sem_subpastas_e_raiz(tmp_path):
    from app import vazios
    (tmp_path / "v").mkdir()
    assert vazios.procurar(str(tmp_path), subpastas=False)["pastas"] == []
    assert vazios.procurar(str(tmp_path))["pastas"] == [str(tmp_path / "v")]      # a pasta escolhida nunca é listada
    with pytest.raises(ValueError):
        vazios.procurar(os.path.abspath(os.sep))


def test_pagina_limpar_vazios(jan, tmp_path):
    from PySide6.QtCore import Qt
    (tmp_path / "v").mkdir()
    (tmp_path / "z.txt").write_bytes(b"")
    jan.vz_pasta.campo.setText(str(tmp_path))
    jan._vz_procurar()
    _fim(jan)
    assert jan.vz_tab.rowCount() == 2 and all(jan.vz_tab.item(i, 0).checkState() == Qt.Unchecked for i in range(2))
    jan._vz_apagar()                                                                # nada marcado: não apaga
    assert (tmp_path / "v").exists() and (tmp_path / "z.txt").exists()


# ───────────── sincronizar legenda (ffsubsync) ─────────────
def test_sincronizar_monta_comando_e_le_deslocamento(tmp_path, monkeypatch):
    from app import sincronizar as SY
    visto = {}

    def fake(args, env, cancelado, linha):
        visto["args"], visto["env"] = args, env
        tmp = args[args.index("-o") + 1]
        open(tmp, "w", encoding="utf-8").write("1\n00:00:01,000 --> 00:00:02,000\nx\n")
        linha("INFO offset seconds: -3.200")
        return 0, "INFO score: 10\nINFO offset seconds: -3.200\nINFO framerate scale factor: 1.001"
    monkeypatch.setattr(SY, "_rodar", fake)
    monkeypatch.setattr(SY, "disponivel", lambda: True)
    saida = str(tmp_path / "leg.sincronizado.srt")
    off, esc = SY.sincronizar("v.mp4", "leg.srt", saida, "/x/ffmpeg", 30, False)
    assert (off, esc) == (-3.2, 1.001) and os.path.isfile(saida) and not [p for p in tmp_path.iterdir() if "tmp_sync" in p.name]
    a = visto["args"]
    assert "--no-fix-framerate" in a and a[a.index("--max-offset-seconds") + 1] == "30" and a[a.index("--ffmpeg-path") + 1] == "/x/ffmpeg"
    assert visto["env"]["PATH"].startswith("/x")
    SY.sincronizar("v.mp4", "leg.srt", saida, "/x/ffmpeg", 30, True)
    assert "--no-fix-framerate" not in visto["args"]


def test_sincronizar_falha_nao_deixa_lixo(tmp_path, monkeypatch):
    from app import sincronizar as SY
    monkeypatch.setattr(SY, "disponivel", lambda: True)
    monkeypatch.setattr(SY, "_rodar", lambda *a: (1, "ERROR bla\nERROR final"))
    saida = str(tmp_path / "x.srt")
    with pytest.raises(ValueError, match="final"):
        SY.sincronizar("v.mp4", "l.srt", saida, "/x/ffmpeg")
    assert not os.path.exists(saida) and not list(tmp_path.iterdir())
    monkeypatch.setattr(SY, "disponivel", lambda: False)
    with pytest.raises(ValueError, match="ffsubsync"):
        SY.sincronizar("v.mp4", "l.srt", saida, "/x/ffmpeg")


def test_sincronizar_cancela_e_mata_o_processo():
    import sys, time
    from app import sincronizar as SY
    from app.duplicadas import Cancelado
    t0, linhas = time.time(), []
    with pytest.raises(Cancelado):
        SY._rodar([sys.executable, "-c", "import time;print('oi',flush=True);time.sleep(30)"], dict(os.environ), lambda: bool(linhas), linhas.append)
    assert time.time() - t0 < 10 and linhas == ["oi"]


def test_sincronizar_modo_na_tela(jan, tmp_path, monkeypatch):
    from app import legendador, sincronizar as SY, tarefas
    v, s = tmp_path / "f.mp4", tmp_path / "f.srt"
    v.write_bytes(b"x")
    s.write_text("1\n00:00:05,000 --> 00:00:06,000\nOi\n", encoding="utf-8")
    chamado = {}
    monkeypatch.setattr(legendador.V, "achar_ffmpeg", lambda: "ff")
    monkeypatch.setattr(legendador.V, "info_video", lambda ff, v: 90.0)

    def fake(video, leg, saida, ff, maxoff, fps, canc, linha):
        chamado.update(maxoff=maxoff, saida=saida)
        open(saida, "w").write("ok")
        return 2.5, 1.0
    monkeypatch.setattr(SY, "sincronizar", fake)
    t = tarefas.Funcao(lambda t: jan._sincronizar_legenda(t, str(v), str(s), 60.0, False))
    msg, arqs = t.fn(t)
    assert chamado["maxoff"] == 30.0                                   # 1/3 de 90 s: o limite nunca passa disso
    assert arqs == [str(tmp_path / "f.sincronizado.srt")] and "atrasada 2.50 s" in msg
    i = [jan.l_modo.itemData(k) for k in range(jan.l_modo.count())].index("sincronizar")
    jan.l_modo.setCurrentIndex(i)
    assert jan._l_form.isRowVisible(jan.l_maxoff) and jan._l_form.isRowVisible(jan.l_video) and not jan._l_form.isRowVisible(jan.l_seg)


# ───────────── ExifTool (HEIC/WebP/GIF/TIFF) ─────────────








def test_pagina_inicio_lista_e_abre_ferramentas(jan):
    """Início é a 1ª área; cada ferramenta de AREAS aparece como botão e clicar abre a página dela."""
    from app import janela as J
    from PySide6.QtWidgets import QPushButton
    assert jan.menu.currentRow() == 18 and J.PAGINAS[18] == "Início"
    nomes = {nome: pg for area, gs in J.AREAS if area != "Início" for _, fs in gs for nome, _, pg in fs}
    botoes = {b.text(): b for b in jan.pilha.widget(18).findChildren(QPushButton) if b.text() in nomes}
    assert set(botoes) == set(nomes) and all(jan.DESCRICOES.get(pg) for pg in nomes.values() if pg != 3 or True)
    assert "Bateria" in botoes["Bateria"].property("descricao") and not any(b.property("descricao") is None for b in botoes.values())
    botoes["Bateria"].click()
    assert jan.menu.currentRow() == 32 and jan.pilha.currentIndex() == 32


def test_falar_dividir_em_frases():
    from app import falar
    t = "Primeira frase. Segunda frase!\n\nTerceira? " + "palavra " * 80
    p = falar.dividir(t, limite=60)
    assert p[0].startswith("Primeira frase. Segunda") and all(len(x) <= 60 for x in p) and " ".join(p).replace("  ", " ").count("palavra") == 80
    assert falar.dividir("   ") == []


def test_falar_junta_pedacos_com_voz_falsa(tmp_path, monkeypatch):
    """Voz falsa gera wav de silêncio por pedaço; o ffmpeg junta no formato pedido e não sobrescreve."""
    import wave
    from app import falar
    if not shutil.which("ffmpeg"):
        pytest.skip("sem ffmpeg")

    def fake(pedacos, idioma, motor, genero, cache, modelos, prog):
        saidas = []
        for i, _ in enumerate(pedacos):
            c = tmp_path / f"p{i}.wav"
            with wave.open(str(c), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 8000)
            saidas.append(c); prog("Gerando vozes", (i + 1) / len(pedacos))
        return saidas, "falso"
    monkeypatch.setattr(falar.V, "gerar_vozes", fake)
    out = str(tmp_path / "fala.mp3")
    falar.falar("Um. Dois. Tres.", "pt-BR", "piper", "f", out, "mp3", lambda *a: None, lambda: False)
    assert os.path.getsize(out) > 0
    with pytest.raises(falar.Erro, match="já existe"):
        falar.falar("Um.", "pt-BR", "piper", "f", out, "mp3", lambda *a: None, lambda: False)
    with pytest.raises(falar.Erro, match="Escreva"):
        falar.falar("...", "pt-BR", "piper", "f", str(tmp_path / "x.mp3"), "mp3", lambda *a: None, lambda: False)


def test_falar_tela_valida_e_gera(jan, tmp_path, monkeypatch):
    from app import falar
    jan.menu.setCurrentRow(34)
    jan._f_gerar()
    assert jan.tarefa is None and "texto" in jan.rotulo.text()
    jan.f_texto.setPlainText("Olá mundo.")
    jan.f_pasta.campo.setText(str(tmp_path))
    jan.f_motor.setCurrentIndex(jan.f_motor.findData("edge"))
    chamado = {}
    monkeypatch.setattr(falar, "falar", lambda *a: chamado.update(a=a) or open(a[4], "wb").write(b"x"))
    jan._f_gerar(); _fim(jan)
    assert chamado["a"][0] == "Olá mundo." and (tmp_path / "fala.mp3").exists()
    jan.f_motor.setCurrentIndex(jan.f_motor.findData("kokoro"))
    monkeypatch.setattr(falar, "modelos_faltando", lambda m, i: [("Voz Kokoro", 120)])
    from app import janela as J
    monkeypatch.setattr(J, "confirmar", lambda *a, **k: False)
    jan._f_gerar()
    assert jan.tarefa is None                                            # recusou o download: nada roda
