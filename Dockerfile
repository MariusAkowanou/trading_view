# Image de base Python officielle légère
FROM python:3.11-slim

# Éviter l'écriture de fichiers .pyc par Python
ENV PYTHONDONTWRITEBYTECODE=1

# Assurer que les sorties de la console Python soient affichées immédiatement sans mise en cache
ENV PYTHONUNBUFFERED=1

# Répertoire de travail dans le conteneur
WORKDIR /app

# Installation de curl et de Node.js (requis pour le module optionnel tradingview-mcp)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Copier le fichier requirements.txt
COPY requirements.txt .

# Installer les dépendances Python
RUN pip install --no-cache-dir -r requirements.txt

# Copier le reste des fichiers du projet dans le conteneur
COPY . .

# Exposer le port par défaut de l'application Flask
EXPOSE 5000

# Commande par défaut pour démarrer le dashboard
CMD ["python", "app.py"]
