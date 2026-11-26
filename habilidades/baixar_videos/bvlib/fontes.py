"""Origens dos componentes, só para MEDIR o tamanho antes de pedir autorização.

Quem baixa yt-dlp e FFmpeg é o motor (motor/src/core/binaries/sources.ts, com hash conferido). Estes valores
precisam ser iguais aos de lá; tests/test_bvlib.py compara os dois arquivos e falha se divergirem.
"""
YTDLP_VERSION = "2026.10.21"
YTDLP_URL = f"https://github.com/yt-dlp/yt-dlp/releases/download/{YTDLP_VERSION}/yt-dlp.exe"
FFMPEG_ZIP_URL = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
HOSTS_GITHUB = ("github.com", "githubusercontent.com")
