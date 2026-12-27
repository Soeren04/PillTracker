FROM python:3.13-slim-bookworm

# numpy 2.2 also runs on older processors and in simple virtual machines
RUN pip install --no-cache-dir --only-binary=:all: numpy==2.2.6 onnxruntime==1.32.0 pillow==12.0.0 paho-mqtt==2.1.0

WORKDIR /app
COPY LICENSE neurons.json *.py ./
COPY web ./web
COPY model ./model
COPY demo ./demo
COPY benchmark ./benchmark

# Without this line ONNX Runtime sends usage data to Microsoft
ENV ORT_DISABLE_TELEMETRY=1
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "service.py"]
