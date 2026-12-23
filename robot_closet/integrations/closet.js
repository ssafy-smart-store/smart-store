async function openCloset(store,load){
  const panel=document.createElement('section');
  store.querySelector('h1').before(panel);
  panel.innerHTML=`
    <style>
      .ondo-market [hidden]{display:none!important}
      .ondo-market input{max-width:100%;padding:11px;border:1px solid #cadbd1;border-radius:10px;font:inherit}
      .ondo-market input[type=color]{padding:3px;height:40px}
      .ondo-market summary{cursor:pointer;font-weight:700;padding:16px 0}
      .ondo-market .piece{display:flex;gap:8px;align-items:center;padding:6px;border-bottom:1px solid #d6e1dc}
      .ondo-market .piece span{flex:1;overflow-wrap:anywhere}
      .ondo-market .piece button,.ondo-market .light{background:white;color:#155741;border:1px solid #cadbd1;padding:8px}
      .ondo-market section{margin:22px 0}
    </style>
    <form id="access" hidden>
      <label>아이디 <input name="loginId" autocomplete="username" pattern="[a-zA-Z0-9_]{4,20}" placeholder="영문, 숫자, _ 4~20자" required></label>
      <label>비밀번호 <input name="password" type="password" autocomplete="current-password" minlength="8" maxlength="64" placeholder="8~64자" required></label>
      <label hidden>닉네임 <input name="nickname" maxlength="20"></label>
      <button id="enter">로그인</button><button type="button" class="light" id="switchMode">회원가입</button>
    </form>
    <div id="personal" hidden>
      <div class="mast"><b id="welcome"></b><button id="logout" class="light">로그아웃</button></div>
      <details id="drawer" open>
        <summary id="count"></summary>
        <div id="pieces"></div>
        <form id="piece">
          <input name="name" required maxlength="60" placeholder="옷 이름" aria-label="옷 이름">
          <select name="type" aria-label="종류"><option value="top">상의</option><option value="pants">바지</option><option value="skirt">스커트</option><option value="outer">겉옷</option><option value="shoes">신발</option></select>
          <input name="color" type="color" value="#374d68" aria-label="색상">
          <label>보온<select name="warmScore"><option value="1">아주 얇음</option><option value="2">얇음</option><option value="3" selected>보통</option><option value="4">따뜻함</option><option value="5">아주 따뜻함</option></select></label>
          <select name="style" aria-label="스타일"><option value="casual">캐주얼</option><option value="formal">포멀</option><option value="sporty">스포티</option><option value="street">스트릿</option><option value="feminine">페미닌</option></select>
          <label><input name="water" type="checkbox"> 방수</label>
          <label><input name="grip" type="checkbox"> 미끄럼 방지</label>
          <button id="savePiece">옷 추가</button><button type="reset" hidden class="light">취소</button>
        </form>
      </details>
    </div>
    <p role="alert" id="notice"></p>`;
  const el=id=>document.getElementById(id);
  const auth=el('access'),form=el('piece'),pin=el('pin');
  const notice=el('notice');
  let editing,signup=false;
  const content=[...store.children].slice([...store.children].indexOf(panel)+1);
  function signedIn(active){
    auth.hidden=active;
    el('personal').hidden=!active;
    content.forEach(c=>c.hidden=!active);
  }
  signedIn(false);
  async function api(path,method='GET',data){
    const res=await fetch('/api/ondo/'+path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    const value=await res.json();
    if(res.status===401)signedIn(false);
    if(!res.ok)throw Error(value.error);
    return value;
  }
  async function run(fn){
    notice.textContent='';
    panel.inert=true;
    try{await fn();}
    catch(e){notice.textContent=e.message;}
    finally{panel.inert=false;}
  }
  el('switchMode').onclick=()=>{
    signup=!signup;
    auth.elements.nickname.parentElement.hidden=!signup;
    auth.elements.nickname.required=signup;
    auth.elements.password.autocomplete=signup?'new-password':'current-password';
    el('enter').textContent=signup?'회원가입':'로그인';
    el('switchMode').textContent=signup?'로그인':'회원가입';
  };
  auth.onsubmit=e=>{
    e.preventDefault();
    run(async()=>{
      notice.textContent='온도옷장에 연결하고 있어요…';
      await api(signup?'signup':'login','POST',Object.fromEntries(new FormData(auth)));
      auth.reset();
      notice.textContent='';
      localStorage.removeItem('smart-store-recent-orders');
      await refresh();
    });
  };
  el('logout').onclick=()=>run(async()=>{
    await api('logout','POST');
    localStorage.removeItem('smart-store-recent-orders');
    location.reload();
  });
  form.onreset=()=>{
    editing=null;
    el('savePiece').textContent='옷 추가';
    form.querySelector('[type=reset]').hidden=true;
  };
  form.onsubmit=e=>{
    e.preventDefault();
    const data=Object.fromEntries(new FormData(form));
    data.warmScore=Number(data.warmScore);
    data.water=!!data.water;
    data.grip=!!data.grip;
    run(async()=>{
      await api(editing?'closet/'+editing:'closet',editing?'PUT':'POST',data);
      form.reset();
      await refresh();
    });
  };
  async function refresh(){
    const {user,clothes}=await api('closet');
    signedIn(true);
    el('welcome').textContent=user.nickname+'님의 온도옷장';
    el('count').textContent='내 옷장 · '+clothes.length+'벌　추가 및 관리';
    el('pieces').replaceChildren();
    const prior=pin.value;
    pin.replaceChildren(new Option('기본 선택',''));
    for(const p of clothes){
      pin.add(new Option(p.name,'own-'+p.id));
      const row=document.createElement('div');
      row.className='piece';
      row.style.borderLeft='10px solid '+p.color;
      const name=document.createElement('span');
      name.textContent=p.name+' · '+[...form.elements.type.options].find(o=>o.value===p.type)?.text+' · 보온 '+p.warmScore;
      const edit=document.createElement('button'),remove=document.createElement('button');
      edit.textContent='수정';
      edit.onclick=()=>{
        editing=p.id;
        for(const field of form.elements){
          if(!field.name)continue;
          if(field.type==='checkbox')field.checked=p[field.name];
          else field.value=p[field.name];
        }
        el('savePiece').textContent='변경 저장';
        form.querySelector('[type=reset]').hidden=false;
        form.elements.name.focus();
      };
      remove.textContent='삭제';
      remove.onclick=()=>run(async()=>{
        if(!confirm(p.name+'을 옷장에서 삭제할까요?'))return;
        await api('closet/'+p.id,'DELETE');
        form.reset();
        await refresh();
      });
      row.append(name,edit,remove);
      el('pieces').append(row);
    }
    if([...pin.options].some(o=>o.value===prior))pin.value=prior;
    await load();
  }
  try{await refresh();}catch(e){if(e.message!=='다시 로그인하세요.')notice.textContent=e.message;}
}
