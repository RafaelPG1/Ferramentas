"""Linha de comando do motor (sem interface). É o que a ponte `acao.py` da Lumi chama por subprocess.

    python -m motor processar --pedido pedido.json     # faz o trabalho (dublar | transcrever | legendar)
    python -m motor estado    --pedido pedido.json     # o que falta para este pedido funcionar (não baixa nada)
    python -m motor instalar  --pedido pedido.json [--plano]   # baixa o que falta (--plano só mostra tamanhos)
    python -m motor limpar    --pedido pedido.json     # apaga parciais de uma execução cancelada

O pedido é um JSON (arquivo ou '-' para stdin). A saída é UMA LINHA JSON POR EVENTO, em UTF-8:
    {"tipo": "progresso", "rotulo": "...", "percentual": 42}   {"tipo": "log", "msg": "..."}
    {"tipo": "estado"|"plano", ...}   {"tipo": "resultado", "ok": true, "arquivos": [...]}
    {"tipo": "erro", "codigo": N, "mensagem": "..."}
Códigos de saída: 0 ok | 2 pedido inválido | 3 arquivo de entrada ausente/inválido | 4 falta componente (pacote,
FFmpeg ou modelo) | 5 erro no processamento | 130 cancelado (SIGTERM/SIGINT; no Windows, CTRL_BREAK).
Downloads ficam BLOQUEADOS em 'processar' e 'estado'; só 'instalar' os libera. Em 'processar' local há ainda uma
segunda trava: qualquer conexão de rede que não seja a própria máquina falha (motor/bloqueio_rede.py).
"""
import argparse
import json
import signal
import sys
import time
from pathlib import Path

from . import ambiente, bloqueio_rede

RAIZ = Path(__file__).resolve().parents[1]
COD_OK, COD_PEDIDO, COD_ENTRADA, COD_COMPONENTE, COD_ERRO, COD_CANCELADO = 0, 2, 3, 4, 5, 130
EXT_MIDIA = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".flv", ".wmv", ".ts", ".mpg", ".mpeg",
             ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"}
MODOS = ("dublar", "transcrever", "legendar")

_canal = None            # onde os eventos JSON são escritos (o stdout original)
_cancelar = False


class Cancelado(BaseException):
    """BaseException (como KeyboardInterrupt) DE PROPÓSITO: o motor tem `except Exception` em volta da transcrição
    (para tentar um modelo menor) e um cancelamento comum seria engolido e virado erro."""


def _emitir(obj):
    (_canal or sys.__stdout__).write(json.dumps(obj, ensure_ascii=False) + "\n")
    (_canal or sys.__stdout__).flush()


def _erro(codigo, mensagem, **extra):
    _emitir({"tipo": "erro", "codigo": codigo, "mensagem": mensagem[:800], **extra})
    return codigo


class _Log:
    """Substitui sys.stdout durante o trabalho: cada linha que o motor imprime vira um evento 'log'."""

    def __init__(self):
        self.buf = ""

    def write(self, s):
        self.buf += s.replace("\r", "")
        while "\n" in self.buf:
            linha, self.buf = self.buf.split("\n", 1)
            if linha.strip():
                _emitir({"tipo": "log", "msg": linha.strip()[:400]})
        return len(s)

    def flush(self):
        pass


class _Progresso:
    """Substitui nucleo.Progresso: manda eventos (sem inundar) e é o ponto onde o cancelamento é percebido."""

    def __init__(self):
        self._ult = (None, -10)

    def __call__(self, rotulo, frac):
        if _cancelar:
            raise Cancelado()
        pct = int(max(0.0, min(1.0, float(frac))) * 100)
        if rotulo != self._ult[0] or pct - self._ult[1] >= 2 or pct == 100 and self._ult[1] != 100:
            self._ult = (rotulo, pct)
            _emitir({"tipo": "progresso", "rotulo": rotulo, "percentual": pct})

    def fim(self):
        pass


def _pedir_cancelamento(*_):
    global _cancelar
    _cancelar = True


def _instalar_sinais():
    for nome in ("SIGTERM", "SIGINT", "SIGBREAK"):
        s = getattr(signal, nome, None)
        if s is not None:
            try:
                signal.signal(s, _pedir_cancelamento)
            except (ValueError, OSError):
                pass


def _ler_pedido(caminho):
    try:
        texto = sys.stdin.read() if caminho == "-" else Path(caminho).read_text("utf-8")
        pedido = json.loads(texto)
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"Não consegui ler o pedido: {e}")
    if not isinstance(pedido, dict):
        raise ValueError("O pedido precisa ser um objeto JSON.")
    return pedido


def _plano_do_pedido(pedido):
    from . import componentes
    modo = pedido.get("modo", "dublar")
    if modo not in MODOS:
        raise ValueError(f"modo inválido: '{modo}' (use {', '.join(MODOS)})")
    destino = componentes.destino_normalizado(pedido.get("idioma"))
    return componentes.plano(RAIZ, pedido.get("modelo", "turbo"), pedido.get("privacidade", "local"), destino, modo,
                             componentes.traduz(modo, pedido),
                             bool(pedido.get("falantes")) and modo in ("dublar", "transcrever"),
                             pedido.get("voz_nome"), pedido.get("voz"))


def _checar_ffmpeg():
    from . import video
    try:
        return video.achar_ffmpeg()
    except video.VideoErro:
        return None


# ------------------------------------------------------------------------------------------------ comandos
def cmd_estado(pedido, **_):
    try:
        p = _plano_do_pedido(pedido)
    except ValueError as e:
        return _erro(COD_PEDIDO, str(e))
    info = p.para_json()
    ff = _checar_ffmpeg()
    info["ffmpeg"] = ff
    if ff is None:
        info["pronto"] = False
        info["faltas"].append("FFmpeg")
    _emitir({"tipo": "estado", **info})
    return COD_OK


def cmd_instalar(pedido, plano_apenas=False, **_):
    from . import componentes
    try:
        p = _plano_do_pedido(pedido)
    except ValueError as e:
        return _erro(COD_PEDIDO, str(e))
    if p.erros:
        return _erro(COD_COMPONENTE, "; ".join(p.erros))
    faltam = p.faltando
    if plano_apenas:
        itens = []
        for c in faltam:
            real = componentes.tamanho_remoto_mb(c)
            itens.append({"id": c.id, "nome": c.nome, "origem": c.origem,
                          "mb": real if real is not None else c.mb, "medido": real is not None or c.medido})
        _emitir({"tipo": "plano", "itens": itens, "total_mb": round(sum(i["mb"] for i in itens), 1),
                 "estimado": any(not i["medido"] for i in itens), "pacotes_faltando": p.pacotes_faltando})
        return COD_OK
    if p.pacotes_faltando:
        return _erro(COD_COMPONENTE, "Faltam pacotes Python (rode o Setup: python setup.py --so-habilidades): " + ", ".join(p.pacotes_faltando))
    ambiente.configurar(RAIZ, offline=False)          # só aqui os downloads são liberados
    for i, c in enumerate(faltam, 1):
        if _cancelar:
            return _erro(COD_CANCELADO, "Instalação interrompida; o que já baixou fica e pode ser retomado.")
        _emitir({"tipo": "log", "msg": f"Baixando {c.nome} ({i} de {len(faltam)})..."})
        try:
            componentes.baixar(c, RAIZ)
        except Exception as e:
            return _erro(COD_COMPONENTE, f"Não consegui baixar {c.nome}: {e}", componente=c.id)
    depois = _plano_do_pedido(pedido)
    if depois.faltando:
        return _erro(COD_COMPONENTE, "Terminou, mas ainda falta: " + ", ".join(c.nome for c in depois.faltando))
    _emitir({"tipo": "resultado", "ok": True, "instalado": [c.id for c in faltam]})
    return COD_OK


def cmd_limpar(pedido, **_):
    from . import nucleo
    video = pedido.get("video")
    if not video:
        return _erro(COD_PEDIDO, "Faltou 'video' no pedido.")
    n = nucleo.limpar_parciais(nucleo.pasta_trabalho(video), tudo=bool(pedido.get("tudo")))
    _emitir({"tipo": "resultado", "ok": True, "apagados": n})
    return COD_OK


def cmd_processar(pedido, fabricas=None, checar_componentes=True, **_):
    global _cancelar
    _cancelar = False
    pedido = dict(pedido)
    video = pedido.pop("video", None)
    privacidade = pedido.pop("privacidade", "local")
    if not video:
        return _erro(COD_PEDIDO, "Faltou 'video' no pedido.")
    if privacidade not in ("local", "online"):
        return _erro(COD_PEDIDO, "privacidade deve ser 'local' ou 'online'.")
    modo = pedido.get("modo", "dublar")
    if modo not in MODOS:
        return _erro(COD_PEDIDO, f"modo inválido: '{modo}'.")
    entrada = Path(video)
    if not entrada.is_file():
        return _erro(COD_ENTRADA, f"O arquivo '{entrada}' não existe.")
    if entrada.suffix.lower() not in EXT_MIDIA:
        return _erro(COD_ENTRADA, f"'{entrada.suffix}' não é um formato de vídeo/áudio aceito.")
    saida = pedido.get("saida")
    if not saida or not Path(saida).is_dir():
        return _erro(COD_PEDIDO, f"A pasta de saída '{saida}' não existe. Nada foi criado.")

    ambiente.configurar(RAIZ, offline=True)           # ANTES de importar o motor: nada baixa sem autorização
    from . import nucleo

    base = nucleo.ler_args([str(entrada), "--modo", modo])
    desconhecidas = sorted(k for k in pedido if k not in vars(base))
    if desconhecidas:
        return _erro(COD_PEDIDO, "Campos desconhecidos no pedido: " + ", ".join(desconhecidas))
    for k, v in pedido.items():
        setattr(base, k, v)
    base.saida_direta = True
    base.ja_entregues = set()
    base.threads = base.threads or None
    # vídeo longo: cortes e partes ficam em trabalho/ (nunca na pasta do usuário), sem perguntas (não há tela), e as
    # partes são juntadas sozinhas no fim. O pedido não pode mudar isto.
    base.partes_em_trabalho, base.passo_a_passo, base.partes, base.juntar_auto = True, False, None, True
    base.confirmar_juntar = base.perguntar_parte = None
    if privacidade == "local":                        # nada de texto sai do computador
        base.tradutor = "local"
        base.voz = "kokoro" if pedido.get("voz") == "kokoro" else "piper"
    try:
        pedido_plano = {**pedido, "modo": modo, "privacidade": privacidade}
        if checar_componentes:
            p = _plano_do_pedido(pedido_plano)
            ff = _checar_ffmpeg()
            if not p.pronto or ff is None:
                faltas = p.faltas() + ([] if ff else ["FFmpeg"])
                return _erro(COD_COMPONENTE, "Falta instalar: " + "; ".join(faltas), faltas=faltas)
    except ValueError as e:
        return _erro(COD_PEDIDO, str(e))
    if modo == "dublar" and privacidade == "local":
        ambiente.desativar_telemetria_onnx()

    trab = nucleo.pasta_trabalho(entrada)
    sys.stdout = _Log()
    nucleo.Progresso = _Progresso
    t0 = time.time()
    bloqueio = bloqueio_rede.ativar() if privacidade == "local" else None    # 2ª trava: nenhuma conexão externa
    try:
        arquivos = nucleo.executar(base, **(fabricas or {}))
    except Cancelado:
        sys.stdout = _canal
        nucleo.limpar_parciais(trab)
        return _erro(COD_CANCELADO, "Cancelado a pedido. Nada foi salvo na pasta de saída.")
    except nucleo.ERROS as e:
        sys.stdout = _canal
        nucleo.limpar_parciais(trab)
        return _erro(COD_ERRO, str(e))
    except Exception as e:                            # inesperado: mensagem curta, sem a pilha inteira
        sys.stdout = _canal
        nucleo.limpar_parciais(trab)
        return _erro(COD_ERRO, f"Erro inesperado ({type(e).__name__}): {e}")
    finally:
        sys.stdout = _canal
        if bloqueio:
            bloqueio_rede.desativar()

    saidas = []
    for a in arquivos:
        a = Path(a)
        saidas.append({"caminho": str(a), "bytes": a.stat().st_size if a.is_file() else 0})
    if not saidas or any(s["bytes"] <= 0 for s in saidas):
        return _erro(COD_ERRO, "O processamento terminou, mas algum arquivo de saída não existe ou está vazio.")
    _emitir({"tipo": "resultado", "ok": True, "arquivos": saidas, "segundos": round(time.time() - t0, 1)})
    return COD_OK


def principal(argv=None, fabricas=None, checar_componentes=True):
    """Ponto de entrada. `fabricas` (transcritor, tradutores, vozes, diarizador falsos) e `checar_componentes=False`
    existem para os testes; a ponte da Lumi nunca os usa."""
    global _canal
    ap = argparse.ArgumentParser(prog="python -m motor", description="Motor do Legendador (sem interface).")
    ap.add_argument("comando", choices=["processar", "estado", "instalar", "limpar"])
    ap.add_argument("--pedido", required=True, help="arquivo JSON com o pedido, ou '-' para ler da entrada padrão")
    ap.add_argument("--plano", action="store_true", help="instalar: só mostra o que seria baixado e os tamanhos")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return COD_PEDIDO
    _canal = sys.stdout
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    _instalar_sinais()
    try:
        pedido = _ler_pedido(a.pedido)
    except ValueError as e:
        return _erro(COD_PEDIDO, str(e))
    if a.comando == "processar":
        return cmd_processar(pedido, fabricas=fabricas, checar_componentes=checar_componentes)
    if a.comando == "estado":
        return cmd_estado(pedido)
    if a.comando == "instalar":
        return cmd_instalar(pedido, plano_apenas=a.plano)
    return cmd_limpar(pedido)
