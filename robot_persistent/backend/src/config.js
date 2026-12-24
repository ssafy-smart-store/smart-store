export function getConfig(env = process.env) {
  const number = (key, fallback) => {
    const n = Number(env[key] ?? fallback);
    if (!Number.isSafeInteger(n) || n < 0) throw new Error('Invalid ' + key);
    return n;
  };
  const mode = (env.ROBOT_MODE || 'MOCK').toUpperCase();
  if (!['MOCK', 'REAL'].includes(mode)) throw new Error('Invalid ROBOT_MODE');
  if (mode === 'REAL' && !env.GATEWAY_TOKEN) throw new Error('REAL requires GATEWAY_TOKEN');
  return {
    host: env.HOST || '127.0.0.1',
    port: number('PORT', 3000),
    dbPath: env.DB_PATH || './data/store.sqlite',
    cameraUrl: env.CAMERA_SERVICE_URL || '',
    cameraPosition: env.CAMERA_POSITION || null,
    dobotCameraUrl: env.DOBOT_CAMERA_SERVICE_URL || '',
    mode,
    devFaults: mode==='MOCK' && env.ENABLE_MOCK_FAULTS==='true',
    mockDelay: number('MOCK_DELAY_MS', 1000),
    mockRecoveryDelay: number('MOCK_RECOVERY_DELAY_MS', 1000),
    taskTimeout: number('TASK_TIMEOUT_MS', 120000),
    gatewayUrl: (env.GATEWAY_URL || 'http://127.0.0.1:8000').replace(/\/$/, ''),
    gatewayToken: env.GATEWAY_TOKEN || '',
    corsOrigins: (env.CORS_ORIGINS || 'http://localhost:5173,http://localhost:5174,http://127.0.0.1:5173,http://127.0.0.1:5174').split(',').map(s=>s.trim())
  };
}
