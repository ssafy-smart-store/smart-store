import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {randomBytes,createHash} from 'node:crypto';
import {resolve} from 'node:path';
import {setTimeout as wait} from 'node:timers/promises';

const root=resolve(import.meta.dirname,'..');
const fail=(status,message)=>Object.assign(Error(message),{status});
const hash=value=>createHash('sha256').update(JSON.stringify(value)).digest('hex');

export function accounts(app,directory=root){
  const sessions=new Map();
  const java=process.env.JAVA_HOME?resolve(process.env.JAVA_HOME,'bin/java.exe'):'java';
  const database=process.argv.includes('--temporary')?'mem:ondo;DB_CLOSE_DELAY=-1':'file:./data/wardrobe;WRITE_DELAY=0';
  const backend=spawn(java,['-jar',resolve(root,'local/ondo-closet/backend/build/libs/app.jar')],{
    cwd:directory,windowsHide:true,stdio:['ignore','pipe','inherit'],
    env:{...process.env,SERVER_ADDRESS:'127.0.0.1',PORT:'0',SPRING_PROFILES_ACTIVE:'local',
      SPRING_DATASOURCE_URL:'jdbc:h2:'+database+';MODE=PostgreSQL;DATABASE_TO_LOWER=TRUE',
      SPRING_JPA_HIBERNATE_DDL_AUTO:'update',SPRING_JPA_SHOW_SQL:'false',
      JWT_SECRET:randomBytes(48).toString('hex'),STORAGE_DIR:resolve(directory,'data/uploads'),
      SPRING_OUTPUT_ANSI_ENABLED:'never'}
  });
  let endpoint;
  backend.on('error',console.error);
  backend.on('exit',()=>{endpoint=null;sessions.clear();});
  createInterface({input:backend.stdout}).on('line',line=>{
    const match=line.match(/Tomcat started on port (\d+)/);
    if(match)endpoint='http://127.0.0.1:'+match[1]+'/api/';
    if(line.includes(' ERROR '))console.error(line);
  });

  async function call(path,method='GET',body,token){
    for(let n=0;n<450&&!endpoint&&backend.exitCode===null;n++)await wait(100);
    if(!endpoint)throw fail(503,'온도옷장 서버를 확인하세요.');
    const headers={'Content-Type':'application/json'};
    if(token)headers.Authorization='Bearer '+token;
    const response=await fetch(endpoint+path,{method,headers,body:JSON.stringify(body),signal:AbortSignal.timeout(8000)});
    const data=await response.json().catch(()=>null);
    if(!response.ok)throw fail(response.status,data?.message||'로그인 정보와 입력값을 확인해 주세요.');
    return data;
  }
  const sid=req=>req.headers.cookie?.match(/(?:^|;\s*)ondo_session=([a-f0-9]+)/)?.[1];
  function session(req){
    const current=sessions.get(sid(req));
    if(!current||current.until<=Date.now())throw fail(401,'다시 로그인하세요.');
    return current;
  }
  app.use('/api/ondo',(_,res,next)=>{res.set('Cache-Control','no-store');next();});
  for(const action of ['signup','login']){
    app.post('/api/ondo/'+action,async(req,res)=>{
      const {loginId,password,nickname}=req.body||{};
      const {accessToken,user}=await call('auth/'+action,'POST',{loginId,password,nickname});
      for(const [key,s] of sessions)if(s.until<=Date.now())sessions.delete(key);
      sessions.delete(sid(req));
      const key=randomBytes(32).toString('hex');
      const maxAge=8*3600000;
      sessions.set(key,{token:accessToken,user,until:Date.now()+maxAge});
      res.cookie('ondo_session',key,{httpOnly:true,sameSite:'strict',maxAge}).json(user);
    });
  }
  app.post('/api/ondo/logout',(req,res)=>{
    sessions.delete(sid(req));
    res.clearCookie('ondo_session').json({});
  });
  async function snapshot(req){
    const {token,user}=session(req);
    const clothes=await call('clothes','GET',undefined,token);
    clothes.sort((a,b)=>a.id-b.id);
    return {user,clothes,owner:hash([user.id,user.loginId]),version:hash(clothes)};
  }
  app.get('/api/ondo/closet',async(req,res)=>{
    const {user,clothes}=await snapshot(req);
    res.json({user,clothes});
  });
  async function change(req,res){
    const {token}=session(req);
    const id=req.params.id;
    if(id&&!/^[1-9]\d*$/.test(id))throw fail(400,'옷 번호를 확인하세요.');
    const {name,type,color,warmScore,style,water,grip}=req.body||{};
    const warm=warmScore<=2?'light':warmScore>=4?'warm':'medium';
    const body=req.method==='DELETE'?undefined:{name,type,color,warmScore,warm,style,water,grip};
    await call(id?'clothes/'+id:'clothes',req.method,body,token);
    res.json({});
  }
  app.post('/api/ondo/closet',change);
  app.put('/api/ondo/closet/:id',change);
  app.delete('/api/ondo/closet/:id',change);
  return {snapshot,close:()=>backend.kill()};
}
