"""Web app: upload a scan, wait, correct the lyrics in the browser, download. Where the scan
looks too poor to read well, the job stops first and asks for a better one, or to go on.
Where READABLEMUSIC_CODE is set, Claude reads only the jobs of those who give that code, as
the key's owner pays for its reading.

Run with `uv run readablemusic-web` and open http://127.0.0.1:8000.
"""

import asyncio
import hmac
import html
import json
import multiprocessing
import os
import re
import shutil
import threading
import time
import traceback
import uuid
from collections import defaultdict
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from xml.etree.ElementTree import ParseError
from xml.etree.ElementTree import parse as parse_xml

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from ..audiveris import AudiverisError
from ..engrave import line_breaks, to_pdf
from ..musicxml import CLEFS
from ..pages import page_count
from ..pipeline import PoorImage, transcribe
from ..progress import Step
from ..reread import reread
from ..staves import restaff

STATIC = Path(__file__).parent / "static"
DATA = Path(os.environ.get("READABLEMUSIC_DATA", "work/web"))  # a Railway volume on the site; nothing is deleted
MIN_FREE_BYTES = 500_000_000  # less free on DATA turns new uploads away, before a job fails for room
MAX_UPLOAD_BYTES = 50_000_000
MAX_SCORE_BYTES = 20_000_000
MAX_PAGES = 30
MAX_WAITING = 5  # jobs queued or running; further uploads are turned away
JOBS_PER_HOUR = 10  # from one address
SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
JOB_ID = re.compile(r"[0-9a-f]{32}")
CODE = os.environ.get("READABLEMUSIC_CODE", "")
CLAUDE = "claude"  # in a job's folder where Claude may read it
ANYWAY = "read anyway"  # in a job's folder where its user chose to read pages the check found poor

app = FastAPI(title="ReadableMusic")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
worker = ThreadPoolExecutor(max_workers=1)  # Audiveris uses all cores; one job at a time
slots = threading.BoundedSemaphore(MAX_WAITING)
recent_jobs: dict[str, list[float]] = defaultdict(list)
answering = threading.Lock()  # one answer to a stopped job
engraving = asyncio.Semaphore(1)  # a large score takes much memory and CPU


def error_response(request: Request, status: int, detail: str):
    if not request.url.path.startswith(("/api/", "/static/")):
        # the upload is a plain form post and a job's address is opened in the browser, so
        # the browser shows this as a page
        page = '<meta name="viewport" content="width=device-width, initial-scale=1">' \
               '<link rel="stylesheet" href="/static/style.css"><main class="narrow"><h1>ReadableMusic</h1>' \
               f'<p>{html.escape(detail)}</p><p><a class="button primary" href="/">Upload pages</a></p></main>'
        return HTMLResponse(page, status)
    return JSONResponse({"detail": detail}, status)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return error_response(request, exc.status_code, str(exc.detail))


@app.middleware("http")
async def limit_body(request: Request, call_next):
    """Turn big uploads away before parsing them, which writes the whole body to temporary files."""
    if request.method in ("POST", "PUT"):
        length = request.headers.get("content-length", "")
        if not length.isdigit():
            return error_response(request, 411, "The upload must state its length")
        if int(length) > MAX_UPLOAD_BYTES + 1_000_000:  # room for the multipart headers
            return error_response(request, 413, "Upload too large (50 MB at most)")
    return await call_next(request)


def job_dir(job: str) -> Path:
    if not JOB_ID.fullmatch(job) or not (DATA / job).is_dir():
        raise HTTPException(404, "No such job. Check the address: each conversion has its own.")
    return DATA / job


def set_status(folder: Path, state: str, **extra) -> None:
    tmp = folder / "status.tmp"
    tmp.write_text(json.dumps({"state": state, **extra}), encoding="utf-8")
    tmp.replace(folder / "status.json")


def isolated(fn, *args):
    """Run fn in a new process: running out of memory then costs one job and not the whole
    server, and the server holds on to none of the job's memory afterwards."""
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
        return pool.submit(fn, *args).result()


def convert(folder: Path, inputs: list[Path], check: bool, claude: bool, again: bool = False) -> None:
    """The conversion's own result is kept as converted.musicxml, and score.musicxml is the
    score as last saved. Run again after a restart, it is given the answers Claude gave it."""
    if not claude:
        os.environ.pop("ANTHROPIC_API_KEY", None)  # in the job's own process

    def log(message) -> None:  # the steps, for the job's page
        if isinstance(message, Step):
            set_status(folder, "running", step=message.what, why=message.why)
    results = transcribe(inputs, folder, log=log, check=check, reuse=again)
    if not results:
        raise RuntimeError("No music was recognised on these pages.")
    results[0].replace(folder / "converted.musicxml")
    shutil.copy(folder / "converted.musicxml", folder / "score.musicxml")
    log(Step("Printing the PDF", "Verovio engraves the finished score, ready to print or to correct here."))
    to_pdf(folder / "score.musicxml", folder / "score.pdf")


def run_job(folder: Path, inputs: list[Path], check: bool = True, again: bool = False) -> None:
    """Convert; the upload and the run are kept (its log, Audiveris's reading, Claude's
    answers), but for the page images, which the upload makes again for free."""
    set_status(folder, "running")
    start = time.time()
    try:
        isolated(convert, folder, inputs, check, (folder / CLAUDE).exists(), again)
        set_status(folder, "done")
        print(f"Job {folder.name} done in {time.time() - start:.0f} s", flush=True)
    except PoorImage as e:  # the input stays for an answer
        set_status(folder, "poor", problems=e.problems, cost=e.cost)
        print(f"Job {folder.name} stopped in {time.time() - start:.0f} s: {' '.join(e.problems)}", flush=True)
    except Exception as e:
        traceback.print_exc()
        (folder / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        # Other exceptions' messages can hold server paths; their names say where it failed.
        if isinstance(e, AudiverisError):
            error = "Audiveris, which recognises the music, could not read these pages."
        elif isinstance(e, BrokenExecutor):
            error = "The server ran out of memory. Fewer pages at a time may help."
        else:
            error = str(e) if type(e) is RuntimeError else f"Recognition failed ({type(e).__name__})."
        set_status(folder, "failed", error=error, check=check)
    finally:
        for image in (folder / "work").glob("*.tif"):
            image.unlink(missing_ok=True)
        slots.release()


def resume_jobs() -> None:
    """Queue again, in the order they came, the jobs a restart or redeploy stopped; their
    answers from Claude are used again, so that a restart does not pay for them twice."""
    stopped = []
    for folder in DATA.iterdir() if DATA.is_dir() else []:
        try:
            state = json.loads((folder / "status.json").read_text(encoding="utf-8"))["state"]
        except (OSError, ValueError, KeyError):
            continue
        if state in ("queued", "running") and (folder / "input").is_dir():
            stopped.append(folder)
    for folder in sorted(stopped, key=lambda f: (f / "input").stat().st_mtime):
        check = not (folder / ANYWAY).exists()
        if not slots.acquire(blocking=False):
            set_status(folder, "failed", error="The site restarted while this conversion waited. Please try again.",
                       check=check)
            continue
        set_status(folder, "queued")
        print(f"Job {folder.name} queued again after a restart", flush=True)
        worker.submit(run_job, folder, sorted((folder / "input").iterdir()), check, True)


def storage_full() -> bool:
    DATA.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(DATA).free
    if free < MIN_FREE_BYTES:
        print(f"Storage nearly full: {free // 1_000_000} MB free; uploads are turned away", flush=True)
    return free < MIN_FREE_BYTES


def client_address(request: Request) -> str:
    # Railway's edge overwrites this header with the address it saw, so clients cannot forge it.
    return request.headers.get("x-real-ip") or request.client.host


def too_many_jobs(address: str) -> bool:
    hour_ago = time.time() - 3600
    recent_jobs[address] = [t for t in recent_jobs[address] if t > hour_ago]
    return len(recent_jobs[address]) >= JOBS_PER_HOUR


async def save_uploads(files: list[UploadFile], folder: Path) -> list[Path]:
    inputs, total = [], 0
    for k, upload in enumerate(files):
        suffix = Path(upload.filename or "").suffix.lower()
        if suffix not in SUFFIXES:
            raise HTTPException(400, f"Unsupported file type: {upload.filename}")
        data = await upload.read()
        total += len(data)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Upload too large (50 MB at most)")
        path = folder / f"page-{k:03}{suffix}"
        path.write_bytes(data)
        inputs.append(path)
    if not inputs:
        raise HTTPException(400, "No files uploaded")
    try:
        pages = sum([await run_in_threadpool(page_count, path) for path in inputs])
    except Exception:  # the PDF and image libraries raise many kinds
        raise HTTPException(400, "Could not read these files. Are they unprotected PDFs or images?")
    if pages > MAX_PAGES:
        raise HTTPException(400, f"Too long: {pages} pages ({MAX_PAGES} at most)")
    return inputs


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/privacy")
def privacy():
    return FileResponse(STATIC / "privacy.html")


@app.post("/jobs")
async def create_job(files: list[UploadFile], request: Request, code: str = Form("")):
    address = client_address(request)
    if too_many_jobs(address):
        raise HTTPException(429, f"At most {JOBS_PER_HOUR} conversions an hour; please try again later.")
    if storage_full():
        raise HTTPException(507, "The site's storage is nearly full, so no new conversion can start. "
                                 "Please try again later.")
    claude = not CODE or hmac.compare_digest(code.encode(), CODE.encode())
    if code and not claude:
        recent_jobs[address].append(time.time())  # a guess counts as a conversion
        raise HTTPException(403, "Wrong access code")
    job = uuid.uuid4().hex
    folder = DATA / job
    (folder / "input").mkdir(parents=True)
    if claude:
        (folder / CLAUDE).touch()
    try:
        inputs = await save_uploads(files, folder / "input")
    except HTTPException:
        shutil.rmtree(folder)
        raise
    if not slots.acquire(blocking=False):
        shutil.rmtree(folder)
        raise HTTPException(503, "The server is busy; please try again in a few minutes.")
    recent_jobs[address].append(time.time())
    set_status(folder, "queued")
    worker.submit(run_job, folder, inputs)
    return RedirectResponse(f"/jobs/{job}", status_code=303)


@app.get("/jobs/{job}")
def job_page(job: str):
    job_dir(job)
    return FileResponse(STATIC / "job.html")


@app.get("/api/jobs/{job}")
def job_status(job: str):
    return json.loads((job_dir(job) / "status.json").read_text(encoding="utf-8"))


def requeue(folder: Path, state: str) -> dict:
    """Queue again the job in folder, which waits in state; its status before."""
    with answering:
        status = json.loads((folder / "status.json").read_text(encoding="utf-8"))
        if status["state"] != state or not (folder / "input").is_dir():
            raise HTTPException(409, "This conversion is not waiting for an answer")
        if not slots.acquire(blocking=False):
            raise HTTPException(503, "The server is busy; please try again in a few minutes.")
        set_status(folder, "queued")
    return status


@app.post("/api/jobs/{job}/anyway")
def read_anyway(job: str):
    """Convert the pages of a job stopped as too poor to read well, as they are."""
    folder = job_dir(job)
    requeue(folder, "poor")
    (folder / ANYWAY).touch()  # the choice, for a restart and for whoever studies the job
    worker.submit(run_job, folder, sorted((folder / "input").iterdir()), False)
    return {"queued": True}


@app.post("/api/jobs/{job}/again")
def try_again(job: str, request: Request):
    """Convert the pages of a failed job once more, as it was asked to; it counts as a conversion."""
    folder = job_dir(job)
    address = client_address(request)
    if too_many_jobs(address):
        raise HTTPException(429, f"At most {JOBS_PER_HOUR} conversions an hour; please try again later.")
    status = requeue(folder, "failed")
    recent_jobs[address].append(time.time())
    worker.submit(run_job, folder, sorted((folder / "input").iterdir()), status.get("check", True))
    return {"queued": True}


def download_name(folder: Path) -> str:
    """The name a job's files are saved under: the score's title, as last saved, made safe
    for a file name ("Lida Rose / Will I Ever Tell You" -> "Lida Rose - Will I Ever Tell
    You"), so that a second song is not "score (1).pdf"; "score" where there is none."""
    try:
        title = parse_xml(folder / "score.musicxml").findtext("work/work-title") or ""
    except (OSError, ParseError):
        title = ""
    title = re.sub(r'[<>"?*\x00-\x1f]', "", re.sub(r"[\\/:|]", " - ", title))
    return " ".join(title.split()).strip(" .-")[:100].rstrip(" .-") or "score"


@app.get("/jobs/{job}/score.{ext}")
def download(job: str, ext: str):
    if ext not in ("musicxml", "pdf"):
        raise HTTPException(404)
    path = job_dir(job) / f"score.{ext}"
    if not path.is_file():
        raise HTTPException(404, "Not ready")
    media = "application/pdf" if ext == "pdf" else "application/vnd.recordare.musicxml+xml"
    return FileResponse(path, media_type=media, filename=f"{download_name(path.parent)}.{ext}")


@app.put("/api/jobs/{job}/score.musicxml")
async def save_score(job: str, request: Request):
    """Store the lyrics-corrected MusicXML from the browser and engrave a new PDF."""
    folder = job_dir(job)
    data = await request.body()
    if len(data) > MAX_SCORE_BYTES or b"<score-partwise" not in data[:2000]:
        raise HTTPException(400, "Not a MusicXML score")
    tmp = folder / "edited.musicxml"

    def engrave() -> None:  # the file keeps the PDF's lines, which edits may have moved
        tmp.write_text(line_breaks(data.decode("utf-8")), encoding="utf-8")
        to_pdf(tmp, folder / "edited.pdf")
    async with engraving:  # also keeps two saves of one job from taking the same version number
        try:
            await run_in_threadpool(engrave)
        except (ValueError, ParseError) as e:
            raise HTTPException(400, str(e))
        tmp.replace(folder / "score.musicxml")
        (folder / "edited.pdf").replace(folder / "score.pdf")
        keep_version(folder)
    return {"saved": True}


def keep_version(folder: Path) -> None:
    """Every score saved is kept, numbered, with the time it was saved: set against
    converted.musicxml, the users' corrections show where the conversion misses."""
    versions = folder / "versions"
    versions.mkdir(exist_ok=True)
    number = len(list(versions.glob("*.musicxml"))) + 1
    stamp = time.strftime("%Y-%m-%d %H.%M.%S", time.gmtime())
    shutil.copy(folder / "score.musicxml", versions / f"{number:03} {stamp} UTC.musicxml")


@app.post("/api/jobs/{job}/reread")
async def reread_score(job: str, request: Request):
    """Return the browser's score read again under the clefs, key and time signature chosen:
    {"score": MusicXML, "clefs": {part id: clef name}, "fifths": int or null, "time": "3/8" or null}."""
    job_dir(job)
    try:
        choice = await request.json()
        score, clefs = choice["score"], choice.get("clefs") or {}
        fifths, time_signature = choice.get("fifths"), choice.get("time") or None
        if (not isinstance(score, str) or len(score) > MAX_SCORE_BYTES or not isinstance(clefs, dict)
                or any(c not in CLEFS for c in clefs.values()) or not isinstance(fifths, (int, type(None)))
                or not isinstance(time_signature, (str, type(None)))):
            raise ValueError("Bad choice")
        xml = await run_in_threadpool(reread, score, clefs, fifths, time_signature)
    except (ValueError, KeyError, TypeError, ParseError) as e:
        raise HTTPException(400, f"Could not read the score again: {e}")
    return Response(xml, media_type="application/vnd.recordare.musicxml+xml")


@app.post("/api/jobs/{job}/staves")
async def restaff_score(job: str, request: Request):
    """Return the browser's score with its voices on the number of staves chosen:
    {"score": MusicXML, "staves": int}."""
    job_dir(job)
    try:
        choice = await request.json()
        score, count = choice["score"], choice["staves"]
        if not isinstance(score, str) or len(score) > MAX_SCORE_BYTES or not isinstance(count, int):
            raise ValueError("Bad choice")
        async with engraving:
            xml = await run_in_threadpool(lambda: line_breaks(restaff(score, count)))
    except (ValueError, KeyError, TypeError, ParseError) as e:
        raise HTTPException(400, f"Could not change the staves: {e}")
    return Response(xml, media_type="application/vnd.recordare.musicxml+xml")


def main() -> None:
    import uvicorn
    resume_jobs()
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")))
