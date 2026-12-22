import express from './backend/node_modules/express/index.js';
import {accounts} from './integrations/accounts.mjs';
import {mkdtempSync} from 'node:fs';
import {once} from 'node:events';
import {setTimeout as wait} from 'node:timers/promises';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';

const directory=mkdtempSync('local/closet-test-');
const credentials={loginId:'restart',password:randomUUID(),nickname:'가을'};
for(const action of ['signup','login']){
  const app=express();
  app.use(express.json());
  const service=accounts(app,directory);
  const server=app.listen(0,'127.0.0.1');
  await once(server,'listening');
  let cookie='';
  async function api(path,body){
    const res=await fetch('http://127.0.0.1:'+server.address().port+'/api/ondo/'+path,{
      method:body?'POST':'GET',headers:{cookie,'Content-Type':'application/json'},body:JSON.stringify(body)
    });
    assert(res.ok,action+' '+path+' '+res.status);
    cookie=res.headers.get('set-cookie')?.split(';')[0]??cookie;
    return res.json();
  }
  try{
    await api(action,credentials);
    if(action==='signup')await api('closet',{name:'면바지',type:'pants',style:'casual',warmScore:3,color:'#808080',water:false,grip:false});
    assert.equal((await api('closet')).clothes[0].name,'면바지');
    console.log('PASS',action);
  }finally{
    server.close();
    service.close();
    await wait(500);
  }
}
