import {defineConfig,loadEnv} from 'vite';
import vue from '@vitejs/plugin-vue';
export default defineConfig(({mode})=>{
  const env=loadEnv(mode,process.cwd(),'');
  const target=env.VITE_BACKEND_TARGET||'http://127.0.0.1:3000';
  const proxy={
    '/api':{target,changeOrigin:true},
    '/ws':{target,changeOrigin:true,ws:true}
  };
  return {plugins:[vue()],server:{host:'127.0.0.1',port:5173,strictPort:true,proxy},preview:{host:'127.0.0.1',port:5173,strictPort:true,proxy}};
});
