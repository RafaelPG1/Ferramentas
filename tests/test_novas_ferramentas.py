"""Motores novos (sem Qt): ajustar legendas, comparar, espaço, backup, mídia. Mídia precisa de ffmpeg."""
import os
import shutil
import subprocess
import time

import pytest

from app import ajustar_legendas as L, backup, comparar, espaco, midia
from app.duplicadas import Cancelado

SRT = "1\n00:00:01,000 --> 00:00:02,500\nOi\n\n2\n00:00:03,000 --> 00:00:04,000\nTudo\nbem\n"


def _w(p, txt="x", mt=None):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(txt)
    if mt:
        os.utime(p, (mt, mt))
    return p


# ---------- legendas
def test_srt_vtt_ida_e_volta():
    f = L.ler(SRT)
    vtt = L.escrever_vtt(f)
    assert vtt.startswith("WEBVTT") and "00:00:01.000 --> 00:00:02.500" in vtt
    assert L.ler(vtt) == f
    assert L.ler(L.escrever_srt(f)) == f


def test_vtt_sem_hora_e_com_nota():
    f = L.ler("WEBVTT\n\nNOTE x\n\n01:02.500 --> 01:03.000 align:start\nA\n")
    assert f[0].ini == 62.5 and f[0].texto == "A"


def test_deslocar_negativo_corta_e_remove():
    f = L.ler(SRT)
    novas, sumiram = L.deslocar(f, -2.0)
    assert sumiram == 0 and novas[0].ini == 0 and novas[0].fim == 0.5 and novas[1].ini == 1.0
    novas, sumiram = L.deslocar(f, -3.0)
    assert sumiram == 1 and len(novas) == 1


def test_juntar_e_dividir():
    f = L.ler(SRT)
    j = L.juntar([f, f], intervalo=1.0)
    assert len(j) == 4 and j[2].ini == 6.0
    antes, depois = L.dividir(f, 2.0)
    assert antes[0].fim == 2.0 and depois[0].ini == 0 and depois[0].fim == 0.5 and depois[1].ini == 1.0


def test_ler_invalido_e_nome_livre(tmp_path):
    with pytest.raises(ValueError):
        L.ler("nada aqui")
    p = tmp_path / "a.srt"
    p.write_text(SRT, encoding="cp1252")
    assert L.ler_arquivo(str(p))[1] == "srt"
    novo = L.nome_livre(str(p), ".ajustado", "srt")
    L.salvar(novo, L.ler(SRT), "srt")
    assert L.nome_livre(str(p), ".ajustado", "srt").endswith("(1).srt")


# ---------- comparar
def test_comparar(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _w(a / "igual.txt", "1"); _w(b / "igual.txt", "1")
    _w(a / "so_a.txt"); _w(b / "so_b.txt")
    _w(a / "sub/d.txt", "aaa"); _w(b / "sub/d.txt", "bbb")      # mesmo tamanho, conteúdo diferente
    _w(a / "t.txt", "1"); _w(b / "t.txt", "12")
    r = comparar.comparar(str(a), str(b))
    assert [x[0] for x in r.so_a] == ["so_a.txt"] and [x[0] for x in r.so_b] == ["so_b.txt"]
    assert sorted(d.rel for d in r.diferentes) == [os.path.join("sub", "d.txt"), "t.txt"]
    assert r.iguais == 1


def test_comparar_cancela(tmp_path):
    _w(tmp_path / "a/x"); _w(tmp_path / "b/x")
    with pytest.raises(Cancelado):
        comparar.comparar(str(tmp_path / "a"), str(tmp_path / "b"), cancelado=lambda: True)


# ---------- espaço
def test_espaco(tmp_path):
    _w(tmp_path / "x.bin", "1234")
    _w(tmp_path / "s1/a.bin", "12"); _w(tmp_path / "s1/s2/b.bin", "123456")
    r = espaco.analisar(str(tmp_path))
    assert r.total[str(tmp_path)] == 12 and r.total[str(tmp_path / "s1")] == 8
    assert r.subpastas(str(tmp_path / "s1")) == [(str(tmp_path / "s1/s2"), 6)]
    assert r.maiores[0][0] == 6 and r.arquivos == 3


# ---------- backup
def test_backup_incremental(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    b.mkdir()
    _w(a / "n.txt", "novo"); _w(a / "s/m.txt", "v1", mt=1_000_000)
    p = backup.planejar(str(a), str(b))
    assert len(p.novos) == 2 and not p.mudados
    n, u, erros, _ = backup.executar(p)
    assert (n, u, erros) == (2, 0, []) and (b / "s/m.txt").read_text() == "v1"
    assert backup.planejar(str(a), str(b)).vazio                       # 2ª vez: nada a fazer
    _w(b / "so_b.txt", "meu")                                          # nunca apaga em B
    _w(a / "s/m.txt", "v2-maior", mt=time.time())
    p = backup.planejar(str(a), str(b))
    assert len(p.mudados) == 1 and p.so_em_b == 1
    backup.executar(p)
    assert (b / "s/m.txt").read_text() == "v2-maior" and (b / "so_b.txt").exists()
    velhas = [f for f in (b / backup.VERSOES).rglob("m.txt")]
    assert len(velhas) == 1 and velhas[0].read_text() == "v1"
    assert backup.planejar(str(a), str(b)).vazio                       # a pasta de versões não conta


def test_backup_b_dentro_de_a_e_a_dentro_de_b(tmp_path):
    a = tmp_path / "a"; _w(a / "f.txt")
    (a / "bk").mkdir()
    p = backup.planejar(str(a), str(a / "bk"))
    assert [r for r, _ in p.novos] == ["f.txt"]
    backup.executar(p)
    assert backup.planejar(str(a), str(a / "bk")).vazio
    with pytest.raises(ValueError):
        backup.validar(str(a), str(a))
    with pytest.raises(ValueError):                                     # origem dentro do backup
        backup.validar(str(a), str(tmp_path))


def test_backup_cancela_sem_deixar_temp(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"; b.mkdir(); _w(a / "f.txt")
    with pytest.raises(Cancelado):
        backup.executar(backup.planejar(str(a), str(b)), cancelado=lambda: True)
    assert list(b.iterdir()) == []


# ---------- mídia
pytestmark_media = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sem ffmpeg")


@pytest.fixture(scope="module")
def videos(tmp_path_factory):
    d = tmp_path_factory.mktemp("vid")
    out = []
    for n, cor in enumerate(("red", "blue")):
        p = d / f"v{n}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color={cor}:s=160x90:d=4:r=10",
                        "-f", "lavfi", "-i", "sine=frequency=440:d=4", "-shortest", "-c:v", "libx264", "-c:a", "aac", str(p)], check=True)
        out.append(str(p))
    return out


@pytestmark_media
def test_midia_audio_cortar_juntar_comprimir(videos, tmp_path):
    v = videos[0]
    mp3 = midia.extrair_audio(v, str(tmp_path / "a.mp3"), "mp3")
    assert mp3.stat().st_size > 0
    with pytest.raises(midia.Erro):
        midia.extrair_audio(v, str(mp3))                                # não sobrescreve
    c = midia.cortar(v, str(tmp_path / "c.mp4"), "1", "3")
    assert 1.8 < midia.info(c).duration < 2.3
    r = midia.cortar(v, str(tmp_path / "r.mp4"), "1", "3", "remover")
    assert 1.8 < midia.info(r).duration < 2.3
    j = midia.juntar(videos, str(tmp_path / "j.mp4"))
    assert 7.5 < midia.info(j).duration < 8.5
    z = midia.comprimir(v, str(tmp_path / "z.mp4"), "forte")
    assert midia.info(z).height <= 90
    assert midia.nome_livre(v, ".comprimido", "mp4").endswith(".comprimido.mp4")


@pytestmark_media
def test_midia_cancelar_nao_deixa_lixo(videos, tmp_path):
    with pytest.raises(Cancelado):
        midia.comprimir(videos[0], str(tmp_path / "z.mp4"), cancelado=lambda: True)
    assert list(tmp_path.iterdir()) == []
