"""Tabela de idiomas: código -> (nome, código Google, código NLLB, código ISO 639-2 para o MP4/MKV)."""

LINGUAS = {
    "pt-BR": ("Português (Brasil)", "pt", "por_Latn", "por"),
    "pt": ("Português", "pt", "por_Latn", "por"),
    "en": ("Inglês", "en", "eng_Latn", "eng"),
    "es": ("Espanhol", "es", "spa_Latn", "spa"),
    "fr": ("Francês", "fr", "fra_Latn", "fra"),
    "de": ("Alemão", "de", "deu_Latn", "deu"),
    "it": ("Italiano", "it", "ita_Latn", "ita"),
    "ru": ("Russo", "ru", "rus_Cyrl", "rus"),
    "zh": ("Chinês", "zh-CN", "zho_Hans", "zho"),
    "ja": ("Japonês", "ja", "jpn_Jpan", "jpn"),
    "ko": ("Coreano", "ko", "kor_Hang", "kor"),
    "ar": ("Árabe", "ar", "arb_Arab", "ara"),
    "hi": ("Hindi", "hi", "hin_Deva", "hin"),
    "tr": ("Turco", "tr", "tur_Latn", "tur"),
    "vi": ("Vietnamita", "vi", "vie_Latn", "vie"),
    "th": ("Tailandês", "th", "tha_Thai", "tha"),
    "id": ("Indonésio", "id", "ind_Latn", "ind"),
    "pl": ("Polonês", "pl", "pol_Latn", "pol"),
    "nl": ("Holandês", "nl", "nld_Latn", "nld"),
    "uk": ("Ucraniano", "uk", "ukr_Cyrl", "ukr"),
    "cs": ("Tcheco", "cs", "ces_Latn", "ces"),
    "sv": ("Sueco", "sv", "swe_Latn", "swe"),
    "ro": ("Romeno", "ro", "ron_Latn", "ron"),
    "el": ("Grego", "el", "ell_Grek", "ell"),
    "he": ("Hebraico", "iw", "heb_Hebr", "heb"),
}

SEM_ESPACO = {"zh", "ja", "th"}  # idiomas escritos sem espaço entre palavras


def normalizar(codigo):
    """'pt_br', 'PT-br', 'ZH' -> chave da tabela. Levanta ValueError se não for suportado."""
    c = (codigo or "").strip().replace("_", "-")
    if c.lower() == "pt-br":
        return "pt-BR"
    c = c.lower()
    if c in LINGUAS:
        return c
    raise ValueError(f"Idioma '{codigo}' não suportado. Disponíveis: " + ", ".join(sorted(LINGUAS)))


def base(codigo):
    """pt-BR -> pt (código curto usado pelo Whisper)."""
    return codigo.split("-")[0]
