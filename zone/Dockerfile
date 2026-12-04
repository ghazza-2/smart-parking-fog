FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/srv CONFIG_DIR=/config MODEL_PATH=/models/occupation.joblib
WORKDIR /srv
RUN uv pip install --system --no-cache paho-mqtt pyyaml fastapi uvicorn joblib scikit-learn
COPY common ./common
COPY zone/zone_app ./zone_app
EXPOSE 8100
CMD ["uvicorn", "zone_app.main:app", "--host", "0.0.0.0", "--port", "8100"]
