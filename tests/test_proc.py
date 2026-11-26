"""Execucao: lê eventos JSON, ignora ruído, cancela de verdade."""
import sys
import time

from app.proc import Execucao

PY = sys.executable


def test_le_eventos_e_ignora_linhas_que_nao_sao_json(tmp_path):
    codigo = 'print("ruido"); print(\'{"tipo":"log","msg":"oi"}\'); print("[1,2]"); print(\'{"tipo":"resultado"}\')'
    ex = Execucao([PY, "-c", codigo], tmp_path)
    assert [e["tipo"] for e in ex.eventos()] == ["log", "resultado"]     # '[1,2]' (lista) e 'ruido' são descartados
    assert ex.esperar() == 0


def test_cancelar_encerra_processo_que_nao_acaba(tmp_path):
    ex = Execucao([PY, "-c", "import time; time.sleep(60)"], tmp_path)
    t0 = time.time()
    ex.cancelar()
    ex.esperar()
    assert ex.cancelado and time.time() - t0 < 5


def test_pedido_via_stdin_chega_ao_motor(tmp_path):
    codigo = "import sys; print(sys.stdin.readline().strip())"
    ex = Execucao([PY, "-c", codigo], tmp_path, pedido_stdin='{"tipo":"eco"}')
    assert list(ex.eventos()) == [{"tipo": "eco"}]
