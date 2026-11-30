"""Actual Chromium UI test against a local fake booking website, never Galaxy."""
import asyncio,json,os,shutil,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
import pytest
from app.browser import BrowserBackend

HTML='''<!doctype html><html><body>
<select id="service"><option value="builder">Builder</option></select>
<select id="tech"><option value="gigi">Gigi</option></select>
<input type="date" id="day"><button id="load">Check</button>
<div id="ready" hidden><div id="slots"></div></div><p id="selected"></p>
<input id="name"><input id="phone"><button id="book">Book</button>
<div id="success" hidden><p id="reference"></p><p id="ss"></p><p id="st"></p><p id="sd"></p><p id="sh"></p></div>
<script>
const $=id=>document.getElementById(id); let selected='';
$('load').onclick=async()=>{ const r=await fetch('/slots'); const times=await r.json(); const ready=$('ready');
ready.dataset.service=$('service').value; ready.dataset.technician=$('tech').value; ready.dataset.date=$('day').value;
$('slots').replaceChildren(); for(const time of times){const b=document.createElement('button');b.textContent=time;b.dataset.time=time;b.onclick=()=>{selected=time;$('selected').textContent=time;};$('slots').append(b);} ready.hidden=false;};
$('book').onclick=async()=>{const data={service:$('service').value,technician:$('tech').value,date:$('day').value,time:selected,name:$('name').value,phone:$('phone').value};
const r=await fetch('/book',{method:'POST',body:JSON.stringify(data)});if(!r.ok)return;const v=await r.json();$('reference').textContent=v.reference;$('ss').textContent=data.service;$('st').textContent=data.technician;$('sd').textContent=data.date;$('sh').textContent=v.mismatch?'00:00':data.time;$('success').hidden=false;};
</script></body></html>'''

@pytest.fixture
def fake_site():
    state={'times':['11:00','12:00'],'writes':0,'mismatch':False}
    class Handler(BaseHTTPRequestHandler):
        def reply(self,status,data,ctype):
            self.send_response(status);self.send_header('Content-Type',ctype);self.end_headers();self.wfile.write(data)
        def do_GET(self):
            if self.path=='/': self.reply(200,HTML.encode(),'text/html')
            elif self.path=='/slots': self.reply(200,json.dumps(state['times']).encode(),'application/json')
            else: self.reply(404,b'','text/plain')
        def do_POST(self):
            data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if self.path!='/book' or data['time'] not in state['times']: self.reply(409,b'{}','application/json');return
            state['times'].remove(data['time']);state['writes']+=1
            self.reply(200,json.dumps({'reference':'LOCAL-123','mismatch':state['mismatch']}).encode(),'application/json')
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    url=f'http://127.0.0.1:{server.server_port}'
    profile={'approved':True,'fixture':True,'url':url+'/', 'allowed_origins':[url], 'services':{'builder-gel':'builder'},'technicians':{'gigi':'gigi'},
             'selectors':{'service':'#service','technician':'#tech','date':'#day','load_slots':'#load','slots_ready':'#ready','slots':'#slots button','slot_time_attribute':'data-time','selected_slot':'#selected','name':'#name','phone':'#phone','submit':'#book','success':'#success','success_reference':'#reference','success_service':'#ss','success_technician':'#st','success_date':'#sd','success_time':'#sh'}}
    try: yield profile,state
    finally:server.shutdown();server.server_close();thread.join()

def test_browser_read_only_and_book(fake_site):
    p,state=fake_site
    executable=os.getenv('BROWSER_EXECUTABLE') or shutil.which('chromium') or ''
    async def scenario():
        ro=BrowserBackend(p,live=False,executable=executable,allow_fixture=True)
        args=('builder-gel','gigi','2027-01-05')
        assert await ro.available(*args)==['11:00','12:00']
        assert (await ro.book(*args,'11:00','Demo','+12025550100'))['status']=='disabled' and state['writes']==0
        b=BrowserBackend(p,live=True,executable=executable,allow_fixture=True)
        result=await b.book(*args,'11:00','Demo','+12025550100')
        assert result=={'status':'confirmed','reference':'LOCAL-123','source':'fixture'} and state['writes']==1
        assert (await b.book(*args,'11:00','Demo','+12025550100'))['status']=='unavailable' and state['writes']==1
        state['mismatch']=True
        assert (await b.book(*args,'12:00','Demo','+12025550100'))['status']=='unknown' and state['writes']==2
    asyncio.run(scenario())

def test_fixture_blocked_by_default(fake_site):
    p,_=fake_site
    with pytest.raises(ValueError): BrowserBackend(p,live=True)
