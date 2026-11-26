"""Adaptador da habilidade FLUXO (habilidades/fluxo): copiar, mover e excluir pastas e arquivos com conferência.

O motor (engine.py) e a ponte com thread (worker.py) são os originais, sem alteração. Aqui ficam só os textos que a
interface mostra e a conversão do resultado em mensagem.
"""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1] / "habilidades" / "fluxo"
sys.path.insert(0, str(RAIZ))
import engine as E                      # noqa: E402
from worker import ScanWorker, TransferWorker   # noqa: E402,F401

Mode, TransferError = E.Mode, E.TransferError
FASES = {"scanning": "Lendo a estrutura", "copying": "Copiando", "verifying": "Conferindo", "moving": "Movendo",
         "deleting": "Excluindo", "finishing": "Finalizando"}
SUBSTANTIVO = {Mode.COPY: "Cópia", Mode.MOVE: "Movimentação", Mode.DELETE: "Exclusão"}
PARTICIPIO = {Mode.COPY: "copiados", Mode.MOVE: "movidos", Mode.DELETE: "excluídos"}
VERBO = {Mode.COPY: "copiar", Mode.MOVE: "mover", Mode.DELETE: "excluir"}


def plural(n, um, varios):
    return f"{E.format_count(n)} {um if n == 1 else varios}"


def texto_progresso(p, modo):
    fase = FASES.get(p.phase, "Processando")
    if p.phase == "scanning":
        return f"{fase}: {plural(p.files_total, 'arquivo', 'arquivos')}…"
    partes = [fase, f"{E.format_count(p.files_done)}/{E.format_count(p.files_total)}"]
    if modo is not Mode.DELETE:
        partes.append(f"{E.format_size(p.bytes_done)}/{E.format_size(p.bytes_total)}")
        if p.speed > 0:
            partes.append(f"{E.format_size(p.speed)}/s")
    if p.speed > 0 and p.eta is not None:
        partes.append(f"faltam {E.format_duration(p.eta)}")
    return " · ".join(partes)


def detalhes(r):
    linhas = []
    if r.fatal:
        linhas += [f"ERRO: {r.fatal}", ""]
    if r.errors:
        linhas.append(f"Falhas ({len(r.errors)}):")
        linhas += [f"  • {e.path}\n      {e.message}" for e in r.errors]
    if r.warnings:
        linhas.append(f"Avisos ({len(r.warnings)}):")
        linhas += [f"  • {w}" for w in r.warnings]
    if r.files_skipped:
        linhas.append(f"{r.files_skipped} arquivo(s) pulados por escolha sua.")
    return "\n".join(linhas).strip()


def resumo(r):
    """Frase final de uma operação concluída (sem erro fatal nem cancelamento)."""
    partes = [f"{plural(r.files_done, 'arquivo', 'arquivos')} {PARTICIPIO[r.mode]}"]
    if r.files_failed:
        partes.append(plural(r.files_failed, "falha", "falhas"))
    if r.files_skipped:
        partes.append(plural(r.files_skipped, "pulado", "pulados"))
    if r.mode is not Mode.DELETE and r.bytes_done:
        partes.append(f"{E.format_size(r.bytes_done)} em {E.format_duration(r.elapsed)}")
    return f"{SUBSTANTIVO[r.mode]} concluída: " + " · ".join(partes)


def pergunta_conflito(info):
    from datetime import datetime

    def quando(ts):
        try:
            return datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M")
        except (OverflowError, OSError, ValueError):
            return "data desconhecida"
    nome, pasta = Path(info.rel).name, str(Path(info.rel).parent)
    onde = f"na pasta “{pasta}” do destino" if pasta not in (".", "") else "na pasta de destino"
    return (f"“{nome}” já existe {onde}.\n\n"
            f"Origem:   {E.format_size(info.src_size)}  ·  modificado em {quando(info.src_mtime)}\n"
            f"Destino:  {E.format_size(info.dst_size)}  ·  modificado em {quando(info.dst_mtime)}\n\n"
            "Deseja substituir o arquivo existente?")


def pergunta_excluir(s):
    o = [plural(s.files, "arquivo", "arquivos")] + ([plural(s.folders, "pasta", "pastas")] if s.folders else [])
    t = f"Serão excluídos {' e '.join(o)} ({E.format_size(s.total_bytes)}).\n\n"
    if s.folders == 0:
        t += "A pasta onde " + ("o arquivo está" if s.files == 1 else "os arquivos estão") + " não será alterada.\n\n"
    return t + "A exclusão é definitiva: os itens não vão para a Lixeira e não podem ser recuperados."


def resumo_analise(s):
    o = [plural(s.files, "arquivo", "arquivos")] + ([plural(s.folders, "pasta", "pastas")] if s.folders else [])
    extra = f" · {s.unreadable} item(ns) ilegível(is)" if s.unreadable else ""
    return f"Serão excluídos {' e '.join(o)} · {E.format_size(s.total_bytes)}{extra}"


def resumo_origens(paths):
    if not paths:
        return ""
    if len(paths) == 1:
        return paths[0]
    return f"{len(paths)} itens: {Path(paths[0]).name}, {Path(paths[1]).name}" + ("…" if len(paths) > 2 else "")
