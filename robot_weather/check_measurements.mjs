import assert from 'node:assert/strict';
import {compare} from './backend/src/verification.js';
const identity=[1,0,0,0,0,1,0,0,0,0,1,0];
const group=(n,row)=>Object.fromEntries(Array.from({length:n},(_,k)=>[k,[...row]]));
const reference={tray:['1'],goods:group(24,identity),base:identity,frames:group(5,identity),arms:group(5,[0,0,0,0])};
function test(change,ok=false){
  const current=structuredClone(reference);
  change(current);
  assert.equal(compare(reference,current).length===0,ok);
}
test(x=>x.goods[1][3]=5,true);
test(x=>x.goods[1][3]=5.1);
test(x=>x.tray=[]);
test(x=>{x.goods[1][3]=4;x.base[3]=-4;});
test(x=>x.arms[1][0]=2,true);
test(x=>x.arms[1][0]=-2.01);
test(x=>x.frames[0][3]=10);
test(x=>x.base[7]=NaN);
test(x=>x.base[0]=1.1);
test(x=>x.base=[0,-1,0,0,1,0,0,0,0,0,1,0]);
test(x=>delete x.goods[7]);
test(x=>x.arms[4].pop());
assert(compare(null,reference).length);
console.log('Pose limits and invalid measurements OK');
