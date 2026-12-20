import {createApp} from './app.js';
import {getConfig} from './config.js';
const config=getConfig();
const {server,orchestrator,close}=createApp(config);
server.listen(config.port,config.host,()=>{
  console.log(`Smart Store API: http://${config.host}:${config.port} (${config.mode})`);
  orchestrator.kick();
});
let closing=false;
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,async()=>{
  if(closing)return; closing=true;
  await close();
});
