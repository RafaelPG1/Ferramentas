"""Resumo de texto com IA LOCAL (Ollama): o texto só vai para o seu próprio computador (127.0.0.1). Sem Qt."""
import json
import urllib.error
import urllib.parse
import urllib.request

from .duplicadas import Cancelado

HOST = "http://127.0.0.1:11434"
BLOCO = 8000                       # letras por chamada (cabe em ~3 mil tokens)
ESTILOS = {
    "curto": "Resuma o texto abaixo em no máximo 5 frases.",
    "topicos": "Resuma o texto abaixo em tópicos curtos (marcadores), agrupando por assunto.",
    "acoes": "Do texto abaixo, liste: 1) decisões tomadas, 2) pontos de ação (quem faz o quê, se aparecer), 3) dúvidas em aberto. Use marcadores.",
}
INSTALAR = ("Ollama não está respondendo. Instale (winget install Ollama.Ollama), abra o Ollama e baixe um modelo, "
            "por exemplo:  ollama pull qwen2.5:3b")


class ResumoErro(Exception):
    pass


def _validar_host(host):
    h = urllib.parse.urlparse(host).hostname
    if h not in ("127.0.0.1", "localhost", "::1"):
        raise ResumoErro("Por privacidade, só falo com o Ollama neste computador (127.0.0.1).")


def modelos(host=HOST):
    _validar_host(host)
    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=5) as r:
            return sorted(m["name"] for m in json.load(r).get("models", []))
    except (urllib.error.URLError, OSError, ValueError):
        raise ResumoErro(INSTALAR)


def dividir(texto, limite=BLOCO):
    blocos, atual = [], ""
    for par in texto.split("\n"):
        while len(par) > limite:
            if atual:
                blocos.append(atual)
                atual = ""
            blocos.append(par[:limite])
            par = par[limite:]
        if atual and len(atual) + len(par) > limite:
            blocos.append(atual)
            atual = ""
        atual += par + "\n"
    return blocos + ([atual] if atual.strip() else [])


def _gerar(prompt, modelo, host, cancelado, ao_pedaco=lambda s: None):
    corpo = json.dumps({"model": modelo, "prompt": prompt, "stream": True, "think": False, "options": {"temperature": 0.2, "num_ctx": 8192}}).encode()
    req = urllib.request.Request(host + "/api/generate", corpo, {"Content-Type": "application/json"})
    saida = []
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            for linha in r:
                if cancelado():
                    raise Cancelado()                                   # fechar a conexão faz o Ollama parar
                if not linha.strip():
                    continue
                js = json.loads(linha)
                if js.get("error"):
                    raise ResumoErro(f"Ollama: {js['error']}")
                saida.append(js.get("response", ""))
                ao_pedaco(js.get("response", ""))
    except urllib.error.HTTPError as e:
        raise ResumoErro("Modelo não encontrado. Rode:  ollama pull " + modelo if e.code == 404 else f"Ollama respondeu com erro {e.code}")
    except (urllib.error.URLError, OSError):
        raise ResumoErro(INSTALAR)
    return "".join(saida).strip()


def resumir(texto, modelo, estilo="curto", progresso=lambda *a: None, cancelado=lambda: False, host=HOST, ao_pedaco=lambda s: None):
    """Texto longo: resume cada bloco e depois resume os resumos. Responde sempre em português do Brasil."""
    _validar_host(host)
    if not texto.strip():
        raise ResumoErro("Escreva ou abra um texto para resumir.")
    instrucao = ESTILOS[estilo] + " Responda em português do Brasil. Não invente nada que não esteja no texto."
    blocos = dividir(texto)
    if len(blocos) == 1:
        progresso("Resumindo…", -1)
        return _gerar(f"{instrucao}\n\nTEXTO:\n{blocos[0]}", modelo, host, cancelado, ao_pedaco)
    parciais = []
    for i, b in enumerate(blocos):
        progresso(f"Lendo parte {i + 1} de {len(blocos)}", i / (len(blocos) + 1))
        parciais.append(_gerar(f"Resuma a parte abaixo de um texto maior em português do Brasil, mantendo fatos, nomes e números.\n\nTEXTO:\n{b}",
                               modelo, host, cancelado))
    progresso("Juntando os resumos…", len(blocos) / (len(blocos) + 1))
    return _gerar(f"{instrucao}\n\nOs trechos abaixo são resumos de partes consecutivas de um mesmo texto.\n\nTEXTO:\n" + "\n\n".join(parciais),
                  modelo, host, cancelado, ao_pedaco)
