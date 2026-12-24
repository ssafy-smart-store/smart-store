// 고객 화면에만 사용하는 주문 단위 상태.
// 정상 분류/배출된 수량이 주문 총수량과 일치하면 상품 도착으로 표시.
// 로봇의 마지막 대기 위치 복귀는 관리자 공정이며 고객 수령 완료와 분리한다.
export function arrivalState(order){
  if(!order)return 'RECEIVED';
  const p=order.progress;
  if(p&&Number.isInteger(p.total_units)&&p.total_units>0&&p.completed_units===p.total_units)return 'ARRIVED';
  // 상세 조회에서 검증된 수량이 없는 과거 주문 목록 캐시는 상태로 대체한다.
  if(!p&&order.status==='COMPLETED')return 'ARRIVED';
  if(['ERROR','STOPPED','STOP_REQUESTED'].includes(order.status))return 'DELAYED';
  if(order.status==='PROCESSING')return 'IN_TRANSIT';
  return 'RECEIVED';
}
export const arrivalLabels={RECEIVED:'주문 접수',IN_TRANSIT:'상품 이송 중',ARRIVED:'상품 도착',DELAYED:'준비 지연'};
