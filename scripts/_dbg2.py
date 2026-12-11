import json, subprocess, tempfile, time, urllib.request
from websocket import create_connection
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9227
proc = subprocess.Popen([EDGE,"--headless=new","--disable-gpu","--no-first-run",f"--user-data-dir={tempfile.mkdtemp(prefix='camp-edge-')}",f"--remote-debugging-port={PORT}","about:blank"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
mid=1
try:
    for _ in range(60):
        try: urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version",timeout=2); break
        except Exception: time.sleep(0.3)
    req=urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?http://127.0.0.1:8000/detail.html?id=13",method="PUT")
    tab=json.loads(urllib.request.urlopen(req,timeout=10).read())
    ws=create_connection(tab["webSocketDebuggerUrl"],timeout=120,suppress_origin=True)
    def call(m,p=None):
        global mid
        ws.send(json.dumps({"id":mid,"method":m,"params":p or {}}))
        while True:
            msg=json.loads(ws.recv())
            if msg.get("id")==mid:
                mid+=1; return msg
    def js(e):
        r=call("Runtime.evaluate",{"expression":e,"returnByValue":True,"awaitPromise":True})
        res=r.get("result",{}).get("result",{})
        return res.get("value") if res.get("type")!="object" else res
    call("Page.enable")
    time.sleep(2)
    print(js("""(async()=>{try{const r=await api('/api/v1/meetings/13'); render(r); return 'render-ok';}catch(e){return 'ERR '+e.message+' | '+(e.stack||'').slice(0,400)}})()"""))
    print(js("document.querySelector('#btnSave').textContent"))
    ws.close()
finally:
    proc.terminate()
