// Browser → Vite proxy → Express. Browser and WebSocket use the same origin.
async function request(path, options={}) {
  let res;
  try {
    res=await fetch('/api'+path,{
      method:options.method||'GET',
      headers:options.body!==undefined?{'Content-Type':'application/json'}:undefined,
      body:options.body!==undefined?JSON.stringify(options.body):undefined,
      signal:AbortSignal.timeout(options.timeout||12000)
    });
  }catch(e){
    const err=new Error('서버에 연결할 수 없습니다. Back 실행 상태를 확인해 주세요.');
    err.uncertain=options.method==='POST';
    throw err;
  }
  let json;
  try{json=await res.json();}catch{
    const err=new Error('서버 응답을 읽을 수 없습니다. Back 연결을 확인해 주세요.');
    err.uncertain=options.method==='POST'; throw err;
  }
  if(!res.ok){const err=new Error(json.error|| '요청 실패 ('+res.status+')');err.status=res.status;err.uncertain=options.method==='POST'&&res.status>=500;throw err;}
  return json;
}
export const api={
  restartStation:()=>request('/admin/station/restart',{method:'POST',body:{}}),
  resume:(incident,test)=>request('/admin/stage/resume',{method:'POST',body:{incident,test}}),
  check:id=>request('/admin/preflight/'+id+'/check',{method:'POST',body:{}}),
  simulate:(id,mode)=>request('/admin/preflight/'+id+'/simulate',{method:'POST',body:{mode}}),
  inspections:()=>request('/admin/inspections'),
  health:()=>request('/health'),
  products:()=>request('/products'),
  createOrder:body=>request('/orders',{method:'POST',body}),
  order:id=>request('/orders/'+id),
  orders:()=>request('/admin/orders'),
  orderDetail:id=>request('/admin/orders/'+id),
  robots:()=>request('/admin/robots'),
  recoverRobot:robot=>request('/admin/robots/'+robot+'/recover',{method:'POST',body:{}}),
  stopRobot:(robot,body)=>request('/admin/robots/'+robot+'/stop',{method:'POST',body}),
  retryRobot:(robot,body)=>request('/admin/robots/'+robot+'/retry',{method:'POST',body}),
  retry:id=>request('/admin/orders/'+id+'/retry',{method:'POST',body:{}}),
  stop:id=>request('/admin/orders/'+id+'/stop',{method:'POST',body:{}})
};
export function socketUrl(path){
  return (location.protocol==='https:'?'wss:':'ws:')+'//'+location.host+path;
}
