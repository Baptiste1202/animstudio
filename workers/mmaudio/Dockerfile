# MMAudio (video -> synchronized ambience and sound effects), local test image.
# Weights are not baked in: they download on the first run into the mounted /cache folder
# (storage/cache/mmaudio on this PC), so later runs start offline.
FROM pytorch/pytorch:2.6.0-cuda12.4-cudnn9-runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/cache/hf \
    TORCH_HOME=/cache/torch

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg git \
    && rm -rf /var/lib/apt/lists/*

# Official repository (hkchengrex/MMAudio) at a fixed commit. torch / torchvision / torchaudio stay
# at the base image's versions: unpinned, pip pulls a newer torch that the installed torchaudio
# cannot load. torchcodec is a declared dependency not used for inference (videos are read with av):
# pinned to the release built for torch 2.6.
RUN git clone https://github.com/hkchengrex/MMAudio.git /opt/MMAudio \
    && git -C /opt/MMAudio checkout 974010a \
    && printf 'torch==2.6.0\ntorchvision==0.21.0\ntorchaudio==2.6.0\ntorchcodec==0.2.1\n' > /tmp/pins.txt \
    && pip install --no-cache-dir -c /tmp/pins.txt -e /opt/MMAudio

COPY run.py /opt/run.py
WORKDIR /cache
ENTRYPOINT ["python", "/opt/run.py"]
