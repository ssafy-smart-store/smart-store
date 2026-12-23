import {ref,watch,onBeforeUnmount} from 'vue';
import {socketUrl} from './api.js';
// An inactive/changed subscription closes its previous socket.
// Polling is handled by the view to recover missed or delayed events.
export function useLive(path,onMessage,onConnect=()=>{}){
  const connected=ref(false);
  let ws=null, retry=null, generation=0, retryCount=0, disposed=false;
  function cleanup(){
    generation++; connected.value=false;clearTimeout(retry);retry=null;
    if(ws){ws.onclose=null;ws.onopen=null;ws.onmessage=null;ws.onerror=null;ws.close();ws=null;}
  }
  function connect(current){
    if(!current||disposed)return;
    const g=generation;
    try{
      ws=new WebSocket(socketUrl(current));
      ws.onopen=()=>{
        if(g!==generation)return;connected.value=true;retryCount=0;onConnect();
      };
      ws.onmessage=event=>{
        if(g!==generation)return;
        try{onMessage(JSON.parse(event.data));}catch(e){console.warn('Invalid socket event',e);}
      };
      ws.onerror=()=>{if(g===generation)connected.value=false;};
      ws.onclose=()=>{
        if(g!==generation||disposed)return;
        connected.value=false;
        retry=setTimeout(()=>connect(current),Math.min(1000*2**retryCount++,10000));
      };
    }catch{if(g===generation)retry=setTimeout(()=>connect(current),3000);}
  }
  watch(path,current=>{cleanup();retryCount=0;connect(current);},{immediate:true});
  onBeforeUnmount(()=>{disposed=true;cleanup();});
  return {connected};
}
