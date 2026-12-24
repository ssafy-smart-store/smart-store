export const money=n=>new Intl.NumberFormat('ko-KR').format(n??0)+'원';
export const number=n=>new Intl.NumberFormat('ko-KR').format(n??0);
export const orderNumber=id=> 'ORD-'+String(id).padStart(4,'0');
export const dateTime=iso=>iso?new Intl.DateTimeFormat('ko-KR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(iso)):'—';
export const statuses={PENDING:'대기',PROCESSING:'처리 중',COMPLETED:'완료',ERROR:'오류',STOPPED:'정지',STOP_REQUESTED:'정지 요청 중',RUNNING:'작업 중',FAILED:'실패',IDLE:'대기',HOMING:'Home 복귀 중',RESTARTING:'재시작 중'};
export const steps={preflight:'장비 준비 대기',navigate_shelf:'진열대 이동',pick:'상품 집기 및 적재',navigate_conveyor:'상품 운반',unload:'상품 하역',inspect:'ArUco 마커 검수',sort:'상품 분류',navigate_standby:'대기 위치 복귀',COMPLETED:'출고 완료'};
export const robots={turtlebot3:'TurtleBot3',so101:'SO-101',dobot:'Dobot',conveyor:'컨베이어'};
export function progress(o){
  const p=o?.progress;
  return p?.total_tasks?Math.min(100,Math.round(100*p.completed_tasks/p.total_tasks)):0;
}
export function readLocal(key,fallback){
  try{return JSON.parse(localStorage.getItem(key))??fallback;}catch{return fallback;}
}
export function writeLocal(key,value){try{localStorage.setItem(key,JSON.stringify(value));}catch{}}
