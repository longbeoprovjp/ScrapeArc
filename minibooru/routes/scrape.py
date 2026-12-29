"""Scraping: manual runs (resumed after a restart), run history, and watches (auto rescans)."""
import json
import re
import threading
import time
import uuid
from datetime import date

from fastapi import Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import core, scraper, watcher
from .helpers import read_stop, safe_next, watch_rows


def register(app, ctx):
    tpl, jobs, scheduler = ctx.tpl, ctx.jobs, ctx.scheduler

    def pending_resume(c):
        """Listing page of a run that a restart cut off and that will continue by itself (None if there is none)."""
        if watcher.current:
            return None
        try:
            return json.loads(core.get_setting(c, "unfinished_run") or "null")["page"]
        except (TypeError, KeyError, ValueError):
            return None

    def scrape_context(c):
        wid, jid = watcher.running_wid, watcher.current_jid
        cur_url, cur_stop = ((f"/watch/{wid}", f"/watches/{wid}/stop") if wid is not None
                             else (f"/scrape/{jid}", f"/scrape/{jid}/stop") if jid else (None, None))
        return {"runs": c.execute("SELECT * FROM scrape_runs ORDER BY id DESC LIMIT 100").fetchall(), "watches": watch_rows(c),
                "scheduler": scheduler, "current": watcher.current, "running_wid": wid,
                "current_url": cur_url, "current_stop": cur_stop,
                "current_for": scraper.fmt_duration(time.time() - watcher.started_at) if watcher.started_at else "",
                "resume_page": pending_resume(c)}

    @app.get("/scrape")
    def scrape_form(request: Request):
        with core.connect() as c:
            ctx = scrape_context(c)
        return tpl.TemplateResponse(request, "scrape.html", {"job": None, **ctx})

    @app.get("/scrape/watches")
    def scrape_watches_fragment(request: Request):
        with core.connect() as c:
            ctx = scrape_context(c)
        return tpl.TemplateResponse(request, "_watches.html", ctx)

    RESUME_KEY = "unfinished_run"     # a manual run that was going when the app stopped (restart, deploy, power cut)

    resuming = threading.Event()      # set while an unfinished run may still be continued by itself (resume_unfinished)
    RESUME_TRIES = 3                  # give up after this many restarts without getting past the same page

    def start_manual(spec: dict, resumed: dict | None = None) -> str:
        """Start a manual scrape from its settings (the Scrape form, or a saved unfinished run). Returns the job id.
        While it runs, its settings and current listing page are saved, so a restart can continue it."""
        if not watcher.scrape_lock.acquire(blocking=False):
            raise HTTPException(409, f"Busy: {watcher.current or 'a scrape'} is still running. Try again when it finishes (see the Scrape page).")
        try:
            if resuming.is_set() and resumed is None and not spec["single"]:   # it would overwrite the bookmark
                with core.connect() as c:
                    if core.get_setting(c, RESUME_KEY):
                        raise HTTPException(409, "A scrape that a restart cut off is about to continue by itself. Wait until it runs (see the Scrape page), then stop it if you don't want it.")
            return start_locked(spec, resumed)
        except BaseException:
            watcher.scrape_lock.release()
            raise

    def start_locked(spec: dict, resumed: dict | None) -> str:
        """start_manual's work, with scrape_lock held; the thread it starts releases the lock."""
        url, single = spec["url"], spec["single"]
        state = dict(resumed or {"spec": spec, "started": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "resumes": 0})
        state["page"] = spec["start_page"]
        state.setdefault("done", 0)
        stop_text = spec["stop_text"] + (f" · starting at listing page {spec['start_page']}" if spec["start_page"] > 1 else "")
        stop_event = threading.Event()
        opt = scraper.Options(keywords=spec["keywords"], limit=spec["limit"], card=spec["card"], title=spec["title"],
                              tag=spec["tag"], media=spec["media"], date=spec["date"], until=spec["until"],
                              cancel=stop_event, single=single, start_page=spec["start_page"],
                              start_url=(state.get("page_url") or "") if resumed is not None else "")
        jid = uuid.uuid4().hex[:8]
        job = jobs[jid] = {"url": url, "keywords": spec["keywords"] or ["(single post: no keyword filter)"],
                           "log": scraper.RunLog(watcher.MAX_LOG_LINES), "running": True, "stats": None,
                           "heading": "Scrape (resumed after a restart)" if resumed else "Scrape",
                           "stop_text": stop_text, "stop_url": f"/scrape/{jid}/stop", "cancel": stop_event}

        def save_state(value):
            with core.connect() as c:
                if value is None:
                    c.execute("DELETE FROM settings WHERE key=?", (RESUME_KEY,))
                else:
                    core.set_setting(c, RESUME_KEY, json.dumps(value))

        def log(line):
            job["log"].append(line)
            if not single and job["log"].page and (job["log"].page != state["page"] or
                                                   job["log"].page_url and job["log"].page_url != state.get("page_url")):
                state["page"] = job["log"].page
                state["page_url"] = job["log"].page_url
                try:
                    save_state(state)
                except Exception:
                    pass                  # a busy database only delays the bookmark of the page

        def on_import():                  # over all resumes, so a post limit counts this run's own posts only
            state["done"] += 1
            try:
                save_state(state)
            except Exception:
                pass

        if not single:
            opt.on_import = on_import

        def work():
            watcher.current, watcher.current_jid = f"manual scrape of {url}", jid
            watcher.started_at = job["log"].started
            try:
                if not single:
                    save_state(state)
                if resumed:
                    log(f"Resumed after a restart, from page {spec['start_page']}")
                with core.connect() as c:
                    run = scraper.scrape_single if single else scraper.scrape
                    job["stats"] = run(c, url, opt, log=log)
            except Exception as e:  # surface any failure in the page instead of dying silently
                job["log"].append(f"Failed: {e}")
            finally:
                # the run ended on its own (or was stopped): nothing to continue. A crash or restart never gets here.
                if not single:
                    try:
                        save_state(None)
                    except Exception:
                        pass
                job["log"].finished = time.time()
                job["running"] = False
                watcher.current = watcher.current_jid = watcher.started_at = None
                watcher.scrape_lock.release()

        threading.Thread(target=work, daemon=True).start()
        return jid

    def resume_unfinished(delay: float = 60.0, retry: float = 30.0):   # gives the network time to come back after a power cut
        """At start-up: continue a manual run that the last shutdown cut off, from the listing page it had reached."""
        with core.connect() as c:
            if not core.get_setting(c, RESUME_KEY):
                return                    # nothing to continue; a bookmark that appears from here on belongs to a new run
        time.sleep(delay)
        while True:
            with core.connect() as c:
                raw = core.get_setting(c, RESUME_KEY)
                if not raw:
                    return
                try:
                    state = json.loads(raw)
                    spec = dict(state["spec"])
                except (ValueError, KeyError, TypeError):
                    c.execute("DELETE FROM settings WHERE key=?", (RESUME_KEY,))
                    return
                page = max(1, int(state.get("page") or spec["start_page"]))
                tries = state.get("resumes", 0) + 1 if page == state.get("last_resume_page") else 1
                if tries > RESUME_TRIES:
                    c.execute("DELETE FROM settings WHERE key=?", (RESUME_KEY,))
                    print(f"Not resuming the unfinished scrape: it stopped at page {page} {RESUME_TRIES} times in a row.")
                    return
                if not spec["until"]:      # 'stop after N posts': only the ones still missing
                    if "done" not in state:
                        state["done"] = c.execute("SELECT COUNT(*) FROM posts WHERE created >= ?", (state["started"],)).fetchone()[0]
                    spec["limit"] -= state["done"]
                    if spec["limit"] <= 0:
                        c.execute("DELETE FROM settings WHERE key=?", (RESUME_KEY,))
                        return
            spec["start_page"] = page
            state.update(resumes=tries, last_resume_page=page)
            try:
                start_manual(spec, resumed=state)
                return
            except HTTPException as e:
                if e.status_code != 409:
                    raise
                time.sleep(retry)         # something else is scraping (an overdue rescan): wait for it

    @app.post("/scrape")
    def scrape_start(url: str = Form(...), keywords: str = Form(""),
                     limit: int = Form(20), stop_mode: str = Form("count"), until: str = Form(""),
                     card: str = Form(""), title: str = Form(""),
                     tag: str = Form(""), media: str = Form(""), date: str = Form(""), url_kind: str = Form("listing"),
                     start_page: int = Form(1)):
        single = url_kind == "single"
        kws = [k.strip() for k in re.split(r"[\n,]", keywords) if k.strip()]
        if not kws and not single:
            raise HTTPException(400, "enter at least one keyword")
        if not url.startswith(("http://", "https://")):
            raise HTTPException(400, "URL must start with http:// or https://")
        n, until_iso, stop_text = read_stop(stop_mode, limit, until) if not single else (1, "", "after this one post")
        spec = {"url": url, "keywords": kws, "single": single, "limit": n, "until": until_iso, "stop_text": stop_text,
                "card": card.strip(), "title": title.strip(), "tag": tag.strip(), "media": media.strip(), "date": date.strip(),
                "start_page": 1 if single else max(1, min(start_page, 1_000_000))}
        return RedirectResponse(f"/scrape/{start_manual(spec)}", 303)

    app.state.resume_unfinished, app.state.resuming = resume_unfinished, resuming   # (for the tests)

    def resume_at_start():
        try:
            resume_unfinished()
        finally:
            resuming.clear()

    if scheduler:
        resuming.set()
        threading.Thread(target=resume_at_start, daemon=True, name="minibooru-resume").start()

    @app.post("/scrape/{jid}/stop")
    def scrape_stop(jid: str, next: str = Form("")):
        job = jobs.get(jid)
        if not job:
            raise HTTPException(404, "that scrape is no longer running")
        job["cancel"].set()
        return RedirectResponse(safe_next(next, f"/scrape/{jid}") if next else f"/scrape/{jid}", 303)

    @app.post("/scrape-runs/bulk-delete")
    def run_bulk_delete(ids: list[int] = Form([])):
        with core.connect() as c:
            c.executemany("DELETE FROM scrape_runs WHERE id=?", [(i,) for i in ids])
        return RedirectResponse("/scrape", 303)

    @app.post("/scrape-runs/{rid}/delete")
    def run_delete(rid: int):
        with core.connect() as c:
            c.execute("DELETE FROM scrape_runs WHERE id=?", (rid,))
        return RedirectResponse("/scrape", 303)

    @app.post("/watches")
    def watch_add(url: str = Form(...), keywords: str = Form(...), max_posts: int = Form(20),
                  w_mode: str = Form("count"), w_until: str = Form(""),
                  interval_min: int = Form(60), card: str = Form(""), title: str = Form(""),
                  tag: str = Form(""), media: str = Form(""), date: str = Form("")):
        if not url.startswith(("http://", "https://")) or not keywords.strip():
            raise HTTPException(400, "need an http(s) URL and at least one keyword")
        n, until_iso, _ = read_stop(w_mode, max_posts, w_until)
        with core.connect() as c:
            c.execute("""INSERT INTO watches(url, keywords, max_posts, until, interval_min, card, title, tag, media, date, next_run)
                         VALUES (?,?,?,?,?,?,?,?,?,?,0)""",
                      (url.strip(), keywords.strip(), n if not until_iso else 20, until_iso,
                       max(15, interval_min), card.strip(), title.strip(), tag.strip(), media.strip(), date.strip()))
        return RedirectResponse("/scrape", 303)

    @app.post("/watches/{wid}/edit")
    def watch_edit(wid: int, max_posts: int = Form(20), w_mode: str = Form("count"), w_until: str = Form(""),
                   interval_min: int = Form(60)):
        n, until_iso, _ = read_stop(w_mode, max_posts, w_until)
        with core.connect() as c:
            c.execute("UPDATE watches SET max_posts=?, until=?, interval_min=?, next_run=MIN(next_run, ?) WHERE id=?",
                      (n if not until_iso else max(1, min(max_posts, 5000)), until_iso, max(15, interval_min),
                       time.time() + max(15, interval_min) * 60, wid))
        return RedirectResponse("/scrape", 303)

    @app.post("/watches/{wid}/{action}")
    def watch_action(wid: int, action: str):
        with core.connect() as c:
            if action == "toggle":
                c.execute("UPDATE watches SET enabled=1-enabled WHERE id=?", (wid,))
            elif action == "run":
                if watcher.running_wid == wid:
                    raise HTTPException(409, "This auto rescan is already running.")
                c.execute("UPDATE watches SET next_run=0, enabled=1 WHERE id=?", (wid,))
            elif action == "stop":       # stop the run in progress; the watch itself stays scheduled
                if watcher.running_wid == wid and watcher.cancel is not None:
                    watcher.cancel.set()
            elif action == "delete":
                if watcher.running_wid == wid and watcher.cancel is not None:
                    watcher.cancel.set()
                c.execute("DELETE FROM watches WHERE id=?", (wid,))
                watcher.logs.pop(wid, None)
            else:
                raise HTTPException(404)
        return RedirectResponse("/scrape", 303)

    @app.get("/watch/{wid}")
    def watch_log(request: Request, wid: int):
        with core.connect() as c:
            w = c.execute("SELECT * FROM watches WHERE id=?", (wid,)).fetchone()
        if not w:
            raise HTTPException(404, "that auto rescan no longer exists")
        running = watcher.running_wid == wid
        job = {"url": w["url"], "keywords": [k.strip() for k in w["keywords"].replace("\n", ",").split(",") if k.strip()],
               "log": watcher.logs.get(wid) or ["No log yet. The log of a run is kept until the server restarts."],
               "running": running, "heading": "Auto rescan", "stop_url": f"/watches/{wid}/stop" if running else None,
               "stop_text": (f"back to {scraper.describe_date(date.fromisoformat(w['until']))}" if w["until"]
                             else f"up to {w['max_posts']} new posts") + ", or at the first post already saved"}
        return tpl.TemplateResponse(request, "scrape.html", {"job": job})

    @app.get("/scrape/{jid}")
    def scrape_status(request: Request, jid: str):
        job = jobs.get(jid)
        if not job:
            raise HTTPException(404)
        return tpl.TemplateResponse(request, "scrape.html", {"job": job, "jid": jid})
