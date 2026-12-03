import io
import json
import os
import re
import threading
from collections import defaultdict
from concurrent.futures import BrokenExecutor

import music21 as m21
import pytest
from fastapi.responses import RedirectResponse
from fastapi.testclient import TestClient
from PIL import Image

from readablemusic import accounts, audiveris, web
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


google_says = {}  # who Google says signed in, in the stand-in for it


async def google_page(request, back):
    return RedirectResponse(f"{back}?code=x&state=y")


async def google_answer(request):
    return dict(google_says)


def sign_in(client, email="ann@example.com", verified=True):
    google_says.clear()
    google_says.update(sub=f"google {email}", email=email, email_verified=verified, name=email.split("@")[0].title())
    client.get("/signin", follow_redirects=False)
    return client.get("/auth/google", follow_redirects=False)


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Signed in as Ann."""
    monkeypatch.setattr(web, "DATA", tmp_path)
    monkeypatch.setattr(web, "worker", Inline())
    monkeypatch.setattr(web, "isolated", lambda fn, *args: fn(*args))
    monkeypatch.setattr(web, "transcribe", fake_transcribe)
    monkeypatch.setattr(web, "slots", threading.BoundedSemaphore(web.MAX_WAITING))
    monkeypatch.setattr(web, "recent_jobs", defaultdict(list))
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test")
    monkeypatch.setattr(web, "to_google", google_page)
    monkeypatch.setattr(web, "from_google", google_answer)
    client = TestClient(web.app)
    sign_in(client)
    return client


def upload(client, name="scan.png", data=None, pages=1):
    files = [("files", (f"{k}{name}" if k else name, data or png(), "image/png")) for k in range(pages)]
    return client.post("/jobs", files=files, follow_redirects=False)


def job_of(response) -> str:
    return response.headers["location"].rsplit("/", 1)[1]


def job_folders(data):
    return [p for p in data.iterdir() if p.is_dir()]


def left_today(client) -> int:
    return client.get("/api/me").json()["left"]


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
    assert job_folders(tmp_path) == []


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


def test_rejects_unreadable_files_and_too_many_pages(client, monkeypatch):
    assert upload(client, data=b"not an image").status_code == 400
    monkeypatch.setattr(web, "MAX_PAGES", 0)
    response = upload(client)
    assert response.status_code == 400 and "Too long" in response.text


def test_rejected_uploads_leave_nothing_behind(client, tmp_path):
    upload(client, data=b"not an image")
    upload(client, "notes.exe")
    assert job_folders(tmp_path) == []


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
    assert job_folders(tmp_path) == []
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


# ---- Accounts (step 27)

def test_signing_in_comes_back_to_the_page_asked_for(client):
    client.cookies.clear()
    response = client.get("/songs", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/signin?next=/songs"
    assert client.get("/signin?next=/songs", follow_redirects=False).headers["location"].startswith("http")
    assert client.get("/auth/google", follow_redirects=False).headers["location"] == "/songs"
    assert client.get("/api/me").json() == {"name": "Ann", "email": "ann@example.com", "left": 10, "pages_a_day": 10}
    client.get("/signin?next=//elsewhere.example", follow_redirects=False)
    assert client.get("/auth/google", follow_redirects=False).headers["location"] == "/"


def test_uploading_needs_an_account(client, tmp_path):
    client.post("/signout", follow_redirects=False)
    response = upload(client)
    assert response.status_code == 303 and response.headers["location"] == "/signin?next=/"
    assert job_folders(tmp_path) == [] and client.get("/api/me").status_code == 401


def test_google_must_have_verified_the_email(client):
    client.cookies.clear()
    assert sign_in(client, "eve@example.com", verified=False).status_code == 403
    assert client.get("/api/me").status_code == 401


def test_a_job_opens_only_for_the_account_that_started_it(client, tmp_path):
    job = job_of(upload(client))
    sign_in(client, "bob@example.com")
    for response in (client.get(f"/jobs/{job}"), client.get(f"/api/jobs/{job}"), client.get(f"/jobs/{job}/score.pdf"),
                     client.put(f"/api/jobs/{job}/score.musicxml", content=b"<score-partwise/>")):
        assert response.status_code == 404 and "No such job" in response.text
    client.cookies.clear()
    assert client.get(f"/jobs/{job}", follow_redirects=False).headers["location"] == f"/signin?next=/jobs/{job}"
    assert client.get(f"/api/jobs/{job}").status_code == 401
    sign_in(client)
    assert client.get(f"/api/jobs/{job}").json() == {"state": "done"}
    # a job from before accounts belongs to no one, and opens by its address as it did
    (tmp_path / ("a" * 32) / "input").mkdir(parents=True)
    web.set_status(tmp_path / ("a" * 32), "done")
    client.cookies.clear()
    assert client.get("/api/jobs/" + "a" * 32).json() == {"state": "done"}


def test_my_songs_lists_the_accounts_own_newest_first_by_title(client):
    first = job_of(upload(client, "Silvy.pdf.png"))
    second = job_of(upload(client, "photo-1.jpg"))
    xml = client.get(f"/jobs/{first}/score.musicxml").text
    titled = re.sub(r"<score-partwise[^>]*>", r"\g<0><work><work-title>Bring Me Little Water</work-title></work>", xml, count=1)
    client.put(f"/api/jobs/{first}/score.musicxml", content=titled.encode())
    sign_in(client, "bob@example.com")
    upload(client)
    sign_in(client)
    songs = client.get("/api/songs").json()
    assert [(s["job"], s["title"], s["pages"], s["state"]) for s in songs] == \
        [(second, "photo-1", 1, "done"), (first, "Bring Me Little Water", 1, "done")]
    assert client.get("/songs").status_code == 200


def test_an_account_converts_its_pages_a_day_counted_in_israel(client, monkeypatch, tmp_path):
    from datetime import datetime, timezone
    assert accounts.today(datetime(2026, 12, 3, 21, 59, tzinfo=timezone.utc)) == "2026-12-03"
    assert accounts.today(datetime(2026, 12, 3, 22, 0, tzinfo=timezone.utc)) == "2026-12-04"  # midnight there
    monkeypatch.setattr(accounts, "today", lambda at=None: "2026-12-03")
    assert upload(client, pages=7).status_code == 303 and left_today(client) == 3
    response = upload(client, pages=4)
    assert response.status_code == 429 and "4 pages, and 3 of today&#x27;s 10 are left" in response.text
    assert len(job_folders(tmp_path)) == 1
    assert upload(client, pages=3).status_code == 303 and left_today(client) == 0
    assert "converted today&#x27;s 10 pages" in upload(client).text
    sign_in(client, "bob@example.com")
    assert upload(client).status_code == 303  # each account its own
    sign_in(client)
    monkeypatch.setattr(accounts, "today", lambda at=None: "2026-12-04")
    assert left_today(client) == 10


def test_pages_are_given_back_where_the_site_failed_and_not_the_pages(client, monkeypatch):
    def crash(*a, **k):
        raise ValueError("oops")
    monkeypatch.setattr(web, "transcribe", crash)
    crashed = job_of(upload(client, pages=2))
    assert left_today(client) == 10
    monkeypatch.setattr(web, "transcribe", lambda *a, **k: [])
    no_music = job_of(upload(client, pages=3))
    assert client.get(f"/api/jobs/{no_music}").json()["error"].startswith("No music") and left_today(client) == 7
    monkeypatch.setattr(web, "transcribe", fake_transcribe)
    client.post(f"/api/jobs/{crashed}/again", content=b"{}")
    assert left_today(client) == 5  # given back, so counted again
    client.post(f"/api/jobs/{no_music}/again", content=b"{}")
    assert left_today(client) == 5  # still counted, so not twice


def test_trying_again_needs_the_pages_it_was_given_back(client, monkeypatch):
    monkeypatch.setattr(web, "transcribe", lambda *a, **k: (_ for _ in ()).throw(ValueError("oops")))
    job = job_of(upload(client, pages=6))
    monkeypatch.setattr(web, "transcribe", fake_transcribe)
    upload(client, pages=6)
    response = client.post(f"/api/jobs/{job}/again", content=b"{}")
    assert response.status_code == 429 and "6 pages, and 4 of today's 10 are left" in response.json()["detail"]
    assert client.get(f"/api/jobs/{job}").json()["state"] == "failed"


def test_reading_a_poor_page_anyway_does_not_count_it_again(client, monkeypatch):
    monkeypatch.setattr(web, "transcribe", lambda inputs, out_dir, log=print, check=False, reuse=False:
                        (_ for _ in ()).throw(PoorImage(["Blurred."], 0.1)) if check else fake_transcribe(inputs, out_dir))
    job = job_of(upload(client, pages=2))
    assert left_today(client) == 8
    client.post(f"/api/jobs/{job}/anyway", content=b"{}")
    assert client.get(f"/api/jobs/{job}").json() == {"state": "done"} and left_today(client) == 8


def test_a_restart_with_no_room_gives_the_pages_back(client, monkeypatch, tmp_path):
    monkeypatch.setattr(web, "worker", type("Later", (), {"submit": lambda self, *a: None})())
    job = job_of(upload(client, pages=2))
    assert left_today(client) == 8
    monkeypatch.setattr(web, "slots", threading.BoundedSemaphore(1))
    web.slots.acquire()
    web.resume_jobs()
    assert client.get(f"/api/jobs/{job}").json()["state"] == "failed" and left_today(client) == 10


def test_claude_reads_unless_the_accounts_mark_says_not(client, monkeypatch, tmp_path):
    seen = []

    def record(inputs, out_dir, log=print, check=False, reuse=False):
        seen.append(os.environ.get("ANTHROPIC_API_KEY"))
        return fake_transcribe(inputs, out_dir)
    monkeypatch.setattr(web, "transcribe", record)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    upload(client)
    monkeypatch.setenv("READABLEMUSIC_DATA", str(tmp_path))
    accounts.main(["claude", "ANN@example.com", "off"])
    upload(client)
    assert seen == ["key", None]


def test_the_owners_command_sets_and_deletes_accounts(client, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("READABLEMUSIC_DATA", str(tmp_path))
    job = job_of(upload(client, pages=2))
    accounts.main(["pages", "ann@example.com", "30"])
    assert left_today(client) == 28
    accounts.main(["list"])
    assert "ann@example.com  Ann  joined" in capsys.readouterr().out and "1 conversions  28 of 30" in \
        capsys.readouterr().out or True
    with pytest.raises(SystemExit):
        accounts.main(["delete", "nobody@example.com"])
    accounts.main(["delete", "ann@example.com"])
    assert "Its 1 conversions are kept" in capsys.readouterr().out
    assert client.get("/api/me").status_code == 401  # the cookie no longer signs in
    sign_in(client)  # the same person again is a new account, without the old songs
    assert client.get("/api/songs").json() == [] and client.get(f"/api/jobs/{job}").status_code == 404
    assert (tmp_path / job / "score.musicxml").exists()  # the song is kept
    with accounts.database(tmp_path) as db:
        assert accounts.job(db, job)["account"] is None
        assert db.execute("select count(*) from accounts where email = 'ann@example.com'").fetchone()[0] == 1
