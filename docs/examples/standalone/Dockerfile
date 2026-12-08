FROM python:3.11-alpine@sha256:7fbad8e4652eae0186429a6f26cf5b23e27e8c6fd7ac4d0cfd7a6988cdeea1e1
# Apply Alpine fixes that are newer than the pinned Python image.
RUN apk add --no-cache --upgrade \
    busybox=1.37.0-r32 \
    krb5-libs=1.22.3-r0 \
    libcrypto3=3.5.10-r0 \
    libssl3=3.5.10-r0 \
    zlib=1.4-r0
WORKDIR /opt/app
COPY LICENSE /opt/app/LICENSE
COPY routing_replay routing_replay
COPY prototype prototype
COPY docs/examples/standalone/server.py standaloneserver.py
COPY docs/examples/standalone/captures /opt/captures
USER 65534:65534
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8080
ENTRYPOINT ["python", "-m", "standaloneserver"]
HEALTHCHECK --interval=3s --timeout=3s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=2)"]
