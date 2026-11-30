#!/bin/sh
# Fill the network volume "animstudio-models" with the open models validated on 17 Nov 2026:
# Qwen Image Edit 2511 (scene images, 4-step version) and LTX-2.5 distilled (video + voice + sounds).
# About 70 GB. Run it once from any pod that mounts the volume (a CPU pod is enough, ~0.12 $/h):
#   sh setup_pod.sh /workspace         (the volume's mount path in that pod)
# The serverless endpoint "animstudio-comfyui" sees the same files under /runpod-volume/models and
# links every folder into ComfyUI at start (endpoint start command).
# Re-running it skips the files already there.
set -e
ROOT=${1:-/workspace}
M=$ROOT/models
STAGE=$ROOT/.hf                       # same filesystem as $M: moving a file is instant
mkdir -p $M/diffusion_models $M/text_encoders $M/vae $M/latent_upscale_models $STAGE

python3 -c 'import huggingface_hub, hf_transfer' 2>/dev/null \
  || pip install -q --break-system-packages "huggingface_hub[cli,hf_transfer]" 2>/dev/null \
  || pip install -q "huggingface_hub[cli,hf_transfer]"
export HF_HUB_ENABLE_HF_TRANSFER=1

get() {  # repo  path-in-repo  model-folder
    name=$(basename "$2")
    if [ -f "$M/$3/$name" ]; then echo "present  $3/$name"; return; fi
    hf download "$1" "$2" --local-dir "$STAGE/$1" >/dev/null
    mv "$STAGE/$1/$2" "$M/$3/$name"
    echo "ok       $3/$name"
}

# Qwen Image Edit 2511, Lightning 4 steps merged in (~30 GB, Apache 2.0)
get lightx2v/Qwen-Image-Edit-2511-Lightning qwen_image_edit_2511_fp8_e4m3fn_scaled_lightning_comfyui_4steps_v1.0.safetensors diffusion_models &
get Comfy-Org/Qwen-Image_ComfyUI split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors text_encoders &
get Comfy-Org/Qwen-Image_ComfyUI split_files/vae/qwen_image_vae.safetensors vae &
wait
# LTX-2.5 distilled, int8 (~40 GB, LTX-2.x community license)
get comfyicu/LTX-2.5 diffusion_models/ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors diffusion_models &
get comfyicu/LTX-2.5 text_encoders/gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors text_encoders &
get comfyicu/LTX-2.5 vae/ltx-2.5-video-vae-bf16.safetensors vae &
get comfyicu/LTX-2.5 vae/ltx-2.5-audio-vae-bf16.safetensors vae &
get comfyicu/LTX-2.5 latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors latent_upscale_models &
wait

rm -rf "$STAGE"
du -sh $M/*
echo "SETUP DONE"
