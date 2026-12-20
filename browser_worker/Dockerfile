# Worker del browser di Lio: contenitore SEPARATO da Home Assistant e da Lio.
# Immagine ufficiale Playwright (Chromium + librerie gia' dentro). Gira come utente non privilegiato, senza volumi.
FROM mcr.microsoft.com/playwright/python:v1.48.0-jammy
RUN pip install --no-cache-dir playwright==1.48.0
WORKDIR /app
COPY appdaemon/apps/mail_assistant/browser_worker.py appdaemon/apps/mail_assistant/browser_sicurezza.py /app/
USER pwuser
ENV PYTHONUNBUFFERED=1
EXPOSE 5060
# BROWSER_TOKEN va passato all'avvio (almeno 16 caratteri casuali): mai nell'immagine.
CMD ["python3", "browser_worker.py", "--host", "0.0.0.0", "--porta", "5060"]
