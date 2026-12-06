import os,time,threading,subprocess,re
from pathlib import Path
from flask import Flask,send_from_directory,abort
import requests
import json
import websocket
from PIL import Image,ImageDraw,ImageFont
app=Flask(__name__)
root=Path('/tmp/charts'); root.mkdir(exist_ok=True)
workers={}; lock=threading.Lock()
HTML='''<!doctype html><html lang="tr"><meta name="viewport" content="width=device-width, initial-scale=1"><meta charset="utf-8"><title>BTCTürk Live Chart</title><style>body{background:#101820;color:white;font:17px system-ui;margin:20px}select,button{padding:12px;margin:8px 0;font-size:17px}video{width:100%;max-width:700px}p{color:#aab8c4}</style><h2>BTCTürk • Canlı 1H V6</h2><select id="coin"></select><button onclick="start()">Grafiği aç</button><video id="v" controls playsinline></video><button onclick="pip()">Küçük pencere</button><p id="s">Coin seçin.</p><script>const v=document.querySelector('#v'),s=document.querySelector('#s'),c=document.querySelector('#coin');fetch('/pairs').then(r=>r.json()).then(a=>{for(const x of a)c.add(new Option(x,x));c.value=localStorage.getItem('chartCoin')||'BTCTRY';if(!c.value)c.value='BTCTRY'}).catch(()=>s.textContent='Pariteler alınamadı');let active='',hiddenAt=0,lastTick=Date.now(),busy=false,lastTime=0,lastMove=Date.now(),wanted=false,lastRecover=0;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function liveEdge(){try{if(v.seekable.length){const end=v.seekable.end(v.seekable.length-1);if(end-v.currentTime>2.5)v.currentTime=Math.max(v.seekable.start(0),end-1.2)}}catch(e){}}
async function connect(pair,recover=false){if(busy||!pair)return;busy=true;active=pair;wanted=true;lastRecover=Date.now();s.textContent=recover?'Canlı bağlantı yenileniyor…':'Akış hazırlanıyor…';try{for(let i=0;i<20;i++){try{const url='/stream/'+pair+'/index.m3u8';const r=await fetch(url,{cache:'no-store'});if(r.ok){if(!recover||v.error||v.readyState<2||Date.now()-lastMove>8000){v.src=url+'?fresh='+Date.now();v.muted=false;v.load()}else liveEdge();try{await v.play()}catch(e){s.textContent='Devam etmek için oynat düğmesine basın.';return}lastMove=Date.now();lastTime=v.currentTime;liveEdge();s.textContent='Küçük pencere düğmesine basın.';return}}catch(e){}await sleep(1500)}s.textContent='Bağlantı bekleniyor; otomatik tekrar denenecek.'}finally{busy=false}}
function start(){localStorage.setItem('chartCoin',c.value);connect(c.value)}
function resume(force=false){if(!wanted||busy||Date.now()-lastRecover<4000)return;if(force===true){lastMove=0;connect(active,true);return}liveEdge();if(v.paused||v.error||v.readyState<2||Date.now()-lastMove>8000)connect(active,true);else v.play().catch(()=>{})}
v.addEventListener('loadedmetadata',liveEdge);v.addEventListener('playing',liveEdge);v.addEventListener('timeupdate',()=>{if(v.currentTime!==lastTime){lastTime=v.currentTime;lastMove=Date.now()}});
for(const event of ['pageshow','focus','online'])window.addEventListener(event,resume);
document.addEventListener('visibilitychange',()=>{if(document.hidden){hiddenAt=Date.now()}else{const gap=Date.now()-hiddenAt;resume(gap>10000);if(gap>10000)setTimeout(()=>resume(true),4500)}});
for(const event of ['stalled','waiting','error','ended'])v.addEventListener(event,()=>{setTimeout(resume,4500)});
setInterval(()=>{const now=Date.now(),gap=now-lastTick;lastTick=now;if(wanted&&!document.hidden){if(gap>10000)resume(true);else resume()}},4000);
async function pip(){try{if(v.webkitSupportsPresentationMode&&v.webkitSupportsPresentationMode('picture-in-picture'))v.webkitSetPresentationMode('picture-in-picture');else if(v.requestPictureInPicture)await v.requestPictureInPicture();else throw Error()}catch(e){s.textContent='PiP desteklenmedi; video kontrollerinden deneyin.'}}</script></html>'''
@app.get('/')
def index():return HTML
@app.get('/pairs')
def pairs():
 r=requests.get('https://api.btcturk.com/api/v2/server/exchangeinfo',timeout=10);r.raise_for_status();return sorted(x['name'] for x in r.json()['data']['symbols'] if x['name'].endswith('TRY'))
def candles(pair):
 now=int(time.time());r=requests.get('https://graph-api.btcturk.com/v1/klines/history',params={'symbol':pair,'resolution':'60','from':now-26*3600,'to':now},timeout=10);r.raise_for_status();d=r.json();return list(zip(d['t'],d['o'],d['h'],d['l'],d['c']))[-24:]
def fmt(p):
 return f'{p:,.8f}'.rstrip('0').rstrip('.').replace(',', ' ').replace('.', ',')

def frame(pair,rows,price,previous,updated,stale):
 im=Image.new('RGB',(640,360),'#101820');d=ImageDraw.Draw(im)
 f=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',32)
 sm=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',17)
 mid=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',20)
 green='#43d9a3'; red='#ff6868'; col=green if previous is not None and price>previous else red if previous is not None and price<previous else 'white'
 d.text((15,8),pair+' | 1H',font=mid,fill='white')
 d.text((15,34),fmt(price)+' TL' if price is not None else 'Veri bekleniyor',font=f,fill=col)
 d.text((455,8),'GECİKMELİ' if stale else 'CANLI',font=mid,fill=red if stale else green)
 d.text((455,37),time.strftime('%H:%M:%S',time.gmtime(updated+10800)) if updated else '--:--:--',font=mid,fill='white')
 if rows:
  change=(price/float(rows[-1][1])-1)*100 if price is not None and float(rows[-1][1]) else 0
  d.text((15,75),f'1H: {change:+.2f}%' if price is not None else '1H: --',font=mid,fill=green if change>=0 else red)
  lo=min(float(x[3]) for x in rows);hi=max(float(x[2]) for x in rows);span=max(hi-lo,abs(hi)*.001,1e-12);y=lambda p:315-(float(p)-lo)/span*210
  for j in range(5):
   yy=105+j*52.5;d.line((15,yy,490,yy),fill='#34404b');d.text((495,yy-8),fmt(lo+(4-j)*span/4),font=sm,fill='#b0bec5')
  for i,(t,o,h,l,c) in enumerate(rows):
   x=25+i*19;cc=green if float(c)>=float(o) else red;d.line((x,y(h),x,y(l)),fill=cc,width=2);aa,bb=sorted((y(o),y(c)));d.rectangle((x-5,aa,x+5,max(aa+2,bb)),fill=cc)
  if price is not None and lo<=price<=hi:
   yy=y(price);d.line((15,yy,490,yy),fill=col,width=1)
  d.text((15,337),time.strftime('%H:%M',time.gmtime(rows[0][0]+10800)),font=sm,fill='#b0bec5');d.text((420,337),time.strftime('%H:%M',time.gmtime(rows[-1][0]+10800)),font=sm,fill='#b0bec5')
 return im.tobytes()

def fetch_data(pair,state,stop):
 rows=[]; price=None; previous=None; updated=0; hist=0; last_ws=0
 guard=threading.Lock()
 def accept(new,stamp=None):
  nonlocal price,previous,updated,rows
  if new<=0:return
  with guard:
   if new!=price:previous=price
   price=new;updated=stamp or time.time();hour=int(updated)//3600*3600
   if rows and int(rows[-1][0])==hour:
    t,o,h,l,c=rows[-1];rows[-1]=(t,o,max(float(h),price),min(float(l),price),price)
   elif rows and int(rows[-1][0])<hour:
    rows=(rows+[(hour,price,price,price,price)])[-24:]
   state['data']=(list(rows),price,previous,updated)
 def socket_loop():
  nonlocal last_ws
  while not stop.is_set():
   ws=None
   try:
    ws=websocket.create_connection('wss://ws-feed-pro.btcturk.com/',timeout=5)
    ws.send(json.dumps([151,{'type':151,'channel':'trade','event':pair,'join':True}]))
    while not stop.is_set():
     msg=json.loads(ws.recv())
     if not isinstance(msg,list) or len(msg)<2 or msg[0]!=422:continue
     item=msg[1]
     if not isinstance(item,dict):continue
     if 'P' not in item:continue
     new=float(item['P']);accept(new);last_ws=time.monotonic()
   except Exception as e:print('websocket',pair,str(e),flush=True)
   finally:
    if ws:
     try:ws.close()
     except Exception:pass
   stop.wait(2)
 threading.Thread(target=socket_loop,daemon=True).start()
 session=requests.Session()
 while not stop.is_set():
  now=time.monotonic()
  if now-hist>=60 or not rows:
   hist=now
   try:
    fresh=candles(pair)
    with guard:
     if rows and fresh and rows[-1][0]==fresh[-1][0]:
      t,o,h,l,c=fresh[-1];old=rows[-1];fresh[-1]=(t,o,max(float(h),float(old[2])),min(float(l),float(old[3])),old[4])
     rows=fresh
     state['data']=(list(rows),price,previous,updated)
   except Exception as e:print('history',pair,str(e),flush=True)
  if now-last_ws>3:
   try:
    r=session.get('https://api.btcturk.com/api/v2/ticker',params={'pairSymbol':pair},timeout=3);r.raise_for_status()
    item=next(x for x in r.json()['data'] if str(x.get('pair','')).replace('_','').upper()==pair or str(x.get('pairNormalized','')).replace('_','').upper()==pair)
    if time.monotonic()-last_ws>3:accept(float(item['last']))
   except Exception as e:print('ticker',pair,str(e),flush=True)
  stop.wait(.5)
 session.close()

def run(pair,state):
 folder=root/pair;folder.mkdir(exist_ok=True)
 for f in folder.glob('*'):
  try:f.unlink()
  except FileNotFoundError:pass
 stop=threading.Event();proc=None
 try:
  proc=subprocess.Popen(['ffmpeg','-loglevel','error','-f','rawvideo','-pixel_format','rgb24','-video_size','640x360','-framerate','4','-i','pipe:0','-f','lavfi','-i','anullsrc=channel_layout=stereo:sample_rate=44100','-map','0:v:0','-map','1:a:0','-c:a','aac','-b:a','64k','-c:v','libx264','-preset','ultrafast','-tune','zerolatency','-pix_fmt','yuv420p','-g','4','-sc_threshold','0','-f','hls','-hls_time','1','-hls_list_size','4','-hls_flags','delete_segments+omit_endlist+independent_segments+temp_file','-hls_start_number_source','epoch',str(folder/'index.m3u8')],stdin=subprocess.PIPE)
  threading.Thread(target=fetch_data,args=(pair,state,stop),daemon=True).start()
  deadline=time.monotonic()
  while time.monotonic()-state['seen']<900:
   rows,price,previous,updated=state.get('data',([],None,None,0))
   proc.stdin.write(frame(pair,rows,price,previous,updated,time.time()-updated>12 or not rows))
   deadline+=.25;time.sleep(max(0,deadline-time.monotonic()))
 except Exception as e:print('stream',pair,str(e),flush=True)
 finally:
  stop.set()
  if proc:
   try:proc.stdin.close()
   except OSError:pass
   proc.terminate();proc.wait()
  with lock:workers.pop(pair,None)
@app.get('/stream/<pair>/<name>')
def stream(pair,name):
 if not re.fullmatch('[A-Z0-9]{2,20}TRY',pair) or not re.fullmatch(r'index\.m3u8|index\d+\.ts',name):abort(404)
 with lock:
  if pair not in workers:
   if len(workers)>=3:abort(503)
   old=root/pair/'index.m3u8'
   if old.exists():old.unlink()
   state={'seen':time.monotonic()};workers[pair]=state;threading.Thread(target=run,args=(pair,state),daemon=True).start()
  workers[pair]['seen']=time.monotonic()
 response=send_from_directory(root/pair,name,mimetype='application/vnd.apple.mpegurl' if name.endswith('m3u8') else 'video/mp2t');response.headers['Cache-Control']='no-store, no-cache, must-revalidate';return response
if __name__=='__main__':app.run(host='0.0.0.0',port=int(os.getenv('PORT','8080')),threaded=True)
