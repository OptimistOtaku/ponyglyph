FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONDONTWRITEBYTECODE=1 GLYPHFIELD_HOST=0.0.0.0 GLYPHFIELD_DATA=/data PORT=8765
EXPOSE 8765
VOLUME ["/data"]
CMD ["python", "server.py"]

