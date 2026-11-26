"""Adaptador da habilidade LEGENDADOR (habilidades/legendador): o motor roda DENTRO deste programa, sem subprocesso.

O motor (legendador_main.executar) e a thread de trabalho (gui.Trabalho) vêm da habilidade, sem alterações, exceto o nome
do arquivo main.py -> legendador_main.py (main.py agora é o ponto de entrada do projeto). Aqui ficam só: a conversão das
opções da tela para os argumentos do motor, a checagem do que falta instalar e o instalador dos modelos.
"""
import importlib.util
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1] / "habilidades" / "legendador"
sys.path.insert(0, str(RAIZ))              # a habilidade importa os módulos dela pelo nome simples (video, vozes, ...)
import gui as G                            # noqa: E402  (thread de trabalho, janela de estilo e de teste de voz)
import legendador_main as M                # noqa: E402
import linguas                             # noqa: E402
import video as V                          # noqa: E402
from traducao import NLLB_REPO             # noqa: E402
from vozes import KOKORO_LINGUA, VOZES_PIPER   # noqa: E402

EXT_MIDIA = G.EXTENSOES
MODOS = ("legendar", "transcrever", "dublar")
MODELOS = ("tiny", "base", "small", "medium", "turbo", "large-v3")
CONTEUDOS = ("nenhuma", "original", "traduzida", "ambas")
MB_WHISPER = {"tiny": 75, "base": 145, "small": 484, "medium": 1530, "large-v3": 3090, "turbo": 1620}
MB_NLLB, MB_PIPER = 620, 65                # estimativas da própria habilidade (traducao.py / preparar_modelos.py)
PACOTES = {"faster_whisper": "faster-whisper", "deep_translator": "deep-translator", "sentencepiece": "sentencepiece",
           "imageio_ffmpeg": "imageio-ffmpeg", "edge_tts": "edge-tts", "piper": "piper-tts", "sherpa_onnx": "sherpa-onnx",
           "kokoro_onnx": "kokoro-onnx", "numpy": "numpy"}
Cancelado = G.Cancelado


class LegendadorErro(Exception):
    pass


def precisa_traduzir(ui):
    return ui["modo"] == "dublar" or ui.get("conteudo") in ("traduzida", "ambas")


def envia(ui):
    """O que sai deste computador com estas opções (lista vazia = nada). Serve para pedir confirmação."""
    if ui.get("privado"):
        return []
    saem = []
    if precisa_traduzir(ui) and ui.get("tradutor", "auto") in ("auto", "google"):
        saem.append("o TEXTO falado no vídeo (Google Tradutor)")
    if ui["modo"] == "dublar" and ui.get("voz", "auto") in ("auto", "edge"):
        saem.append("o TEXTO da dublagem (voz online da Microsoft)")
    if ui.get("asr", "local") != "local":
        saem.append("o ÁUDIO do vídeo (transcrição na nuvem do Groq)")
    return saem


def argumentos(ui, saida):
    """Opções da tela -> argumentos do motor (o mesmo que gui.Janela._opcoes monta). Levanta LegendadorErro se inválidas."""
    try:
        modo, idioma = ui["modo"], linguas.normalizar(ui.get("idioma", "pt-BR"))
        origem = ui.get("origem", "auto")
        origem = "auto" if origem == "auto" else linguas.normalizar(origem)
    except ValueError as e:
        raise LegendadorErro(str(e)) from None
    if modo not in MODOS:
        raise LegendadorErro(f"Ação '{modo}' inválida. Use: {', '.join(MODOS)}.")
    if ui.get("modelo", "small") not in MODELOS:
        raise LegendadorErro(f"Modelo '{ui.get('modelo')}' não existe. Use: {', '.join(MODELOS)}.")
    conteudo = ui.get("conteudo", "traduzida")
    if conteudo not in CONTEUDOS or (modo == "legendar" and conteudo in ("nenhuma", "ambas")):
        raise LegendadorErro(f"Conteúdo '{conteudo}' não vale para '{modo}'.")
    if not 1.0 <= ui.get("vel_max", 1.5) <= 2.0 or not 0.0 <= ui.get("original_volume", 0.0) <= 1.0:
        raise LegendadorErro("Velocidade da voz fica entre 1.0 e 2.0; volume do original entre 0 e 1.")
    privado = bool(ui.get("privado"))
    voz = ui.get("voz", "auto")
    if privado and voz not in ("piper", "kokoro"):
        voz = "piper"                       # modo privado: nada de voz online
    legenda_dub = ui.get("legenda_dublada", "nenhuma")
    a = vars(M.ler_args([]))                # padrões do motor para tudo que a tela não pergunta
    a.pop("video")                           # o vídeo vem junto de cada arquivo (gui.Trabalho)
    a.update(
        modo=modo, idioma=idioma, idioma_explicito=True, origem=origem, modelo=ui.get("modelo", "small"),
        tradutor="local" if privado else ui.get("tradutor", "auto"), asr="local" if privado else ui.get("asr", "local"),
        nomes=(ui.get("nomes") or "").strip(), voz=voz, genero=ui.get("genero", "f"), voz_nome=ui.get("voz_nome") or None,
        vel_max=float(ui.get("vel_max", 1.5)), original_volume=float(ui.get("original_volume", 0.0)),
        embutir=False, embutir_solta=False, saida_direta=True, formato_transcricao="txt",
        falantes=bool(ui.get("falantes")) and modo != "legendar", num_falantes=int(ui.get("num_falantes", 0)),
        transcricao="nenhuma" if modo == "legendar" else conteudo,
        legenda=conteudo if modo == "legendar" else (legenda_dub if legenda_dub != "nenhuma" else "traduzida"),
        com_legenda=modo == "dublar" and legenda_dub != "nenhuma", legenda_tipo=ui.get("legenda_tipo", "fixa"),
        se_existir=ui.get("se_existir", "numerar"), estilo_legenda=ui.get("estilo") or G.carregar_estilo_salvo(),
        manter_arquivos=bool(ui.get("manter_arquivos")), rapido=bool(ui.get("rapido")), refazer=bool(ui.get("refazer")),
        parte_min=int(ui.get("parte_min", a["parte_min"])), passo_a_passo=ui.get("passo_a_passo", False),
        juntar_auto=ui.get("juntar_auto", False), saida=str(saida), glossario=str(RAIZ / "glossario.txt"), threads=None)
    return a


def validar_nuvem(ui):
    """Transcrição na nuvem pede a chave GROQ_API_KEY no ambiente. A chave nunca é lida aqui, só se existe."""
    if ui.get("asr", "local") != "local" and not ui.get("privado") and not os.environ.get("GROQ_API_KEY", "").strip():
        raise LegendadorErro("A transcrição na nuvem precisa da variável de ambiente GROQ_API_KEY (chave grátis em "
                             "console.groq.com). Defina-a e abra o programa de novo, ou escolha 'Local'.")


def validar_arquivo(video):
    video = Path(video)
    if video.suffix.lower() not in EXT_MIDIA:
        raise LegendadorErro(f"'{video.suffix}' não é um formato de vídeo/áudio aceito.")
    return video


_orig_rede = {}


def _host_local(host):
    return not isinstance(host, str) or host in ("", "localhost", "::1") or host.startswith("127.") or host.startswith("::ffff:127.")


def _bloquear_rede(ligar):
    """Trava de verdade (só deste programa Python): conexões e consultas de DNS para fora do computador falham.
    Não cobre programas externos (FFmpeg) nem o baixador de vídeos (Node), que é uma página à parte."""
    import socket
    if ligar and not _orig_rede:
        def negar(host):
            raise OSError(f"Rede bloqueada pelo modo privado ({host})")

        for nome in ("connect", "connect_ex"):
            def f(self, addr, _o=getattr(socket.socket, nome)):
                if isinstance(addr, tuple) and not _host_local(addr[0]):
                    negar(addr[0])
                return _o(self, addr)
            _orig_rede[nome] = getattr(socket.socket, nome)
            setattr(socket.socket, nome, f)

        def gai(host, *a, _o=socket.getaddrinfo, **k):
            if isinstance(host, (str, bytes)) and not _host_local(host.decode() if isinstance(host, bytes) else host):
                negar(host)
            return _o(host, *a, **k)
        _orig_rede["getaddrinfo"] = socket.getaddrinfo
        socket.getaddrinfo = gai
    elif not ligar and _orig_rede:
        socket.socket.connect, socket.socket.connect_ex = _orig_rede["connect"], _orig_rede["connect_ex"]
        socket.getaddrinfo = _orig_rede["getaddrinfo"]
        _orig_rede.clear()


def offline(ligar):
    """Bloqueio de internet (só com o modo privado): variáveis que as bibliotecas respeitam + trava de rede do Python."""
    for k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "LEGENDADOR_OFFLINE"):
        if ligar:
            os.environ[k] = "1"
        else:
            os.environ.pop(k, None)
    try:                                    # se o huggingface_hub já foi importado, a constante já foi lida
        import huggingface_hub.constants as c
        c.HF_HUB_OFFLINE = bool(ligar)
    except Exception:
        pass
    _bloquear_rede(bool(ligar))


def vozes_do_idioma(idioma, kokoro=False):
    return idioma in VOZES_PIPER or (kokoro and idioma in KOKORO_LINGUA)


# ───────────────────────────── o que está instalado ─────────────────────────────
def pacotes_faltando():
    return [nome for mod, nome in PACOTES.items() if importlib.util.find_spec(mod) is None]


def ffmpeg_ok():
    try:
        V.achar_ffmpeg()
        return True
    except V.VideoErro:
        return False


def _tem_whisper(modelo):
    try:
        from faster_whisper.utils import _MODELS
        pasta = "models--" + _MODELS[modelo].replace("/", "--")
        return any((RAIZ / "modelos" / "whisper" / pasta).glob("snapshots/*/model.bin"))
    except Exception:
        return False


def _tem_nllb():
    pasta = "models--" + NLLB_REPO.replace("/", "--")
    return any((RAIZ / "modelos" / "nllb" / pasta).glob("snapshots/*/model.bin"))


def _tem_piper(idioma):
    voz = VOZES_PIPER.get(idioma)
    arq = RAIZ / "modelos" / "piper" / f"{voz}.onnx"
    return bool(voz) and arq.is_file() and arq.stat().st_size > 0


def modelos(modelo, idioma):
    """Modelos do modo privado: [{'id','nome','mb','ok'}]. A voz Piper só entra se o idioma tem voz."""
    itens = [{"id": "whisper", "nome": f"Whisper '{modelo}' (transcrição)", "mb": MB_WHISPER[modelo], "ok": _tem_whisper(modelo)},
             {"id": "nllb", "nome": "NLLB-200 (tradução local)", "mb": MB_NLLB, "ok": _tem_nllb()}]
    if idioma in VOZES_PIPER:
        itens.append({"id": "piper", "nome": f"Voz Piper ({idioma})", "mb": MB_PIPER, "ok": _tem_piper(idioma)})
    return itens


def estado(modelo, idioma):
    """{'pacotes': [...faltando], 'ffmpeg': bool, 'modelos': [...]} — só olha arquivos, não usa a rede."""
    return {"pacotes": pacotes_faltando(), "ffmpeg": ffmpeg_ok(), "modelos": modelos(modelo, idioma)}


def instalar(modelo, idioma, aviso, parar=lambda: False):
    """Baixa os modelos que faltam (mesma lógica do preparar_modelos.py). Chamar SÓ depois de mostrar os tamanhos."""
    if pacotes_faltando():
        raise LegendadorErro("Faltam pacotes Python: " + ", ".join(pacotes_faltando()) + ". Rode:  python main.py --instalar")
    offline(False)
    pasta, falhas = RAIZ / "modelos", []
    for item in modelos(modelo, idioma):
        if item["ok"]:
            continue
        if parar():
            raise Cancelado()
        aviso(f"Baixando {item['nome']} (~{item['mb']} MB)…")
        try:
            if item["id"] == "whisper":
                from faster_whisper import WhisperModel
                WhisperModel(modelo, device="cpu", compute_type="int8", download_root=str(pasta / "whisper"))
            elif item["id"] == "nllb":
                from traducao import TradutorNLLB
                TradutorNLLB("en", idioma, pasta)._carregar()
            else:
                from vozes import MotorPiper
                MotorPiper(idioma, pasta)._carregar()
        except Exception as e:
            falhas.append(f"{item['nome']}: {e}")
    if falhas:
        raise LegendadorErro("Não baixou: " + " | ".join(falhas))


def a_baixar(ui):
    """O que ESTA execução ainda vai baixar na primeira vez: [{'nome','mb'}]. Serve para pedir confirmação antes."""
    privado, modo, idioma = bool(ui.get("privado")), ui["modo"], ui.get("idioma", "pt-BR")
    faltam = lambda i: [x for x in modelos(ui.get("modelo", "small"), idioma) if x["id"] == i and not x["ok"]]   # noqa: E731
    itens = []
    if privado or ui.get("asr", "local") == "local":
        itens += faltam("whisper")
    if precisa_traduzir(ui) and (privado or ui.get("tradutor", "auto") == "local"):
        itens += faltam("nllb")
    voz = ui.get("voz", "auto")
    if modo == "dublar" and (voz == "piper" or (privado and voz != "kokoro")) and not ui.get("voz_nome"):
        itens += faltam("piper")
    if modo == "dublar" and voz == "kokoro":
        pasta = RAIZ / "modelos" / "kokoro"
        if not all((pasta / n).is_file() for n in ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")):
            itens.append({"nome": "Voz Kokoro", "mb": 120})
    if ui.get("falantes") and modo != "legendar":
        pasta = RAIZ / "modelos" / "diarizacao"
        if not all((pasta / n).is_file() for n in ("pyannote-segmentation-3-0.onnx", "3dspeaker_eres2net_base.onnx")):
            itens.append({"nome": "Separação de falantes", "mb": 47})
    return itens
