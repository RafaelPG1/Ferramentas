"""Separação de falantes (diarização) 100% LOCAL, com sherpa-onnx: roda na CPU, sem torch, sem conta e sem token.

O áudio nunca sai do computador. A única coisa que usa a internet é o DOWNLOAD (uma vez, ~46 MB) dos dois modelos,
que ficam no GitHub do projeto sherpa-onnx; depois disso funciona offline. Com a variável de ambiente
LEGENDADOR_OFFLINE=1 (a interface define quando você marca "Bloquear downloads") nem o download é tentado.

Fluxo: diarizar() -> turnos [[ini, fim, falante], ...]  ->  dividir_por_falante() corta os trechos do Whisper
(usando o tempo de cada PALAVRA) nos pontos em que a pessoa muda e etiqueta cada pedaço com o falante.
Os falantes são numerados pela ORDEM EM QUE COMEÇAM A FALAR: 0 = quem fala primeiro no vídeo.
"""
import hashlib
import os
import urllib.request
from pathlib import Path

_BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
URL_SEGMENTACAO = f"{_BASE}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
# (o nome da release tem mesmo o erro de digitação "recongition")
URL_EMBEDDING = f"{_BASE}/speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
ARQ_SEGMENTACAO = "pyannote-segmentation-3-0.onnx"
ARQ_EMBEDDING = "3dspeaker_eres2net_base.onnx"
TAMANHO_MIN = {ARQ_SEGMENTACAO: 1_000_000, ARQ_EMBEDDING: 10_000_000}   # só para detectar download pela metade
# SHA-256 dos arquivos baixados do GitHub (conferidos em dois downloads independentes). Se o arquivo da internet vier
# diferente, ele é DESCARTADO e o download falha: nunca se usa um modelo que não bate.
SHA256 = {URL_SEGMENTACAO: "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488",
          URL_EMBEDDING: "1a331345f04805badbb495c775a6ddffcdd1a732567d5ec8b3d5749e3c7a5e4b"}


class FalantesErro(Exception):
    """Erro com mensagem pronta para o usuário."""


def _baixar(url, destino, rotulo, sha256=None):
    """Baixa para 'destino' (via arquivo .part). Com 'sha256', o arquivo só é aceito se o hash bater."""
    print(f"Baixando {rotulo} (uma vez só)...", flush=True)
    tmp = destino.with_suffix(destino.suffix + ".part")
    try:
        h = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
            while True:
                bloco = r.read(1 << 20)
                if not bloco:
                    break
                h.update(bloco)
                f.write(bloco)
        if sha256 and h.hexdigest() != sha256:
            raise FalantesErro(f"O arquivo baixado NÃO bate com o hash esperado (esperado {sha256[:12]}…, obtido "
                               f"{h.hexdigest()[:12]}…). Descartei o arquivo e não vou usá-lo.")
        tmp.replace(destino)
    except FalantesErro:
        tmp.unlink(missing_ok=True)
        raise
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise FalantesErro(f"Não consegui baixar o modelo de falantes ({e}). Precisa de internet só nesta primeira vez "
                           f"(github.com). Alternativa manual: baixe {url} e coloque em {destino.parent}")


def garantir_modelos(pasta_modelos):
    """Devolve (caminho da segmentação, caminho do embedding), baixando o que faltar."""
    pasta = Path(pasta_modelos) / "diarizacao"
    pasta.mkdir(parents=True, exist_ok=True)
    seg, emb = pasta / ARQ_SEGMENTACAO, pasta / ARQ_EMBEDDING

    def ok(p):
        return p.exists() and p.stat().st_size >= TAMANHO_MIN[p.name]

    if not (ok(seg) and ok(emb)) and os.environ.get("LEGENDADOR_OFFLINE") == "1":
        raise FalantesErro("O modelo de falantes ainda não foi baixado e os downloads estão bloqueados. Desmarque "
                           "'Bloquear downloads' uma vez para baixá-lo (~46 MB); depois pode bloquear de novo.")
    if not ok(emb):
        _baixar(URL_EMBEDDING, emb, "o modelo de voz dos falantes (~40 MB)", SHA256[URL_EMBEDDING])
    if not ok(seg):
        import tarfile
        tar_tmp = pasta / "segmentacao.tar.bz2"
        _baixar(URL_SEGMENTACAO, tar_tmp, "o modelo de segmentação (~7 MB)", SHA256[URL_SEGMENTACAO])
        try:
            with tarfile.open(tar_tmp, "r:bz2") as t:
                membro = next(m for m in t.getmembers() if m.name.endswith("/model.onnx") or m.name == "model.onnx")
                seg.write_bytes(t.extractfile(membro).read())
        except Exception as e:
            seg.unlink(missing_ok=True)
            raise FalantesErro(f"O modelo de segmentação baixado está corrompido ({e}). Apague {pasta} e tente de novo.")
        finally:
            tar_tmp.unlink(missing_ok=True)
    return seg, emb


def diarizar(audio, pasta_modelos, n_falantes=0, threads=None, progresso=None):
    """audio: float32 mono 16 kHz. n_falantes: 0 = descobrir sozinho. Retorna [[ini, fim, falante], ...]."""
    try:
        import sherpa_onnx
    except ImportError:
        raise FalantesErro("Pacote sherpa-onnx não instalado. Rode: pip install -r requirements.txt")
    seg, emb = garantir_modelos(pasta_modelos)
    n = max(1, threads or (os.cpu_count() or 2) // 2)
    cfg = sherpa_onnx.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(seg)), num_threads=n),
        embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(emb), num_threads=n),
        clustering=sherpa_onnx.FastClusteringConfig(num_clusters=n_falantes if n_falantes and n_falantes > 0 else -1,
                                                    threshold=0.5),
        min_duration_on=0.3, min_duration_off=0.5)
    if not cfg.validate():
        raise FalantesErro(f"Os modelos de falantes parecem corrompidos. Apague a pasta {seg.parent} e tente de novo.")
    sd = sherpa_onnx.OfflineSpeakerDiarization(cfg)
    if sd.sample_rate != 16000:
        raise FalantesErro(f"O modelo de falantes espera {sd.sample_rate} Hz (o programa fornece 16000 Hz).")
    erro = []

    def callback(feitos, total):           # devolver != 0 aborta; erros (ex.: Cancelar) são relançados depois
        try:
            if progresso:
                progresso("Separando falantes", min(feitos / max(total, 1), 1.0))
            return 0
        except BaseException as e:
            erro.append(e)
            return 1

    resultado = sd.process(audio, callback=callback)
    if erro:
        raise erro[0]
    return [[round(float(s.start), 3), round(float(s.end), 3), int(s.speaker)] for s in resultado.sort_by_start_time()]


# ------------------------------------------------------------------------------------------ casar com a transcrição
def _falante_do_intervalo(ini, fim, turnos, tolerancia=1.0):
    """Quem fala mais dentro de [ini, fim]; se ninguém, o turno mais próximo (até 'tolerancia' s); senão None."""
    soma = {}
    for a, b, s in turnos:
        ov = min(b, fim) - max(a, ini)
        if ov > 0:
            soma[s] = soma.get(s, 0.0) + ov
    if soma:
        return max(soma, key=soma.get)
    meio, melhor, dist = (ini + fim) / 2, None, tolerancia
    for a, b, s in turnos:
        d = 0.0 if a <= meio <= b else min(abs(a - meio), abs(b - meio))
        if d < dist:
            melhor, dist = s, d
    return melhor


def dividir_por_falante(segs, turnos):
    """Etiqueta cada trecho com 'falante' (0 = quem começa a falar primeiro) e o CORTA onde a pessoa muda.
    Usa o tempo de cada palavra ('palavras': [[ini, fim, texto], ...]); sem palavras, o trecho inteiro vai para
    quem mais fala nele. Retorna nova lista de {"ini","fim","texto","falante"}."""
    novos, ultimo = [], None
    for s in segs:
        padrao = _falante_do_intervalo(s["ini"], s["fim"], turnos)
        palavras = s.get("palavras") or []
        if not palavras:
            if padrao is None:
                padrao = ultimo
            novos.append({"ini": s["ini"], "fim": s["fim"], "texto": s["texto"], "falante": padrao})
            ultimo = padrao if padrao is not None else ultimo
            continue
        donos = []
        for ws, we, _t in palavras:
            d = _falante_do_intervalo(ws, we, turnos)
            donos.append(d if d is not None else (donos[-1] if donos else padrao))
        for i in range(1, len(donos) - 1):          # uma palavra curta "isolada" entre duas iguais é erro de borda
            if donos[i] != donos[i - 1] == donos[i + 1] and palavras[i][1] - palavras[i][0] < 0.5:
                donos[i] = donos[i - 1]
        inicio = 0
        for i in range(1, len(palavras) + 1):
            if i == len(palavras) or donos[i] != donos[inicio]:
                texto = "".join(p[2] for p in palavras[inicio:i]).strip()
                if texto:
                    novos.append({"ini": palavras[inicio][0], "fim": palavras[i - 1][1], "texto": texto,
                                  "falante": donos[inicio], "palavras": palavras[inicio:i]})
                inicio = i
        ultimo = donos[-1] if donos and donos[-1] is not None else ultimo
    ordem = {}                                       # renumera pela ordem de aparição: 0, 1, 2...
    for f in novos:
        if f["falante"] is not None:
            f["falante"] = ordem.setdefault(f["falante"], len(ordem))
        else:
            f["falante"] = 0
    return novos


def quantos(frases):
    """Número de falantes distintos nas frases (0 se não houver etiqueta)."""
    return len({f["falante"] for f in frases if f.get("falante") is not None})
