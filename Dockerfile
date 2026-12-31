FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 BOT_HOSTED=1 BOT_DATA=/data PORT=3000
WORKDIR /srv/oxygen
COPY requirements.txt .
COPY --chown=10001:10001 app.py ./
COPY --chown=10001:10001 scripts/backup.py scripts/backup.py
COPY --chown=10001:10001 backend/ backend/
COPY --chown=10001:10001 web/ web/
# Verified public PDF text-only assets; no PDF runtime or inference service.
COPY scripts/prepare_pdf_device.py scripts/
RUN python scripts/prepare_pdf_device.py
# Browser assets, not a production inference process. No voice download until selected.
ARG CHATTPG_MITHI_PACK=0
COPY scripts/prepare_mithi.py scripts/reproduce_mithi_espeak.py scripts/mithi-espeak-file-list.json scripts/
RUN if [ "$CHATTPG_MITHI_PACK" = "1" ]; then python scripts/prepare_mithi.py; elif [ "$CHATTPG_MITHI_PACK" != "0" ]; then exit 1; fi
# One catalog source for standalone/workspace and unified guest builds.
COPY --chown=10001:10001 guest/before-login/data/plugin-catalog.js guest/before-login/data/plugin-logo-registry.js guest/before-login/data/
COPY --chown=10001:10001 guest/before-login/assets/ guest/before-login/assets/
RUN apt-get update && apt-get install -y --no-install-recommends chromium chromium-sandbox git curl ca-certificates ffmpeg tesseract-ocr tesseract-ocr-tam fonts-noto-core fonts-dejavu-core libpangoft2-1.0-0 libgomp1 && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt \
    && mkdir models && curl -fLsS --retry 3 https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin -o models/ggml-base.bin && echo "465707469ff3a37a2b9b8d8f89f2f99de7299dac  models/ggml-base.bin" | sha1sum -c - \
    && useradd -m -u 10001 oxygen && mkdir /data && chown oxygen /data
# Optional pinned native browser speech assets. Build-time only; default off.
# Runtime still requires explicit BOT_TINYASR_ASSET_DIR=/opt/tinyasr-assets.
ARG BOT_TINYASR_PREFETCH=0
COPY scripts/prepare_tinyasr_assets.py scripts/prepare_tinyasr_assets.py
RUN if [ "$BOT_TINYASR_PREFETCH" = "1" ]; then python scripts/prepare_tinyasr_assets.py --download --dest /opt/tinyasr-assets; elif [ "$BOT_TINYASR_PREFETCH" != "0" ]; then exit 1; fi
USER oxygen
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s CMD curl -fsS http://127.0.0.1:3000/api/health || exit 1
CMD ["python","app.py","--accounts","--host","0.0.0.0"]
