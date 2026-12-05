FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN git clone https://github.com/pallets/click.git /app && git checkout c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0
RUN pip install --no-cache-dir -e . 'pytest<9'
