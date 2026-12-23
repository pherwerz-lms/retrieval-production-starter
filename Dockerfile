FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt requirements-models.txt ./
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt
ARG MODELS=0
RUN if [ "$MODELS" = "1" ]; then pip install --no-cache-dir --root-user-action=ignore -r requirements-models.txt; fi
RUN useradd --create-home shop && mkdir /models && chown shop /models
USER shop
