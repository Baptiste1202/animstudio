"""The GPU queue: one job at a time, first come first served, a waiting job can be cancelled, nested calls pass."""

import threading
import time

import pytest

from animstudio.core import gpu_queue


@pytest.fixture
def queue(tmp_path, monkeypatch):
    monkeypatch.setattr(gpu_queue, "POLL_S", 0.02)
    gpu_queue.configure(tmp_path)
    return gpu_queue


def test_jobs_run_one_at_a_time_in_order(queue):
    order, release = [], threading.Event()

    def first():
        with queue.gpu_job("clip scène 1"):
            order.append("clip 1 commence")
            release.wait(2)
            order.append("clip 1 fini")

    def then(label):
        with queue.gpu_job(label):
            order.append(label)

    a = threading.Thread(target=first)
    a.start()
    time.sleep(0.1)
    b = threading.Thread(target=then, args=("découpage",))
    b.start()
    time.sleep(0.1)
    c = threading.Thread(target=then, args=("image",))
    c.start()
    time.sleep(0.1)
    assert [j["state"] for j in queue.jobs()] == ["running", "waiting", "waiting"]      # waits, does not fail
    release.set()
    for t in (a, b, c):
        t.join(3)
    assert order == ["clip 1 commence", "clip 1 fini", "découpage", "image"]
    assert [j["state"] for j in queue.jobs()] == ["done", "done", "done"]


def test_a_waiting_job_can_be_cancelled(queue):
    release, errors = threading.Event(), []

    def hold():
        with queue.gpu_job("fabrication"):
            release.wait(2)

    def wait():
        try:
            with queue.gpu_job("image"):
                errors.append("a tourné")
        except queue.JobCancelled as e:
            errors.append(str(e))

    a, b = threading.Thread(target=hold), threading.Thread(target=wait)
    a.start(); time.sleep(0.1); b.start(); time.sleep(0.1)
    waiting = next(j for j in queue.jobs() if j["label"] == "image")
    assert queue.cancel(waiting["id"]) and not queue.cancel(waiting["id"])
    b.join(2)
    release.set(); a.join(2)
    assert errors == ["retiré de la file d'attente"]


def test_nested_calls_go_through(queue):
    with queue.gpu_job("clip scène 1"):
        with queue.gpu_job("ComfyUI"):              # would wait for itself otherwise
            pass
    assert [j["label"] for j in queue.jobs()] == ["clip scène 1"]
