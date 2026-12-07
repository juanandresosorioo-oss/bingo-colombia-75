import time, json, random, secrets, socket, io, threading, os, sqlite3, logging
from functools import lru_cache
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from pathlib import Path
lock=threading.RLock()
DATA=Path(os.environ.get('BINGO_DATA',str(Path(__file__).with_name('data')))); DATA.mkdir(parents=True,exist_ok=True)
db=sqlite3.connect(DATA/'bingo.sqlite3',check_same_thread=False)
db.execute('PRAGMA journal_mode=WAL')
db.execute('CREATE TABLE IF NOT EXISTS rooms(code TEXT PRIMARY KEY, payload TEXT NOT NULL)')
rooms={code:json.loads(payload) for code,payload in db.execute('SELECT code,payload FROM rooms')}
def persist(code):
 with db: db.execute('INSERT OR REPLACE INTO rooms VALUES (?,?)',(code,json.dumps(rooms[code],ensure_ascii=False)))
@lru_cache(maxsize=256)
def qr_bytes(url):
 import qrcode
 b=io.BytesIO(); qrcode.make(url).save(b,format='PNG'); return b.getvalue()
class Server(ThreadingHTTPServer):
 request_queue_size=512
 daemon_threads=True
 def get_request(self):
  sock,addr=super().get_request();sock.settimeout(12);return sock,addr

def card():
 c=[random.sample(range(i*15+1,i*15+16),5) for i in range(5)]; return [0 if r==2 and j==2 else c[j][r] for r in range(5) for j in range(5)]
def patterns(mode):
 if mode=='x': return [[0,6,12,18,24,4,8,16,20]]
 if mode=='t': return [[0,1,2,3,4,7,12,17,22]]
 if mode=='full': return [list(range(25))]
 if mode=='corners': return [[0,4,20,24]]
 return [[r*5+j for j in range(5)] for r in range(5)]+[[r*5+j for r in range(5)] for j in range(5)]+[[0,6,12,18,24],[4,8,12,16,20]]
class H(BaseHTTPRequestHandler):
 def log_message(self,fmt,*args):
  if len(args)>1 and str(args[1]).startswith(('4','5')): logging.warning('%s %s',urlparse(self.path).path,args[1])
 def sendj(self,x,status=200): self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(json.dumps(x).encode())
 def do_GET(self):
  p=urlparse(self.path); q=parse_qs(p.query)
  if p.path=='/paisaje.svg':
   data=Path(__file__).with_name('paisaje.svg').read_bytes();self.send_response(200);self.send_header('Content-Type','image/svg+xml');self.send_header('Cache-Control','public, max-age=3600');self.end_headers();self.wfile.write(data);return
  if p.path=='/health': return self.sendj({'ok':True})
  if p.path=='/':
   self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(Path(__file__).with_name('index.html').read_bytes()); return
  if p.path.startswith('/voz/'):
   name=p.path.split('/')[-1]
   if name not in {str(n)+'.mp3' for n in range(1,76)} | {'bienvenida.mp3','ganador.mp3'}: return self.sendj({'error':'No encontrado'},404)
   f=Path(__file__).with_name('voz')/name
   if not f.is_file(): f=DATA/'voz'/name
   if not f.is_file(): return self.sendj({'error':'Voz no preparada'},404)
   data=f.read_bytes(); self.send_response(200); self.send_header('Content-Type','audio/mpeg'); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','public, max-age=86400'); self.end_headers(); self.wfile.write(data); return
  if p.path=='/qr':
   import qrcode
   url=q.get('url',[''])[0]
   if not url.startswith(('http://','https://')) or len(url)>512:return self.sendj({'error':'QR inválido'},400)
   b=qr_bytes(url); self.send_response(200); self.send_header('Content-Type','image/png'); self.send_header('Cache-Control','public, max-age=3600'); self.end_headers(); self.wfile.write(b); return
  if p.path=='/state':
   with lock:
    r=rooms.get(q.get('room',[''])[0]); token=q.get('token',[''])[0]
    if not r: return self.sendj({'error':'Sala no disponible'},404)
    host=token==r['host']; player=r['players'].get(token)
    if not host and not player:return self.sendj({'error':'Acceso inválido'},403)
    if player: player['seen']=time.time()
    payload={'started':r['started'],'pending':list(r['pending'].values()) if host else [],'locked':r['locked'],'archive':r['archive'],'theme':r['theme'],'auto':r['auto'],'presence':[time.time()-p['seen']<15 for p in r['players'].values()],'cards':player['cards'] if player else [],'drawn':r['drawn'],'mode':r['mode'],'count':len(r['players']),'players':[p['name'] for p in r['players'].values()],'winners':[w['name'] for w in r['winners']],'card':player['card'] if player else None,'round':r['round']}
   return self.sendj(payload)
  self.sendj({'error':'No encontrado'},404)
 def do_POST(self):
  try:
   size=int(self.headers.get('Content-Length','0'))
   if not 0<size<=8192:return self.sendj({'error':'Solicitud inválida'},400)
   d=json.loads(self.rfile.read(size)); action=self.path[1:]
   with lock:
    if action=='create':
     code=secrets.token_hex(3).upper()
     while code in rooms:code=secrets.token_hex(3).upper()
     token=secrets.token_urlsafe(24); rooms[code]={'host':token,'players':{},'drawn':[],'mode':'line','winners':[],'round':0,'started':False,'locked':False,'pending':{},'archive':[],'theme':'colombia','auto':False,'next':0}; persist(code); return self.sendj({'room':code,'token':token})
    code=d.get('room');r=rooms.get(code); token=d.get('token');
    if not r: return self.sendj({'error':'Sala no disponible'},404)
    if action=='join':
     if r['locked']:return self.sendj({'error':'Admisión cerrada'},403)
     if len(r['players'])>=300:return self.sendj({'error':'Sala llena'},400)
     token=secrets.token_urlsafe(24); c=card()
     while any(p['card']==c for p in r['players'].values()):c=card()
     cards=[c]
     r['players'][token]={'name':str(d.get('name','Jugador'))[:40], 'card':c,'cards':cards,'seen':time.time()}; persist(code); return self.sendj({'token':token})
    if action=='claim':
     p=r['players'].get(token)
     if not p:return self.sendj({'error':'Acceso inválido'},403)
     if not r['started']:return self.sendj({'error':'La partida aún no comienza'},400)
     c=p['card']; marked=set(d.get('marked',[])); valid=any(all(c[i]==0 or (c[i] in r['drawn'] and i in marked) for i in pat) for pat in patterns(r['mode']))
     if not valid:return self.sendj({'error':'Todavía no tienes bingo válido'},400)
     if not any(w['id']==token for w in r['winners']):r['winners'].append({'id':token,'name':p['name']});persist(code)
     return self.sendj({'ok':True})
    if token!=r['host']:return self.sendj({'error':'Solo organizador'},403)
    if action=='start':
     if r['started']:return self.sendj({'ok':True,'started':True})
     if d.get('mode') not in ['line','corners','full','x','t']:return self.sendj({'error':'Modalidad inválida'},400)
     r['mode']=d['mode'];r['started']=True;persist(code);return self.sendj({'ok':True,'started':True})
    elif action in ['draw','auto','reset'] and not r['started']:return self.sendj({'error':'Inicia la partida primero'},400)
    elif action=='lock':r['locked']=not r['locked']
    elif action=='theme':
     if d.get('theme') in ['colombia','navidad','cumple','fiesta']:r['theme']=d['theme']
    elif action=='auto':r['auto']=not r['auto'];r['next']=time.time()
    elif action=='draw':
     remaining=list(set(range(1,76))-set(r['drawn'])); n=d.get('number')
     if not remaining:return self.sendj({'error':'No quedan números'},400)
     if n is None:n=random.choice(remaining)
     if n not in remaining:return self.sendj({'error':'Número inválido o repetido'},400)
     r['drawn'].append(n)
    elif action=='reset':
     if d.get('mode') not in ['line','corners','full','x','t']:return self.sendj({'error':'Modalidad inválida'},400)
     if r['drawn']:r['archive'].append({'round':r['round']+1,'mode':r['mode'],'winners':[w['name'] for w in r['winners']]});r['archive']=r['archive'][-100:]
     r['auto']=False;r['mode']=d['mode'];r['drawn']=[];r['winners']=[];r['round']+=1
    else:return self.sendj({'error':'Acción inválida'},400)
    persist(code);return self.sendj({'ok':True})
  except Exception:return self.sendj({'error':'Solicitud inválida'},400)
def automatic():
 while True:
  time.sleep(.25)
  with lock:
   for code,r in rooms.items():
    if r['auto'] and time.time()>=r['next']:
     remaining=list(set(range(1,76))-set(r['drawn']))
     if remaining:r['drawn'].append(random.choice(remaining));r['next']=time.time()+8
     else:r['auto']=False
     persist(code)
if __name__=='__main__':
 threading.Thread(target=automatic,daemon=True).start()
 print('Bingo Colombia V6 — servidor con salas persistentes',flush=True)
 print('Abre http://localhost:8000. Para otros celulares usa la IP local del ordenador.')
 print('IP estimada:',socket.gethostbyname(socket.gethostname()))
 Server(('0.0.0.0',int(os.environ.get('PORT','8000'))),H).serve_forever()
