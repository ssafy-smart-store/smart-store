import {randomUUID} from 'node:crypto';

const isVector=(v,n)=>Array.isArray(v)&&v.length===n&&v.every(Number.isFinite);

function validPose(p){
  if(!isVector(p,12))return false;
  const [a,b,c,,d,e,f,,g,h,i]=p;
  const det=a*(e*i-f*h)-b*(d*i-f*g)+c*(d*h-e*g);
  return Math.abs(det-1)<1e-5&&[0,4,8].every(k=>Math.abs(Math.hypot(...p.slice(k,k+3))-1)<1e-5);
}

function difference(a,b){
  if(!validPose(a)||!validPose(b))throw Error('위치 측정값 누락');
  const mm=Math.hypot(...[3,7,11].map(i=>a[i]-b[i]));
  const trace=a.reduce((sum,x,i)=>i%4===3?sum:sum+x*b[i],0);
  const deg=Math.acos(Math.max(-1,Math.min(1,(trace-1)/2)))*180/Math.PI;
  return {mm,deg};
}

function relativePosition(base,product){
  const delta=[3,7,11].map(i=>product[i]-base[i]);
  return [0,1,2].map(col=>delta.reduce((sum,d,i)=>sum+d*base[4*i+col],0));
}

export function compare(reference,reading){
  const errors=[];
  function checkPose(label,a,b){
    const {mm,deg}=difference(a,b);
    if(mm>5||deg>2+1e-9)errors.push(label+' · '+mm.toFixed(1)+' mm / '+deg.toFixed(1)+'°');
  }
  try{
    if(!reference||!reading)throw Error('기준값 또는 측정값 없음');
    checkPose('TurtleBot3',reference.base,reading.base);
    if(!Array.isArray(reference.tray)||!Array.isArray(reading.tray)||reference.tray.length>1||
       reference.tray.length!==reading.tray.length||reference.tray[0]!==reading.tray[0])
      errors.push('트레이 적재 상태 불일치');
    else if(reference.tray.length){
      const key=reference.tray[0];
      const expected=relativePosition(reference.base,reference.goods[key]);
      const actual=relativePosition(reading.base,reading.goods[key]);
      const offset=Math.hypot(...actual.map((v,i)=>v-expected[i]));
      if(!Number.isFinite(offset)||offset>5)errors.push('트레이 내 상품 위치 오차 '+offset.toFixed(1)+' mm');
    }
    for(const group of ['goods','frames','arms']){
      const keys=Object.keys(reference[group]);
      if(keys.length!==(group==='goods'?24:5)||Object.keys(reading[group]).length!==keys.length)
        throw Error('상품 또는 로봇 수 불일치');
      for(const key of keys){
        const a=reference[group][key],b=reading[group][key];
        if(group!=='arms')checkPose((group==='goods'?'상품 ':'')+key,a,b);
        else{
          if(!a.length||!isVector(a,a.length)||!isVector(b,a.length))throw Error(key+' 관절값 누락');
          a.forEach((v,i)=>{
            const delta=Math.abs(v-b[i]);
            if(delta>2)errors.push(key+' J'+(i+1)+' · '+delta.toFixed(1)+'°');
          });
        }
      }
    }
  }catch(e){errors.push(e instanceof TypeError?'측정 형식 오류':e.message);}
  return errors;
}

export function createVerifier(db,sim){
  let pending;
  function save(scope,reading,initial=false){
    const mode=initial?'IGNORE':'REPLACE';
    db.prepare('INSERT OR '+mode+' INTO pose_reference VALUES (?,?,?)').run(scope,JSON.stringify(reading??null),Date.now());
  }
  function receive(msg){
    if(!pending||pending.nonce!==msg.nonce||pending.command!==msg.command_id)return;
    const {finish,deadline}=pending;
    pending=null;
    finish(performance.now()<deadline?msg.reading:null);
  }
  async function verify(job,test){
    const scope=job.phase==='MOVING'?job.incident:'boundary';
    const row=db.prepare('SELECT reading FROM pose_reference WHERE scope=?').get(scope);
    const reference=JSON.parse(row?.reading??'null');
    const nonce=randomUUID(),command=job.task.command_id;
    const measured=await new Promise(resolve=>{
      const timer=setTimeout(()=>receive({nonce,command_id:command,reading:null}),3500);
      pending={nonce,command,deadline:performance.now()+3500,finish(value){clearTimeout(timer);resolve(value);}};
      sim.write({control:'measure',nonce,command_id:command,test});
    });
    const errors=compare(reference,measured);
    db.prepare('INSERT INTO recovery_checks(command_id,incident,checked_at,test,verdict,reference,measured) VALUES (?,?,?,?,?,?,?)')
      .run(command,job.incident,Date.now(),test,errors.join(' / ')||'PASS',row?.reading??null,JSON.stringify(measured??null));
    return errors;
  }
  return {save,receive,verify};
}
