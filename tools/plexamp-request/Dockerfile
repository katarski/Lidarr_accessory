FROM python:3.12-alpine
RUN apk add --no-cache espeak-ng ffmpeg chromaprint nodejs \
 && pip install --no-cache-dir -U "yt-dlp[default]" ytmusicapi mutagen \
 && (command -v fpcalc && node --version && yt-dlp --version)
