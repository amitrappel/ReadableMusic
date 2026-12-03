import io
import json
import os
import re
import threading
from collections import defaultdict
from concurrent.futures import BrokenExecutor

import music21 as m21
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from readablemusic import audiveris, web
from readablemusic.pipeline import PoorImage
from readablemusic.progress import Step


def png() -> bytes:
    buffer = io.BytesIO()
    Image.new("L", (8, 8)).save(buffer, "png")
    return buffer.getvalue()


class Inline:
    def submit(self, fn, *args):
        fn(*args)


def fake_transcribe(inputs, out_dir, log=print, check=False, reuse=False):
    note = m21.note.Note("C4", quarterLength=4)
    note.lyric = "hel"
    part = m21.stream.Part([m21.stream.Measure([note])])
    dest = out_dir / "page.musicxml"
    m21.stream.Score([part]).write("musicxml", dest)
    return [dest]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "DATA", tmp_path)
    monkeypatch.setattr(web, "worker", Inline())
    monkeypatch.setattr(web, "isolated", lambda fn, *args: fn(*args))
    monkeypatch.setattr(web, "transcribe", fake_transcribe)
    monkeypatch.setattr(web, "slots", threading.BoundedSemaphore(web.MAX_WAITING))
    monkeypatch.setattr(web, "recent_jobs", defaultdict(list))
    return TestClient(web.app)


def upload(client, name="scan.png", data=None, code=""):
    response = client.post("/jobs", files=[("files", (name, data or png(), "image/png"))], data={"code": code},
                           follow_redirects=False)
    return response


def test_upload_converts_and_serves_results(client):
    response = upload(client)
    assert response.status_code == 303
    job = response.headers["location"].rsplit("/", 1)[1]
    assert client.get(f"/api/jobs/{job}").json() == {"state": "done"}
    assert client.get(f"/jobs/{job}").status_code == 200
    assert b"<lyric" in client.get(f"/jobs/{job}/score.musicxml").content
    assert client.get(f"/jobs/{job}/score.pdf").content.startswith(b"%PDF")


def test_edited_score_replaces_results(client):
    job = upload(client).headers["location"].rsplit("/", 1)[1]
    xml = client.get(f"/jobs/{job}/score.musicxml").text.replace(">hel<", ">hello<")
    assert client.put(f"/api/jobs/{job}/score.musicxml", content=xml.encode()).json() == {"saved": True}
    assert ">hello<" in client.get(f"/jobs/{job}/score.musicxml").text


def test_downloads_are_named_after_the_title_as_saved(client):
    job = upload(client).headers["location"].rsplit("/", 1)[1]
    named = lambda ext: client.get(f"/jobs/{job}/score.{ext}").headers["content-disposition"]  # noqa: E731
    assert named("pdf") == 'attachment; filename="score.pdf"'  # no title read
    xml = client.get(f"/jobs/{job}/score.musicxml").text
    for title, name in [("Lida Rose / Will I Ever Tell You", "Lida%20Rose%20-%20Will%20I%20Ever%20Tell%20You"),
                        ("נועדת לי", "%D7%A0%D7%95%D7%A2%D7%93%D7%AA%20%D7%9C%D7%99"),
                        ('"?*', "score")]:
        titled = re.sub(r"<score-partwise[^>]*>", rf"\g<0><work><work-title>{title}</work-title></work>", xml, count=1)
        assert client.put(f"/api/jobs/{job}/score.musicxml", content=titled.encode()).json() == {"saved": True}
        expected = f"filename*=utf-8''{name}" if name != "score" else 'filename="score'
        assert expected in named("musicxml") and expected in named("pdf")


def test_rejects_bad_input(client):
    assert upload(client, "notes.exe").status_code == 400
    assert client.get("/api/jobs/../../etc").status_code == 404
    assert client.get("/api/jobs/" + "0" * 32).status_code == 404
    job = upload(client).headers["location"].rsplit("/", 1)[1]
    assert client.put(f"/api/jobs/{job}/score.musicxml", content=b"<html/>").status_code == 400


def test_failed_job_reports_error(client, monkeypatch):
    monkeypatch.setattr(web, "transcribe", lambda *a, **k: [])
    job = upload(client).headers["location"].rsplit("/", 1)[1]
    status = client.get(f"/api/jobs/{job}").json()
    assert status["state"] == "failed" and "No music" in status["error"]


def test_failure_message_hides_server_paths(client, monkeypatch):
    def fail(*a, **k):
        raise audiveris.AudiverisError("Audiveris failed (exit 1), see /data/x/audiveris.log")
    monkeypatch.setattr(web, "transcribe", fail)
    job = upload(client).headers["location"].rsplit("/", 1)[1]
    status = client.get(f"/api/jobs/{job}").json()
    assert status["state"] == "failed" and "/data" not in status["error"]


def test_a_failed_job_is_tried_again_as_it_was_asked(client, monkeypatch, tmp_path):
    asked = []

    def fail_once(inputs, out_dir, log=print, check=False, reuse=False):
        asked.append(check)
        if len(asked) == 1:
            raise ValueError("oops")
        return fake_transcribe(inputs, out_dir)
    monkeypatch.setattr(web, "transcribe", fail_once)
    job = upload(client).headers["location"].rsplit("/", 1)[1]
    assert client.get(f"/api/jobs/{job}").json() == {"state": "failed", "error": "Recognition failed (ValueError).",
                                                     "check": True}
    assert client.post(f"/api/jobs/{job}/again", content=b"{}").json() == {"queued": True}
    assert client.get(f"/api/jobs/{job}").json() == {"state": "done"} and asked == [True, True]
    assert client.post(f"/api/jobs/{job}/again", content=b"{}").status_code == 409


def test_a_missing_job_is_a_page_in_the_browser(client):
    response = client.get("/jobs/" + "0" * 32)
    assert response.status_code == 404 and "Upload pages" in response.text and "No such job" in response.text


def test_the_page_is_told_each_step_and_why(client, monkeypatch):
    seen = []

    def steps(inputs, out_dir, log=print, check=False, reuse=False):
        log("A message for the command line")
        log(Step("Recognising the music of 1 page", "Audiveris finds the notes."))
        seen.append(json.loads((out_dir / "status.json").read_text(encoding="utf-8")))
        return fake_transcribe(inputs, out_dir)
    monkeypatch.setattr(web, "transcribe", steps)
    upload(client)
    assert seen == [{"state": "running", "step": "Recognising the music of 1 page", "why": "Audiveris finds the notes."}]


def test_a_finished_job_keeps_its_upload_and_run_but_not_its_page_images(client, monkeypatch, tmp_path):
    def run(inputs, out_dir, log=print, check=False, reuse=False):
        work = out_dir / "work"
        (work / "claude").mkdir(parents=True)
        for name in ("page.tif", "page.omr", "audiveris.log", "claude/system 1234.json"):
            (work / name).write_text("x")
        return fake_transcribe(inputs, out_dir)
    monkeypatch.setattr(web, "transcribe", run)
    job = tmp_path / upload(client).headers["location"].rsplit("/", 1)[1]
    kept = {p.relative_to(job).as_posix() for p in job.rglob("*") if p.is_file()}
    assert {"input/page-000.png", "work/page.omr", "work/audiveris.log", "work/claude/system 1234.json",
            "converted.musicxml", "score.musicxml", "score.pdf"} <= kept
    assert "work/page.tif" not in kept
    assert (job / "converted.musicxml").read_bytes() == (job / "score.musicxml").read_bytes()


def test_every_saved_score_is_kept_and_the_conversion_too(client, tmp_path):
    job = upload(client).headers["location"].rsplit("/", 1)[1]
    converted = (tmp_path / job / "converted.musicxml").read_text(encoding="utf-8")
    xml = client.get(f"/jobs/{job}/score.musicxml").text
    for word in ("hello", "hallo"):
        assert client.put(f"/api/jobs/{job}/score.musicxml", content=xml.replace(">hel<", f">{word}<").encode()).status_code == 200
    first, second = sorted((tmp_path / job / "versions").iterdir())
    assert first.name.startswith("001 ") and second.name.startswith("002 ") and second.name.endswith(" UTC.musicxml")
    assert ">hello<" in first.read_text(encoding="utf-8") and ">hallo<" in second.read_text(encoding="utf-8")
    assert (tmp_path / job / "converted.musicxml").read_text(encoding="utf-8") == converted


def test_a_restart_queues_stopped_jobs_again_in_order_with_their_answers(client, monkeypatch, tmp_path):
    ran = []

    def run(inputs, out_dir, log=print, check=False, reuse=False):
        ran.append((out_dir.name, check, reuse))
        return fake_transcribe(inputs, out_dir)
    monkeypatch.setattr(web, "transcribe", run)
    for k, (name, state) in enumerate([("b" * 32, "running"), ("a" * 32, "queued"), ("c" * 32, "done"),
                                        ("d" * 32, "poor"), ("e" * 32, "failed")]):
        (tmp_path / name / "input").mkdir(parents=True)
        (tmp_path / name / "input" / "page-000.png").write_bytes(png())
        os.utime(tmp_path / name / "input", (1000 + k, 1000 + k))  # the order they came in
        web.set_status(tmp_path / name, state)
    (tmp_path / ("a" * 32) / web.ANYWAY).touch()  # read anyway, so not checked again
    web.resume_jobs()
    assert ran == [("b" * 32, True, True), ("a" * 32, False, True)]
    assert [client.get(f"/api/jobs/{c * 32}").json()["state"] for c in "abcde"] == \
        ["done", "done", "done", "poor", "failed"]


def test_a_restart_with_no_room_in_the_queue_asks_to_try_again(client, monkeypatch, tmp_path):
    monkeypatch.setattr(web, "slots", threading.BoundedSemaphore(1))
    web.slots.acquire()
    (tmp_path / ("a" * 32) / "input").mkdir(parents=True)
    web.set_status(tmp_path / ("a" * 32), "running")
    web.resume_jobs()
    status = client.get("/api/jobs/" + "a" * 32).json()
    assert status["state"] == "failed" and "try again" in status["error"] and status["check"] is True


def test_uploads_are_turned_away_when_storage_is_nearly_full(client, monkeypatch, tmp_path):
    monkeypatch.setattr(web, "MIN_FREE_BYTES", 10**18)
    response = upload(client)
    assert response.status_code == 507 and "storage" in response.text
    assert list(tmp_path.iterdir()) == []


def test_the_privacy_page_says_what_is_kept_and_whom_to_write_to(client):
    page = client.get("/privacy").text
    assert "kept" in page and "amitrappel@gmail.com" in page and "Anthropic" in page
    assert 'href="/privacy"' in client.get("/").text


def test_a_poor_scan_stops_and_is_read_anyway_when_asked(client, monkeypatch, tmp_path):
    def poor(inputs, out_dir, log=print, check=False, reuse=False):
        if check:
            raise PoorImage(["Blurred."], 0.32)
        return fake_transcribe(inputs, out_dir)
    monkeypatch.setattr(web, "transcribe", poor)
    job = upload(client).headers["location"].rsplit("/", 1)[1]
    assert client.get(f"/api/jobs/{job}").json() == {"state": "poor", "problems": ["Blurred."], "cost": 0.32}
    assert (tmp_path / job / "input").is_dir()
    assert client.post(f"/api/jobs/{job}/anyway", content=b"{}").json() == {"queued": True}
    assert client.get(f"/api/jobs/{job}").json() == {"state": "done"}
    assert (tmp_path / job / web.ANYWAY).exists()  # the choice is kept
    assert client.post(f"/api/jobs/{job}/anyway", content=b"{}").status_code == 409


def test_claude_reads_only_with_the_code_where_one_is_set(client, monkeypatch, tmp_path):
    seen = []

    def record(inputs, out_dir, log=print, check=False, reuse=False):
        seen.append(os.environ.get("ANTHROPIC_API_KEY"))
        return fake_transcribe(inputs, out_dir)
    monkeypatch.setattr(web, "transcribe", record)
    monkeypatch.setattr(web, "CODE", "tenor")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    assert upload(client, code="bass").status_code == 403 and list(tmp_path.iterdir()) == []
    upload(client, code="tenor")
    upload(client)
    assert seen == ["key", None]


def test_rejects_unreadable_files_and_too_many_pages(client, monkeypatch):
    assert upload(client, data=b"not an image").status_code == 400
    monkeypatch.setattr(web, "MAX_PAGES", 0)
    response = upload(client)
    assert response.status_code == 400 and "Too long" in response.text


def test_rejected_uploads_leave_nothing_behind(client, tmp_path):
    upload(client, data=b"not an image")
    upload(client, "notes.exe")
    assert list(tmp_path.iterdir()) == []


def test_big_upload_is_refused_before_parsing(client, monkeypatch):
    monkeypatch.setattr(web, "MAX_UPLOAD_BYTES", 0)
    response = client.post("/jobs", content=b"x" * 2_000_000, headers={"content-type": "multipart/form-data; boundary=b"})
    assert response.status_code == 413


def test_upload_without_a_length_is_refused(client):
    def chunks():
        yield b"x"
    response = client.post("/jobs", content=chunks(), headers={"content-type": "multipart/form-data; boundary=b"})
    assert response.status_code == 411


def test_full_queue_turns_uploads_away(client, monkeypatch, tmp_path):
    monkeypatch.setattr(web, "slots", threading.BoundedSemaphore(1))
    web.slots.acquire()
    response = upload(client)
    assert response.status_code == 503 and "busy" in response.text
    assert list(tmp_path.iterdir()) == []
    assert not web.recent_jobs["testclient"]  # waiting for a free slot does not use up the hourly allowance


def test_rate_limit_counts_the_address_the_proxy_saw(client, monkeypatch):
    monkeypatch.setattr(web, "JOBS_PER_HOUR", 1)
    def post(address):
        return client.post("/jobs", files=[("files", ("a.png", png(), "image/png"))], follow_redirects=False,
                           headers={"x-real-ip": address})
    assert post("1.1.1.1").status_code == 303
    assert post("1.1.1.1").status_code == 429
    assert post("2.2.2.2").status_code == 303


def test_slot_is_released_after_a_failed_job(client, monkeypatch):
    monkeypatch.setattr(web, "slots", threading.BoundedSemaphore(1))
    monkeypatch.setattr(web, "transcribe", lambda *a, **k: [])
    assert upload(client).status_code == 303
    assert upload(client).status_code == 303


def test_form_errors_are_escaped_pages_and_api_errors_are_json(client):
    response = upload(client, "<script>.exe")
    assert response.status_code == 400 and "<script>" not in response.text and "Upload pages" in response.text
    assert client.get("/api/jobs/" + "0" * 32).json()["detail"].startswith("No such job")


def test_isolated_runs_elsewhere_and_outlives_a_crash():
    assert web.isolated(os.getpid) != os.getpid()
    with pytest.raises(BrokenExecutor):
        web.isolated(os._exit, 1)
    assert web.isolated(os.getpid) != os.getpid()


def test_score_is_reread_in_the_chosen_clef_key_and_time(client):
    job = upload(client).headers["location"].rsplit("/", 1)[1]
    xml = client.get(f"/jobs/{job}/score.musicxml").text
    part = re.search(r'<part id="([^"]+)"', xml).group(1)
    choice = {"score": xml, "clefs": {part: "bass"}, "fifths": -3, "time": "3/8"}
    response = client.post(f"/api/jobs/{job}/reread", json=choice)
    assert response.status_code == 200
    out = response.text
    # C4 on the first ledger line below a treble staff is E2 below a bass staff; the key flats it.
    assert re.search(r"<step>E</step>\s*<alter>-1</alter>\s*<octave>2</octave>", out)
    assert "<fifths>-3</fifths>" in out and "<beat-type>8</beat-type>" in out and "<sign>F</sign>" in out
    bad = client.post(f"/api/jobs/{job}/reread", json={**choice, "clefs": {part: "soprano"}})
    assert bad.status_code == 400 and "detail" in bad.json()


def test_voices_are_moved_onto_the_staves_chosen(client):
    from test_staves import SCORE
    job = upload(client).headers["location"].rsplit("/", 1)[1]
    response = client.post(f"/api/jobs/{job}/staves", json={"score": SCORE, "staves": 4})
    assert response.status_code == 200
    assert response.text.count("<score-part ") == 4 and "<part-name>Tenor</part-name>" in response.text
    bad = client.post(f"/api/jobs/{job}/staves", json={"score": SCORE, "staves": 1})
    assert bad.status_code == 400 and "detail" in bad.json()
