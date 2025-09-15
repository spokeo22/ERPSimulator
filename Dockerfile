# Usa Python slim per avere un'immagine leggera
FROM python:3.11-slim

# Impostazioni runtime comode per container
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# (Opzionale) Installa dipendenze di sistema essenziali
# RUN apt-get update && apt-get install -y --no-install-recommends \
#     tini \
#  && rm -rf /var/lib/apt/lists/*

# Crea un utente non-root per sicurezza
ARG UID=10001
ARG GID=10001
RUN groupadd -g ${GID} appgroup && \
    useradd -m -u ${UID} -g ${GID} -s /bin/bash appuser

# Directory di lavoro
WORKDIR /app

# (Se avessi requirements, copia e installa prima per sfruttare la cache)
# COPY requirements.txt /app/
# RUN pip install --no-cache-dir -r requirements.txt

# Qui non abbiamo dipendenze extra: copiamo direttamente i sorgenti
COPY simulatore.py runner.py /app/

# Passa a utente non-root
USER appuser

# Punto di ingresso: esegue direttamente il runner
# Puoi passare tutti gli argomenti del runner al `podman run ...`
# Esempio: podman run ... --scenario base --kpi
ENTRYPOINT ["python", "runner.py"]

# (Opzionale) Argomenti di default, sovrascrivibili a runtime
# CMD ["--scenario", "base", "--kpi"]
