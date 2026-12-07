# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# GeoDjango needs GDAL, GEOS and PROJ at runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gdal-bin libgeos-c1t64 libproj25 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN useradd --create-home --uid 1000 outpost

FROM base AS dev
COPY requirements/ requirements/
RUN pip install -r requirements/dev.txt
COPY . .
USER outpost
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "config.asgi:application"]

FROM base AS prod
COPY requirements/ requirements/
RUN pip install -r requirements/base.txt
COPY . .
RUN DJANGO_SETTINGS_MODULE=config.settings.prod DJANGO_SECRET_KEY=build-only-collectstatic \
    ALLOWED_HOSTS=localhost python manage.py collectstatic --noinput
USER outpost
ENV DJANGO_SETTINGS_MODULE=config.settings.prod PORT=8000
EXPOSE 8000
# Render cannot run one-off jobs on the free plan, so migrations and the idempotent seed run
# at start. In production, run migrations as a separate job before starting the web tier.
CMD ["sh", "-c", "python manage.py migrate --noinput && if [ \"$SEED_DEMO\" = \"1\" ]; then python manage.py seed_demo; fi && exec daphne -b 0.0.0.0 -p ${PORT} --proxy-headers config.asgi:application"]
