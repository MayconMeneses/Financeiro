# Sistema e banco no mesmo contêiner: uma instalação atende uma conta.
FROM python:3.14-slim-trixie

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates postgresql-common tzdata \
 && sed -i 's/^#\?create_main_cluster.*/create_main_cluster = false/' /etc/postgresql-common/createcluster.conf \
 && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y \
 && apt-get install -y --no-install-recommends postgresql-18 \
 && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 LANG=C.UTF-8 \
    TZ=America/Sao_Paulo FIN_AMBIENTE=real FIN_AMBIENTES=real \
    FIN_DADOS=/dados FIN_PG_BIN=/usr/lib/postgresql/18/bin

WORKDIR /sistema
COPY requisitos/base.txt requisitos/base.txt
RUN pip install --no-cache-dir --disable-pip-version-check --only-binary=:all: \
    --require-hashes -r requisitos/base.txt

COPY . .
RUN useradd --uid 10400 --no-create-home --shell /usr/sbin/nologin financeiro \
 && install -d -o financeiro -g financeiro -m 700 /dados estaticos_coletados

ARG VERSAO=
ENV FIN_VERSAO=$VERSAO
USER financeiro
VOLUME /dados
EXPOSE 8400
CMD ["python", "scripts/servidor.py"]
