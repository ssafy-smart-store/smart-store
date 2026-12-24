  user={guest:true};
  const store=document.createElement('main');
  store.className='ondo-market';
  store.innerHTML=`
    <style>
      .ondo-market{width:min(1080px,94%);margin:36px auto 70px;color:#193c34;font-family:Pretendard,"맑은 고딕",sans-serif}
      .ondo-market .mast,.ondo-market form,.ondo-market .conditions{display:flex;flex-wrap:wrap;align-items:center;gap:12px}
      .ondo-market .mast{justify-content:space-between;font-weight:700}
      .ondo-market a{color:#28584d}
      .ondo-market h1{font-size:clamp(26px,4vw,40px);line-height:1.25;margin:28px 0 16px;letter-spacing:-.04em}
      .ondo-market form,.ondo-market .order-box{padding:16px;background:#e9f1eb;border-radius:16px}
      .ondo-market label{font-size:14px;font-weight:600}
      .ondo-market select,.ondo-market button{padding:12px;color:#1d4c40;background:white;border:1px solid #d6e1dc;border-radius:10px;font:inherit;cursor:pointer}
      .ondo-market select{margin-left:8px;min-width:105px}
      .ondo-market button{background:#155741;color:white;font-weight:700;border:0}
      .ondo-market button:disabled{opacity:.55;cursor:wait}
      .ondo-market .order-box button{width:100%;margin-top:6px}
      .ondo-market .conditions{margin:16px 0;line-height:1.5}
      .ondo-market .conditions b{font-size:20px}
      .ondo-market .conditions small{color:#597467}
      .ondo-market .order-box p:empty{display:none}
      .ondo-market [role=alert]{color:#963622}
      .ondo-market .result-grid{margin-top:18px}
      .ondo-market .wardrobe-match-box{gap:12px}
      .ondo-market footer{margin-top:28px;font-size:13px}
    </style>
    <div class="mast"><span>온도옷장　×　Smart Store</span><a href="/">매장 상품 보기 →</a></div>
    <h1>오늘 날씨에 맞는 코디</h1>
    <form id="weatherForm">
      <label>기준 옷<select id="pin"></select></label>
      <label>지역<select id="city"></select></label>
      <label>외출 목적<select id="occasion"></select></label>
      <button type="submit">날씨와 추천 새로고침</button>
    </form>
    <div id="conditions" class="conditions" role="status"></div>
    <small>보유한 상의와 하의를 먼저 활용하고 없는 종류만 매장에서 추천해요 · 사진은 예시입니다. 주문하면 가상 로봇이 상품을 준비합니다.</small>`;
  const area=$('recommendationArea');
  store.append(area);
  const footer=document.createElement('footer');
  footer.innerHTML='<a href="https://open-meteo.com/" target="_blank" rel="noreferrer">날씨 데이터 제공 Open-Meteo</a>';
  store.append(footer);
  document.body.replaceChildren(store);
  const form=$('weatherForm');
  const conditions=$('conditions');
  async function load(){
    area.replaceChildren();
    conditions.textContent='현재 날씨와 매장 재고를 확인하고 있어요…';
    for(const c of form.elements)c.disabled=true;
    try{
      if(!$('city').options.length){
        const opts=await fetch('/api/ondo/options').then(r=>r.json());
        for(const city of opts.cities)$('city').add(new Option(city,city));
        for(const place of opts.places)$('occasion').add(new Option(place,place));
      }
      const query=new URLSearchParams({city:$('city').value,pin:$('pin').value,place:$('occasion').value});
      const res=await fetch('/api/ondo/recommend?'+query,{signal:AbortSignal.timeout(22000)});
      const result=await res.json();
      if(!res.ok){conditions.textContent=result.error;return;}
      const {input:w,time,city}=result.forecast;
      conditions.replaceChildren(node('b',city+' '+w.temp_c+'°C · '+w.sky),
        node('span','체감 '+w.feels_like_c+'°C　최저 '+w.temp_min_c+'° / 최고 '+w.temp_max_c+'°'),
        node('small',time.replace('T',' ')+' KST · Open-Meteo'));
      const condition=w.sky==='비'?'rain':w.sky==='눈'?'snow':'dry';
      renderOutfits(result,{paletteName:$('occasion').value,colors:['#151515','#808080','#a6c8e6','#f3ecd9']},
        {feel:w.feels_like_c,condition,layer:w.feels_like_c<12?'기온이 낮아 따뜻한 겉옷도 챙기세요.':'일교차에 맞춰 얇은 겉옷을 챙기세요.'},'women');
    }catch(e){
      conditions.textContent='연결을 확인한 후 날씨와 추천을 다시 조회하세요.';
      console.error(e);
    }finally{
      for(const c of form.elements)c.disabled=false;
    }
  }
  form.onchange=load;
  form.onsubmit=e=>{e.preventDefault();load();};
  openCloset(store,load);
