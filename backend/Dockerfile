# ---- build stage: compile wheels once ----
FROM python:3.12-slim AS build
WORKDIR /w
ARG REQUIREMENTS=requirements.txt
COPY requirements*.txt ./
RUN pip install --no-cache-dir --prefix=/install -r ${REQUIREMENTS}

# ---- runtime stage: minimal, non-root ----
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=production
RUN useradd --system --uid 10001 --no-create-home appuser
WORKDIR /app
COPY --from=build /install /usr/local
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini healthcheck.py ./
COPY mapping ./mapping
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD ["python", "healthcheck.py"]
# --proxy-headers so rate limiting sees the real client IP behind nginx / a load balancer
CMD ["uvicorn", "app.main:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
