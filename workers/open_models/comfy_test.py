"""Drive the test pod's ComfyUI: upload references, run Qwen Image Edit 2511 / FLUX.2 dev / LTX-2.5
graphs, measure execution time from ComfyUI's own history, save the outputs locally."""

import json
import random
import sys
import time
from pathlib import Path

import httpx

BASE = "https://hxbsw6p4rnyjnz-8188.proxy.runpod.net"
ROOT = Path(r"C:\Users\bateb\source\repos\IA_farm_bot_anime")
OUT = ROOT / "output" / "test-modeles-ouverts"
OUT.mkdir(parents=True, exist_ok=True)
S = ROOT / "storage"
C = httpx.Client(base_url=BASE, timeout=120)

ARCANE = ("non-photorealistic painterly 3D animation still, 2D-3D hybrid, 3D-modeled characters with hand-painted "
          "brushstroke textures on skin, hair and clothing, painted matte-painting background with visible brushwork, "
          "angular stylized faces with sharp cheekbones and strong jawlines, slightly elongated proportions, expressive "
          "eyes with painted highlights, thin hand-drawn ink linework on silhouettes and facial features, dramatic rim "
          "lighting, high-contrast chiaroscuro, saturated colored light pools against deep shadows, soft painted bokeh, "
          "cinematic composition, concept-art quality")
LENA = ("Léna: young woman about 25, angular face with sharp cheekbones, long straight black hair in a low bun, "
        "grey-blue almond eyes, warm tan skin, two beauty marks (under the left eye and on the chin), white linen cap, "
        "ecru shirt with rolled-up sleeves, laced brown bodice, mustard-ochre skirt, floury white apron")
CLIENTE = ("La Cliente: sturdy working-class Parisian woman in her fifties, square weathered face, rosy cheeks, worried "
           "hazel eyes, grey curls under a large ruffled white linen bonnet, faded red crossed shawl, striped blue and "
           "cream dress, stained white apron, enormous empty wicker basket")
MACRON = ("Macron: man in his forties, short swept-back light brown hair, blue eyes, clean-shaven, Louis XVI royal costume: "
          "blue velvet coat embroidered with gold fleurs-de-lys, ermine-lined royal mantle, lace jabot")

REFS = {
    "lena_face": S / "projects/prj_4374cadd4d/cast/lena_v8/images/ref_01.jpg",
    "lena_frame1": S / "library/styles/peinture_arcane/ref_04.png",
    "lena_frame2": S / "library/styles/peinture_arcane/ref_01.png",
    "cliente": S / "library/characters/la-cliente/images/ref_01.jpeg",
    "bakery": S / "library/places/boulangerie-de-lena/images/img_01.jpeg",
    "macron": S / "library/characters/emmanuelle-macron-4/images/ref_01.png",
    "macron_frame": S / "library/styles/peinture_arcane/ref_02.png",
    "galerie": S / "library/places/galerie-des-glaces/images/img_01.jpeg",
}

W, H = 928, 1664          # 9:16, ~1.5 Mpx, same size for both image models

SCENES = {
    "s01_lena": {
        "refs": ["lena_face", "lena_frame1", "lena_frame2", "bakery"],
        "roles": ["the face of Léna", "a finished frame of this film showing Léna: it sets the art style of the whole image",
                  "another finished frame of this film showing Léna", "the bakery: use it only for its architecture, not for its drawing style"],
        "shot": ("Medium close-up, waist up, of Léna facing the camera in the middle of her empty bakery, flour on her cheeks, "
                 "an empty wicker basket in her hands; all around her, dozens of empty wicker baskets stacked up to the "
                 "ceiling, warm morning light."),
        "who": [LENA],
    },
    "s07_cliente_lena": {
        "refs": ["lena_face", "lena_frame1", "cliente", "bakery"],
        "roles": ["the face of Léna", "a finished frame of this film showing Léna: it sets the art style of the whole image",
                  "La Cliente: use it for her look only", "the bakery: use it only for its architecture, not for its drawing style"],
        "shot": ("Medium shot inside the bakery: La Cliente in the foreground on the left, pressed against the wooden counter "
                 "with her huge empty wicker basket, wide panicked eyes; Léna behind the counter on the right, in focus, face "
                 "clearly visible, looking at her with a tired, doubtful expression; warm light from the bread oven."),
        "who": [CLIENTE, LENA],
    },
    "s03_macron": {
        "refs": ["macron", "macron_frame", "galerie"],
        "roles": ["the look of Macron", "a finished frame of this film showing Macron: it sets the art style of the whole image",
                  "the Hall of Mirrors: use it only for its architecture, not for its drawing style"],
        "shot": ("Macron in his blue velvet royal costume with fleur-de-lys and ermine mantle, seen from behind three-quarter "
                 "at a tall window of the Hall of Mirrors, looking down at a crowd outside, mirrors and chandeliers around, "
                 "warm sunset light."),
        "who": [MACRON],
    },
}


def prompt_for(scene: dict, word: str, refs: list[str]) -> str:
    lines = [f"{word} {i + 1} is {scene['roles'][scene['refs'].index(r)]}." for i, r in enumerate(refs)]
    return (f"A single vertical 9:16 frame from an animated film, not a collage, not a character sheet. "
            f"{' '.join(lines)} Draw every character exactly as in their references, each one only once, redrawn in the "
            f"style of the finished frames with the same realistic proportions, never as a caricature. Draw no other person. "
            f"{scene['shot']} {' '.join(scene['who'])}. Art style: {ARCANE}. No text, no watermark.")


def upload(key: str) -> str:
    p = REFS[key]
    r = C.post("/upload/image", files={"image": (f"{key}{p.suffix}", p.read_bytes())}, data={"overwrite": "true"})
    r.raise_for_status()
    return r.json()["name"]


def qwen_graph(names: list[str], text: str, seed: int) -> dict:
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "qwen_image_edit_2511_fp8_e4m3fn_scaled_lightning_comfyui_4steps_v1.0.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.1}},
        "3": {"class_type": "CFGNorm", "inputs": {"model": ["2", 0], "strength": 1}},
        "4": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_2.5_vl_7b_fp8_scaled.safetensors", "type": "qwen_image", "device": "default"}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
        "20": {"class_type": "EmptySD3LatentImage", "inputs": {"width": W, "height": H, "batch_size": 1}},
        "30": {"class_type": "KSampler", "inputs": {"model": ["3", 0], "positive": ["12", 0], "negative": ["13", 0], "latent_image": ["20", 0],
                                                   "seed": seed, "steps": 4, "cfg": 1, "sampler_name": "euler", "scheduler": "simple", "denoise": 1}},
        "31": {"class_type": "VAEDecode", "inputs": {"samples": ["30", 0], "vae": ["5", 0]}},
        "32": {"class_type": "SaveImage", "inputs": {"images": ["31", 0], "filename_prefix": "qwen"}},
    }
    pos = {"clip": ["4", 0], "vae": ["5", 0], "prompt": text}
    neg = {"clip": ["4", 0], "vae": ["5", 0], "prompt": ""}
    for i, n in enumerate(names[:3]):
        g[f"40{i}"] = {"class_type": "LoadImage", "inputs": {"image": n}}
        pos[f"image{i + 1}"] = [f"40{i}", 0]
        neg[f"image{i + 1}"] = [f"40{i}", 0]
    g["10"] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": pos}
    g["11"] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": neg}
    g["12"] = {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["10", 0], "reference_latents_method": "index_timestep_zero"}}
    g["13"] = {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["11", 0], "reference_latents_method": "index_timestep_zero"}}
    return g


def flux2_graph(names: list[str], text: str, seed: int, steps: int = 20) -> dict:
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "flux2_dev_fp8mixed.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "mistral_3_small_flux2_fp8.safetensors", "type": "flux2", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "flux2-vae.safetensors"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": text}},
        "5": {"class_type": "FluxGuidance", "inputs": {"conditioning": ["4", 0], "guidance": 4}},
    }
    cond = ["5", 0]
    for i, n in enumerate(names):
        g[f"40{i}"] = {"class_type": "LoadImage", "inputs": {"image": n}}
        g[f"41{i}"] = {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": [f"40{i}", 0], "upscale_method": "area", "megapixels": 1, "resolution_steps": 1}}
        g[f"42{i}"] = {"class_type": "VAEEncode", "inputs": {"pixels": [f"41{i}", 0], "vae": ["3", 0]}}
        g[f"43{i}"] = {"class_type": "ReferenceLatent", "inputs": {"conditioning": cond, "latent": [f"42{i}", 0]}}
        cond = [f"43{i}", 0]
    g.update({
        "20": {"class_type": "BasicGuider", "inputs": {"model": ["1", 0], "conditioning": cond}},
        "21": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "22": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "23": {"class_type": "Flux2Scheduler", "inputs": {"steps": steps, "width": W, "height": H}},
        "24": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": W, "height": H, "batch_size": 1}},
        "25": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["21", 0], "guider": ["20", 0], "sampler": ["22", 0], "sigmas": ["23", 0], "latent_image": ["24", 0]}},
        "26": {"class_type": "VAEDecode", "inputs": {"samples": ["25", 0], "vae": ["3", 0]}},
        "27": {"class_type": "SaveImage", "inputs": {"images": ["26", 0], "filename_prefix": "flux2"}},
    })
    return g


def run(graph: dict, out_name: str, timeout_s: int = 1800) -> dict:
    r = C.post("/prompt", json={"prompt": graph, "client_id": "animstudio-test"})
    if r.status_code != 200:
        raise RuntimeError(r.text[:2000])
    pid = r.json()["prompt_id"]
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        h = C.get(f"/history/{pid}").json()
        if pid in h:
            entry = h[pid]
            st = entry.get("status", {})
            msgs = {m[0]: m[1] for m in st.get("messages", [])}
            start = msgs.get("execution_start", {}).get("timestamp")
            end = (msgs.get("execution_success") or msgs.get("execution_error") or {}).get("timestamp")
            if st.get("status_str") == "error":
                raise RuntimeError(json.dumps(msgs.get("execution_error", {}))[:2000])
            files = []
            for node in entry.get("outputs", {}).values():
                for kind in ("images", "gifs", "videos", "audio"):
                    for f in node.get(kind, []):
                        data = C.get("/view", params={"filename": f["filename"], "subfolder": f.get("subfolder", ""),
                                                      "type": f.get("type", "output")}).content
                        dest = OUT / f"{out_name}{Path(f['filename']).suffix}"
                        dest.write_bytes(data)
                        files.append(str(dest))
            secs = round((end - start) / 1000, 1) if start and end else None
            return {"name": out_name, "exec_s": secs, "wall_s": round(time.time() - t0, 1), "files": files}
        time.sleep(2)
    raise TimeoutError(out_name)


if __name__ == "__main__":
    which = sys.argv[1]                 # qwen | flux2
    scenes = sys.argv[2:] or list(SCENES)
    names = {k: upload(k) for k in REFS}
    results = []
    for sid in scenes:
        sc = SCENES[sid]
        refs = sc["refs"]
        if which == "qwen":
            refs = [r for r in refs if r != "lena_frame2"][:3]
            g = qwen_graph([names[r] for r in refs], prompt_for(sc, "Picture", refs), random.randint(1, 2**31))
        else:
            g = flux2_graph([names[r] for r in refs], prompt_for(sc, "Image", refs), random.randint(1, 2**31))
        res = run(g, f"{which}_{sid}")
        print(json.dumps(res, ensure_ascii=False), flush=True)
        results.append(res)
    log = OUT / "timings.jsonl"
    with log.open("a", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps({"model": which, **r}, ensure_ascii=False) + "\n")
