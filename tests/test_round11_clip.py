"""The save window: files that couldn't be fetched are said, and two presses of the bookmark never mix two posts."""
import json
import shutil
import subprocess

import pytest

from test_clip import cl, jpg, save, scene  # noqa: F401
from minibooru import clip

DOM = r"""
const els={};function el(){const e={style:{setProperty(){}},hidden:true,disabled:false,textContent:'',value:'',children:[],
 appendChild(x){this.children.push(x)},append(x){this.textContent+=typeof x==='string'?x:''},addEventListener(){},click(){}};return e}
const listeners=[],sent=[];let closed=false;
const document={getElementById:i=>els[i]||(els[i]=el()),createElement:el};
const opener={closed:false,postMessage:m=>sent.push(m)};
const window={opener,addEventListener:(t,f)=>listeners.push(f),close(){closed=true}};
const URL={createObjectURL:()=>'blob:x'};const mbTime=x=>x;
const later=[];let setTimeout=f=>later.push(f);
const settle=()=>new Promise(r=>setImmediate(()=>setImmediate(()=>setImmediate(r))));
const say=async m=>{listeners.forEach(f=>f({source:opener,origin:'https://site.example',data:m}));await settle()};
let fetch;
"""


def popup(cl, scenario):
    """Runs the save window's own script in Node with a tiny stand-in for the page; returns what the scenario prints."""
    if not shutil.which("node"):
        pytest.skip("needs node")
    page = cl.get("/clip").text
    script = page[page.index("(function(){\nconst $=id=>"):]
    script = script[:script.index("</script>")]
    code = DOM + "(async()=>{" + scenario.replace("RUN", script) + "})()"
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_two_pages_at_once_keep_only_the_newest(cl):  # noqa: F811
    got = popup(cl, """
    const answers={};fetch=(u,o)=>new Promise(r=>answers[JSON.parse(o.body).url]=r);
    RUN
    say({type:'page',url:'https://site.example/1',html:'a'});say({type:'page',url:'https://site.example/2',html:'b'});
    const reply=n=>answers['https://site.example/'+n]({ok:true,json:async()=>({title:'post '+n,tags:[],media:['https://site.example/'+n+'.jpg'],posted:null,already:null})});
    reply(2);await settle();reply(1);await settle();   /* the first page's answer comes last */
    const title=els.ctitle.value,asked=sent.filter(m=>m.type==='fetch').map(m=>m.urls);
    await say({type:'file',i:0,url:'https://site.example/1.jpg',mime:'image/jpeg',buf:new ArrayBuffer(4)});
    await say({type:'done'});const early=els.csave.disabled;
    await say({type:'file',i:0,url:'https://site.example/2.jpg',mime:'image/jpeg',buf:new ArrayBuffer(4)});
    await say({type:'done'});
    console.log(JSON.stringify({title,asked,early,late:els.csave.disabled}));""")
    assert got == {"title": "post 2", "asked": [["https://site.example/2.jpg"]], "early": True, "late": False}


@pytest.mark.parametrize("problems", [0, 2])
def test_the_window_stays_open_when_files_are_missing(cl, problems):  # noqa: F811
    got = popup(cl, """
    fetch=async u=>({ok:true,json:async()=>u==='/clip/parse'?{title:'t',tags:[],media:['https://site.example/1.jpg'],posted:null,already:null}
      :{post_id:5,status:'new',files:1,notes:['could not download one file: x'],problems:%d}});
    globalThis.FormData=class{append(){}};
    RUN
    await say({type:'page',url:'https://site.example/1',html:'a'});
    await say({type:'file',i:0,url:'https://site.example/1.jpg',mime:'image/jpeg',buf:new ArrayBuffer(4)});await say({type:'done'});
    await els.csave.onclick();later.forEach(f=>f());
    console.log(JSON.stringify({closed,told:sent.filter(m=>m.state==='saved').map(m=>m.text)}));""" % problems)
    assert got == {"closed": not problems, "told": ["Saved ✓ post #5" + (", but 2 files missing" if problems else "")]}


def test_save_counts_what_could_not_be_downloaded(cl, monkeypatch):  # noqa: F811
    def fail(self, url, d):
        raise clip.scraper.ScrapeError("needs a login")
    monkeypatch.setattr(clip.scraper.Fetcher, "download", fail)
    a = scene(91)
    files = [("a.jpg", jpg(a), "image/jpeg"), ("small.jpg", jpg(a.resize((150, 100))), "image/jpeg")]
    meta = {"url": "https://site.example/post/91/", "title": "t", "tags": []}
    r = save(cl, files, {**meta, "missing": ["https://site.example/m/x.jpg"]}).json()
    assert r["problems"] == 1 and any("needs a login" in n for n in r["notes"])
    r = save(cl, files, {**meta, "url": "https://site.example/post/92/"}).json()
    assert r["problems"] == 0 and r["notes"]   # a skipped copy is a note, not a problem


def test_a_second_press_stops_the_first(cl):  # noqa: F811
    if not shutil.which("node"):
        pytest.skip("needs node")
    bml = cl.get("/clip/bookmarklet").text
    code = bml[bml.index("function mbClipRun(APP)"):bml.index("const APP=location.origin")]
    out = subprocess.run(["node", "-e", """
    let on=[];const w={sent:[],postMessage(m){this.sent.push(m)}};const location={href:'https://site.example/1'};
    const window={open:()=>w};const document={documentElement:{outerHTML:'x'}};
    const addEventListener=(t,f)=>on.push(f),removeEventListener=(t,f)=>{on=on.filter(x=>x!==f)};
    """ + code + """
    mbClipRun('https://app');location.href='https://site.example/2';mbClipRun('https://app');
    on.forEach(f=>f({source:w,origin:'https://app',data:{type:'ready'}}));console.log(JSON.stringify(w.sent.map(m=>m.url)));"""],
                         capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["https://site.example/2"]
