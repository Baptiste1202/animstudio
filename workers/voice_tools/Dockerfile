# Worker "voice_tools" (RunPod Serverless or this PC with Docker): Demucs (voice / background separation)
# + Chatterbox VC (voice conversion towards a character's reference voice)
# + Chatterbox multilingual TTS (the exact line, in French, imitating a voice sample).
# Weights are baked into the image, so a cold start only loads them from local disk.
FROM pytorch/pytorch:2.6.0-cuda12.4-cudnn9-runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/models/hf \
    TORCH_HOME=/models/torch

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir --no-deps demucs==4.0.1

# Download the weights at build time (Chatterbox from Hugging Face, htdemucs from torch hub).
RUN python -c "from chatterbox.vc import ChatterboxVC; ChatterboxVC.from_pretrained('cpu')" \
    && python -c "from chatterbox.mtl_tts import ChatterboxMultilingualTTS; ChatterboxMultilingualTTS.from_pretrained('cpu')" \
    && python -c "from demucs.pretrained import get_model; get_model('htdemucs')"

# Weights are in the image: no Hugging Face lookup at cold start.
ENV HF_HUB_OFFLINE=1
COPY handler.py .
CMD ["python", "-u", "handler.py"]
