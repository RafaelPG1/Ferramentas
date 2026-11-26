"""Legendador/Dublador: transcreve o áudio de um vídeo, traduz, gera legendas SRT e DUBLA o vídeo.

Sem --modo, mostra um menu: 1 transcrever | 2 traduzir + legendas | 3 dublar vídeo (padrão pt-BR).
Uso:
    python main.py                                (menu; processa os vídeos de entrada\\)
    python main.py aula.mp4 --modo dublar         (gera entrada\\...\\aula_dublado.mp4 em saida\\aula\\)
    python main.py "C:\\Videos\\video.mp4" --modo dublar --idioma en
    python main.py "C:\\Videos\\video.mp4" --modo traduzir --embutir
"""
import argparse
import copy
import hashlib
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

import dublagem
import falantes
import legendas
import linguas
import partes as PT
import video as V
from dublagem import DublagemErro
from falantes import FalantesErro
from traducao import (TraducaoErro, TradutorGoogle, TradutorNLLB, aplicar_glossario,
                      carregar_glossario)
from transcricao import TranscricaoErro, transcrever
from vozes import VozErro, gerar_vozes

ERROS = (V.VideoErro, TranscricaoErro, TraducaoErro, DublagemErro, VozErro, FalantesErro, ValueError)

RAIZ = Path(__file__).resolve().parent


class _Cronometro:
    """Envolve o Progresso e soma quanto tempo cada etapa levou; resumo() imprime o total por etapa."""

    def __init__(self, base):
        self.base, self.t, self.atual, self.marca = base, {}, None, time.time()

    def _somar(self):
        agora = time.time()
        if self.atual is not None:
            self.t[self.atual] = self.t.get(self.atual, 0.0) + agora - self.marca
        self.marca = agora

    def __call__(self, rotulo, frac):
        self._somar()
        self.atual = rotulo
        self.base(rotulo, frac)

    def fim(self):
        self.base.fim()

    def resumo(self):
        self._somar()
        itens = sorted(((v, k) for k, v in self.t.items() if v >= 1), reverse=True)
        if itens:
            print("Tempo por etapa: " + " | ".join(f"{k} {v / 60:.1f} min" for v, k in itens))


class Progresso:
    """Mostra 'Rótulo: 45%' na mesma linha; muda de linha quando a etapa muda."""

    def __init__(self):
        self.rotulo = None
        self.ultimo = -1

    def __call__(self, rotulo, frac):
        pct = int(frac * 100)
        if rotulo != self.rotulo:
            self.fim()
            self.rotulo, self.ultimo = rotulo, -1
        if pct != self.ultimo:
            self.ultimo = pct
            print(f"\r  {rotulo}: {pct:3d}%", end="", flush=True)

    def fim(self):
        if self.rotulo is not None:
            print()
            self.rotulo = None


def ler_args(argv=None):
    ap = argparse.ArgumentParser(
        prog="main.py", description="Transcreve, traduz e gera legendas SRT para um vídeo.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='Exemplos:\n  python main.py "C:\\Videos\\video.mp4"\n'
               '  python main.py "C:\\Videos\\video.mp4" --idioma en\n'
               '  python main.py "C:\\Videos\\video.mp4" --origem zh --embutir-solta')
    ap.add_argument("video", nargs="?", default=None,
                    help="vídeo (ou áudio) de entrada: caminho completo ou nome de um arquivo da pasta entrada\\. "
                         "Se omitido, processa TODOS os arquivos da pasta entrada\\")
    ap.add_argument("--modo", choices=["1", "2", "3", "transcrever", "traduzir", "dublar", "legendar"], default=None,
                    help="1/transcrever = só transcreve e gera legenda original | 2/traduzir = traduz e gera legendas | "
                         "3/dublar = traduz, gera a voz e exporta o vídeo dublado | legendar = grava a legenda no "
                         "vídeo. Sem --modo: mostra o menu")
    ap.add_argument("--legenda", choices=["original", "traduzida"], default="traduzida",
                    help="modo legendar: legenda no idioma falado (original) ou traduzida para --idioma. Padrão: traduzida")
    ap.add_argument("--com-legenda", action="store_true", dest="com_legenda",
                    help="modo dublar: grava TAMBÉM a legenda no vídeo dublado (um arquivo só; use --legenda para "
                         "escolher o idioma e --legenda-tipo fixa|solta)")
    ap.add_argument("--se-existir", choices=["numerar", "substituir", "pular"], default="numerar", dest="se_existir",
                    help="com saída direta, se já houver arquivo com o mesmo nome na pasta: numerar = cria 'nome (2)' "
                         "sem apagar nada (padrão) | substituir | pular = nem processa esse vídeo")
    ap.add_argument("--estilo-legenda", default=None, dest="estilo_legenda", metavar="ARQUIVO.json",
                    help="estilo da legenda GRAVADA na imagem (fonte, tamanho, cores, fundo, posição). O arquivo é o "
                         "estilo_legenda.json que a interface salva; campos ausentes usam o padrão")
    ap.add_argument("--legenda-tipo", choices=["fixa", "solta"], default="fixa", dest="legenda_tipo",
                    help="modo legendar: fixa = gravada na imagem, embaixo (MP4, mais lento) | solta = faixa que o "
                         "player liga/desliga (MKV, rápido). Padrão: fixa")
    ap.add_argument("--idioma", default=None,
                    help="idioma de DESTINO (legendas e dublagem). Padrão: pt-BR")
    ap.add_argument("--origem", default="auto",
                    help="idioma falado no vídeo (ex.: en, zh, ja). Padrão: auto (detecta)")
    ap.add_argument("--modelo", default="turbo",
                    help="modelo Whisper: tiny, base, small, medium, turbo, large-v3. Padrão: turbo "
                         "(use small se estiver lento)")
    ap.add_argument("--rapido", action="store_true",
                    help="prioriza velocidade: modelo small (se --modelo não foi trocado), busca gulosa e sem tempo "
                         "por palavra (a menos que use --falantes). Um pouco menos preciso, bem mais rápido")
    ap.add_argument("--asr", choices=["local", "groq", "groq-turbo"], default="local",
                    help="onde transcrever: local = faster-whisper no PC | groq = Whisper large-v3 na nuvem do Groq "
                         "(MUITO mais rápido e preciso; o ÁUDIO é enviado; precisa da variável GROQ_API_KEY) | "
                         "groq-turbo = igual, modelo turbo (mais barato, um pouco menos preciso)")
    ap.add_argument("--nomes", default="",
                    help='nomes próprios/termos separados por vírgula, ex.: "Sung Jin-woo, Cha Hae-in". Ajuda o Whisper '
                         'a escrever certo (os termos do glossário também entram)')
    ap.add_argument("--tradutor", choices=["auto", "google", "local"], default="auto",
                    help="auto = Google online e, se falhar, NLLB local; google = só online; "
                         "local = só offline (NLLB). Padrão: auto")
    ap.add_argument("--embutir", action="store_true",
                    help="gera também um MP4 com a legenda gravada na imagem (recodifica o vídeo: lento em CPU)")
    ap.add_argument("--embutir-solta", action="store_true", dest="embutir_solta",
                    help="gera também um MKV com a legenda como faixa ligável/desligável (rápido, sem recodificar)")
    ap.add_argument("--saida", default=str(RAIZ / "saida"), help="pasta base dos resultados. Padrão: .\\saida")
    ap.add_argument("--saida-direta", action="store_true", dest="saida_direta",
                    help="grava os arquivos DIRETO na pasta de --saida, sem criar a subpasta com o nome do vídeo")
    ap.add_argument("--glossario", default=str(RAIZ / "glossario.txt"),
                    help="arquivo de glossário 'termo=tradução' (opcional)")
    ap.add_argument("--threads", type=int, default=None, help="threads de CPU (padrão: metade dos núcleos lógicos)")
    ap.add_argument("--parte-min", type=int, default=PT.PARTE_MIN_PADRAO, dest="parte_min", metavar="MIN",
                    help="vídeos muito longos são divididos em partes IGUAIS de cerca de MIN minutos (padrão: 60), "
                         "processadas uma a uma e juntadas no fim. Só divide se passar de ~1,34x esse tempo "
                         "(1h20 com 60). 0 = nunca dividir")
    ap.add_argument("--passo-a-passo", action="store_true", dest="passo_a_passo",
                    help="vídeo longo: CORTA primeiro (pasta 'cortes' dentro da saída) e, antes de cada parte, "
                         "pergunta se pode processar (resultados na pasta 'traducao'). Nada é apagado")
    ap.add_argument("--partes", default=None, metavar="LISTA",
                    help="vídeo longo: processa SÓ estas partes, sem perguntar (ex.: 2   |   2,3   |   2-5). As já "
                         "prontas são reaproveitadas. Combine com --passo-a-passo")
    ap.add_argument("--juntar-auto", action="store_true", dest="juntar_auto",
                    help="vídeo longo dividido em partes: junta as partes no fim SEM perguntar (sem esta opção, "
                         "pergunta antes, para você poder assistir às partes prontas)")
    ap.add_argument("--testar-voz", action="store_true", dest="testar_voz",
                    help="não processa vídeo: abre o teste de voz (digite um texto e ouça como ficam o Edge e o Piper)")
    ap.add_argument("--manter-partes", action="store_true", dest="manter_partes",
                    help="não apaga a pasta das partes ao terminar (por padrão ela é apagada quando tudo dá certo)")
    ap.add_argument("--refazer", action="store_true", help="ignora a transcrição salva e transcreve de novo")
    ap.add_argument("--falantes", action="store_true",
                    help="separa os falantes (local, sem nuvem): a dublagem usa uma voz diferente para cada pessoa e a "
                         "transcrição indica quem fala. Baixa ~46 MB de modelos na primeira vez")
    ap.add_argument("--num-falantes", type=int, default=0, dest="num_falantes",
                    help="quantos falantes há no vídeo (0 = descobrir sozinho; informar costuma acertar mais)")
    g = ap.add_argument_group("dublagem (modo 3)")
    g.add_argument("--manter-arquivos", action="store_true", dest="manter_arquivos",
                   help="no modo 3, mantém também legendas, transcrição e trilha .wav (por padrão sobra só o MP4 dublado)")
    g.add_argument("--voz", choices=["auto", "edge", "piper", "kokoro"], default="auto",
                   help="auto = Edge (online) e, se falhar, Piper (local) | edge = só online | piper = só offline "
                        "(rápido, mais robótica) | kokoro = só offline (mais natural, mais lento; baixa ~120 MB na 1ª vez)")
    g.add_argument("--genero", choices=["f", "m"], default="f", help="voz feminina (f) ou masculina (m). Padrão: f "
                   "(o Piper só tem voz masculina em pt-BR)")
    g.add_argument("--voz-nome", default=None, dest="voz_nome",
                   help="nome exato da voz (Edge: pt-BR-AntonioNeural | Piper: pt_BR-faber-medium)")
    g.add_argument("--vel-max", type=float, default=1.5, dest="vel_max",
                   help="aceleração máxima da voz para caber no tempo da fala original (1.0–2.0). Padrão: 1.5")
    g.add_argument("--original-volume", type=float, default=0.0, dest="original_volume",
                   help="volume do áudio ORIGINAL ao fundo (0 = silenciado, 0.15 = baixinho). Padrão: 0")
    args = ap.parse_args(argv)
    args.idioma_explicito = args.idioma is not None
    args.idioma = args.idioma or "pt-BR"
    args.modo = {"1": "transcrever", "2": "traduzir", "3": "dublar"}.get(args.modo, args.modo)
    if not 1.0 <= args.vel_max <= 2.0:
        ap.error("--vel-max precisa estar entre 1.0 e 2.0")
    if not 0.0 <= args.original_volume <= 1.0:
        ap.error("--original-volume precisa estar entre 0 e 1")
    return args


MENU = """
============================================
  LEGENDADOR / DUBLADOR DE VÍDEOS
============================================
  1 — Somente transcrever
      (transcrição + legenda no idioma original; sem tradução nem dublagem)
  2 — Traduzir e gerar legendas
      (traduz as falas e gera os arquivos .srt; sem dublar)
  3 — Dublar vídeo
      (traduz, gera a voz e exporta o vídeo final dublado)
"""


def menu_inicial(args):
    """Pergunta o modo (e o idioma, se não veio por argumento). Enter = padrão. Retorna False se o usuário cancelar."""
    print(MENU)
    modos = {"1": "transcrever", "2": "traduzir", "3": "dublar"}
    while True:
        r = input("Escolha 1, 2 ou 3 [3]: ").strip() or "3"
        if r in modos:
            args.modo = modos[r]
            break
        print("  Opção inválida.")
    if args.modo != "transcrever" and not args.idioma_explicito:
        print("\nIdiomas: " + ", ".join(f"{c} ({v[0]})" for c, v in linguas.LINGUAS.items()))
        while True:
            r = input("Idioma de destino [pt-BR]: ").strip() or "pt-BR"
            try:
                args.idioma = linguas.normalizar(r)
                break
            except ValueError as e:
                print(f"  {e}")
    return True


def parse_selecao(texto, total):
    """'1,3' | '2-4' | 't'/'todos' -> lista ordenada de índices (0-based). None se inválido ou vazio."""
    t = texto.strip().lower().replace(" ", "")
    if t in ("t", "todos", "todas", "*"):
        return list(range(total))
    achados = set()
    for pedaco in t.replace(";", ",").split(","):
        if not pedaco:
            continue
        try:
            if "-" in pedaco:
                a, b = pedaco.split("-", 1)
                a, b = int(a), int(b)
                if a > b:
                    a, b = b, a
                nums = range(a, b + 1)
            else:
                nums = [int(pedaco)]
        except ValueError:
            return None
        for x in nums:
            if not 1 <= x <= total:
                return None
            achados.add(x - 1)
    return sorted(achados) or None


def _janela_pasta():
    """Abre a janela do Windows para escolher a pasta. None se cancelar ou se não houver interface gráfica."""
    try:
        import tkinter
        from tkinter import filedialog
        raiz = tkinter.Tk()
        raiz.withdraw()
        raiz.attributes("-topmost", True)
        try:
            return filedialog.askdirectory(title="Escolha a PASTA onde estão os vídeos", mustexist=True) or None
        finally:
            raiz.destroy()
    except Exception:
        return None


def _midias_da_pasta(pasta):
    return sorted((p for p in Path(pasta).iterdir() if p.is_file() and p.suffix.lower() in EXTENSOES),
                  key=lambda p: p.name.lower())


def _descricao(p, parte_min):
    """'  1) aula.mp4   [1.2 GB, 2h 05min -> será dividido em 3 partes]'"""
    tam = p.stat().st_size / 1024 ** 3
    tam_txt = f"{tam:.1f} GB" if tam >= 1 else f"{p.stat().st_size / 1024 ** 2:.0f} MB"
    try:
        ff = V.achar_ffmpeg()
        dur = V.info_video(ff, p)
    except ERROS:
        return f"{p.name}   [{tam_txt}]"
    h, m = int(dur // 3600), int(dur % 3600 // 60)
    dur_txt = f"{h}h {m:02d}min" if h else f"{m} min"
    n = len(PT.planejar(dur, parte_min)) + 1
    extra = f" -> será dividido em {n} partes" if n > 1 else ""
    return f"{p.name}   [{tam_txt}, {dur_txt}{extra}]"


def escolher_videos(args, entrada_fn=input):
    """Pergunta a PASTA, lista os vídeos dela e deixa escolher quais processar. Retorna a lista de caminhos
    (str), ou None se o usuário cancelar (Ctrl+C)."""
    parte_min = getattr(args, "parte_min", PT.PARTE_MIN_PADRAO)
    while True:
        print("\nEm qual PASTA estão os vídeos?")
        print("  - cole o caminho da pasta aqui (ou arraste a pasta para esta janela) e aperte Enter")
        print("  - ou aperte só Enter para abrir a janela de escolher a pasta")
        r = entrada_fn("Pasta: ").strip().strip('"').strip("'").strip()
        if not r:
            r = _janela_pasta()
            if not r:
                print("  Nenhuma pasta escolhida (ou a janela não abriu). Digite o caminho da pasta.")
                continue
        pasta = Path(os.path.expandvars(r)).expanduser()
        if pasta.is_file():                       # colou o caminho de um arquivo: usa só ele
            return [str(pasta)]
        if not pasta.is_dir():
            print(f"  Não encontrei essa pasta: {pasta}")
            continue
        midias = _midias_da_pasta(pasta)
        if not midias:
            print(f"  Não há vídeos/áudios em {pasta} (procuro só dentro dela, sem subpastas). Tente outra pasta.")
            continue
        print(f"\nVídeos em {pasta}:")
        for i, m in enumerate(midias, 1):
            print(f"  {i:>3}) {_descricao(m, parte_min)}")
        while True:
            r = entrada_fn("\nQuais processar? números separados por vírgula (ex.: 1,3), faixa (2-4), "
                           "t = todos, p = trocar de pasta: ").strip()
            if r.lower() in ("p", "pasta"):
                break
            idx = parse_selecao(r, len(midias))
            if idx is None:
                print("  Não entendi. Exemplos: 1   |   1,3   |   2-4   |   t")
                continue
            return [str(midias[i]) for i in idx]


def _prompt_nomes(args):
    """Texto de apoio para o Whisper acertar nomes: --nomes + termos de origem do glossário (cabe em ~224 tokens)."""
    brutos = [n.strip() for n in str(getattr(args, "nomes", "") or "").replace("\n", ",").replace(";", ",").split(",")]
    brutos += [a for a, _ in carregar_glossario(getattr(args, "glossario", None))]
    nomes = list(dict.fromkeys(n for n in brutos if n))
    return ("Nomes e termos: " + ", ".join(nomes) + ".")[:600] if nomes else ""


def _chave_cache(video_path, modelo, origem):
    st = video_path.stat()
    return {"tamanho": st.st_size, "mtime": int(st.st_mtime), "modelo": modelo, "origem": origem}


def executar(args, transcritor=transcrever, fabrica_google=TradutorGoogle, fabrica_nllb=TradutorNLLB,
             gerador_vozes=gerar_vozes, diarizador=falantes.diarizar):
    """Roda o fluxo todo. Os 4 últimos parâmetros existem só para os testes poderem trocar as partes pesadas."""
    modo = getattr(args, "modo", None) or "traduzir"
    t0 = time.time()
    prog = _Cronometro(Progresso())
    entrada = Path(args.video).expanduser()
    if not entrada.is_file():  # nome solto (ex.: "aula.mp4"): procura na pasta entrada\ do projeto
        alternativa = RAIZ / "entrada" / args.video
        if alternativa.is_file():
            entrada = alternativa
        else:
            raise V.VideoErro(f"Arquivo não encontrado: {entrada}  (também não está em {RAIZ / 'entrada'})")

    destino = linguas.normalizar(args.idioma)
    origem_pedida = None if args.origem.lower() == "auto" else linguas.normalizar(args.origem)

    ffmpeg = V.achar_ffmpeg()
    duracao = V.info_video(ffmpeg, entrada)
    if modo == "legendar" and not V.tem_video(ffmpeg, entrada):
        raise V.VideoErro(f"{entrada.name} não tem imagem (é só áudio): não há onde gravar a legenda.")
    direta = bool(getattr(args, "saida_direta", False))
    if direta:
        # resultados direto na pasta escolhida (sem subpasta); os intermediários (cache, vozes...) ficam numa
        # pasta de trabalho própria de cada vídeo, para dois vídeos na mesma pasta de saída não se misturarem
        pasta = Path(args.saida)
        trab = RAIZ / "trabalho" / f"{entrada.stem}-{hashlib.md5(str(entrada.resolve()).encode()).hexdigest()[:6]}"
    else:
        pasta = Path(args.saida) / entrada.stem
        trab = pasta
    pasta.mkdir(parents=True, exist_ok=True)
    trab.mkdir(parents=True, exist_ok=True)
    print(f"Vídeo: {entrada.name}  ({duracao / 60:.1f} min)\nSaída: {pasta}")
    politica = getattr(args, "se_existir", "numerar")
    ja = getattr(args, "ja_entregues", None)
    if ja is None:
        ja = set()
    if direta and politica == "pular":
        existentes = [n for n in _nomes_principais(args, modo, entrada.stem, destino,
                                                   V.tem_video(ffmpeg, entrada) if modo == "dublar" else True)
                      if (pasta / n).exists() and _chave(pasta / n) not in ja]
        if existentes:
            print(f"Já existe \"{existentes[0]}\" em {pasta}: pulando este vídeo (opção \"Pular\").")
            return []

    # ---- vídeo muito longo: divide em partes grandes (~1 h), processa uma a uma e junta no fim
    cortes = PT.planejar(duracao, getattr(args, "parte_min", PT.PARTE_MIN_PADRAO))
    if cortes:
        res = _executar_em_partes(args, entrada, ffmpeg, duracao, cortes, pasta, direta, politica, ja, t0, prog, modo,
                                  destino, (transcritor, fabrica_google, fabrica_nllb, gerador_vozes, diarizador))
        if direta:
            try:
                trab.rmdir()           # a pasta de trabalho deste vídeo ficou vazia (o trabalho foi nas partes)
            except OSError:
                pass
        return res

    # ---- transcrição (com cache: se já foi feita para este arquivo/modelo, reaproveita)
    cache = trab / "transcricao.json"
    chave = _chave_cache(entrada, f"{args.modelo}|{getattr(args, 'asr', 'local')}|{int(bool(getattr(args, 'rapido', False)))}"
                                  f"|{_prompt_nomes(args)}", origem_pedida)
    quer_falantes = bool(getattr(args, "falantes", False)) and modo in ("dublar", "transcrever")
    n_pedido = int(getattr(args, "num_falantes", 0) or 0)
    audio = None
    dados = None
    if cache.exists() and not args.refazer:
        try:
            salvo = json.loads(cache.read_text("utf-8"))
            if salvo.get("chave") == chave:
                if quer_falantes and not salvo.get("palavras"):
                    print("A transcrição salva não tem o tempo de cada palavra (necessário para separar falantes): "
                          "transcrevendo de novo.")
                else:
                    dados = salvo
                    print("Transcrição já existente reaproveitada (use --refazer para refazer).")
        except (json.JSONDecodeError, OSError):
            pass
    if dados is None:
        print("Extraindo áudio...")
        audio = V.extrair_audio(ffmpeg, entrada)
        cod_whisper = linguas.base(origem_pedida) if origem_pedida else None
        import transcricao as _tr
        rapido = getattr(args, "rapido", False)
        modelo = "small" if rapido and args.modelo == "turbo" else args.modelo
        _tr.beam_size = 1 if rapido else 5
        _tr.com_palavras = bool(args.falantes) or not rapido
        _tr.prompt_inicial = _prompt_nomes(args)
        asr = getattr(args, "asr", "local")
        _tr.groq_modelo = "whisper-large-v3-turbo" if asr == "groq-turbo" else "whisper-large-v3"
        if asr != "local" and transcritor is transcrever:
            transcritor = _tr.transcrever_groq
        idioma_det, prob, segs = transcritor(audio, duracao, modelo, cod_whisper, RAIZ / "modelos", prog,
                                             args.threads)
        prog.fim()
        dados = {"chave": chave, "idioma": idioma_det, "prob": prob, "segmentos": segs,
                 "palavras": bool(segs) and all("palavras" in s for s in segs)}
        trab.mkdir(parents=True, exist_ok=True)  # a pasta pode ter sumido durante a transcrição (demorada)
        cache.write_text(json.dumps(dados, ensure_ascii=False, indent=1), "utf-8")
    if quer_falantes and (dados.get("turnos") is None or dados.get("n_pedido") != n_pedido):
        if audio is None:
            print("Extraindo áudio...")
            audio = V.extrair_audio(ffmpeg, entrada)
        print("Separando falantes (local)...")
        dados["turnos"] = diarizador(audio, RAIZ / "modelos", n_pedido, args.threads, prog)
        dados["n_pedido"] = n_pedido
        prog.fim()
        trab.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(dados, ensure_ascii=False, indent=1), "utf-8")
    segs = dados["segmentos"]
    det = dados["idioma"]
    args.idioma_detectado = (det, dados["prob"])     # usado pela divisão em partes (mesmo idioma em todas)
    print(f"Idioma do áudio: {det} ({dados['prob'] * 100:.0f}% de confiança)  |  {len(segs)} trechos")
    if quer_falantes:
        segs = falantes.dividir_por_falante(segs, dados["turnos"])
        k = falantes.quantos(segs)
        print(f"Falantes detectados: {k}" + ("" if k > 1 else "  (só um: a dublagem usa uma voz só)"))

    try:
        origem = linguas.normalizar(det)
    except ValueError:
        origem = None  # idioma que não está na tabela: o Google ainda aceita 'auto'; o local não

    # legenda GRAVADA na imagem: fonte e largura das linhas acompanham o formato do vídeo (vertical x horizontal)
    com_legenda = modo == "legendar" or (modo == "dublar" and bool(getattr(args, "com_legenda", False)))
    tipo_leg = getattr(args, "legenda_tipo", "fixa")
    fixa = (tipo_leg != "solta") if com_legenda else bool(args.embutir and not args.embutir_solta)
    estilo = V.carregar_estilo(getattr(args, "estilo_legenda", None))
    dims = V.dimensoes_video(ffmpeg, entrada) if fixa else None
    lay = V.layout_legenda(*(dims or (1280, 720)), estilo["tamanho"] / 100) if fixa else None

    def max_chars(sem_espaco):
        return 2 * V.chars_por_linha(lay, sem_espaco) if lay else None

    sem_esp_orig = bool(origem) and linguas.base(origem) in linguas.SEM_ESPACO
    frases = legendas.agrupar_frases(segs, sem_espaco=sem_esp_orig)

    # ---- legenda no idioma original
    srt_orig = trab / f"{entrada.stem}.{det}.srt"
    legendas.escrever_srt(legendas.montar_blocos(frases, sem_esp_orig, max_chars(sem_esp_orig)), srt_orig)
    resultados = [srt_orig]

    # saída direta: o que entregar como transcrição (.txt): nenhuma | original | traduzida | ambas
    conteudo = getattr(args, "transcricao", None) or ("original" if modo == "transcrever" else "nenhuma")
    if modo == "transcrever" and conteudo == "nenhuma":
        conteudo = "original"
    traduz_txt = direta and conteudo in ("traduzida", "ambas")
    finais = None

    if modo == "transcrever" and not traduz_txt:
        if direta:
            resultados = entregar_grupo(_entregar_transcricao(args, entrada, frases, None, srt_orig, trab, None, conteudo),
                                        pasta, entrada.stem, politica, ja)
            extras = []
        else:
            extras = [cache]
        print(f"\nPronto em {(time.time() - t0) / 60:.1f} min (modo: somente transcrever). Arquivos em {pasta}:")
        for r in resultados + extras:
            print(f"  - {r.name}")
        return resultados

    # ---- tradução
    srt_final = None
    legenda = getattr(args, "legenda", "traduzida")
    if modo == "legendar" and legenda == "original":
        pass                                          # legenda no idioma falado: nada a traduzir
    elif origem and linguas.base(origem) == linguas.base(destino):
        print(f"O áudio já está em {linguas.LINGUAS[origem][0]}: não há o que traduzir. "
              f"(--idioma é o idioma de DESTINO; para fixar o idioma falado use --origem.)")
    else:
        textos = aplicar_glossario([f["texto"] for f in frases], carregar_glossario(args.glossario))
        traduzidos, motor = _traduzir(args, textos, origem, destino, prog, fabrica_google, fabrica_nllb)
        prog.fim()
        print(f"Tradutor usado: {motor}")
        sem_esp_dest = linguas.base(destino) in linguas.SEM_ESPACO
        finais = [{"ini": f["ini"], "fim": f["fim"], "texto": t, "falante": f.get("falante")}
                  for f, t in zip(frases, traduzidos)]
        srt_final = trab / f"{entrada.stem}.{destino}.srt"
        legendas.escrever_srt(legendas.montar_blocos(finais, sem_esp_dest, max_chars(sem_esp_dest)), srt_final)
        resultados.insert(0, srt_final)

    if modo == "transcrever":   # só chega aqui com saída direta e transcrição traduzida/ambas
        resultados = entregar_grupo(_entregar_transcricao(args, entrada, frases, finais, srt_orig, trab, destino, conteudo),
                                    pasta, entrada.stem, politica, ja)
        print(f"\nPronto em {(time.time() - t0) / 60:.1f} min (modo: somente transcrever). Arquivos em {pasta}:")
        for r in resultados:
            print(f"  - {r.name}")
        return resultados

    # ---- dublagem
    if modo == "dublar":
        if srt_final is None:
            raise DublagemErro(f"O áudio já está em {linguas.LINGUAS[origem][0]}: não há o que dublar. "
                               f"Escolha outro idioma de destino (--idioma).")
        total = duracao or (finais[-1]["fim"] + 1.0)
        saida_v = _dublar(args, entrada, ffmpeg, trab, destino, finais, total, prog, gerador_vozes)
        if com_legenda:
            if saida_v.suffix.lower() == ".m4a":
                print("O arquivo é só áudio: não há imagem para receber a legenda.")
            else:
                usar_orig = getattr(args, "legenda", "traduzida") == "original"
                lingua = (origem or "en") if usar_orig else destino
                saida_v = _legendar_dublado(ffmpeg, saida_v, srt_orig if usar_orig else srt_final, tipo_leg,
                                            linguas.LINGUAS[lingua][3], linguas.LINGUAS[lingua][0], duracao, prog, lay,
                                            estilo)
        resultados.insert(0, saida_v)

    # ---- vídeo com legenda
    if modo == "legendar":
        modo_video = "solta" if getattr(args, "legenda_tipo", "fixa") == "solta" else "fixa"
    else:
        modo_video = "solta" if args.embutir_solta else ("fixa" if args.embutir else None)
    if modo_video:
        srt_usar = srt_final or srt_orig
        iso3 = linguas.LINGUAS[destino if srt_final else (origem or "en")][3]
        titulo = linguas.LINGUAS[destino if srt_final else (origem or "en")][0]
        if modo_video == "solta":
            saida_v = trab / f"{entrada.stem}.legendado.mkv"
            V.embutir_solta(ffmpeg, entrada, srt_usar, saida_v, iso3, titulo)
        else:
            saida_v = trab / f"{entrada.stem}.legendado.mp4"
            V.embutir_fixa(ffmpeg, entrada, srt_usar, saida_v, duracao, prog, force_style=V.estilo_ass(lay, estilo),
                           arquivo_fonte=estilo["arquivo_fonte"])
            prog.fim()
        resultados.append(saida_v)

    extras = [cache]
    if direta:
        manter = modo not in ("dublar", "legendar") or args.manter_arquivos
        wav = trab / f"{entrada.stem}.{destino}.dublagem.wav"
        if modo == "dublar" and manter and wav.exists():
            resultados.append(wav)
        lote = [r for r in resultados if r.exists() and (manter or r.suffix.lower() in (".mp4", ".m4a", ".mkv"))]
        if modo == "dublar" and conteudo != "nenhuma":
            lote += _entregar_transcricao(args, entrada, frases, finais, srt_orig, trab, destino, conteudo)
        resultados = entregar_grupo(lote, pasta, entrada.stem, politica, ja)
        if modo == "dublar":
            shutil.rmtree(trab, ignore_errors=True)   # sucesso: cache e vozes temporárias não servem mais
        extras = []
    elif modo == "dublar" and not args.manter_arquivos:
        _limpar_intermediarios(pasta, entrada.stem, destino)   # sucesso: o MP4 dublado basta
        resultados = [r for r in resultados if r.exists() and r.suffix.lower() in (".mp4", ".m4a", ".mkv")]
        extras = []
    prog.resumo()
    print(f"\nPronto em {(time.time() - t0) / 60:.1f} min. Arquivos em {pasta}:")
    for r in resultados + [e for e in extras if e.exists()]:
        print(f"  - {r.name}")
    if modo == "dublar" and not args.manter_arquivos:
        print("  (legendas, transcrição e vozes temporárias foram apagadas; use --manter-arquivos para guardá-las)")
    return resultados


class _ProgressoParte:
    """Faz a barra de UMA parte andar dentro da barra do vídeo inteiro, com o rótulo 'Parte k/n'."""

    def __init__(self, base, k, n):
        self.base, self.k, self.n = base, k, n

    def __call__(self, rotulo, frac):
        self.base(f"Parte {self.k}/{self.n} - {rotulo}", (self.k - 1 + min(max(frac, 0.0), 1.0)) / self.n)

    def fim(self):
        fim = getattr(self.base, "fim", None)
        if callable(fim):
            fim()


# opções que mudam o RESULTADO de uma parte: se mudarem entre duas execuções, as partes prontas não são reaproveitadas
_OPCOES_ASSINATURA = ("modo", "idioma", "origem", "modelo", "tradutor", "voz", "genero", "voz_nome", "vel_max",
                      "original_volume", "falantes", "num_falantes", "com_legenda", "legenda", "legenda_tipo",
                      "embutir", "embutir_solta", "estilo_legenda", "transcricao", "formato_transcricao",
                      "manter_arquivos", "glossario")


def _executar_em_partes(args, entrada, ffmpeg, duracao, cortes, pasta, direta, politica, ja, t0, prog, modo, destino,
                        motores):
    """Vídeo muito longo: corta em partes iguais (~1 h, sem recodificar), roda o fluxo normal em cada uma e junta os
    resultados (legendas com os tempos somados; vídeos/áudios concatenados sem recodificar).

    Dois jeitos de trabalhar:
      - normal: tudo numa pasta própria de trabalho ('<video> (partes)' ou 'partes\\'), processa as partes em
        sequência, junta e apaga a pasta no fim (se der tudo certo);
      - passo a passo (--passo-a-passo / caixa na interface): CORTA PRIMEIRO, em '<saída>\\cortes\\', e antes de cada
        parte PERGUNTA se pode processar. Os resultados vão para '<saída>\\traducao\\'. Nada é apagado.
    Se algo falhar ou você parar, ao rodar de novo as partes já prontas são reaproveitadas."""
    global Progresso
    n = len(cortes) + 1
    stem = entrada.stem
    passo = getattr(args, "passo_a_passo", False)
    passo = passo() if callable(passo) else bool(passo)
    if passo:
        base = pasta
        cortes_dir, res_dir, final_dir = pasta / "cortes", pasta / "traducao", pasta / f"_juntando_{stem}"
        meta = cortes_dir
        filhos_diretos = True                       # resultados soltos (planos) em traducao\, sem subpasta por parte
    else:
        base = (pasta / f"{stem} (partes)") if direta else (pasta / "partes")
        cortes_dir, res_dir, final_dir = base / "cortes", base / "resultados", base / "final"
        meta = base
        filhos_diretos = direta
    tamanho = entrada.stat().st_size
    assin = {k: str(getattr(args, k, None)) for k in _OPCOES_ASSINATURA}
    plano = {"tamanho": tamanho, "mtime": int(entrada.stat().st_mtime), "n": n, "opcoes": assin}
    if passo:
        print(f"Vídeo longo ({duracao / 3600:.1f} h): vou CORTAR em {n} partes de ~{duracao / n / 60:.0f} min e, "
              f"antes de cada uma, perguntar se pode processar.\nCortes em: {cortes_dir}\nResultados em: {res_dir}")
    else:
        print(f"Vídeo longo ({duracao / 3600:.1f} h): vou dividir em {n} partes de ~{duracao / n / 60:.0f} min, "
              f"processar uma a uma e juntar no fim.\nPartes em: {base}")

    antigo = PT.ler_plano(meta, stem)
    chaves = ("tamanho", "mtime", "n") if passo else tuple(plano)       # passo a passo: trocar voz/opções não apaga nada
    reaproveitar = (antigo is not None and all(antigo.get(k) == plano[k] for k in chaves)
                    and bool(antigo.get("partes")) and (passo or (
                        not args.refazer and all((cortes_dir / nome).is_file() for nome in antigo["partes"]))))
    if not reaproveitar:
        if passo:
            PT.apagar_do_video(stem, cortes_dir, res_dir)
        else:
            shutil.rmtree(base, ignore_errors=True)
        PT.checar_espaco(pasta, tamanho, modo)
        arqs = PT.cortar(ffmpeg, entrada, cortes, cortes_dir, stem, duracao, prog)
        prog.fim()
        plano["partes"] = [a.name for a in arqs]
        plano["duracoes"] = [V.info_video(ffmpeg, a) for a in arqs]
        PT.gravar_plano(meta, stem, plano)
        if passo:
            print(f"Vídeo cortado em {len(arqs)} partes (pasta: {cortes_dir}).")
    else:
        print("Vídeo já dividido em uma execução anterior: continuando de onde parou.")
        plano = antigo
    arqs = [cortes_dir / nome for nome in plano["partes"]]
    duracoes = plano["duracoes"]
    n = len(arqs)

    selecionadas = None                                   # --partes 2,3 : só estas, sem perguntar
    pedido = getattr(args, "partes", None)
    if pedido:
        idx = parse_selecao(str(pedido), n)
        if idx is None:
            raise V.VideoErro(f"--partes \"{pedido}\" não vale: este vídeo tem {n} partes. Exemplos: 2   |   2,3   |   2-5")
        selecionadas = {i + 1 for i in idx}

    # partes que já estão prontas (resultado ainda existe na pasta; se você apagou, conta como não feita)
    feitas, origem_forcada = {}, None
    if not (passo and args.refazer):
        for k in range(1, n + 1):
            marca = PT.ler_marca(meta, stem, k)
            if marca and marca["arquivos"] and all(Path(f).is_file() for f in marca["arquivos"]):
                feitas[k] = [Path(f) for f in marca["arquivos"]]
                origem_forcada = origem_forcada or marca.get("idioma")

    perguntar = getattr(args, "perguntar_parte", None) if (passo and selecionadas is None) else None
    sem_perguntar, juntar_agora = False, False
    for k, parte in enumerate(arqs, 1):
        nome_p = PT.nome_parte(stem, k)
        if k in feitas:
            print(f"\n----- Parte {k}/{n}: já pronta -----")
            continue
        if selecionadas is not None and k not in selecionadas:
            continue
        if perguntar and not sem_perguntar:
            prog.fim()
            r = perguntar({"k": k, "n": n, "video": entrada.name, "arquivo": str(parte),
                           "minutos": duracoes[k - 1] / 60, "pasta_cortes": str(cortes_dir),
                           "pasta_resultados": str(res_dir), "prontas": sorted(feitas)})
            if r == "parar":
                print(f"\nParando antes da parte {k}/{n}. Para continuar, rode o mesmo comando de novo.")
                break
            if r == "juntar":
                juntar_agora = True
                break
            if r == "pular":
                print(f"\n----- Parte {k}/{n}: pulada (por enquanto) -----")
                continue
            if r == "todas":
                sem_perguntar = True
        if not parte.is_file():                           # o corte foi apagado: refaz só este
            print(f"O corte {parte.name} não existe mais: refazendo só ele...")
            PT.recortar_parte(ffmpeg, entrada, sum(duracoes[:k - 1]), duracoes[k - 1], parte)
        print(f"\n----- Parte {k}/{n} ({duracoes[k - 1] / 60:.0f} min) -----")
        filho = copy.copy(args)
        filho.video, filho.saida, filho.saida_direta = str(parte), str(res_dir), filhos_diretos
        filho.parte_min, filho.se_existir, filho.ja_entregues, filho.idioma_detectado = 0, "substituir", set(), None
        filho.passo_a_passo, filho.perguntar_parte, filho.partes = False, None, None
        if origem_forcada and str(args.origem).lower() == "auto":
            filho.origem = origem_forcada          # todas as partes usam o idioma detectado na primeira
        original = Progresso
        Progresso = lambda o=original, k=k: _ProgressoParte(o(), k, n)
        try:
            executar(filho, *motores)
        finally:
            Progresso = original
        det = getattr(filho, "idioma_detectado", None)
        if det and not origem_forcada and str(args.origem).lower() == "auto" and det[1] >= 0.6:
            try:
                origem_forcada = linguas.normalizar(det[0])
            except ValueError:
                pass
        onde = res_dir if filhos_diretos else res_dir / nome_p
        feitos = sorted(f for f in onde.glob(nome_p + "*") if f.is_file()) if onde.is_dir() else []
        if not feitos:
            raise V.VideoErro(f"A parte {k}/{n} não gerou nenhum arquivo.")
        feitas[k] = feitos
        PT.gravar_marca(meta, stem, k, {"arquivos": [str(f) for f in feitos], "idioma": origem_forcada})
        principal = next((f for f in feitos if f.suffix.lower() in PT.EXT_MIDIA), feitos[0])
        print(f"\nParte {k}/{n} PRONTA — já dá para abrir: {principal}")

    pendentes = [k for k in range(1, n + 1) if k not in feitas]
    if pendentes and not juntar_agora:
        prog.fim()
        print(f"\nProntas: {', '.join(map(str, sorted(feitas))) or 'nenhuma'}. Sem processar: "
              f"{', '.join(map(str, pendentes))}. Para fazer as outras, rode o mesmo comando de novo (as prontas não "
              f"são refeitas). Para juntar só as que existem, rode de novo e responda [j] na pergunta.\n"
              f"Cortes: {cortes_dir}\nResultados: {res_dir}")
        return [f for k in sorted(feitas) for f in feitas[k]]
    if juntar_agora and len(feitas) < 2:
        print("\nHá menos de 2 partes prontas: não tem o que juntar.")
        return [f for k in sorted(feitas) for f in feitas[k]]

    # cada parte já está pronta e pode ser assistida/usada; antes de juntar, pergunta (a menos que "juntar
    # automaticamente" esteja ligado, ou que você tenha pedido para juntar agora)
    onde_prontas = res_dir if filhos_diretos else res_dir / "<parte>"
    auto = getattr(args, "juntar_auto", False)
    auto = auto() if callable(auto) else bool(auto)
    confirmar = getattr(args, "confirmar_juntar", None)
    if not auto and not juntar_agora and confirmar:
        prog.fim()
        print(f"\nAs {n} partes estão prontas em: {onde_prontas}\nVocê pode assistir a cada uma antes de juntar.")
        if not confirmar({"n": n, "pasta": str(res_dir), "pasta_base": str(base), "video": entrada.name}):
            print(f"Partes mantidas (NÃO foram juntadas) em: {res_dir}\n"
                  f"Para juntar depois, rode de novo o mesmo vídeo com as mesmas opções: as partes prontas são "
                  f"reaproveitadas e ele pergunta de novo.")
            return [f for k in sorted(feitas) for f in feitas[k]]

    ks = sorted(feitas)
    desloc, acum = {}, 0.0
    for k in ks:                                          # a linha do tempo do resultado começa na 1ª parte incluída
        desloc[k] = acum
        acum += duracoes[k - 1]
    stem_saida = stem + PT.rotulo_partes(ks, n)
    print(f"\nJuntando as partes {', '.join(map(str, ks))}..." if len(ks) < n else "\nJuntando os resultados das partes...")
    shutil.rmtree(final_dir, ignore_errors=True)
    finais = PT.juntar_resultados(ffmpeg, [(k, feitas[k]) for k in ks], stem, desloc, final_dir, stem_saida)
    if not finais:
        raise V.VideoErro(f"Nenhum arquivo para juntar. As partes continuam em {base}")
    if direta or passo:
        resultados = entregar_grupo(finais, pasta, stem_saida, politica, ja)
    else:
        resultados = [_mover(f, pasta / f.name) for f in finais]
    shutil.rmtree(final_dir, ignore_errors=True)
    if passo:
        print(f"As pastas de cortes e de resultados foram mantidas em {pasta}")
        apagar = getattr(args, "apagar_partes", None)
        if apagar and all(r.is_file() for r in resultados) and apagar(
                {"ks": ks, "n": n, "video": entrada.name, "pasta_cortes": str(cortes_dir),
                 "pasta_resultados": str(res_dir), "bytes": PT.tamanho_usadas(feitas, arqs, ks)}):
            PT.apagar_usadas(stem, meta, feitas, arqs, ks)
            print(f"Partes {', '.join(map(str, ks))} apagadas (cortes e resultados de cada parte). "
                  f"O arquivo juntado ficou em {pasta}.")
    elif getattr(args, "manter_partes", False):
        print(f"As partes foram mantidas em {base}")
    else:
        shutil.rmtree(base, ignore_errors=True)
    print(f"\nPronto em {(time.time() - t0) / 60:.1f} min ({len(ks)} partes juntadas). Arquivos em {pasta}:")
    for r in resultados:
        print(f"  - {r.name}")
    return resultados


def _chave(p):
    return os.path.normcase(os.path.abspath(str(p)))


def _nomes_principais(args, modo, stem, destino, tem_imagem=True):
    """Nome(s) do arquivo principal que este modo vai gerar (usado para 'Pular se já existir'). Os testes garantem
    que batem com o que realmente é gerado."""
    solta = getattr(args, "legenda_tipo", "fixa") == "solta"
    if modo == "dublar":
        suf = "_dublado" if destino == "pt-BR" else f"_dublado_{destino}"
        ext = ".m4a" if not tem_imagem else (".mkv" if getattr(args, "com_legenda", False) and solta else ".mp4")
        return [f"{stem}{suf}{ext}"]
    if modo == "legendar":
        return [f"{stem}.legendado.{'mkv' if solta else 'mp4'}"]
    if modo == "transcrever":
        c = getattr(args, "transcricao", None) or "original"
        if c == "traduzida":
            return [f"{stem}.{destino}.txt"]
        if c == "ambas":
            return [f"{stem}.bilingue.txt"]
        if getattr(args, "formato_transcricao", "txt") in ("txt", "ambos"):
            return [f"{stem}.txt"]
    return []


def _nome_numerado(nome, stem, n):
    """'v_dublado.mp4' -> 'v_dublado (2).mp4'; 'v.pt-BR.srt' -> 'v (2).pt-BR.srt'. O número entra logo depois do nome do
    vídeo (e do sufixo _dublado[_idioma], se houver), então o nome do vídeo original continua reconhecível."""
    if nome.startswith(stem):
        resto = nome[len(stem):]
        m = re.match(r"_dublado(?:_[A-Za-z]{2,3}(?:-[A-Za-z]{2,4})?)?(?=\.)", resto)
        corte = len(stem) + (m.end() if m else 0)
        return f"{nome[:corte]} ({n}){nome[corte:]}"
    p = Path(nome)
    return f"{p.stem} ({n}){p.suffix}"


def entregar_grupo(arquivos, pasta, stem, politica="numerar", ja=None):
    """Move os arquivos finais (de uma mesma execução) para 'pasta' SEM destruir o que o usuário já tem lá.
    numerar (padrão): se algum nome já existe, o grupo INTEIRO ganha o mesmo número: 'video (2).legendado.mp4' e
                      'video (2).pt-BR.srt' (nunca mistura nomes com e sem número).
    substituir:       sobrescreve o que já existia; mas nunca um arquivo que ESTE lote acabou de criar ('ja'),
                      senão dois vídeos de mesmo nome (de pastas diferentes) se apagariam.
    Retorna os caminhos finais."""
    ja = ja if ja is not None else set()
    arquivos = list(dict.fromkeys(Path(a) for a in arquivos if Path(a).exists()))
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        destinos = [pasta / (a.name if n == 1 else _nome_numerado(a.name, stem, n)) for a in arquivos]
        if not any(_chave(d) in ja or (politica != "substituir" and d.exists()) for d in destinos):
            break
        n += 1
    substituidos = [d.name for d in destinos if d.exists()]
    saidas = []
    for a, d in zip(arquivos, destinos):
        saidas.append(_mover(a, d))
        ja.add(_chave(d))
    if n > 1:
        print(f"Já existia arquivo com esse nome na pasta: salvei como \"{saidas[0].name}\" (nada foi apagado).")
    elif substituidos:
        print(f"Substituí o que já existia na pasta: {', '.join(substituidos)}")
    return saidas


def _legendar_dublado(ffmpeg, dublado, srt, tipo, iso3, titulo, duracao, prog, lay, estilo=None):
    """Dublagem + legenda no MESMO arquivo: a legenda entra no vídeo já dublado (que substitui o sem legenda)."""
    if tipo == "solta":
        final = dublado.with_suffix(".mkv")
        V.embutir_solta(ffmpeg, dublado, srt, final, iso3, titulo)
        dublado.unlink(missing_ok=True)
        return final
    final = dublado.with_name(dublado.stem + "._com_legenda.mp4")
    V.embutir_fixa(ffmpeg, dublado, srt, final, duracao, prog, copiar_audio=True,
                   force_style=V.estilo_ass(lay, estilo), arquivo_fonte=(estilo or {}).get("arquivo_fonte"))
    prog.fim()
    dublado.unlink(missing_ok=True)
    final.replace(dublado)
    return dublado


def _mover(origem, destino):
    """Move (substituindo se já existir) e devolve o novo caminho."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.unlink(missing_ok=True)
    shutil.move(str(origem), str(destino))
    return destino


def _entregar_transcricao(args, entrada, frases, finais, srt_orig, pasta, destino, conteudo="original"):
    """Gera a transcrição como .txt em 'pasta' (a de trabalho; a entrega final é feita por entregar_grupo).
    original  -> <video>.txt                (idioma do vídeo)
    traduzida -> <video>.<destino>.txt      (idioma escolhido)
    ambas     -> <video>.bilingue.txt       (cada frase original seguida da sua tradução)"""
    if conteudo in ("traduzida", "ambas") and not finais:
        print("O áudio já está no idioma de destino: entregando só a transcrição original.")
        conteudo = "original"
    saidas = []
    quem = (lambda f: f"Falante {f['falante'] + 1}: ") if falantes.quantos(frases) > 1 else (lambda f: "")
    if conteudo == "original":
        fmt = getattr(args, "formato_transcricao", "txt")
        if fmt in ("txt", "ambos"):
            txt = pasta / f"{entrada.stem}.txt"
            txt.write_text("\n".join(quem(f) + f["texto"].strip() for f in frases) + "\n", "utf-8")
            saidas.append(txt)
        if fmt in ("srt", "ambos"):
            saidas.append(srt_orig)
    elif conteudo == "traduzida":
        txt = pasta / f"{entrada.stem}.{destino}.txt"
        txt.write_text("\n".join(quem(f) + f["texto"].strip() for f in finais) + "\n", "utf-8")
        saidas.append(txt)
    elif conteudo == "ambas":
        txt = pasta / f"{entrada.stem}.bilingue.txt"
        blocos = [f"{quem(o)}{o['texto'].strip()}\n{t['texto'].strip()}\n" for o, t in zip(frases, finais)]
        txt.write_text("\n".join(blocos), "utf-8")
        saidas.append(txt)
    return saidas


def _limpar_intermediarios(pasta, stem, destino):
    """Apaga só o que o próprio programa gera como intermediário (nunca o MP4 final nem o vídeo original)."""
    import shutil
    for nome in (f"{stem}.{destino}.dublagem.wav", "transcricao.json", "_legenda_temp.srt"):
        (pasta / nome).unlink(missing_ok=True)
    for srt in pasta.glob(f"{stem}.*.srt"):
        srt.unlink(missing_ok=True)
    shutil.rmtree(pasta / "_vozes", ignore_errors=True)


def _dublar(args, entrada, ffmpeg, pasta, destino, finais, total, prog, gerador_vozes):
    """Gera as vozes, monta a trilha sincronizada e exporta o vídeo final. Retorna o caminho do arquivo."""
    textos = [f["texto"] for f in finais]
    tons = None
    if getattr(args, "falantes", False) and falantes.quantos(finais) > 1:
        arquivos, tons, motor = _vozes_por_falante(args, destino, finais, textos, pasta / "_vozes", prog, gerador_vozes)
    else:
        arquivos, motor = gerador_vozes(textos, destino, args.voz, args.genero, pasta / "_vozes", RAIZ / "modelos",
                                        prog, args.voz_nome)
    prog.fim()
    print(f"Voz usada: {motor}")
    trilha, st = dublagem.montar_trilha(ffmpeg, [f["ini"] for f in finais], [f["fim"] for f in finais], arquivos,
                                        total, args.vel_max, prog, tons=tons)
    prog.fim()
    wav = pasta / f"{entrada.stem}.{destino}.dublagem.wav"
    dublagem.salvar_wav(trilha, wav)
    sufixo = "_dublado" if destino == "pt-BR" else f"_dublado_{destino}"
    saida_v = V.montar_dublado(ffmpeg, entrada, wav, pasta / f"{entrada.stem}{sufixo}.mp4", total, prog,
                               args.original_volume, linguas.LINGUAS[destino][3], linguas.LINGUAS[destino][0])
    prog.fim()
    print(f"Dublagem: {st['falas']} falas; {st['aceleradas']} aceleradas (até {st['vel_max']:.2f}x); "
          f"atraso máximo em relação ao original: {st['atraso_max']:.1f} s"
          + (f"; {st['cortadas']} cortadas no fim do vídeo" if st["cortadas"] else ""))
    return saida_v


# Fatores de tom usados para diferenciar falantes. Edge tem uma voz feminina e uma masculina por idioma: alternam;
# a cada 2 falantes as vozes se repetem com outro tom. O Piper tem 1 voz por idioma: só o tom diferencia.
TONS_EDGE = [1.0, 0.9, 1.1, 0.85, 1.15]
TONS_PIPER = [1.0, 0.82, 1.2, 0.9, 1.1, 0.75, 1.3]


class _SubProgresso:
    """Reparte a barra de progresso entre os falantes."""

    def __init__(self, prog, k, n):
        self.prog, self.k, self.n = prog, k, n

    def __call__(self, rotulo, frac):
        self.prog(f"{rotulo} (falante {self.k + 1}/{self.n})", (self.k + frac) / self.n)

    def fim(self):
        pass


def _vozes_por_falante(args, destino, finais, textos, pasta_vozes, prog, gerador_vozes):
    """Gera as vozes uma vez por falante. Retorna (arquivos por frase, tom por frase, nome do motor).
    --voz-nome aceita vários nomes separados por vírgula (um por falante, na ordem em que começam a falar)."""
    ids = sorted({f["falante"] for f in finais if f.get("falante") is not None})
    nomes = [n.strip() for n in (args.voz_nome or "").split(",") if n.strip()]
    arquivos, tons = [None] * len(textos), [None] * len(textos)
    motor_nome, motor_arg = None, args.voz
    for pos, fid in enumerate(ids):
        idx = [i for i, f in enumerate(finais) if f.get("falante") == fid or (pos == 0 and f.get("falante") is None)]
        if not any(any(c.isalnum() for c in textos[i]) for i in idx):
            continue
        genero, nome, tom = args.genero, None, 1.0
        if nomes:                                        # vozes escolhidas pelo usuário
            nome = nomes[pos % len(nomes)]
            if pos >= len(nomes):
                tom = TONS_PIPER[pos % len(TONS_PIPER)]
        elif pos > 0:                                    # automático: depende do motor que a 1ª voz usou
            if motor_nome.startswith(("Edge", "Kokoro")):
                genero = args.genero if pos % 2 == 0 else ("m" if args.genero == "f" else "f")
                tom = TONS_EDGE[(pos // 2) % len(TONS_EDGE)]
            else:
                tom = TONS_PIPER[pos % len(TONS_PIPER)]
        arqs, nm = gerador_vozes([textos[i] for i in idx], destino, motor_arg, genero, pasta_vozes, RAIZ / "modelos",
                                 _SubProgresso(prog, pos, len(ids)), nome)
        if motor_nome is None:
            motor_nome = nm
            motor_arg = ("edge" if nm.startswith("Edge") else "kokoro" if nm.startswith("Kokoro")
                         else "piper")                          # os próximos falantes usam o mesmo motor
        for i, a in zip(idx, arqs):
            arquivos[i] = a
            tons[i] = tom
        if nome:
            desc = nome
        elif motor_nome.startswith(("Edge", "Kokoro")):
            desc = "voz feminina" if genero == "f" else "voz masculina"
        else:
            desc = "voz padrão"
        print(f"  Falante {pos + 1}: {desc}" + (f", tom {tom:.2f}x" if abs(tom - 1.0) > 0.01 else ""))
    return arquivos, tons, motor_nome or "?"


def _traduzir(args, textos, origem, destino, prog, fab_google, fab_nllb):
    escolha = args.tradutor
    if escolha in ("auto", "google"):
        try:
            t = fab_google(origem, destino)
            return t.traduzir(textos, prog), t.nome
        except TraducaoErro as e:
            prog.fim()
            if escolha == "google":
                raise
            print(f"  Aviso: {e}\n  Usando o tradutor local (NLLB)...")
    t = fab_nllb(origem, destino, RAIZ / "modelos", args.threads)
    return t.traduzir(textos, prog), t.nome


EXTENSOES = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".flv", ".wmv",
             ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"}


def executar_todos(args, transcritor=transcrever, fabrica_google=TradutorGoogle, fabrica_nllb=TradutorNLLB,
                   gerador_vozes=gerar_vozes, diarizador=falantes.diarizar):
    """Com 'video' informado, processa só ele. Sem 'video', processa todos os arquivos de mídia da pasta entrada\\.
    Um arquivo com erro não impede os seguintes. Retorna a lista de arquivos que falharam."""
    pasta = RAIZ / "entrada"
    pasta.mkdir(exist_ok=True)
    if args.video:
        nomes = [args.video]
    elif getattr(args, "lista_videos", None):
        nomes = list(args.lista_videos)
    else:
        nomes = sorted(p.name for p in pasta.iterdir() if p.is_file() and p.suffix.lower() in EXTENSOES)
        if not nomes:
            print(f"Nenhum vídeo em {pasta}. Coloque os arquivos lá e rode de novo "
                  f"(ou informe o caminho: python main.py \"C:\\Videos\\video.mp4\").")
            return []
        print(f"{len(nomes)} arquivo(s) em {pasta}")
    falhas = []
    if getattr(args, "ja_entregues", None) is None:
        args.ja_entregues = set()          # vale para o lote: dois vídeos de mesmo nome não se sobrescrevem
    for i, nome in enumerate(nomes, 1):
        if len(nomes) > 1:
            print(f"\n===== [{i}/{len(nomes)}] {Path(nome).name} =====")
        args.video = nome
        try:
            executar(args, transcritor, fabrica_google, fabrica_nllb, gerador_vozes, diarizador)
        except ERROS as e:
            print(f"\nERRO em {nome}: {e}", file=sys.stderr)
            falhas.append(nome)
            if len(nomes) == 1:
                raise
    if falhas:
        print(f"\nFalharam: {', '.join(falhas)}", file=sys.stderr)
    return falhas


def _abrir_arquivo(caminho):
    """Toca/abre o arquivo no programa padrão do Windows (em outros sistemas só mostra onde está)."""
    try:
        if sys.platform == "win32":
            os.startfile(str(caminho))
            return True
    except OSError:
        pass
    return False


def perguntar_parte_terminal(info, entrada_fn=input):
    """Passo a passo: 'processar a parte k agora?' -> 'sim' | 'pular' | 'todas' | 'parar' | 'juntar'."""
    print(f"\nParte {info['k']}/{info['n']} (~{info['minutos']:.0f} min): {info['arquivo']}")
    while True:
        extra = f"  [j] só juntar as já prontas ({', '.join(map(str, info['prontas']))})" if len(info.get("prontas", [])) > 1 else ""
        r = entrada_fn("Processar esta parte agora? [S] sim  [p] pular  [t] sim, e todas as restantes sem perguntar  "
                       f"[n] parar aqui{extra}: ").strip().lower()
        if r in ("", "s", "sim"):
            return "sim"
        if r in ("p", "pular"):
            return "pular"
        if r in ("t", "todas", "todos"):
            return "todas"
        if r in ("n", "nao", "não", "parar"):
            return "parar"
        if r in ("j", "juntar") and len(info.get("prontas", [])) > 1:
            return "juntar"
        print("  Não entendi. Digite S, p, t, n" + (" ou j." if len(info.get("prontas", [])) > 1 else "."))


def confirmar_juntar_terminal(info):
    r = input(f"Juntar as {info['n']} partes agora? [S = juntar / n = deixar as partes como estão]: ").strip().lower()
    return r not in ("n", "nao", "não")


def apagar_partes_terminal(info):
    mb = info["bytes"] / 1024 ** 2
    r = input(f"\nJuntado! Apagar as partes {', '.join(map(str, info['ks']))} que entraram na junção "
              f"(cortes e resultados de cada parte, libera ~{mb:.0f} MB)? O arquivo juntado NÃO é apagado.\n"
              f"Se rodar o mesmo comando depois, essas partes serão refeitas.\n[s = apagar / N = manter]: ").strip().lower()
    return r in ("s", "sim")


def testar_voz_terminal(args, entrada_fn=input, abrir=_abrir_arquivo):
    """Teste de voz no terminal: você digita o texto, escolhe o motor e ouve o resultado."""
    from vozes import TEXTO_TESTE, VozErro, testar_voz
    destino = linguas.normalizar(args.idioma)
    print(f"\n=== TESTE DE VOZ ({linguas.LINGUAS[destino][0]}) ===")
    print("Texto que a voz vai falar (Enter = texto de exemplo):")
    texto = entrada_fn("> ").strip() or TEXTO_TESTE
    print("\nQual voz testar?\n  1 - Edge (online, mais natural; envia o texto à Microsoft)\n"
          "  2 - Piper (local/offline, rápida, mais robótica)\n"
          "  3 - Kokoro (local/offline, mais natural que o Piper, mais lenta; baixa ~120 MB na 1ª vez)\n"
          "  4 - Todas, uma depois da outra")
    r = entrada_fn("Escolha [4]: ").strip() or "4"
    motores = {"1": ["edge"], "2": ["piper"], "3": ["kokoro"]}.get(r, ["edge", "piper", "kokoro"])
    genero = args.genero
    if destino in ("pt-BR",) and "piper" in motores and genero == "f":
        print("(O Piper só tem voz masculina em pt-BR; o Edge usa a feminina.)")
    pasta = RAIZ / "trabalho" / "teste_voz"
    for m in motores:
        print(f"\nGerando com {m}...")
        try:
            arq, nome, voz = testar_voz(texto, destino, m, genero, args.voz_nome, RAIZ / "modelos", pasta)
        except VozErro as e:
            print(f"  Não deu: {e}")
            continue
        print(f"  {nome} - voz {voz}\n  Arquivo: {arq}")
        if not abrir(arq):
            print("  (abra o arquivo acima para ouvir)")
        if len(motores) > 1:
            entrada_fn("  Aperte Enter para ouvir a próxima... ")
    return 0


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    args = ler_args(argv)
    if args.testar_voz:
        try:
            return testar_voz_terminal(args)
        except (KeyboardInterrupt, EOFError):
            print("\nCancelado.")
            return 130
    if sys.stdin is not None and sys.stdin.isatty():
        args.confirmar_juntar = confirmar_juntar_terminal      # vídeo longo: pergunta antes de juntar as partes
        args.perguntar_parte = perguntar_parte_terminal        # --passo-a-passo: pergunta antes de cada parte
        args.apagar_partes = apagar_partes_terminal            # --passo-a-passo: pergunta se apaga as partes após juntar
    if args.modo is None:
        if sys.stdin is not None and sys.stdin.isatty():
            try:
                menu_inicial(args)
            except (KeyboardInterrupt, EOFError):
                print("\nCancelado.")
                return 130
        else:
            args.modo = "traduzir"  # sem terminal interativo e sem --modo: comportamento antigo (traduzir + legendas)
    if args.video is None and sys.stdin is not None and sys.stdin.isatty():
        try:
            args.lista_videos = escolher_videos(args)
        except (KeyboardInterrupt, EOFError):
            print("\nCancelado.")
            return 130
    try:
        falhas = executar_todos(args)
    except ERROS as e:
        print(f"\nERRO: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrompido. A transcrição (e as vozes já geradas) ficam salvas: rode de novo para continuar de onde parou.")
        return 130
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
