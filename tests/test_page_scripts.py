"""Regression checks for the page scripts."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1] / "minibooru"
BASE = (ROOT / "templates/base.html").read_text(encoding="utf-8")
NEWS = (ROOT / "static/news.js").read_text(encoding="utf-8")
EDITOR = (ROOT / "templates/_bgeditor.html").read_text(encoding="utf-8")


def test_theme_reads_latest_settings():
    assert "function read(){try{return JSON.parse(localStorage.getItem(KEY)||'{}')" in BASE
    for method in ("set(k,v)", "load(colors,dim)", "reset()"):
        assert method + "{st=read();" in BASE
    assert "window.addEventListener('storage',e=>{if(e.key===KEY){st=read();apply()}" in BASE


def test_suggestions_close_on_every_input():
    assert "inp.addEventListener('input',()=>{close();const w=word()" in BASE


def test_phone_menu_pauses_seen():
    check = NEWS.split("function check() {", 1)[1].split("const top =", 1)[0]
    assert "head.classList.contains('menu-open')) { since.clear(); return; }" in check


def test_open_bell_refreshes_only_for_new_runs():
    assert "const fresh = told && r.runs.some(x => !told.has(x.id));" in NEWS
    assert NEWS.index("told = new Set") < NEWS.index("if (fresh && box) { close(); return open(); }")
    assert "if (late && !box) toast(late);" in NEWS


def test_stale_news_is_retried_after_seen():
    assert NEWS.index("const gen = generation;") < NEWS.index("fetch('/news')")
    assert NEWS.index("if (gen !== generation) return look();") < NEWS.index("data = r;")
    assert "generation++;" in NEWS.split("fetch('/news/seen'", 1)[1].split("bell.onclick", 1)[0]
    assert "generation++;" in NEWS.split("fetch('/new/seen'", 1)[1].split("catch (e)", 1)[0]


def test_background_save_waits_for_picture():
    assert """role="alert" hidden>This picture can't be opened.""" in EDITOR
    opened = EDITOR.split("open(src,o){", 1)[1]
    assert opened.index("$('bged-ok').disabled=true;$('bged-error').hidden=true") < opened.index("img.src=src")
    assert "img.onload=()=>{forSlot();$('bged-ok').disabled=false}" in opened
    assert "img.onerror=()=>{$('bged-error').hidden=false;$('bged-ok').disabled=true}" in opened


def test_fixed_crop_minimum_preserves_ratio():
    assert "if(q){w=Math.min(W,H*q,Math.max(MIN,MIN*q,Math.min(w,h*q)));h=w/q}" in EDITOR


def test_background_url_revoked_once_on_dialog_close():
    assert "if(opts.revoke)dlg.addEventListener('close',()=>URL.revokeObjectURL(src),{once:true})" in EDITOR
    assert EDITOR.count("URL.revokeObjectURL(") == 1
