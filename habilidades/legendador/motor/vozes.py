"""Voz sintética para a dublagem. Três motores gratuitos:

  edge   Vozes neurais da Microsoft Edge via pacote 'edge-tts'. ONLINE, sem chave, qualidade muito boa.
         Limitações: precisa de internet; é um serviço não oficial (a Microsoft pode mudar/bloquear a qualquer momento).
  piper  Piper TTS (OHF-voice/piper1-gpl). 100% LOCAL/offline, roda em CPU. A voz (~60 MB) é baixada UMA vez
         do Hugging Face para modelos\\piper\\. Qualidade boa, um pouco mais "robótica" que a do Edge.
         Só há vozes masculinas em pt-BR. Licença do Piper: GPL-3.0; cada voz tem a sua licença (veja o cartão da voz).
  kokoro Kokoro-82M (Apache 2.0) via 'kokoro-onnx'. 100% LOCAL/offline, CPU. Mais natural que o Piper e mais lento
         (perto do tempo real). Modelo + vozes (~120 MB) em models\\kokoro\\, baixados SÓ pelo comando 'instalar'
         e conferidos por SHA-256.

'auto' (padrão): tenta o Edge; se não houver internet/serviço, usa o Piper para o vídeo INTEIRO (nunca mistura vozes).
Cada trecho gerado fica em cache (pasta _vozes\\): se algo falhar no meio, rodar de novo não refaz o que já está pronto.
"""
import asyncio
import hashlib
import os
import urllib.request
import wave
from pathlib import Path


class VozErro(Exception):
    """Erro com mensagem pronta para o usuário."""


# idioma (chave de linguas.LINGUAS) -> (voz feminina, voz masculina) do Edge
VOZES_EDGE = {
    "pt-BR": ("pt-BR-FranciscaNeural", "pt-BR-AntonioNeural"),
    "pt": ("pt-PT-RaquelNeural", "pt-PT-DuarteNeural"),
    "en": ("en-US-AriaNeural", "en-US-GuyNeural"),
    "es": ("es-ES-ElviraNeural", "es-ES-AlvaroNeural"),
    "fr": ("fr-FR-DeniseNeural", "fr-FR-HenriNeural"),
    "de": ("de-DE-KatjaNeural", "de-DE-ConradNeural"),
    "it": ("it-IT-ElsaNeural", "it-IT-DiegoNeural"),
    "ru": ("ru-RU-SvetlanaNeural", "ru-RU-DmitryNeural"),
    "zh": ("zh-CN-XiaoxiaoNeural", "zh-CN-YunxiNeural"),
    "ja": ("ja-JP-NanamiNeural", "ja-JP-KeitaNeural"),
    "ko": ("ko-KR-SunHiNeural", "ko-KR-InJoonNeural"),
    "ar": ("ar-SA-ZariyahNeural", "ar-SA-HamedNeural"),
    "hi": ("hi-IN-SwaraNeural", "hi-IN-MadhurNeural"),
    "tr": ("tr-TR-EmelNeural", "tr-TR-AhmetNeural"),
    "vi": ("vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural"),
    "th": ("th-TH-PremwadeeNeural", "th-TH-NiwatNeural"),
    "id": ("id-ID-GadisNeural", "id-ID-ArdiNeural"),
    "pl": ("pl-PL-ZofiaNeural", "pl-PL-MarekNeural"),
    "nl": ("nl-NL-ColetteNeural", "nl-NL-MaartenNeural"),
    "uk": ("uk-UA-PolinaNeural", "uk-UA-OstapNeural"),
    "cs": ("cs-CZ-VlastaNeural", "cs-CZ-AntoninNeural"),
    "sv": ("sv-SE-SofieNeural", "sv-SE-MattiasNeural"),
    "ro": ("ro-RO-AlinaNeural", "ro-RO-EmilNeural"),
    "el": ("el-GR-AthinaNeural", "el-GR-NestorasNeural"),
    "he": ("he-IL-HilaNeural", "he-IL-AvriNeural"),
}

# Vozes Piper que sei que existem no repositório rhasspy/piper-voices. Outros idiomas: use --voz-nome com o nome
# de uma voz da lista oficial (python -m piper.download_voices lista todas).
VOZES_PIPER = {
    "pt-BR": "pt_BR-faber-medium",
    "en": "en_US-lessac-medium",
    "es": "es_ES-davefx-medium",
    "fr": "fr_FR-siwis-medium",
    "de": "de_DE-thorsten-medium",
    "it": "it_IT-paola-medium",
    "ru": "ru_RU-denis-medium",
    "zh": "zh_CN-huayan-medium",
    "tr": "tr_TR-dfki-medium",
    "uk": "uk_UA-ukrainian_tts-medium",
}


def _hash(*partes):
    return hashlib.sha1("|".join(partes).encode("utf-8")).hexdigest()[:20]


class MotorEdge:
    nome = "Edge (online)"
    extensao = "mp3"

    def __init__(self, destino, genero="f", voz_nome=None, simultaneos=4, tentativas=3):
        if voz_nome:
            self.voz = voz_nome
        elif destino in VOZES_EDGE:
            self.voz = VOZES_EDGE[destino][0 if genero == "f" else 1]
        else:
            raise VozErro(f"Sem voz Edge configurada para '{destino}'. Use --voz-nome com o nome de uma voz Edge.")
        self.destino, self.genero = destino, genero
        self.simultaneos, self.tentativas = simultaneos, tentativas
        self._alternativa_testada = False

    def chave(self):
        return "edge-" + self.voz

    async def _um(self, texto, caminho, sem):
        import edge_tts
        async with sem:
            ultimo = None
            for t in range(self.tentativas):
                try:
                    await edge_tts.Communicate(texto, self.voz).save(str(caminho))
                    if caminho.exists() and caminho.stat().st_size > 0:
                        return
                    ultimo = RuntimeError("arquivo de áudio vazio")
                except Exception as e:  # rede, WebSocket, NoAudioReceived...
                    ultimo = e
                caminho.unlink(missing_ok=True)
                await asyncio.sleep(1.5 * (t + 1))
            raise VozErro(f"Falha ao gerar voz no Edge ({type(ultimo).__name__}: {ultimo}).")

    async def _achar_voz_alternativa(self):
        """Se a voz da tabela foi aposentada pela Microsoft, procura outra do mesmo idioma e gênero."""
        import edge_tts
        lista = await edge_tts.list_voices()
        prefixo = self.voz.split("-")[0] + "-" + self.voz.split("-")[1]
        genero = "Female" if self.genero == "f" else "Male"
        for v in lista:
            if v["Locale"].lower() == prefixo.lower() and v["Gender"] == genero:
                return v["ShortName"]
        for v in lista:
            if v["Locale"].lower().startswith(prefixo.split("-")[0].lower()) and v["Gender"] == genero:
                return v["ShortName"]
        return None

    async def _todos(self, itens, progresso):
        sem = asyncio.Semaphore(self.simultaneos)
        feitos = 0
        pendentes = [(t, c) for t, c in itens if not (c.exists() and c.stat().st_size > 0)]
        total = max(len(itens), 1)
        feitos = len(itens) - len(pendentes)
        progresso("Gerando vozes", feitos / total)
        if not pendentes:
            return
        try:  # o primeiro trecho serve de teste (voz válida? internet?) antes de disparar os demais
            await self._um(*pendentes[0], sem)
        except VozErro:
            alt = None if self._alternativa_testada else await self._achar_voz_alternativa()
            self._alternativa_testada = True
            if not alt or alt == self.voz:
                raise
            self.voz = alt
            await self._um(*pendentes[0], sem)
        feitos += 1
        progresso("Gerando vozes", feitos / total)

        async def rodar(t, c):
            nonlocal feitos
            await self._um(t, c, sem)
            feitos += 1
            progresso("Gerando vozes", feitos / total)

        res = await asyncio.gather(*(rodar(t, c) for t, c in pendentes[1:]), return_exceptions=True)
        for r in res:
            if isinstance(r, Exception):
                raise r

    def sintetizar(self, textos, pasta, progresso):
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            raise VozErro("Pacote edge-tts não instalado. Rode: pip install -r requirements.txt")
        itens = [(t, self._caminho(t, pasta)) for t in textos]
        try:
            asyncio.run(self._todos(itens, progresso))
        except VozErro:
            raise
        except Exception as e:
            raise VozErro(f"Falha ao usar o Edge TTS ({type(e).__name__}: {e}). Provável falta de internet.")
        return [c for _, c in itens]

    def _caminho(self, texto, pasta):
        return Path(pasta) / f"{_hash(self.chave(), texto)}.{self.extensao}"


class MotorPiper:
    nome = "Piper (local)"
    extensao = "wav"

    def __init__(self, destino, pasta_modelos, voz_nome=None):
        self.voz_nome = voz_nome or VOZES_PIPER.get(destino)
        if not self.voz_nome:
            raise VozErro(f"Sem voz Piper configurada para '{destino}'. Use --voz-nome com o nome de uma voz Piper "
                          f"(lista: python -m piper.download_voices) ou --voz edge.")
        self.pasta = Path(pasta_modelos) / "piper"
        self._voz = None

    def chave(self):
        return "piper-" + self.voz_nome

    def _carregar(self):
        if self._voz is not None:
            return self._voz
        try:
            from piper import PiperVoice
            from piper.download_voices import download_voice
        except ImportError:
            raise VozErro("Pacote piper-tts não instalado. Rode: pip install -r requirements.txt")
        self.pasta.mkdir(parents=True, exist_ok=True)
        modelo = self.pasta / f"{self.voz_nome}.onnx"
        if not modelo.exists() or modelo.stat().st_size == 0:
            if os.environ.get("LEGENDADOR_OFFLINE") == "1":
                raise VozErro(f"A voz Piper '{self.voz_nome}' ainda não foi baixada e os downloads estão bloqueados. "
                              f"Instale os componentes (acao=instalar) antes.")
            print(f"Baixando a voz '{self.voz_nome}' (uma vez só, ~60 MB)...", flush=True)
            try:
                download_voice(self.voz_nome, self.pasta)
            except Exception as e:
                raise VozErro(
                    f"Não consegui baixar a voz Piper '{self.voz_nome}' ({e}). Precisa de internet (huggingface.co). "
                    f"Alternativa manual: baixe '{self.voz_nome}.onnx' e '{self.voz_nome}.onnx.json' de "
                    f"https://huggingface.co/rhasspy/piper-voices e coloque em {self.pasta}")
        try:
            self._voz = PiperVoice.load(modelo)
        except Exception as e:
            raise VozErro(f"Não consegui carregar a voz Piper '{self.voz_nome}': {e}")
        return self._voz

    def sintetizar(self, textos, pasta, progresso):
        voz = self._carregar()
        saidas = []
        total = max(len(textos), 1)
        for i, t in enumerate(textos):
            c = Path(pasta) / f"{_hash(self.chave(), t)}.{self.extensao}"
            if not (c.exists() and c.stat().st_size > 0):
                try:
                    with wave.open(str(c), "wb") as w:
                        voz.synthesize_wav(t, w)
                except Exception as e:
                    c.unlink(missing_ok=True)
                    raise VozErro(f"Falha ao gerar voz no Piper: {e}")
            saidas.append(c)
            progresso("Gerando vozes", (i + 1) / total)
        return saidas

# ----------------------------------------------------------------------------- Kokoro (local, mais natural)
# idioma do projeto -> código de idioma do Kokoro (espeak-ng)
KOKORO_LINGUA = {"pt-BR": "pt-br", "pt": "pt-br", "en": "en-us", "es": "es", "fr": "fr-fr", "it": "it", "ja": "ja",
                 "zh": "cmn", "hi": "hi"}
# idioma -> (voz feminina, voz masculina) padrão
VOZES_KOKORO = {
    "pt-BR": ("pf_dora", "pm_alex"), "pt": ("pf_dora", "pm_alex"), "en": ("af_heart", "am_adam"),
    "es": ("ef_dora", "em_alex"), "fr": ("ff_siwis", "ff_siwis"), "it": ("if_sara", "im_nicola"),
    "ja": ("jf_alpha", "jm_kumo"), "zh": ("zf_xiaoxiao", "zm_yunxi"), "hi": ("hf_alpha", "hm_omega"),
}
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
# nome -> (tamanho exato em bytes, SHA-256). Medidos em 2026-11-08 (UM download de cada; não há assinatura do autor).
# Se o arquivo da internet vier diferente, é DESCARTADO e o download falha: nunca se usa um modelo que não bate.
KOKORO_ARQUIVOS = {
    "kokoro-v1.0.int8.onnx": (92_361_271, "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb"),
    "voices-v1.0.bin": (28_214_398, "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
}
MB_KOKORO = round(sum(t for t, _ in KOKORO_ARQUIVOS.values()) / 1e6, 1)       # 120,6 MB (medido)


def kokoro_completo(pasta):
    """Os dois arquivos existem com o tamanho exato (um download interrompido ou adulterado não passa)."""
    pasta = Path(pasta)
    try:
        return all((pasta / n).is_file() and (pasta / n).stat().st_size == t for n, (t, _) in KOKORO_ARQUIVOS.items())
    except OSError:
        return False


def baixar_kokoro(pasta, progresso=None):
    """Baixa (uma vez só, ~120 MB) o modelo e as vozes do Kokoro para 'pasta'. Só o comando 'instalar' chama isto
    (com downloads liberados e depois de autorizado na tela). Cada arquivo só é aceito se tamanho e SHA-256 baterem."""
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, (tamanho, sha) in KOKORO_ARQUIVOS.items():
        destino = pasta / nome
        if destino.is_file() and destino.stat().st_size == tamanho:
            continue
        print(f"Baixando '{nome}' do Kokoro (uma vez só)...", flush=True)
        parcial = destino.with_name(nome + ".part")
        h = hashlib.sha256()
        try:
            with urllib.request.urlopen(KOKORO_URL + nome, timeout=60) as r, open(parcial, "wb") as f:
                while True:
                    bloco = r.read(1 << 20)
                    if not bloco:
                        break
                    f.write(bloco)
                    h.update(bloco)
            if parcial.stat().st_size != tamanho or h.hexdigest() != sha:
                raise OSError("o arquivo baixado NÃO bate com o tamanho/hash esperado; descartei e não vou usá-lo")
            parcial.replace(destino)
        except Exception as e:
            parcial.unlink(missing_ok=True)
            raise VozErro(f"Não consegui baixar '{nome}' do Kokoro ({e}). Precisa de internet (github.com). "
                          f"Alternativa manual: baixe de {KOKORO_URL}{nome} e coloque em {pasta}")


class MotorKokoro:
    """Kokoro-82M (Apache 2.0) via pacote 'kokoro-onnx', 100% local em CPU. Mais natural que o Piper; mais lento
    (perto do tempo real em CPU comum) e só tem vozes para alguns idiomas (pt-BR tem 3: pf_dora, pm_alex, pm_santa)."""
    nome = "Kokoro (local)"
    extensao = "wav"

    def __init__(self, destino, pasta_modelos, voz_nome=None, genero="f"):
        if destino not in KOKORO_LINGUA:
            raise VozErro(f"O Kokoro não tem voz para '{destino}'. Idiomas: {', '.join(KOKORO_LINGUA)}.")
        self.destino, self.lingua = destino, KOKORO_LINGUA[destino]
        self.voz = voz_nome or VOZES_KOKORO[destino][0 if genero == "f" else 1]
        self.pasta = Path(pasta_modelos) / "kokoro"
        self._k = None

    def chave(self):
        return "kokoro-" + self.voz

    def _carregar(self):
        if self._k is not None:
            return self._k
        try:
            from kokoro_onnx import Kokoro
        except ImportError:
            raise VozErro("Pacote kokoro-onnx não instalado. Rode o Setup (python setup.py --so-habilidades) e aceite o pacote da voz Kokoro.")
        if not kokoro_completo(self.pasta):
            if os.environ.get("LEGENDADOR_OFFLINE") == "1":
                raise VozErro("Faltam os arquivos do Kokoro (~120 MB) e os downloads estão bloqueados. Instale os "
                              "componentes (acao=instalar) antes.")
            baixar_kokoro(self.pasta)
        try:
            self._k = Kokoro(str(self.pasta / "kokoro-v1.0.int8.onnx"), str(self.pasta / "voices-v1.0.bin"))
        except Exception as e:
            raise VozErro(f"Não consegui carregar o Kokoro: {e}")
        if self.voz not in self._k.get_voices():
            prefixo = VOZES_KOKORO[self.destino][0][:1]
            raise VozErro(f"O Kokoro não tem a voz '{self.voz}'. Para este idioma tente: "
                          f"{', '.join(v for v in self._k.get_voices() if v.startswith(prefixo))}")
        return self._k

    def sintetizar(self, textos, pasta, progresso):
        import numpy as np
        k = self._carregar()
        saidas, total = [], max(len(textos), 1)
        for i, t in enumerate(textos):
            c = Path(pasta) / f"{_hash(self.chave(), t)}.{self.extensao}"
            if not (c.exists() and c.stat().st_size > 0):
                try:
                    amostras, taxa = k.create(t, voice=self.voz, speed=1.0, lang=self.lingua)
                    pcm = (np.clip(amostras, -1, 1) * 32767).astype(np.int16)
                    with wave.open(str(c), "wb") as w:
                        w.setnchannels(1)
                        w.setsampwidth(2)
                        w.setframerate(int(taxa))
                        w.writeframes(pcm.tobytes())
                except Exception as e:
                    c.unlink(missing_ok=True)
                    raise VozErro(f"Falha ao gerar voz no Kokoro: {e}")
            saidas.append(c)
            progresso("Gerando vozes", (i + 1) / total)
        return saidas


def gerar_vozes(textos, destino, motor, genero, pasta_cache, pasta_modelos, progresso, voz_nome=None,
                fabrica_edge=MotorEdge, fabrica_piper=MotorPiper, fabrica_kokoro=MotorKokoro):
    """Gera um áudio por texto. textos: lista de str (vazios/sem letras viram None).
    motor: 'auto' | 'edge' | 'piper' | 'kokoro'. Retorna (lista de Path|None, nome do motor usado)."""
    pasta_cache = Path(pasta_cache)
    pasta_cache.mkdir(parents=True, exist_ok=True)
    idx = [i for i, t in enumerate(textos) if t and any(ch.isalnum() for ch in t)]
    falar = [textos[i].strip() for i in idx]
    if not falar:
        raise VozErro("Não há texto para falar.")

    def com(m):
        arquivos = m.sintetizar(falar, pasta_cache, progresso)
        res = [None] * len(textos)
        for i, a in zip(idx, arquivos):
            res[i] = a
        return res, m.nome

    if motor == "edge":
        return com(fabrica_edge(destino, genero, voz_nome))
    if motor == "piper":
        return com(fabrica_piper(destino, pasta_modelos, voz_nome))
    if motor == "kokoro":
        return com(fabrica_kokoro(destino, pasta_modelos, voz_nome, genero))
    try:
        return com(fabrica_edge(destino, genero, voz_nome if voz_nome and "Neural" in voz_nome else None))
    except VozErro as e:
        print(f"\n  Aviso: {e}\n  Usando a voz local (Piper) para o vídeo inteiro...", flush=True)
        try:
            return com(fabrica_piper(destino, pasta_modelos, voz_nome if voz_nome and "Neural" not in voz_nome else None))
        except VozErro as e2:
            raise VozErro(f"Nenhum motor de voz funcionou.\n  Edge: {e}\n  Piper: {e2}")


# ----------------------------------------------------------------------------- teste de voz
TEXTO_TESTE = ("Olá! Esta é uma amostra da voz que vai dublar o seu vídeo. "
               "Ouça com calma e escolha a que soar mais natural.")


def testar_voz(texto, destino, motor, genero="f", voz_nome=None, pasta_modelos=".", pasta_saida=None,
               fabrica_edge=MotorEdge, fabrica_piper=MotorPiper, fabrica_kokoro=MotorKokoro):
    """Gera UMA amostra de áudio com UM motor ('edge', 'piper' ou 'kokoro'; aqui NÃO há troca automática de motor, para você
    saber exatamente qual voz está ouvindo). Retorna (caminho do áudio, nome do motor, nome da voz).
    O arquivo fica em cache: ouvir o mesmo texto com a mesma voz de novo é instantâneo."""
    import tempfile
    texto = (texto or "").strip()
    if not any(ch.isalnum() for ch in texto):
        raise VozErro("Escreva um texto para a voz falar.")
    pasta = Path(pasta_saida) if pasta_saida else Path(tempfile.mkdtemp(prefix="teste_voz_"))
    pasta.mkdir(parents=True, exist_ok=True)
    if motor == "edge":
        m = fabrica_edge(destino, genero, voz_nome)
    elif motor == "piper":
        m = fabrica_piper(destino, pasta_modelos, voz_nome)
    elif motor == "kokoro":
        m = fabrica_kokoro(destino, pasta_modelos, voz_nome, genero)
    else:
        raise VozErro("Escolha o motor: edge, piper ou kokoro.")
    arquivo = m.sintetizar([texto], pasta, lambda *a: None)[0]
    return arquivo, m.nome, getattr(m, "voz", None) or getattr(m, "voz_nome", None)


def listar_vozes_edge(destino):
    """Vozes do Edge (online) disponíveis para o idioma de destino: lista de (nome, 'Female'/'Male')."""
    try:
        import edge_tts
        lista = asyncio.run(edge_tts.list_voices())
    except ImportError:
        raise VozErro("Pacote edge-tts não instalado. Rode: pip install -r requirements.txt")
    except Exception as e:
        raise VozErro(f"Não consegui buscar a lista de vozes do Edge ({type(e).__name__}: {e}). Precisa de internet.")
    padrao = VOZES_EDGE.get(destino, (destino + "-",))[0]
    locale = "-".join(padrao.split("-")[:2]).lower()
    achadas = [(v["ShortName"], v["Gender"]) for v in lista if v["Locale"].lower() == locale]
    if not achadas:
        lingua = locale.split("-")[0]
        achadas = [(v["ShortName"], v["Gender"]) for v in lista if v["Locale"].lower().startswith(lingua)]
    return sorted(achadas)
