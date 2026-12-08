import json

import pytest

from animstudio.core.budget import ConfirmationRequired, check_budget, guard
from animstudio.core.config import LLMPrice, load_config, save_settings, secret
from animstudio.core.costs import claude_cost, gpu_cost
from animstudio.core.repository import HookSceneProtected
from animstudio.core.schemas import CostEntry, Project, Scene, slugify
from animstudio.core.storage import StorageError, check_key


# --- config ---

def test_config_loads_providers(cfg):
    assert cfg.mock is True
    assert (cfg.llm.provider, cfg.llm.model) == ("ollama", "mistral-small3.2")     # local LLM
    for cat, pid in (("video", "ltx25_selfhosted"), ("video", "wan22_selfhosted"), ("image", "qwen_edit_selfhosted")):
        p = cfg.provider(cat, pid)
        assert p.transport == "local_comfyui" and not p.pricing and not p.hidden   # this PC's ComfyUI, free
    assert cfg.provider("video", "seedance15_pro").hidden                     # kept for old scenes, not offered
    assert cfg.provider("image", "nano_banana_pro_edit").hidden               # paid: not offered, all on the tower
    assert cfg.runpod.gpu_endpoint_id is None                                 # no RunPod GPU session
    assert "seedance25" not in json.dumps(cfg.model_dump(mode="json"))   # dropped: too expensive


def test_settings_override_and_guard(cfg):
    cfg.llm.provider = "anthropic"                                       # Claude models come from config.yaml
    new = save_settings(cfg, {"llm.model": "claude-opus-5-5", "llm.effort": "high"})
    assert (new.llm.model, new.llm.effort) == ("claude-opus-5-5", "high")
    assert load_config(cfg.root).llm.model == "claude-opus-5-5"          # persisted
    with pytest.raises(ValueError):
        save_settings(cfg, {"runpod.api_base": "http://evil"})            # not editable from the UI
    with pytest.raises(ValueError):
        save_settings(cfg, {"llm.model": "gpt-x"})


def test_secret_from_env_file(cfg):
    (cfg.root / ".env.test").write_text("RUNPOD_API_KEY=abc\n", encoding="utf-8")
    assert secret(cfg, "RUNPOD_API_KEY") == "abc"
    assert secret(cfg, "ANTHROPIC_API_KEY") is None


# --- storage ---

@pytest.mark.parametrize("bad", ["../x", "/abs/path", "a/../../b", ""])
def test_storage_rejects_escaping_keys(bad):
    with pytest.raises(StorageError):
        check_key(bad)


def test_storage_roundtrip_and_data_uri(context):
    key = context.storage.write_bytes("projects/p/x.png", b"\x89PNG")
    assert context.storage.read_bytes(key) == b"\x89PNG"
    assert context.storage.public_ref(key).startswith("data:image/png;base64,")
    with pytest.raises(StorageError):
        context.storage.public_ref(key, "tunnel")


def test_slugify():
    assert slugify("Léa & le Dragon !") == "lea-le-dragon"
    assert slugify("???") == "sans-nom"


# --- library ---

def test_library_versions_duplicate_snapshot(context):
    lib = context.library
    lea = lib.create("Léa", description="petite fille rousse")
    assert lea.slug == "lea" and lea.version == 1
    lea = lib.add_image("lea", "face.png", b"img")
    assert lea.version == 2 and lea.reference_images == ["ref_01.png"]
    lea = lib.update("lea", {"outfit": "salopette jaune", "version": 99, "slug": "hack"})
    assert lea.version == 3 and lea.slug == "lea" and lea.outfit == "salopette jaune"
    assert (context.storage.path("library/characters/lea/history/v2.json")).is_file()
    copy = lib.duplicate("lea")
    assert copy.slug == "lea-copie" and copy.reference_images == ["ref_01.png"] and copy.version == 1
    key = lib.snapshot("lea", "projects/p1/cast/lea_v3")
    assert lib.load_snapshot(key).version == 3
    lib.update("lea", {"outfit": "robe"})
    assert lib.load_snapshot(key).outfit == "salopette jaune"   # the project keeps its version


def test_library_rejects_non_image(context):
    context.library.create("Max")
    with pytest.raises(StorageError):
        context.library.add_image("max", "notes.txt", b"x")


# --- repository ---

def test_scenes_timecodes_and_hook_protection(context):
    repo = context.repo
    p = repo.save_project(Project(slug="p", title="P"))
    hook = repo.save_scene(Scene(project_id=p.id, order=0, is_hook=True, duration_s=3.5))
    s1 = repo.save_scene(Scene(project_id=p.id, order=1, duration_s=6))
    repo.save_scene(Scene(project_id=p.id, order=2, duration_s=5))
    scenes = repo.list_scenes(p.id)
    assert [s.start_s for s in scenes] == [0.0, 3.5, 9.5]
    with pytest.raises(HookSceneProtected):
        repo.delete_scene(hook.id)
    repo.delete_scene(s1.id)
    assert [(s.order, s.start_s) for s in repo.list_scenes(p.id)] == [(0, 0.0), (1, 3.5)]


# --- costs and budget ---

def test_claude_cost_from_usage():
    class U:
        input_tokens, output_tokens, cache_read_input_tokens, cache_creation_input_tokens = 10_000, 2_000, 50_000, 0
    prices = {"claude-sonnet-5-5": LLMPrice(input=2, output=10, cache_read=0.1)}
    # 10k * 2 + 50k * 0.1 + 2k * 10 = 20000 + 5000 + 20000 = 45000 per 1M -> 0.045 $
    assert claude_cost(prices, "claude-sonnet-5-5", U) == pytest.approx(0.045)
    assert claude_cost(prices, "unknown", U) == 0.0


def test_gpu_cost_counts_cold_start():
    # IA_farm job of 14 Nov: 236.7 s execution + 342.1 s delay at 1.89 $/h
    assert gpu_cost(236_692, 342_092, 1.89) == pytest.approx(0.3039, abs=1e-3)
    assert gpu_cost(236_692, 342_092, 1.89, include_delay=False) == pytest.approx(0.1243, abs=1e-3)


def test_cost_summary_and_csv(context):
    log = context.costs
    log.record(CostEntry(project_id="p1", step="video", provider="seedance15_pro", model="seedance", usd=0.12))
    log.record(CostEntry(project_id="p1", step="llm:breakdown", provider="anthropic", model="claude-sonnet-5-5",
                         usd=0.03, estimated=True))
    log.record(CostEntry(project_id="p2", step="video", provider="wan22_selfhosted", model="wan", usd=0.05))
    s = log.summary("p1")
    assert s["total_usd"] == pytest.approx(0.15)
    assert s["by_step"] == {"llm": 0.03, "video": 0.12}
    assert s["by_video_model"] == {"seedance15_pro": 0.12}
    assert log.summary()["by_video_model"] == {"seedance15_pro": 0.12, "wan22_selfhosted": 0.05}
    csv_text = log.to_csv("p1")
    assert csv_text.splitlines()[0].startswith("at;project_id")
    assert len(csv_text.strip().splitlines()) == 3


def test_budget_confirmation(context):
    cfg, costs = context.cfg, context.costs
    p = Project(slug="p", title="P", budget_usd=1.0)
    assert not check_budget(cfg, costs, p, 0.10).needs_confirmation
    assert check_budget(cfg, costs, p, 0.60).needs_confirmation          # above confirm_above_usd
    costs.record(CostEntry(project_id=p.id, step="video", provider="x", model="x", usd=0.95))
    over = check_budget(cfg, costs, p, 0.10)
    assert over.over_budget and over.needs_confirmation
    with pytest.raises(ConfirmationRequired):
        guard(cfg, costs, p, 0.10, confirmed=False)
    assert guard(cfg, costs, p, 0.10, confirmed=True).over_budget


def test_library_style_switch_keeps_each_style_images(context):
    lib = context.library
    lena = lib.create("Léna")
    lib.add_images(lena.slug, [("a.png", b"x")], "final")                          # active style (default)
    lib.add_images(lena.slug, [("b.png", b"y")], "final", style="realiste_1789")   # put aside
    other = lib.create("Sans images")
    assert lib.get(lena.slug).reference_images == ["ref_01.png"]
    assert lib.get(lena.slug).style_images == {"realiste_1789": ["ref_02.png"]}
    v = lib.get(lena.slug).version
    lib.set_style("realiste_1789")
    after = lib.get(lena.slug)
    assert lib.active_style() == "realiste_1789" and after.reference_images == ["ref_02.png"]
    assert after.style_images == {"peinture_arcane": ["ref_01.png"]} and after.version == v + 1
    assert lib.get(other.slug).version == 1                                       # nothing to swap
    lib.add_images(lena.slug, [("c.png", b"z")], "final", style="realiste_1789")  # now the active one
    assert lib.get(lena.slug).reference_images == ["ref_02.png", "ref_03.png"]
    lib.remove_image(lena.slug, "ref_01.png")                                     # an image put aside
    assert lib.get(lena.slug).style_images == {"peinture_arcane": []}
    lib.set_style("peinture_arcane")
    assert lib.get(lena.slug).reference_images == [] and lib.get(lena.slug).style_images == {
        "realiste_1789": ["ref_02.png", "ref_03.png"]}
