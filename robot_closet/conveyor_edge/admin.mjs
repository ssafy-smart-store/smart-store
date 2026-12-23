import {createRequire} from 'node:module'
import http from 'node:http'
import https from 'node:https'
import {readFileSync,mkdirSync} from 'node:fs'
import {resolve} from 'node:path'
import {DatabaseSync} from 'node:sqlite'
import {randomUUID} from 'node:crypto'
import {spawn} from 'node:child_process'
const require=createRequire(new URL('../backend/package.json',import.meta.url))
const express=require('express')
const {WebSocketServer,WebSocket}=require('ws')
const runtime=resolve(import.meta.dirname,'runtime')
mkdirSync(runtime,{recursive:true})
const port=5261
const origin='http://127.0.0.1:'+port
const device=JSON.parse(readFileSync(resolve(runtime,'device.json')))
const db=new DatabaseSync(resolve(runtime,'results.sqlite'))
db.exec('CREATE TABLE IF NOT EXISTS results(id TEXT PRIMARY KEY, seq INTEGER UNIQUE, body TEXT NOT NULL)')
const cursor=()=>db.prepare('SELECT COALESCE(MAX(seq),0) AS n FROM results').get().n
const history=()=>db.prepare('SELECT body FROM results ORDER BY seq DESC LIMIT 10').all().map(r=>JSON.parse(r.body))
const save=db.prepare('INSERT OR IGNORE INTO results VALUES(?,?,?)')
const app=express(),server=http.createServer(app)
const ws=new WebSocketServer({noServer:true,maxPayload:512})
let status={},rtt=null,online=false,healthy=0,last=0,preview=null,busyPreview=false
const busy=()=>['release','armed','running'].includes(status.job?.state)
function fieldMode(){
  try{return JSON.parse(readFileSync(resolve(runtime,'field-active.json'),'utf8')).mode}
  catch(e){return e.code==='ENOENT'?null:'unknown'}
}
const fresh=()=>online && Date.now()-last<2200
const allowVideo=()=>fresh() && healthy>=5 && status.camera && !busy()
function send(client){
  if(client.readyState!==1||client.bufferedAmount>64000)return
  const visible=client.wantsUntil>Date.now() && allowVideo()
  const live=fresh()
  client.send(JSON.stringify({online:live,field:fieldMode(),rtt:live?rtt:null,healthy,video:allowVideo(),
    status:live?status:null,history:history(),
    jpg:visible&&preview&&Date.now()-preview.at<1500?preview.jpg:null}))
}
function broadcast(){for(const client of ws.clients) send(client)}
function pi(path,body){
  return new Promise((ok,fail)=>{
    const req=https.request({hostname:device.host,port:5262,path,
      ca:device.cert,method:body?'POST':'GET',signal:AbortSignal.timeout(1900),
      headers:{Authorization:'Bearer '+device.token,'Content-Type':'application/json'}},res=>{
      const parts=[]
      res.on('error',fail)
      res.on('data',d=>parts.push(d))
      res.on('end',()=>{
        try{
          const bytes=Buffer.concat(parts)
          if(res.statusCode>=400)return fail(Error(JSON.parse(bytes).detail||'Pi 요청 거절'))
          ok(path==='/preview'?bytes:JSON.parse(bytes))
        }catch(e){fail(e)}
      })
    })
    req.on('error',fail)
    req.end(body?JSON.stringify(body):undefined)
  })
}
async function poll(){
  const start=Date.now()
  try{
    const {results,...current}=await pi('/state?after='+cursor())
    rtt=Date.now()-start
    healthy=rtt<220 && (!last||Date.now()-last<1300)?Math.min(healthy+1,5):0
    for(const row of results)save.run(row.id,row.seq,JSON.stringify(row))
    status=current
    online=true
    last=Date.now()
  }catch(e){
    if(online || !last)console.warn('Pi offline:',e.code||e.name)
    online=false
    healthy=0
  }
  if(!allowVideo()) preview=null
  broadcast()
  setTimeout(poll,online?550:1800)
}
setInterval(async()=>{
  if(!allowVideo()||busyPreview||![...ws.clients].some(c=>c.wantsUntil>Date.now())){
    preview=null
    return
  }
  busyPreview=true
  const start=Date.now()
  try{
    const jpg=await pi('/preview')
    if(Date.now()-start>=350) healthy=0
    preview=jpg.length && allowVideo()?{jpg:jpg.toString('base64'),at:Date.now()}:null
  }catch{healthy=0;preview=null}
  finally{busyPreview=false;broadcast()}
},1000)

app.use((req,res,next)=>{
  if(req.headers.host!==origin.slice(7)||(req.headers.origin && req.headers.origin!==origin))return res.sendStatus(403)
  res.set({'X-Frame-Options':'DENY','Cache-Control':'no-store'})
  next()
})
app.post('/edge/:action',express.json({limit:'1kb'}),async(req,res)=>{
  if(req.headers.origin!==origin || req.headers['x-edge']!=='1')return res.sendStatus(403)
  try{
    if(fieldMode())throw Error('실물 시험 콘솔 사용 중 · 현장 버튼과 독립 전원 차단 수단을 사용하세요.')
    if(req.params.action==='stop')return res.json(await pi('/stop',{}))
    if(req.params.action==='sort'){
      const {boot,expected,index,observed}=req.body
      if(!fresh()||status.physical!==false||busy()||!status.camera||boot!==status.boot||
        !Number.isInteger(index)||!Number.isInteger(observed)||status.sorting?.scene?.[index]!==observed)
        throw Error('분류 대상이 바뀌었습니다.')
      return res.json(await pi('/virtual-sort',{id:randomUUID(),boot,frame:status.frame,expected,index,observed}))
    }
    if(req.params.action!=='trial')return res.sendStatus(404)
    if(!fresh()||busy()||!status.camera||status.fault||req.body.boot!==status.boot||
       req.body.physical!==status.physical||status.physical&&healthy<5)
      throw Error('연결, 운전 모드와 카메라 상태를 다시 확인하세요.')
    const {target,expected}=req.body
    const id=randomUUID()
    const accepted=await pi('/tasks',{id,expected,target,boot:status.boot,frame:status.frame})
    res.json(accepted)
  }catch(e){res.status(409).json({error:e.message+' · 작업 상태 확인 후 진행하세요.'})}
})
app.use('/api',(req,res)=>{
  const client=http.request({host:'127.0.0.1',port:5250,path:req.originalUrl,method:req.method,
    headers:{...req.headers,host:'127.0.0.1:5250',origin:'http://127.0.0.1:5173'}},r=>{
      res.writeHead(r.statusCode,r.headers);r.pipe(res)
    })
  client.on('error',()=>{if(!res.headersSent) res.status(503).json({error:'매장 서버 5250 연결 대기'})})
  req.pipe(client)
})
const dist=resolve(runtime,'admin')
app.use(express.static(dist))
app.get('/admin',(_,res)=>res.sendFile(resolve(dist,'index.html')))
const store=new WebSocketServer({noServer:true})
server.on('upgrade',(req,socket,head)=>{
  if(req.headers.host!==origin.slice(7)||req.headers.origin!==origin)return socket.destroy()
  if(req.url==='/edge/live')return ws.handleUpgrade(req,socket,head,c=>{
    c.on('error',()=>c.terminate())
    c.on('message',data=>{c.wantsUntil=data.toString()==='watch'?Date.now()+1800:0})
    send(c)
  })
  if(!/^\/ws(\/admin|\?order_id=\d+)$/.test(req.url))return socket.destroy()
  store.handleUpgrade(req,socket,head,c=>{
    const peer=new WebSocket('ws://127.0.0.1:5250'+req.url,{origin:'http://127.0.0.1:5173'})
    peer.on('message',data=>{if(c.readyState===1)c.send(data.toString())})
    for(const [a,b] of [[peer,c],[c,peer]]){
      a.on('close',()=>b.close());a.on('error',()=>b.terminate())
    }
  })
})
server.listen(port,'127.0.0.1',()=>{
  const url=origin+'/admin#conveyor'
  console.log(url)
  if(process.argv.includes('--open'))spawn('explorer.exe',[url],{windowsHide:true,stdio:'ignore'}).unref()
  poll()
})
