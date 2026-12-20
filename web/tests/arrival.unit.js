import {test} from 'node:test';
import assert from 'node:assert/strict';
import {arrivalState} from '../src/orderArrival.js';
const order=(status,completed,total)=>({status,progress:{completed_units:completed,total_units:total}});
test('Never shows arrival while only part of a multi-product order is delivered',()=>{
  assert.equal(arrivalState(order('PENDING',0,3)),'RECEIVED');
  assert.equal(arrivalState(order('PROCESSING',0,3)),'IN_TRANSIT');
  assert.equal(arrivalState(order('PROCESSING',1,3)),'IN_TRANSIT');
  assert.equal(arrivalState(order('PROCESSING',2,3)),'IN_TRANSIT');
});
test('Customer sees arrival after last successful output, without waiting for standby',()=>{
  assert.equal(arrivalState(order('PROCESSING',3,3)),'ARRIVED');
  assert.equal(arrivalState(order('COMPLETED',3,3)),'ARRIVED');
  assert.equal(arrivalState(order('ERROR',3,3)),'ARRIVED');
});
test('Failed or stopped partial orders show delay; no empty or invalid total can imply arrival',()=>{
  assert.equal(arrivalState(order('ERROR',1,3)),'DELAYED');
  assert.equal(arrivalState(order('STOPPED',2,3)),'DELAYED');
  assert.equal(arrivalState(order('STOP_REQUESTED',0,3)),'DELAYED');
  assert.notEqual(arrivalState(order('PROCESSING',0,0)),'ARRIVED');
  assert.notEqual(arrivalState(order('COMPLETED',1,3)),'ARRIVED');
});
