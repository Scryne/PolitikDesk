FROM python:3.12-slim

# B-54: worker imajı `embed-local` ekstrasıyla kurulur (torch + sentence-
# transformers), API/beat imajı kurulmaz. Aksi halde her konteyner ~2,5 GB
# taşır. Boş bırakılırsa temel kurulum yapılır.
ARG PD_EXTRAS=""
ARG GIT_SHA=""
ARG BUILD_TIMESTAMP=""
ARG IMAGE_DIGEST=""

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf-cache \
    PD_GIT_SHA=$GIT_SHA \
    PD_BUILD_TIMESTAMP=$BUILD_TIMESTAMP \
    PD_IMAGE_DIGEST=$IMAGE_DIGEST

WORKDIR /app

# Güvenlik sertleştirmesi: non-root appuser oluştur (UID 1000)
RUN useradd -u 1000 -m -d /home/appuser -s /bin/bash appuser \
 && mkdir -p /opt/hf-cache /home/appuser/.cache \
 && chown -R appuser:appuser /opt/hf-cache /home/appuser

# Bağımlılık katmanı önce — kod değişince yeniden kurulmasın
COPY pyproject.toml uv.lock README.md ./
COPY politikdesk/__init__.py ./politikdesk/__init__.py
# Sürümler `uv.lock`'tan gelir: kilitsiz kurulumda imaj, CI'ın sınadığından başka
# sürümler taşıyordu ve bağımlılık taraması imajı temsil etmiyordu.
# torch varsayılan PyPI'da CUDA tekerleriyle gelir (~2,5 GB fazladan). MVP tek
# VPS üzerinde CPU ile koşar (D12), bu yüzden aynı sürüm CPU indeksinden kurulur.
RUN pip install --upgrade pip uv \
 && uv export --frozen --no-hashes --no-emit-project --no-header \
        --extra embed-local -o /tmp/kilit.txt \
 && if [ -n "$PD_EXTRAS" ]; then \
        pip install --no-deps --index-url https://download.pytorch.org/whl/cpu \
            "$(grep '^torch==' /tmp/kilit.txt | cut -d' ' -f1)" \
     && pip install -c /tmp/kilit.txt -e ".[$PD_EXTRAS]"; \
    else \
        pip install -c /tmp/kilit.txt -e .; \
    fi \
 && rm /tmp/kilit.txt

COPY politikdesk ./politikdesk
COPY migrations ./migrations
COPY scripts ./scripts
COPY config ./config
# `certs/` KODUN PARÇASIDIR, isteğe bağlı bir geliştirme kolaylığı değil
# (F5-20). Buraya kopyalanmazsa `ca_bundle_path()` sessizce yalnız
# certifi'ye düşer ve Resmî Gazete konteynerde `CERTIFICATE_VERIFY_FAILED`
# alır — yerelde çalışırken üretimde düşer. Ölçülen arıza: kaynak sağlık
# panosunda amber, 24 saatte 1 kalem. Denetleyicisi
# `scripts/check_deployment.py` (varlik denetimi).
COPY certs ./certs

RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

CMD ["uvicorn", "politikdesk.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
