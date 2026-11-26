"""Roda o backup incremental sem tela, para o Agendador de Tarefas do Windows:  pythonw -m app.backup_agendado "A" "B"
Mesmas regras do app: nada é apagado em B e versões antigas vão para _versoes_antigas. Se B não existir (HD externo desligado),
NÃO cria a pasta: só registra o motivo. Log em <pasta de dados>/backup.log."""
import sys
import time

from . import backup, historico


def _log(msg):
    try:
        p = historico.pasta_dados()
        p.mkdir(parents=True, exist_ok=True)
        with open(p / "backup.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}\n")
    except OSError:
        pass


def rodar(a, b):
    """-> código de saída (0 ok, 1 erro, 2 destino indisponível)."""
    import os
    try:
        if not os.path.isdir(a) or not os.path.isdir(b):
            _log(f"PULOU: pasta indisponível (A={a} existe={os.path.isdir(a)}; B={b} existe={os.path.isdir(b)}).")
            return 2
        backup.validar(a, b)
        plano = backup.planejar(a, b)
        if plano.vazio:
            _log("Nada novo para copiar.")
            return 0
        novos, atual, erros, tam = backup.executar(plano)
        _log(f"OK: {novos} novo(s), {atual} atualizado(s), {tam} bytes, {len(erros)} erro(s)." + "".join(f"\n    {e}" for e in erros[:20]))
        return 1 if erros else 0
    except Exception as e:                        # roda sem tela: qualquer erro precisa ir para o log
        _log(f"ERRO: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(rodar(*sys.argv[1:3]) if len(sys.argv) >= 3 else 1)
