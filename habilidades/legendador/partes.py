"""Vídeos MUITO longos: dividir em partes grandes (~1 h), processar cada uma e juntar os resultados no fim.

Por quê: o programa carrega o áudio inteiro na RAM (e a dublagem monta a trilha inteira também). Em um vídeo de 10 h
isso passa de vários GB e o programa trava/dá erro. Em partes de ~1 h cada etapa usa pouca memória, e se algo falhar
na parte 7, ao rodar de novo as partes 1 a 6 já prontas são reaproveitadas.

Regras de divisão (de propósito NÃO corta em pedaços pequenos):
  - até 1 h 20 min (com parte = 60 min): não divide;
  - acima disso: n = teto(duração / parte) partes IGUAIS. Ex.: 1 h 30 -> 2 x 45 min; 3 h -> 3 x 1 h; 10 h -> 10 x 1 h.
O corte é feito SEM recodificar (-c copy): rápido e sem perda; cai no quadro-chave mais próximo (alguns segundos).
Os tempos das legendas de cada parte são somados à duração REAL das partes anteriores, então a junção fica certa.
"""
import json
import math
import re
import shutil
from pathlib import Path

import video as V

PARTE_MIN_PADRAO = 60          # minutos por parte
FOLGA = 1.34                   # só divide se a duração passar de FOLGA x parte (evita sobrar um pedacinho)


def planejar(duracao, parte_min):
    """Retorna os instantes de corte (em segundos). Lista vazia = não precisa dividir."""
    if not parte_min or parte_min <= 0 or not duracao:
        return []
    parte = parte_min * 60.0
    if duracao <= parte * FOLGA:
        return []
    n = math.ceil(duracao / parte)
    return [duracao * i / n for i in range(1, n)]


def espaco_necessario(tamanho_bytes, modo):
    """Estimativa grosseira de disco livre exigido: cortes (1x o original) + resultado por parte (dublar/legendar
    geram outro vídeo do mesmo tamanho) + a junção final (mais 1x)."""
    return int(tamanho_bytes * (3.2 if modo in ("dublar", "legendar") else 1.3))


def checar_espaco(pasta, tamanho_bytes, modo):
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    livre = shutil.disk_usage(pasta).free
    precisa = espaco_necessario(tamanho_bytes, modo)
    if livre < precisa:
        raise V.VideoErro(
            f"Pouco espaço em disco para dividir este vídeo: livre {livre / 1024 ** 3:.1f} GB, "
            f"preciso de ~{precisa / 1024 ** 3:.1f} GB em {pasta.anchor or pasta}. Libere espaço ou escolha outra "
            f"pasta de saída.")


def nome_parte(stem, i):
    return f"{stem}_parte{i:02d}"


def cortar(ffmpeg, video, cortes, pasta, stem, duracao, progresso):
    """Corta 'video' nos instantes 'cortes' (sem recodificar) para pasta\\<stem>_parteNN<ext>.
    Retorna a lista de arquivos, em ordem."""
    video = Path(video)
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    for velho in pasta.glob(f"{stem}_parte*"):
        velho.unlink(missing_ok=True)
    mapa = ["-map", "0:v:0", "-map", "0:a:0"] if V.tem_video(ffmpeg, video) else ["-map", "0:a:0"]
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(video.resolve()), *mapa, "-c", "copy",
           "-f", "segment", "-segment_times", ",".join(f"{t:.3f}" for t in cortes),
           "-segment_start_number", "1", "-reset_timestamps", "1",
           str(pasta / f"{stem}_parte%02d{video.suffix.lower()}")]
    cod, err = V._rodar_com_progresso(cmd, duracao, "Dividindo o vídeo em partes", progresso)
    if cod != 0:
        raise V.VideoErro("Não consegui dividir o vídeo em partes: " + err.strip()[-500:])
    achados = []
    for p in pasta.glob(f"{stem}_parte*{video.suffix.lower()}"):
        m = re.fullmatch(re.escape(stem) + r"_parte(\d+)", p.stem)
        if m and p.stat().st_size > 0:
            achados.append((int(m[1]), p))
    achados.sort()
    if len(achados) < 2:
        raise V.VideoErro("A divisão em partes não gerou arquivos suficientes (o vídeo pode ter poucos quadros-chave).")
    return [p for _, p in achados]


# ----------------------------------------------------------------------------- juntar resultados
_TEMPO = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")


def _seg(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000


def ler_srt(caminho):
    """Retorna [(ini, fim, texto)]."""
    txt = Path(caminho).read_text("utf-8-sig", errors="replace").replace("\r\n", "\n")
    blocos = []
    for bloco in re.split(r"\n\s*\n", txt.strip()):
        linhas = bloco.split("\n")
        for i, l in enumerate(linhas):
            m = _TEMPO.search(l)
            if m:
                blocos.append((_seg(*m.groups()[:4]), _seg(*m.groups()[4:]), "\n".join(linhas[i + 1:]).strip()))
                break
    return blocos


def juntar_srt(arquivos, deslocamentos, saida):
    """Junta vários .srt somando o deslocamento (em s) de cada um; renumera os blocos."""
    from legendas import escrever_srt
    todos = []
    for arq, off in zip(arquivos, deslocamentos):
        todos += [{"ini": a + off, "fim": b + off, "texto": t} for a, b, t in ler_srt(arq)]
    escrever_srt(todos, Path(saida))
    return Path(saida)


def juntar_txt(arquivos, saida):
    partes = [Path(a).read_text("utf-8", errors="replace").strip("\n") for a in arquivos]
    Path(saida).write_text("\n".join(p for p in partes if p) + "\n", "utf-8")
    return Path(saida)


def juntar_midia(ffmpeg, arquivos, saida):
    """Concatena vídeos/áudios que têm os MESMOS codecs (como as partes do mesmo vídeo), sem recodificar."""
    saida = Path(saida)
    lista = saida.with_name(saida.stem + "._lista.txt")
    lista.write_text("".join("file '{}'\n".format(str(Path(a).resolve()).replace("\\", "/").replace("'", "'\\''"))
                             for a in arquivos), "utf-8")
    try:
        saida.unlink(missing_ok=True)
        p = V._rodar([ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lista), "-map", "0",
                      "-c", "copy", "-movflags", "+faststart", str(saida)])
        if p.returncode != 0 or not saida.exists():
            raise V.VideoErro(f"Não consegui juntar as partes em {saida.name}: " + p.stderr.strip()[-500:])
    finally:
        lista.unlink(missing_ok=True)
    return saida


EXT_MIDIA = {".mp4", ".mkv", ".mov", ".webm", ".m4v", ".avi", ".m4a", ".mp3", ".wav", ".aac", ".ogg", ".flac"}


def rotulo_partes(ks, total):
    """'' se são todas as partes; senão algo como '_partes_2-3' ou '_partes_1_3_5' (para não confundir com o vídeo inteiro)."""
    ks = sorted(ks)
    if len(ks) == total:
        return ""
    if len(ks) > 1 and ks == list(range(ks[0], ks[-1] + 1)):
        return f"_partes_{ks[0]}-{ks[-1]}"
    return "_partes_" + "_".join(map(str, ks))


def juntar_resultados(ffmpeg, por_parte, stem, deslocamentos, pasta_final, stem_saida=None):
    """por_parte: lista de (número da parte, [arquivos gerados nela]), na ordem; os arquivos são nomeados
    '<stem>_parteNN<resto>'. deslocamentos: {número da parte: segundos a somar nas legendas}. Junta os de mesmo
    <resto> num único '<stem_saida><resto>' dentro de pasta_final (stem_saida = stem por padrão).
    Pode juntar só ALGUMAS partes (ex.: 2 e 3): a linha do tempo do resultado começa na primeira parte incluída.
    Retorna a lista de arquivos finais."""
    pasta_final = Path(pasta_final)
    pasta_final.mkdir(parents=True, exist_ok=True)
    stem_saida = stem_saida or stem
    grupos = {}                                   # resto -> [(número da parte, caminho)]
    for k, arquivos in por_parte:
        prefixo = nome_parte(stem, k)
        for a in arquivos:
            a = Path(a)
            if a.name.startswith(prefixo) and a.is_file():
                grupos.setdefault(a.name[len(prefixo):], []).append((k, a))
    finais = []
    for resto, itens in sorted(grupos.items()):
        ext = Path(resto).suffix.lower()
        destino = pasta_final / (stem_saida + resto)
        arqs = [a for _, a in itens]
        if ext == ".srt":
            juntar_srt(arqs, [deslocamentos[k] for k, _ in itens], destino)
        elif ext == ".txt":
            juntar_txt(arqs, destino)
        elif ext in EXT_MIDIA:
            if len(arqs) == 1:
                shutil.copyfile(arqs[0], destino)
            else:
                juntar_midia(ffmpeg, arqs, destino)
        else:
            continue
        finais.append(destino)
    return finais


def recortar_parte(ffmpeg, video, inicio, duracao, destino):
    """Refaz UM corte que foi apagado (sem recodificar). Pode ficar alguns segundos diferente do corte original,
    porque cai no quadro-chave mais próximo."""
    video, destino = Path(video), Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    mapa = ["-map", "0:v:0", "-map", "0:a:0"] if V.tem_video(ffmpeg, video) else ["-map", "0:a:0"]
    p = V._rodar([ffmpeg, "-y", "-v", "error", "-ss", f"{inicio:.3f}", "-i", str(video.resolve()), "-t",
                  f"{duracao:.3f}", *mapa, "-c", "copy", "-avoid_negative_ts", "make_zero", str(destino)])
    if p.returncode != 0 or not destino.exists() or destino.stat().st_size == 0:
        raise V.VideoErro(f"Não consegui refazer o corte {destino.name}: " + p.stderr.strip()[-400:])
    return destino


# ----------------------------------------------------------------------------- retomada
# Os "metadados" (plano de corte e marcas de parte pronta) levam o nome do vídeo, para dois vídeos poderem dividir
# a mesma pasta de cortes sem se misturar.
def _plano_path(pasta, stem):
    return Path(pasta) / f".plano_{stem}.json"


def _marca_path(pasta, stem, k):
    return Path(pasta) / f".{stem}_parte{k:02d}.ok"


def ler_plano(pasta, stem):
    try:
        return json.loads(_plano_path(pasta, stem).read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def gravar_plano(pasta, stem, plano):
    Path(pasta).mkdir(parents=True, exist_ok=True)
    _plano_path(pasta, stem).write_text(json.dumps(plano, indent=1), "utf-8")


def ler_marca(pasta, stem, k):
    try:
        return json.loads(_marca_path(pasta, stem, k).read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def gravar_marca(pasta, stem, k, dados):
    _marca_path(pasta, stem, k).write_text(json.dumps(dados, ensure_ascii=False), "utf-8")


def tamanho_usadas(feitas, cortes, ks):
    """Bytes ocupados pelos resultados e cortes das partes ks (para dizer ao usuário quanto libera)."""
    arqs = [Path(f) for k in ks for f in feitas.get(k, [])] + [Path(cortes[k - 1]) for k in ks]
    return sum(a.stat().st_size for a in arqs if a.is_file())


def apagar_usadas(stem, meta, feitas, cortes, ks):
    """Apaga os resultados e os cortes das partes ks (já juntadas) e as marcas de 'pronta'. Só mexe nesses arquivos."""
    for k in ks:
        for f in list(feitas.get(k, [])) + [Path(cortes[k - 1]), _marca_path(meta, stem, k)]:
            Path(f).unlink(missing_ok=True)


def apagar_do_video(stem, *pastas):
    """Apaga só o que pertence a este vídeo (cortes, resultados e metadados), sem mexer no resto das pastas."""
    for pasta in pastas:
        pasta = Path(pasta)
        if not pasta.is_dir():
            continue
        for f in list(pasta.glob(f"{stem}_parte*")) + list(pasta.glob(f".{stem}_parte*")) + [_plano_path(pasta, stem)]:
            if f.is_file():
                f.unlink(missing_ok=True)
