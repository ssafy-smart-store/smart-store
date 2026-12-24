import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {randomUUID} from 'node:crypto';

import {accounts} from './accounts.mjs';

const root=resolve(import.meta.dirname,'..');
const closet=resolve(root,'local/ondo-closet');
const cities=new Map(Object.entries({
  광주:[35.16,126.85],서울:[37.57,126.98],부산:[35.18,129.08],대전:[36.35,127.38],
  대구:[35.87,128.60],인천:[37.46,126.71],제주:[33.50,126.53],구미:[36.12,128.34]
}));
const places=['일상','출근','격식','데이트','야외활동','운동'];
const catalog={
  1:['상의','검정',1,'캐주얼','블랙 반팔 티셔츠','#151515'],
  2:['상의','회색',3,'스트릿','후드티','#808080'],
  3:['바지','연청',3,'캐주얼','연청 데님 팬츠','#a6c8e6'],
  4:['상의','크림',4,'캐주얼','크림 니트','#f3ecd9']
};

function sky(code){
  if([71,73,75,77,85,86].includes(code))return '눈';
  if(code>=51)return '비';
  return code>=2?'흐림':'맑음';
}

async function weather(city){
  const [latitude,longitude]=cities.get(city);
  const query=new URLSearchParams({latitude,longitude,current:'temperature_2m,apparent_temperature,weather_code,wind_speed_10m',
    wind_speed_unit:'ms',daily:'temperature_2m_min,temperature_2m_max,precipitation_probability_max',
    timezone:'Asia/Seoul',forecast_days:1});
  const res=await fetch('https://api.open-meteo.com/v1/forecast?'+query,{signal:AbortSignal.timeout(9000)});
  if(!res.ok)throw Error('weather '+res.status);
  const {current:c,daily:d}=await res.json();
  const observed=Date.parse(c.time+':00+09:00');
  const values=[c.temperature_2m,c.apparent_temperature,c.weather_code,c.wind_speed_10m,d.temperature_2m_min[0],d.temperature_2m_max[0],observed];
  if(!values.every(Number.isFinite)||d.time[0]!==c.time.slice(0,10)||Math.abs(Date.now()-observed)>3600000)
    throw Error('Invalid or stale weather');
  return {city,time:c.time,input:{temp_c:c.temperature_2m,feels_like_c:c.apparent_temperature,sky:sky(c.weather_code),
    wind_ms:c.wind_speed_10m,temp_min_c:d.temperature_2m_min[0],temp_max_c:d.temperature_2m_max[0],
    precip_prob:Number.isFinite(d.precipitation_probability_max[0])?d.precipitation_probability_max[0]/100:null}};
}

function startAI(){
  const child=spawn(resolve(root,'.venv/Scripts/python.exe'),['-X','utf8','-u',resolve(root,'integrations/serve.py')],{
    cwd:resolve(closet,'ai'),windowsHide:true,stdio:['pipe','pipe','inherit'],
    env:{...process.env,PYTHONPATH:resolve(closet,'ai'),ONDO_WARMUP:''}
  });
  let endpoint;
  child.on('error',e=>console.error(e.message));
  child.stdin.on('error',()=>{});
  child.on('exit',()=>{endpoint=null;});
  createInterface({input:child.stdout}).on('line',line=>{
    if(/^\d+$/.test(line))endpoint='http://127.0.0.1:'+line+'/ai/recommend';
  });
  return {
    close(){child.stdin.end();},
    async recommend(input){
      for(let i=0;i<50&&!endpoint&&child.exitCode===null;i++)await new Promise(r=>setTimeout(r,100));
      if(!endpoint)throw Error('온도옷장 서버가 준비되지 않았습니다.');
      const result=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(input),signal:AbortSignal.timeout(5000)});
      if(!result.ok)throw Error('recommend '+result.status);
      return result.json();
    }
  };
}

export function mountOndo(app,express,db){
  const base=resolve(closet,'ondo-wardrobe');
  const source=file=>readFileSync(resolve(base,file),'utf8');
  const page=source('ondo-wardrobe-weather.html');
  const ui=source('assets/js/server-ui.js').replaceAll('\r\n','\n');
  if(!ui.includes('info.append(stack);')||!ui.includes('  restoreSession();'))throw Error('온도옷장 버전을 확인하세요.');
  const ai=startAI();
  const auth=accounts(app);
  app.get('/ondo',(_,res)=>res.type('html').send(page
    .replace(/  loadWeather\(\);\r?\n<\/script>/,'</script>')
    .replace('<head>','<head><base href="/ondo/">')
    .replace('<script src="assets/js/server-ui.js','<script src="/ondo/order.js"></script><script src="assets/js/server-ui.js')));
  app.get('/ondo/order.js',(_,res)=>res.type('js').send(['handoff.js','closet.js'].map(f=>readFileSync(resolve(import.meta.dirname,f),'utf8')).join('\n')));
  app.get('/ondo/assets/js/server-ui.js',(_,res)=>res.type('js').send(ui
    .replace('item.score + 15 * paletteMatch(item.items || [], palette.colors)','item.score')
    .replace("text.append(node('strong', item.name));","text.append(node('strong',(item.owned?'보유 · ':'구매 · ')+item.name));")
    .replace('appendPinterestPreview(reference, outfit.items, gender);','')
    .replace('for (const color of palette.colors) {\n        const swatch', 'for (const color of outfit.items.map(p=>p.color)) {\n        const swatch')
    .replace('info.append(stack);','info.append(orderButton(outfit),stack);')
    .replace('  restoreSession();',()=>readFileSync(resolve(import.meta.dirname,'weather.js'),'utf8'))));
  app.use('/ondo/assets',express.static(resolve(base,'assets')));
  app.get('/api/ondo/options',(_,res)=>res.json({cities:[...cities.keys()],places}));
  app.get('/api/ondo/recommend',async(req,res)=>{
    res.set('Cache-Control','no-store');
    const {city,place}=req.query;
    if(!cities.has(city)||!places.includes(place))return res.status(400).json({error:'도시와 외출 목적을 선택하세요.'});
    const {owner,version,clothes}=await auth.snapshot(req);
    let forecast;
    try{forecast=await weather(city);}
    catch(e){console.error(e.message);return res.status(503).json({error:'현재 날씨를 확인하지 못했습니다. 다시 조회해 주세요.'});}
    const products=db.prepare('SELECT id,name,price FROM products WHERE stock>0 ORDER BY id').all().filter(p=>catalog[p.id]);
    const types={top:'상의',pants:'바지',skirt:'스커트',outer:'겉옷',shoes:'신발'};
    const styles={casual:'캐주얼',formal:'포멀',sporty:'스포티',street:'스트릿',feminine:'페미닌'};
    const owned=clothes.map(p=>({...p,id:'own-'+p.id,owned:true}));
    const hasTop=owned.some(p=>p.type==='top');
    const hasBottom=owned.some(p=>['pants','skirt'].includes(p.type));
    const stock=products.filter(p=>p.id===3?!hasBottom:!hasTop).map(p=>({
      ...p,type:p.id===3?'pants':'top',owned:false,name:catalog[p.id][4],storeName:p.name,color:catalog[p.id][5]
    }));
    const candidates=[...owned,...stock];
    const wardrobe=candidates.map(p=>{
      if(p.owned)return {id:p.id,name:p.name,category:types[p.type],colors:[p.color],warmth:p.warmScore,
        style:styles[p.style],waterproof:!!p.water,grip:!!p.grip};
      const [category,color,warmth,style,name]=catalog[p.id];
      return {id:p.id,category,colors:[color],warmth,style,name};
    });
    const bottoms=candidates.filter(p=>['pants','skirt'].includes(p.type));
    if(!bottoms.length||!candidates.some(p=>p.type==='top'))return res.status(409).json({error:'코디에 필요한 상의 또는 하의 재고가 없습니다.'});
    const pin=owned.find(p=>p.id===req.query.pin)??bottoms[0];
    try{
      const result=await ai.recommend({wardrobe,pinned_id:pin.id,place,weather:forecast.input,top_k:3,today:forecast.time.slice(0,10)});
      const offers=result.recommendations.map(rec=>{
        const items=rec.items.map(it=>{
          const p=candidates.find(p=>String(p.id)===String(it.garment_id));
          if(!p)throw Error('Unknown garment');
          return p;
        });
        if(!items.some(p=>p.type==='top')||!items.some(p=>['pants','skirt'].includes(p.type)))throw Error('Incomplete outfit');
        const missing=items.filter(p=>!p.owned);
        return {...rec,items,total:missing.reduce((n,p)=>n+p.price,0),key:missing.length?randomUUID():null};
      });
      if(!offers.length)throw Error('No outfits');
      const now=Date.now();
      db.prepare('DELETE FROM offers WHERE expires<? AND order_id IS NULL').run(now);
      const save=db.prepare('INSERT INTO offers(key,details,expires) VALUES (?,?,?)');
      for(const {key,items,total} of offers){
        if(!key)continue;
        const offer={items:items.filter(p=>!p.owned),total,reason:'옷장에 없는 상품만 출고'};
        save.run(key,JSON.stringify({owner,version,forecast,place,offer}),now+600000);
      }
      res.json({...result,recommendations:offers,forecast});
    }catch(e){
      console.error(e.message);
      res.status(503).json({error:'온도옷장 추천 서버를 확인한 뒤 다시 시도해 주세요.'});
    }
  });
  return {snapshot:auth.snapshot,close(){ai.close();auth.close();}};
}
