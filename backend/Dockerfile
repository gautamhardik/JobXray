# syntax=docker/dockerfile:1
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
WORKDIR /srv
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
RUN python -m playwright install --with-deps chromium-headless-shell && rm -rf /var/lib/apt/lists/*
# The Hindi reading model is fetched here, once, and compared with the hash the RapidOCR project publishes for it.
RUN python -c "import numpy; from rapidocr import RapidOCR, LangRec, ModelType, OCRVersion as V; \
RapidOCR(params={'Rec.lang_type': LangRec.DEVANAGARI, 'Rec.ocr_version': V.PPOCRV5, 'Rec.model_type': ModelType.MOBILE})(numpy.full((48, 320, 3), 255, 'uint8'), use_det=False, use_cls=False, use_rec=True)" \
 && echo "d6f0a906580e3fa6b324a318718f1f31f268b6ea8ef985f91c2012a37f52c91e  $(python -c 'import rapidocr, os; print(os.path.dirname(rapidocr.__file__))')/models/devanagari_PP-OCRv5_rec_mobile.onnx" | sha256sum -c -
RUN useradd --create-home --uid 1000 app && mkdir -p /srv/data && chown app /srv/data
COPY app ./app
USER app
# Read one picture in both languages with the network off and as the user the server runs as:
# the build fails here if any model would have to be downloaded later.
RUN --network=none python -W ignore -c "import base64, io; from PIL import Image, ImageDraw; from app.input import ocr; \
p = Image.new('RGB', (900, 300), 'white'); ImageDraw.Draw(p).text((40, 120), 'Pay 1,999 registration fee today', fill='black', font_size=40); \
b = io.BytesIO(); p.save(b, 'PNG'); u = 'data:image/png;base64,' + base64.b64encode(b.getvalue()).decode(); \
r = ocr.read(u); assert 'registration' in r.text.lower(), r; ocr._engine('devanagari')"
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python", "-c", "import os,urllib.request as r; r.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\",\"7860\")}/healthz', timeout=4)"]
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860} --no-server-header --no-access-log --limit-concurrency 120 --timeout-graceful-shutdown 20"]
