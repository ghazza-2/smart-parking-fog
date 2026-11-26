FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/srv CONFIG_DIR=/config
WORKDIR /srv
RUN uv pip install --system --no-cache paho-mqtt pyyaml
COPY common ./common
COPY simulator/simulate.py simulator/sim_core.py ./
CMD ["python", "simulate.py"]
