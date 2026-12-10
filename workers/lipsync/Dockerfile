# LatentSync 1.6 (ByteDance; code Apache 2.0, weights OpenRAIL++): the mouth of one face redrawn to
# match a voice track, after LTX. Weights are not baked in: they download on the first run into the
# mounted /cache folder (storage/cache/lipsync on this PC), so later runs start offline. ~18 GB of VRAM.
FROM pytorch/pytorch:2.6.0-cuda12.4-cudnn9-runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/cache/hf \
    TORCH_HOME=/cache/torch

# build-essential: insightface has no wheel; libgl1 / libglib2.0-0: OpenCV
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg git build-essential libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Official repository at a fixed commit. torch / torchvision stay at the base image's versions (the
# repository pins 2.5.1, 2.6 runs it the same); the demo UI and the training / evaluation tools (gradio,
# mediapipe, face-alignment, lpips, scenedetect: none is imported for inference) are left out.
RUN git clone https://github.com/bytedance/LatentSync.git /opt/LatentSync \
    && git -C /opt/LatentSync checkout a229c39 \
    && grep -v -E "^(torch|torchvision|gradio|mediapipe|face-alignment|lpips|scenedetect|--extra-index-url)" /opt/LatentSync/requirements.txt > /tmp/req.txt \
    && printf 'torch==2.6.0\ntorchvision==0.21.0\n' > /tmp/pins.txt \
    && pip install --no-cache-dir -c /tmp/pins.txt -r /tmp/req.txt \
    && ln -s /cache/latentsync /opt/LatentSync/checkpoints

COPY run.py /opt/run.py
WORKDIR /opt/LatentSync
ENTRYPOINT ["python", "/opt/run.py"]
