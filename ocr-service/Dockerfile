FROM ubuntu:22.04

# Install Python and system dependencies
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y \
    python3.10 \
    python3-pip \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    poppler-utils \
    git \
    && rm -rf /var/lib/apt/lists/*

# Symlink python3 to python
RUN ln -s /usr/bin/python3.10 /usr/bin/python

# PaddleOCR model cache path (writable inside container)
ENV PADDLEOCR_HOME=/app/.paddleocr
RUN mkdir -p /app/.paddleocr

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip3 install --no-cache-dir --upgrade pip && \
    pip3 install --no-cache-dir --timeout 2000 --retries 10 -r requirements.txt

# Install extra dependencies (if any)
COPY requirements-extra.txt .
RUN pip3 install --no-cache-dir --timeout 2000 --retries 10 -r requirements-extra.txt


COPY . .


CMD ["celery", "-A", "app.worker.celery_app", "worker", "--loglevel=info"]

