FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 \
    YOLO_CONFIG_DIR=/tmp/yolo TORCH_HOME=/tmp/torch MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.lock /app/backend/requirements.lock
COPY deploy/google/requirements.in /app/deploy/google/requirements.in
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
    torch==2.15.0+cpu torchvision==0.29.2+cpu \
    && pip install --no-cache-dir -r deploy/google/requirements.in
COPY backend /app/backend
COPY ml/demo_service.py ml/motion_pipeline.py ml/motion_tracking.py /app/ml/
COPY ml/model_runtime /app/ml/model_runtime
COPY ml/models/motion /app/ml/models/motion
COPY deploy/google/assets.json /app/deploy/google/assets.json
RUN groupadd --gid 10001 holycow && useradd --uid 10001 --gid holycow --no-create-home holycow \
    && chown -R holycow:holycow /app/ml/models/motion
USER holycow
CMD ["sh", "-c", "exec uvicorn backend.cloud_app:create_app --factory --host 0.0.0.0 --port ${PORT} --workers 1 --no-access-log"]
