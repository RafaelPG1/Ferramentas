"""Divide um arquivo em partes de tamanho escolhido e junta de volta. Sem Qt.
Partes: nome.parte001.ext (a extensão original é mantida, para apps que só aceitam .zip, .pdf…).
Ao lado das partes vai nome.ext.sha256.txt: o SHA-256 do original, para conferir ao juntar."""
import hashlib
import os
import re
import shutil
import zipfile

from .duplicadas import Cancelado

BLOCO = 1024 * 1024
UNIDADES = {"KB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3}
MAX_PARTES = 10000
_PARTE = re.compile(r"^(?P<base>.+)\.parte(?P<n>\d+)(?P<ext>\.[^.]*)?$")


def em_bytes(valor, unidade):
    return int(valor * UNIDADES[unidade])


def quantas(tamanho, parte):
    return max(1, -(-tamanho // parte))


def _nome_parte(base, ext, n, largura):
    return f"{base}.parte{n:0{largura}d}{ext}"


def _sha_arquivos(caminhos, progresso, cancelado, ini, fim, total):
    h, lido = hashlib.sha256(), 0
    for c in caminhos:
        with open(c, "rb") as f:
            while b := f.read(BLOCO):
                if cancelado():
                    raise Cancelado()
                h.update(b)
                lido += len(b)
                progresso("Conferindo as partes", ini + (fim - ini) * lido / max(1, total))
    return h.hexdigest()


def pasta_padrao(origem):
    return os.path.splitext(origem)[0] + " (dividido)"


def dividir(origem, parte, pasta=None, progresso=lambda t, f: None, cancelado=lambda: False):
    """-> (pasta, [partes], sha256). Cancelar ou falhar apaga só as partes criadas nesta execução."""
    if not os.path.isfile(origem):
        raise ValueError("O arquivo não existe.")
    total = os.path.getsize(origem)
    if parte < 1024:
        raise ValueError("O tamanho de cada parte deve ser pelo menos 1 KB.")
    if total == 0:
        raise ValueError("O arquivo está vazio.")
    n = quantas(total, parte)
    if n < 2:
        raise ValueError("O arquivo já cabe em uma parte desse tamanho. Escolha um tamanho menor que o arquivo.")
    if n > MAX_PARTES:
        raise ValueError(f"Isso daria {n} partes (o limite é {MAX_PARTES}). Escolha um tamanho maior.")
    pasta = pasta or pasta_padrao(origem)
    os.makedirs(pasta, exist_ok=True)
    if shutil.disk_usage(pasta).free < total * 1.02:
        raise ValueError("Não há espaço livre suficiente na pasta de destino.")
    nome = os.path.basename(origem)
    base, ext = os.path.splitext(nome)
    largura = max(3, len(str(n)))
    for velho in os.listdir(pasta):                                   # partes antigas deste mesmo arquivo: evita misturar execuções
        m = _PARTE.match(velho)
        if m and m["base"] + (m["ext"] or "") == nome:
            os.remove(os.path.join(pasta, velho))
    criadas, h = [], hashlib.sha256()
    try:
        with open(origem, "rb") as f:
            lido = 0
            for i in range(1, n + 1):
                destino = os.path.join(pasta, _nome_parte(base, ext, i, largura))
                criadas.append(destino)
                falta = min(parte, total - lido)
                with open(destino, "wb") as d:
                    while falta > 0:
                        if cancelado():
                            raise Cancelado()
                        b = f.read(min(BLOCO, falta))
                        if not b:
                            raise OSError("O arquivo terminou antes do esperado (foi alterado durante a divisão?).")
                        d.write(b)
                        h.update(b)
                        falta -= len(b)
                        lido += len(b)
                        progresso(f"Parte {i} de {n}", 0.5 * lido / total)
        sha = h.hexdigest()
        if _sha_arquivos(criadas, progresso, cancelado, 0.5, 1.0, total) != sha:
            raise OSError("A conferência SHA-256 das partes falhou. Tente de novo (o disco pode estar com problema).")
        with open(os.path.join(pasta, nome + ".sha256.txt"), "w", encoding="utf-8") as s:
            s.write(f"{sha}  {nome}\n")
    except BaseException:
        for c in criadas:
            if os.path.exists(c):
                os.remove(c)
        raise
    return pasta, criadas, sha


def achar_partes(uma_parte):
    """A partir de qualquer parte -> (nome_original, [caminhos em ordem]). Erra se faltar parte ou houver número repetido."""
    pasta, nome = os.path.split(os.path.abspath(uma_parte))
    m = _PARTE.match(nome)
    if not m:
        raise ValueError("Esse arquivo não parece uma parte (o nome deve ser como 'arquivo.parte001.zip').")
    original = m["base"] + (m["ext"] or "")
    achadas = []
    for f in os.listdir(pasta):
        k = _PARTE.match(f)
        if k and k["base"] + (k["ext"] or "") == original and os.path.isfile(os.path.join(pasta, f)):
            achadas.append((int(k["n"]), os.path.join(pasta, f)))
    achadas.sort()
    numeros = [n for n, _ in achadas]
    if numeros != list(range(1, len(achadas) + 1)):
        faltam = sorted(set(range(1, max(numeros) + 1)) - set(numeros))
        raise ValueError("Faltam partes ou há número repetido" + (f" (faltam: {', '.join(map(str, faltam[:10]))})." if faltam else "."))
    return original, [c for _, c in achadas]


def juntar(uma_parte, saida=None, progresso=lambda t, f: None, cancelado=lambda: False):
    """-> (arquivo, verificado): True se o SHA-256 confere, None se não há .sha256.txt. SHA-256 diferente = erro e nada é salvo.
    Não sobrescreve: se já existe um arquivo com o nome original, usa 'nome (juntado).ext'."""
    original, partes = achar_partes(uma_parte)
    pasta = os.path.dirname(partes[0])
    total = sum(os.path.getsize(p) for p in partes)
    if shutil.disk_usage(pasta).free < total * 1.02:
        raise ValueError("Não há espaço livre suficiente para juntar.")
    base, ext = os.path.splitext(original)
    saida = saida or os.path.join(pasta, original)
    n = 0
    while os.path.exists(saida):
        n += 1
        saida = os.path.join(pasta, f"{base} (juntado{f' {n}' if n > 1 else ''}){ext}")
    tmp, h, lido = saida + ".tmp_juntando", hashlib.sha256(), 0
    try:
        with open(tmp, "wb") as d:
            for p in partes:
                with open(p, "rb") as f:
                    while b := f.read(BLOCO):
                        if cancelado():
                            raise Cancelado()
                        d.write(b)
                        h.update(b)
                        lido += len(b)
                        progresso("Juntando", lido / max(1, total))
        sidecar = os.path.join(pasta, original + ".sha256.txt")
        ok = None
        if os.path.isfile(sidecar):
            esperado = open(sidecar, encoding="utf-8").read().split()[0].lower()
            ok = esperado == h.hexdigest()
            if not ok:
                raise ValueError("O SHA-256 do arquivo junto não bate com o original: alguma parte está corrompida ou foi trocada. Nada foi salvo.")
        if ext.lower() == ".zip" and zipfile.is_zipfile(tmp):
            with zipfile.ZipFile(tmp) as z:
                if z.testzip() is not None:
                    raise ValueError("O ZIP juntado está corrompido.")
        os.replace(tmp, saida)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return saida, ok
