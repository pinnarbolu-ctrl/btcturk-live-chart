import os,time,threading,subprocess,re
from pathlib import Path
from flask import Flask,send_from_directory,abort
import requests
from PIL import Image,ImageDraw,ImageFont
app=Flask(__name__)
root=Path('/tmp/charts'); root.mkdir(exist_ok=True)
workers={}; lock=threading.Lock()
HTML='''<!doctype html><html lang="tr"><meta name="viewport" content="width=device-width, initial-scale=1"><meta charset="utf-8"><title>BTCTürk Live Chart</title><style>body{background:#101820;color:white;font:17px system-ui;margin:20px}select,button{padding:12px;margin:8px 0;font-size:17px}video{width:100%;max-width:700px}p{color:#aab8c4}</style><h2>BTCTürk • Canlı 1H</h2><select id="coin"></select><button onclick="start()">Grafiği aç</button><video id="v" controls playsinline muted></video><button onclick="pip()">Küçük pencere</button><p id="s">Coin seçin.</p><script>const v=document.querySelector('#v'),s=document.querySelector('#s'),c=document.querySelector('#coin');fetch('/pairs').then(r=>r.json()).then(a=>{for(const x of a)c.add(new Option(x,x));c.value='BTCTRY'}).catch(()=>s.textContent='Pariteler alınamadı');async function start(){s.textContent='Akış hazırlanıyor…';const p=c.value;for(let i=0;i<30;i++){try{let r=await fetch('/stream/'+p+'/index.m3u8',{cache:'no-store'});if(r.ok){v.src=r.url;await v.play();s.textContent='Küçük pencere düğmesine basın.';return}}catch(e){}await new Promise(r=>setTimeout(r,2000))}s.textContent='Akış açılamadı. Tekrar deneyin.'}async function pip(){try{if(v.webkitSupportsPresentationMode&&v.webkitSupportsPresentationMode('picture-in-picture'))v.webkitSetPresentationMode('picture-in-picture');else if(v.requestPictureInPicture)await v.requestPictureInPicture();else throw Error()}catch(e){s.textContent='PiP desteklenmedi; video kontrollerinden deneyin.'}}</script></html>'''
@app.get('/')
def index():return HTML
@app.get('/pairs')
def pairs():
 r=requests.get('https://api.btcturk.com/api/v2/server/exchangeinfo',timeout=10);r.raise_for_status();return sorted(x['name'] for x in r.json()['data']['symbols'] if x['name'].endswith('TRY'))
def candles(pair):
 now=int(time.time());r=requests.get('https://graph-api.btcturk.com/v1/klines/history',params={'symbol':pair,'resolution':'60','from':now-26*3600,'to':now},timeout=10);r.raise_for_status();d=r.json();return list(zip(d['t'],d['o'],d['h'],d['l'],d['c']))[-24:]
def frame(pair,rows,price,stale):
 im=Image.new('RGB',(640,360),'#101820');d=ImageDraw.Draw(im);f=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',23);sm=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',15)
 d.text((16,10),pair+'  |  1H',font=f,fill='white');d.text((16,43),f'{price:.8g} TRY' if price else 'Veri bekleniyor',font=f,fill='white');d.text((470,15),'GECIKMELI' if stale else 'CANLI',font=sm,fill='#ef5350' if stale else '#26a69a')
 if rows:
  lo=min(float(x[3]) for x in rows);hi=max(float(x[2]) for x in rows);span=max(hi-lo,abs(hi)*0.001,1e-12);y=lambda p:305-(float(p)-lo)/span*220
  for j in range(5):
   yy=85+j*55;d.line((15,yy,520,yy),fill='#34404b');d.text((525,yy-8),f'{lo+(4-j)*span/4:.6g}',font=sm,fill='#b0bec5')
  for i,(t,o,h,l,c) in enumerate(rows):
   x=25+i*20;col='#26a69a' if float(c)>=float(o) else '#ef5350';d.line((x,y(h),x,y(l)),fill=col,width=2);a,b=sorted((y(o),y(c)));d.rectangle((x-6,a,x+6,max(a+2,b)),fill=col)
  d.text((16,325),time.strftime('%H:%M',time.gmtime(rows[0][0]+10800))+'                         '+time.strftime('%H:%M',time.gmtime(rows[-1][0]+10800))+' TR',font=sm,fill='#b0bec5')
 return im.tobytes()
def run(pair,state):
 folder=root/pair;folder.mkdir(exist_ok=True)
 for f in folder.glob('*'):f.unlink()
 proc=subprocess.Popen(['ffmpeg','-loglevel','error','-f','rawvideo','-pixel_format','rgb24','-video_size','640x360','-framerate','2','-i','pipe:0','-c:v','libx264','-preset','ultrafast','-tune','zerolatency','-pix_fmt','yuv420p','-g','4','-sc_threshold','0','-f','hls','-hls_time','2','-hls_list_size','5','-hls_flags','delete_segments+omit_endlist+independent_segments',str(folder/'index.m3u8')],stdin=subprocess.PIPE)
 rows=[];price=None;last=0;hist=0;tick=0
 try:
  while time.monotonic()-state['seen']<1800:
   now=time.monotonic()
   if now-hist>60 or not rows:
    try:rows=candles(pair);hist=now
    except Exception:hist=now
   if now-tick>=3:
    tick=now
    try:
     r=requests.get('https://api.btcturk.com/api/v2/ticker',params={'pairSymbol':pair},timeout=4);r.raise_for_status();price=float(r.json()['data'][0]['last']);last=now
     hour=int(time.time())//3600*3600
     if rows and int(rows[-1][0])==hour:
      t,o,h,l,c=rows[-1];rows[-1]=(t,o,max(float(h),price),min(float(l),price),price)
     elif rows and int(rows[-1][0])==hour-3600:rows=(rows+[(hour,price,price,price,price)])[-24:]
    except Exception:pass
   proc.stdin.write(frame(pair,rows,price,now-last>12 or not rows));time.sleep(.5)
 except (BrokenPipeError,OSError):pass
 finally:
  proc.stdin.close();proc.terminate();proc.wait();
  with lock:workers.pop(pair,None)
@app.get('/stream/<pair>/<name>')
def stream(pair,name):
 if not re.fullmatch('[A-Z0-9]{2,20}TRY',pair) or not re.fullmatch(r'index\.m3u8|index\d+\.ts',name):abort(404)
 with lock:
  if pair not in workers:
   if len(workers)>=3:abort(503)
   state={'seen':time.monotonic()};workers[pair]=state;threading.Thread(target=run,args=(pair,state),daemon=True).start()
  workers[pair]['seen']=time.monotonic()
 response=send_from_directory(root/pair,name,mimetype='application/vnd.apple.mpegurl' if name.endswith('m3u8') else 'video/mp2t');response.headers['Cache-Control']='no-store';return response
if __name__=='__main__':app.run(host='0.0.0.0',port=int(os.getenv('PORT','8080')),threaded=True)
