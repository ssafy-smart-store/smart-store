function orderButton(outfit){
  const box=document.createElement('div');
  const button=document.createElement('button');
  const details=document.createElement('p');
  const status=document.createElement('p');
  box.className='order-box';
  if(!outfit.key){
    box.textContent='모두 보유 중 · 주문 없이 입을 수 있어요.';
    return box;
  }
  const label=outfit.total.toLocaleString('ko-KR')+'원 · 없는 옷만 주문';
  details.textContent=outfit.items.filter(p=>!p.owned).map(p=>p.storeName+' 1개').join(' + ');
  button.type='button';
  button.textContent=label;
  status.setAttribute('role','alert');
  button.onclick=async()=>{
    const controls=document.querySelectorAll('.order-box button,#weatherForm button,#weatherForm select');
    controls.forEach(c=>c.disabled=true);
    button.textContent='주문 접수 중…';
    status.textContent='';
    try{
      const response=await fetch('/api/ondo/orders',{method:'POST',headers:{'content-type':'application/json'},
        body:JSON.stringify({key:outfit.key}),signal:AbortSignal.timeout(10000)});
      const order=await response.json();
      if(!response.ok){status.textContent=order.error;return;}
      location.replace('/?order='+order.order_id+'#orders');
    }catch{
      status.textContent='주문 응답이 없습니다. 같은 버튼으로 다시 확인할 수 있습니다.';
    }finally{
      controls.forEach(c=>c.disabled=false);
      button.textContent=label;
    }
  };
  box.append(details,button,status);
  return box;
}
