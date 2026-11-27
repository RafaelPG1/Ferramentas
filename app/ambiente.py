"""O que está (ou não) instalado para as ferramentas que dependem de algo de fora. Só olha; não instala, não baixa, não grava. Sem Qt."""
import importlib.util
import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

OLLAMA = "http://127.0.0.1:11434"


def _tem(modulo):
    try:
        return importlib.util.find_spec(modulo) is not None
    except (ImportError, ValueError):                    # módulo “de mentira” em sys.modules (testes) ou quebrado
        return False


def _item(nome, ok, detalhe, usado_em, resolver=""):
    return {"nome": nome, "ok": ok, "detalhe": detalhe, "usado_em": usado_em, "resolver": resolver}


def _rodar(args, timeout=4):
    extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, **extra)
    return (p.stdout + p.stderr).strip()


def _ollama(host):
    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=1.5) as r:
            modelos = sorted(m["name"] for m in json.load(r).get("models", []))
    except (urllib.error.URLError, OSError, ValueError):
        if shutil.which("ollama"):
            return _item("Ollama (IA local)", False, "instalado, mas fechado", "Resumo com IA", "Abra o aplicativo Ollama e verifique de novo.")
        return _item("Ollama (IA local)", False, "não encontrado", "Resumo com IA",
                     "Só precisa se for usar o Resumo com IA. Instale em ollama.com e rode:  ollama pull qwen3.5:4b")
    if not modelos:
        return _item("Ollama (IA local)", False, "aberto, mas sem nenhum modelo", "Resumo com IA", "Rode:  ollama pull qwen3.5:4b")
    return _item("Ollama (IA local)", True, f"{len(modelos)} modelo(s): " + ", ".join(modelos[:4]) + ("…" if len(modelos) > 4 else ""), "Resumo com IA")


def _git():
    if not shutil.which("git"):
        return _item("Git", False, "não encontrado", "Painel Git, Caçar segredos (histórico)", "Instale:  winget install Git.Git")
    try:
        return _item("Git", True, _rodar(["git", "--version"]).splitlines()[0], "Painel Git, Caçar segredos (histórico)")
    except (OSError, subprocess.SubprocessError, IndexError):
        return _item("Git", True, "instalado", "Painel Git, Caçar segredos (histórico)")


def _java():
    uso = "Audiolivro (PDF com títulos)"
    tem_pacote = _tem("opendataloader_pdf")
    if not shutil.which("java"):
        return _item("Java 11+ e OpenDataLoader", False, "Java não encontrado", uso, "Opcional: sem ele o PDF usa o leitor simples (PyMuPDF). Instale um Java 11+.")
    try:
        linhas = [l for l in _rodar(["java", "-version"]).splitlines() if not l.startswith("Picked up")]       # JAVA_TOOL_OPTIONS adiciona uma linha antes
        v = next((l for l in linhas if "version" in l), linhas[0])
    except (OSError, subprocess.SubprocessError, IndexError, StopIteration):
        v = "Java instalado"
    if not tem_pacote:
        return _item("Java 11+ e OpenDataLoader", False, f"{v}, mas falta o pacote opendataloader-pdf", uso, "Rode:  pip install opendataloader-pdf")
    return _item("Java 11+ e OpenDataLoader", True, v, uso)


def _microfone():
    uso = "Ditado"
    if not _tem("sounddevice"):
        return _item("Microfone (sounddevice)", False, "pacote sounddevice não instalado", uso, "Rode:  pip install sounddevice")
    try:
        import sounddevice as sd
        entradas = [d["name"] for d in sd.query_devices() if d.get("max_input_channels", 0) > 0]
    except Exception as e:                                  # PortAudio ausente, sem permissão de microfone, etc.
        return _item("Microfone (sounddevice)", False, f"não consegui ler os dispositivos ({e})", uso, "Veja Configurações do Windows → Privacidade → Microfone.")
    if not entradas:
        return _item("Microfone (sounddevice)", False, "nenhum microfone encontrado", uso, "Conecte um microfone e verifique de novo.")
    return _item("Microfone (sounddevice)", True, f"{len(entradas)} entrada(s), ex.: {entradas[0]}", uso)


def _pacote(mod, nome, uso, pip):
    ok = _tem(mod)
    return _item(nome, ok, "instalado" if ok else "não instalado", uso, "" if ok else f"Rode:  pip install {pip}")


def verificar(host=OLLAMA):
    """Lista de {nome, ok, detalhe, usado_em, resolver}. Nunca levanta erro: o que falhar vira um item com ok=False."""
    itens = []
    for f in (lambda: _ollama(host), _git, _java, _microfone,
              lambda: _pacote("pymupdf", "PyMuPDF", "Buscar nos arquivos (PDF), Audiolivro", "pymupdf"),
              lambda: _pacote("send2trash", "send2trash", "Lixo de projetos (vai para a Lixeira)", "send2trash")):
        try:
            itens.append(f())
        except Exception as e:                              # nenhuma checagem derruba a tela
            itens.append(_item("Verificação", False, f"erro: {e}", ""))
    return itens
