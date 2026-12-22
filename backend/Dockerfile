FROM python:3.11-slim

WORKDIR /app

# Some networks block the default Fastly-backed deb.debian.org mirror
# outright (both HTTP 403 and HTTPS connection resets have been observed),
# so try it and a couple of alternate mirrors, over both schemes, until one
# actually works instead of failing the whole build.
RUN set -eux; \
    for f in /etc/apt/sources.list /etc/apt/sources.list.d/debian.sources; do \
        [ -f "$f" ] && cp "$f" "$f.orig"; \
    done; \
    ok=""; \
    for target in \
        "https://deb.debian.org" "http://deb.debian.org" \
        "https://debian.c3sl.ufpr.br" "http://debian.c3sl.ufpr.br" \
        "https://ftp.br.debian.org" "http://ftp.br.debian.org" \
    ; do \
        for f in /etc/apt/sources.list /etc/apt/sources.list.d/debian.sources; do \
            [ -f "$f.orig" ] && sed -E "s#https?://deb\.debian\.org#${target}#g" "$f.orig" > "$f"; \
        done; \
        echo "Tentando mirror Debian: $target"; \
        if apt-get update; then ok="$target"; break; fi; \
    done; \
    [ -n "$ok" ] || { echo "Nao foi possivel acessar nenhum mirror Debian (verifique a rede/proxy do host)." >&2; exit 1; }; \
    echo "Usando mirror Debian: $ok" \
    && apt-get install -y --no-install-recommends gcc libpq-dev openssh-client iputils-ping \
    && rm -rf /var/lib/apt/lists/* /etc/apt/sources.list.orig /etc/apt/sources.list.d/debian.sources.orig

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

ENV PYTHONUNBUFFERED=1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
