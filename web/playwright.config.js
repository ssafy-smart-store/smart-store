import {defineConfig} from '@playwright/test';
import {resolve} from 'node:path';
export default defineConfig({
  testDir:'./tests',
  fullyParallel:false,
  workers:1,
  timeout:45000,
  expect:{timeout:20000},
  use:{
    baseURL:'http://127.0.0.1:5173',
    browserName:'chromium',
    headless:true,
    launchOptions:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,args:['--no-sandbox','--disable-dev-shm-usage','--disable-gpu']}:{},
    screenshot:'only-on-failure'
  },
  webServer:[
    {command:'node src/server.js',cwd:resolve('../backend'),env:{PORT:'3010',HOST:'127.0.0.1',DB_PATH:':memory:',ROBOT_MODE:'MOCK',ENABLE_MOCK_FAULTS:'true',MOCK_DELAY_MS:'450',MOCK_RECOVERY_DELAY_MS:'750'},url:'http://127.0.0.1:3010/api/health',reuseExistingServer:false,timeout:30000},
    {command:'npm run dev',env:{VITE_BACKEND_TARGET:'http://127.0.0.1:3010'},url:'http://127.0.0.1:5173',reuseExistingServer:false,timeout:30000},
  ],
  reporter:'list'
});
