#!/usr/bin/env bash
# Night run of the Léna video LoRA test (10-11 Dec 2026): waits for the ai-toolkit training to end, makes its
# checkpoints visible to ComfyUI, starts ComfyUI, then runs scripts/test_lora_video.py (images, videos, report).
# Log: ~/ComfyUI/logs/test_lora_video.log
set -u
cd ~/workspace/animstudio
OUT=output/lora/lena_video/test_v1
LOG=~/ComfyUI/logs/test_lora_video.log
TRAIN=~/ComfyUI/logs/train_lena_video_v1.log
echo "=== $(date +%T) waiting for the training to end" > $LOG
until grep -q "^TRAIN EXIT" $TRAIN; do sleep 60; done
sleep 30                                             # the final file is copied right after
tail -2 $TRAIN >> $LOG
for f in ~/ai-toolkit/output/lena_video_ltx25_v1/lena_video_ltx25_v1_0000*.safetensors; do
  ln -sf "$f" ~/ComfyUI/models/loras/
done
if ! curl -s -o /dev/null 127.0.0.1:8188/system_stats; then
  echo "=== $(date +%T) starting ComfyUI" >> $LOG
  (cd ~/ComfyUI && setsid nohup .venv/bin/python main.py --listen 127.0.0.1 --port 8188 >> logs/comfyui.log 2>&1 &)
  until curl -s -o /dev/null 127.0.0.1:8188/system_stats; do sleep 5; done
fi
echo "=== $(date +%T) test" >> $LOG
mkdir -p $OUT
PYTHONUNBUFFERED=1 .venv/bin/python scripts/test_lora_video.py $OUT >> $LOG 2>&1
echo "TEST EXIT $? $(date +%T)" >> $LOG
