"""Tudo que usa FFmpeg: ler duração/áudio, anexar legenda (faixa) ou gravar legenda na imagem."""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np


class VideoErro(Exception):
    """Erro com mensagem pronta para o usuário."""


def achar_ffmpeg():
    """FFmpeg a usar, em ordem: variável LEGENDADOR_FFMPEG -> bin/ da habilidade -> o que vem no pacote
    imageio-ffmpeg (dentro do .venv da habilidade) -> o do PATH do sistema (por último, para não depender dele)."""
    escolhido = os.environ.get("LEGENDADOR_FFMPEG")
    if escolhido and Path(escolhido).is_file():
        return escolhido
    pasta_bin = Path(__file__).resolve().parents[1] / "bin"
    for nome in ("ffmpeg.exe", "ffmpeg"):
        if (pasta_bin / nome).is_file():
            return str(pasta_bin / nome)
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    raise VideoErro("FFmpeg não encontrado. Rode o Setup (python setup.py --so-habilidades) ou coloque o ffmpeg.exe "
                    "na pasta bin\\ da habilidade.")


def _rodar(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p


def info_video(ffmpeg, video):
    """Retorna duração em segundos. Falha se o arquivo não abre ou não tem áudio."""
    p = _rodar([ffmpeg, "-hide_banner", "-i", str(video)])  # sem saída: ffmpeg retorna erro, mas imprime os dados
    txt = p.stderr
    if "No such file" in txt or "Invalid data found" in txt:
        raise VideoErro(f"Não consegui abrir o arquivo: {video}")
    if " Audio:" not in txt:
        raise VideoErro("O arquivo não tem faixa de áudio para transcrever.")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", txt)
    dur = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0
    return dur


def extrair_audio(ffmpeg, video):
    """Decodifica o áudio para float32 mono 16 kHz (formato que o Whisper espera)."""
    p = subprocess.run([ffmpeg, "-v", "error", "-i", str(video), "-vn", "-f", "f32le", "-ac", "1",
                        "-ar", "16000", "-"], capture_output=True)
    if p.returncode != 0:
        raise VideoErro("Falha ao extrair o áudio: " + p.stderr.decode("utf-8", "replace")[-400:])
    audio = np.frombuffer(p.stdout, dtype=np.float32).copy()
    if audio.size == 0:
        raise VideoErro("O áudio extraído está vazio.")
    return audio


def embutir_solta(ffmpeg, video, srt, saida, iso3, titulo):
    """Legenda como faixa selecionável (MKV, sem recodificar: rápido e sem perda)."""
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(video), "-i", str(srt),
           "-map", "0:v?", "-map", "0:a?", "-map", "1:0", "-c", "copy", "-c:s", "srt",
           "-metadata:s:s:0", f"language={iso3}", "-metadata:s:s:0", f"title={titulo}", str(saida)]
    p = _rodar(cmd)
    if p.returncode != 0:
        raise VideoErro("Não consegui anexar a legenda: " + p.stderr.strip()[-600:])


def tem_filtro_legenda(ffmpeg):
    p = _rodar([ffmpeg, "-hide_banner", "-filters"])
    return bool(re.search(r"\bsubtitles\b", p.stdout))


def _dimensoes_do_texto(txt):
    """Extrai (largura, altura) EXIBIDAS da saída de 'ffmpeg -i': considera a proporção do pixel (SAR) e a rotação
    gravada por celulares (vídeo 'deitado' com rotation=90 é exibido em pé). None se não achar."""
    linha = next((l for l in txt.splitlines() if " Video:" in l and "attached pic" not in l), None)
    m = re.search(r",\s*(\d{2,5})x(\d{2,5})\b", linha or "")
    if not m:
        return None
    w, h = int(m[1]), int(m[2])
    sar = re.search(r"SAR (\d+):(\d+)", linha)
    if sar and int(sar[2]) and int(sar[1]) != int(sar[2]):
        w = round(w * int(sar[1]) / int(sar[2]))
    rot = re.search(r"rotation of (-?\d+(?:\.\d+)?) degrees", txt) or re.search(r"rotate\s*:\s*(-?\d+)", txt)
    if rot and round(abs(float(rot[1]))) % 180 == 90:
        w, h = h, w
    return w, h


def dimensoes_video(ffmpeg, arquivo):
    return _dimensoes_do_texto(_rodar([ffmpeg, "-hide_banner", "-i", str(arquivo)]).stderr)


ESTILO_PADRAO = {
    "fonte": "Arial", "arquivo_fonte": None,        # família instalada, ou um arquivo .ttf/.otf (tem prioridade)
    "tamanho": 100,                                  # % do tamanho automático (que já se adapta ao formato do vídeo)
    "cor_texto": "#FFFFFF",
    "contorno": True, "cor_contorno": "#000000",
    "fundo": False, "cor_fundo": "#000000", "opacidade_fundo": 70,
    "alinhamento": "centro",                         # esquerda | centro | direita
    "margem_v": 7.6,                                 # % da altura, da borda de baixo até a base do texto
}


def estilo_padrao():
    return dict(ESTILO_PADRAO)


def normalizar_estilo(estilo=None):
    """Completa o que faltar com o padrão e corrige valores inválidos (nunca falha por causa do estilo)."""
    e = estilo_padrao()
    for k, val in dict(estilo or {}).items():
        if k in e:
            e[k] = val

    def num(chave, lo, hi, tipo):
        try:
            e[chave] = min(hi, max(lo, tipo(e[chave])))
        except (TypeError, ValueError):
            e[chave] = ESTILO_PADRAO[chave]
    num("tamanho", 30, 300, int)
    num("margem_v", 0.0, 90.0, float)
    num("opacidade_fundo", 0, 100, int)
    for k in ("cor_texto", "cor_contorno", "cor_fundo"):
        if not (isinstance(e[k], str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", e[k])):
            e[k] = ESTILO_PADRAO[k]
    for k in ("contorno", "fundo"):
        e[k] = bool(e[k])
    if e["alinhamento"] not in ("esquerda", "centro", "direita"):
        e["alinhamento"] = "centro"
    if not (isinstance(e["fonte"], str) and e["fonte"].strip()):
        e["fonte"] = ESTILO_PADRAO["fonte"]
    if not (isinstance(e["arquivo_fonte"], str) and e["arquivo_fonte"]):
        e["arquivo_fonte"] = None
    return e


def carregar_estilo(origem=None):
    """origem: None | dict | caminho de um .json. Retorna o estilo completo e validado."""
    if isinstance(origem, (str, Path)):
        try:
            origem = json.loads(Path(origem).read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise ValueError(f"Não consegui ler o estilo da legenda em {origem}: {e}")
    return normalizar_estilo(origem)


def _ass_cor(hex_, opacidade=100):
    """'#RRGGBB' -> '&HAABBGGRR' do ASS (a ordem é BGR e o alfa é INVERTIDO: 00 = opaco, FF = transparente)."""
    h = hex_.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"&H{round((100 - opacidade) / 100 * 255):02X}{b:02X}{g:02X}{r:02X}"


def estilo_ass(layout, estilo=None):
    """Texto do force_style do libass para o estilo escolhido.
    Posição: SEMPRE alinhado embaixo (1/2/3) e a altura controlada por MarginV. Não uso alinhamento de topo/meio
    porque o ffmpeg interpreta esses números pelo padrão ANTIGO do SSA (Alignment=8 sai no meio, 5 no topo),
    que difere do ASS atual: os valores 1, 2 e 3 são iguais nos dois."""
    e = normalizar_estilo(estilo)
    nome = re.sub(r"[',:\\]", " ", e["fonte"]).strip() or "Arial"
    p = [f"FontName={nome}", f"FontSize={layout['fonte']}", f"PrimaryColour={_ass_cor(e['cor_texto'])}", "Shadow=0"]
    if e["fundo"]:
        # BorderStyle=3 = caixa opaca; no libass a cor da caixa é a OutlineColour e o Outline vira a folga
        p += ["BorderStyle=3", f"Outline={max(1.5, round(layout['fonte'] * 0.2, 1))}",
              f"OutlineColour={_ass_cor(e['cor_fundo'], e['opacidade_fundo'])}"]
    else:
        p += ["BorderStyle=1", f"Outline={layout['contorno'] if e['contorno'] else 0}",
              f"OutlineColour={_ass_cor(e['cor_contorno'])}"]
    alin = {"esquerda": 1, "centro": 2, "direita": 3}[e["alinhamento"]]
    p += [f"Alignment={alin}", f"MarginV={round(e['margem_v'] / 100 * 288)}"]
    if alin != 2:
        p += ["MarginL=12", "MarginR=12"]
    return ",".join(p)


def layout_legenda(largura, altura, escala=1.0):
    """Tamanho da legenda gravada, adaptado ao FORMATO do vídeo. O libass mede a fonte pela ALTURA (20 = 7% da
    altura), o que fica enorme em vídeo vertical (9:16). Por isso a referência é min(altura, 0,8 x largura):
    em vídeo horizontal (16:9, 4:3) nada muda (fonte 20 = ~3,9% da largura); em vertical a letra passa a ~5,6% da
    LARGURA (um pouco maior que no horizontal, porque a tela do celular é pequena)."""
    ref = min(altura, largura * 0.8)
    fonte = round(20 * ref / altura * escala, 1)
    return {"fonte": fonte, "contorno": max(1.0, round(2 * fonte / 20, 1)), "px": fonte / 288 * altura,
            "largura": largura}


def chars_por_linha(layout, sem_espaco=False):
    """Quantos caracteres cabem numa linha (~82% da largura). Letra latina ~0,5 em; ideogramas ~1 em."""
    return max(8, int(0.82 * layout["largura"] / (layout["px"] * (1.0 if sem_espaco else 0.5))))


def embutir_fixa(ffmpeg, video, srt, saida, duracao, progresso, crf=20, preset="veryfast", tamanho_fonte=20,
                 contorno=2, copiar_audio=False, force_style=None, arquivo_fonte=None):
    """Grava a legenda na imagem (MP4 H.264). Recodifica o vídeo: lento em CPU.
    O .srt é copiado para um nome simples e o ffmpeg roda na pasta dele, evitando os problemas de
    escape do Windows (C:\\, acentos, vírgulas e colchetes) dentro do filtro."""
    if not tem_filtro_legenda(ffmpeg):
        raise VideoErro("Este FFmpeg não tem o filtro 'subtitles' (libass). Instale a versão completa: "
                        "winget install Gyan.FFmpeg  — ou use  --embutir solta.")
    pasta = Path(saida).parent
    temp = pasta / "_legenda_temp.srt"
    shutil.copyfile(srt, temp)
    estilo = force_style or f"FontName=Arial,FontSize={tamanho_fonte},Outline={contorno},Shadow=0,MarginV=22"
    fontes = pasta / "_fontes_temp"
    extra = ""
    if arquivo_fonte and Path(arquivo_fonte).is_file():
        fontes.mkdir(exist_ok=True)
        shutil.copyfile(arquivo_fonte, fontes / Path(arquivo_fonte).name)
        extra = f":fontsdir={fontes.name}"                 # caminho RELATIVO (o ffmpeg roda nessa pasta): sem escape
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(Path(video).resolve()),
           "-vf", f"subtitles=_legenda_temp.srt{extra}:force_style='{estilo}'",
           "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
           *(["-c:a", "copy"] if copiar_audio else ["-c:a", "aac", "-b:a", "192k"]),
           "-movflags", "+faststart", Path(saida).name]
    try:
        with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as errf, \
                subprocess.Popen(cmd + ["-progress", "pipe:1", "-nostats"], cwd=pasta, stdout=subprocess.PIPE,
                                 stderr=errf, text=True, encoding="utf-8", errors="replace") as proc:
            try:
                for linha in proc.stdout:
                    if linha.startswith(("out_time_us=", "out_time_ms=")) and duracao:
                        try:
                            progresso("Gravando legenda na imagem",
                                      min(int(linha.split("=", 1)[1]) / 1_000_000 / duracao, 1.0))
                        except ValueError:
                            pass
            except BaseException:
                proc.kill()                    # Cancelar / erro: não deixa o ffmpeg rodando em segundo plano
                raise
            codigo = proc.wait()
            errf.seek(0)
            err = errf.read()
        if codigo != 0:
            raise VideoErro("O FFmpeg falhou ao gravar a legenda: " + err.strip()[-600:])
    finally:
        temp.unlink(missing_ok=True)
        shutil.rmtree(fontes, ignore_errors=True)


def _dims_previa(largura, altura, maximo):
    k = min(1.0, maximo / max(largura, altura))
    return max(2, round(largura * k) // 2 * 2), max(2, round(altura * k) // 2 * 2)


def previa_fundo(ffmpeg, largura, altura, video=None, fundo_cor="#000000", maximo=720):
    """Fundo da prévia como RGB uint8 (altura, largura, 3): um quadro do vídeo (se informado) ou uma cor lisa.
    Retorna (array, w, h) já reduzidos para 'maximo' no lado maior."""
    w, h = _dims_previa(largura, altura, maximo)
    tentativas = []
    if video:
        for ss in (["-ss", "1"], []):
            tentativas.append([ffmpeg, "-v", "error", *ss, "-i", str(Path(video).resolve()), "-frames:v", "1",
                               "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
    tentativas.append([ffmpeg, "-v", "error", "-f", "lavfi", "-i", f"color=c=0x{fundo_cor.lstrip('#')}:s={w}x{h}:d=1",
                       "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
    for cmd in tentativas:
        p = subprocess.run(cmd, capture_output=True)
        if p.returncode == 0 and len(p.stdout) == w * h * 3:
            return np.frombuffer(p.stdout, np.uint8).reshape(h, w, 3).copy(), w, h
    raise VideoErro("Não consegui gerar o fundo da prévia.")


def camada_legenda(ffmpeg, largura, altura, estilo, maximo=720, texto="Assim fica a sua legenda\npor cima do vídeo"):
    """A legenda SOZINHA, como imagem RGBA com cor pré-multiplicada (altura, largura, 4) e transparência exata, para a
    janela de estilo poder MOVÊ-LA e compô-la sobre qualquer fundo sem chamar o FFmpeg de novo.
    O filtro de legenda não escreve transparência; então o libass desenha a mesma legenda sobre PRETO e sobre BRANCO
    (num só FFmpeg) e a conta sai exata: cor = render sobre preto (já pré-multiplicada) e alfa = 1 - (branco - preto)."""
    e = normalizar_estilo(estilo)
    w, h = _dims_previa(largura, altura, maximo)
    lay = layout_legenda(w, h, e["tamanho"] / 100)
    pasta = Path(tempfile.mkdtemp(prefix="camada_legenda_"))
    try:
        (pasta / "p.srt").write_text(f"1\n00:00:00,000 --> 00:00:09,000\n{texto}\n", "utf-8")
        extra = ""
        if e["arquivo_fonte"] and Path(e["arquivo_fonte"]).is_file():
            (pasta / "f").mkdir()
            shutil.copyfile(e["arquivo_fonte"], pasta / "f" / Path(e["arquivo_fonte"]).name)
            extra = ":fontsdir=f"
        f = f"subtitles=p.srt{extra}:force_style='{estilo_ass(lay, e)}'"
        cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:d=1", "-f", "lavfi", "-i",
               f"color=c=white:s={w}x{h}:d=1", "-filter_complex", f"[0:v]{f}[a];[1:v]{f}[b];[a][b]hstack", "-frames:v", "1",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        p = subprocess.run(cmd, cwd=pasta, capture_output=True)
        if p.returncode != 0 or len(p.stdout) != 2 * w * h * 3:
            raise VideoErro("Não consegui desenhar a legenda de exemplo: " + p.stderr.decode("utf-8", "replace")[-300:])
        par = np.frombuffer(p.stdout, np.uint8).reshape(h, 2 * w, 3)
        preto, branco = par[:, :w].astype(np.int16), par[:, w:].astype(np.int16)
        alfa = np.clip(255 - (branco - preto).mean(axis=2), 0, 255)
        rgba = np.dstack([preto.astype(np.uint8), np.rint(alfa).astype(np.uint8)])
        return np.ascontiguousarray(rgba), w, h
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def compor(fundo_rgb, camada_rgba, dy=0):
    """Compõe a camada (cor pré-multiplicada) sobre o fundo, deslocada 'dy' pixels PARA CIMA. Devolve RGB uint8."""
    h = fundo_rgb.shape[0]
    cam = np.zeros_like(camada_rgba)
    dy = int(round(dy))
    if dy >= 0:
        cam[:h - dy] = camada_rgba[dy:]
    else:
        cam[-dy:] = camada_rgba[:h + dy]
    a = cam[..., 3:4].astype(np.float32) / 255
    return np.clip(cam[..., :3] + fundo_rgb * (1 - a) + 0.5, 0, 255).astype(np.uint8)


def previa_legenda(ffmpeg, largura, altura, estilo, destino, video=None, fundo_cor="#000000", maximo=960,
                   texto="Assim fica a sua legenda\npor cima do vídeo"):
    """Gera um PNG com uma legenda de exemplo, desenhada pelo MESMO libass que grava a legenda de verdade (então
    fonte, cor, caixa e posição aparecem exatamente como ficarão). Fundo: um quadro do 'video' (se informado) ou
    uma cor lisa do tamanho/formato do vídeo. Retorna o caminho do PNG."""
    e = normalizar_estilo(estilo)
    k = min(1.0, maximo / max(largura, altura))
    w, h = max(2, round(largura * k) // 2 * 2), max(2, round(altura * k) // 2 * 2)
    lay = layout_legenda(w, h, e["tamanho"] / 100)
    pasta = Path(tempfile.mkdtemp(prefix="previa_legenda_"))
    try:
        (pasta / "p.srt").write_text(f"1\n00:00:00,000 --> 00:00:09,000\n{texto}\n", "utf-8")
        extra = ""
        if e["arquivo_fonte"] and Path(e["arquivo_fonte"]).is_file():
            (pasta / "f").mkdir()
            shutil.copyfile(e["arquivo_fonte"], pasta / "f" / Path(e["arquivo_fonte"]).name)
            extra = ":fontsdir=f"
        filtro = f"subtitles=p.srt{extra}:force_style='{estilo_ass(lay, e)}'"
        out = Path(destino).resolve()
        tentativas = []
        if video:
            tentativas.append([ffmpeg, "-y", "-v", "error", "-ss", "1", "-i", str(Path(video).resolve()),
                               "-frames:v", "1", "-vf", f"scale={w}:{h},{filtro}", str(out)])
            tentativas.append([ffmpeg, "-y", "-v", "error", "-i", str(Path(video).resolve()),
                               "-frames:v", "1", "-vf", f"scale={w}:{h},{filtro}", str(out)])
        tentativas.append([ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i",
                           f"color=c=0x{fundo_cor.lstrip('#')}:s={w}x{h}:d=1", "-frames:v", "1", "-vf", filtro, str(out)])
        erro = ""
        for cmd in tentativas:
            out.unlink(missing_ok=True)
            p = subprocess.run(cmd, cwd=pasta, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if p.returncode == 0 and out.exists():
                return out
            erro = p.stderr.strip()[-400:]
        raise VideoErro("Não consegui gerar a prévia da legenda: " + erro)
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def tem_video(ffmpeg, arquivo):
    """True se o arquivo tem imagem (False para mp3/wav/m4a...). Capa de álbum não conta."""
    txt = _rodar([ffmpeg, "-hide_banner", "-i", str(arquivo)]).stderr
    return any(" Video:" in l and "attached pic" not in l for l in txt.splitlines())


def _rodar_com_progresso(cmd, duracao, rotulo, progresso, cwd=None):
    """Roda o ffmpeg mostrando porcentagem. Retorna (código, texto de erro)."""
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as errf, \
            subprocess.Popen(cmd[:1] + ["-progress", "pipe:1", "-nostats"] + cmd[1:], cwd=cwd, stdout=subprocess.PIPE,
                             stderr=errf, text=True, encoding="utf-8", errors="replace") as proc:
        try:
            for linha in proc.stdout:
                if linha.startswith(("out_time_us=", "out_time_ms=")) and duracao:
                    try:
                        progresso(rotulo, min(int(linha.split("=", 1)[1]) / 1_000_000 / duracao, 1.0))
                    except ValueError:
                        pass
        except BaseException:
            proc.kill()                        # Cancelar / erro: não deixa o ffmpeg rodando em segundo plano
            raise
        codigo = proc.wait()
        errf.seek(0)
        return codigo, errf.read()


def montar_dublado(ffmpeg, video, trilha_wav, saida, duracao, progresso, vol_original=0.0, iso3="por", titulo="Dublagem"):
    """Gera o arquivo final: IMAGEM ORIGINAL (copiada, sem recodificar) + áudio dublado (AAC).
    vol_original 0 = silencia a fala original; 0.1–0.3 = deixa o áudio original baixinho ao fundo.
    Se o vídeo não puder ser copiado para MP4, recodifica (H.264) automaticamente. Áudio puro vira .m4a."""
    saida = Path(saida)
    com_imagem = tem_video(ffmpeg, video)
    if not com_imagem:
        saida = saida.with_suffix(".m4a")
    entradas = [ffmpeg, "-y", "-v", "error", "-i", str(Path(video).resolve()), "-i", str(trilha_wav)]
    if vol_original > 0:
        filtro = (f"[0:a:0]volume={vol_original:.3f}[o];[1:a:0]anull[d];"
                  f"[o][d]amix=inputs=2:duration=longest:normalize=0[a]")
        mapa_audio = ["-filter_complex", filtro, "-map", "[a]"]
    else:
        mapa_audio = ["-map", "1:a:0"]
    meta = ["-metadata:s:a:0", f"language={iso3}", "-metadata:s:a:0", f"title={titulo}"]
    audio = ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"] + meta
    fim = ["-movflags", "+faststart", str(saida)]

    if not com_imagem:
        cmd = entradas + mapa_audio + ["-vn"] + audio + fim
        cod, err = _rodar_com_progresso(cmd, duracao, "Exportando áudio dublado", progresso)
        if cod != 0:
            raise VideoErro("O FFmpeg falhou ao gerar o áudio dublado: " + err.strip()[-600:])
        return saida

    copiar = entradas + ["-map", "0:v:0"] + mapa_audio + ["-c:v", "copy"] + audio + ["-shortest"] + fim
    cod, err = _rodar_com_progresso(copiar, duracao, "Exportando vídeo dublado", progresso)
    if cod != 0:
        progresso("Exportando vídeo dublado", 0)
        print("\n  A imagem não pôde ser copiada sem recodificar; recodificando em H.264 (mais lento)...", flush=True)
        recod = entradas + ["-map", "0:v:0"] + mapa_audio + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                                                             "-pix_fmt", "yuv420p"] + audio + ["-shortest"] + fim
        cod, err = _rodar_com_progresso(recod, duracao, "Recodificando vídeo", progresso)
        if cod != 0:
            Path(saida).unlink(missing_ok=True)
            raise VideoErro("O FFmpeg falhou ao gerar o vídeo dublado: " + err.strip()[-600:])
    return saida
