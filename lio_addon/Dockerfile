# Lio come componente aggiuntivo. Base fissa, scelta da noi.
FROM python:3.12-alpine

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 LIO_HOST=addon

RUN apk add --no-cache tesseract-ocr tesseract-ocr-data-ita poppler-utils rclone tzdata ca-certificates \
 && pip install --no-cache-dir cryptography pdfminer.six pypdf PyYAML pillow pytesseract

WORKDIR /opt/lio
COPY run.py /opt/lio/run.py
COPY app /opt/lio/app

CMD ["python", "/opt/lio/run.py"]
