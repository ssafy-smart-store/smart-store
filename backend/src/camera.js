import {Readable} from 'node:stream';
import {pipeline} from 'node:stream/promises';

export function addCameraRoutes(app, cameraUrl, position = null, source = '') {
  const sourcePath = source ? '/' + source : '';
  const prefix = '/api/admin/camera' + sourcePath;
  const activeStreams = new Set();

  async function readJson(path, fallback) {
    if (!cameraUrl) return fallback;
    try {
      const upstream = await fetch(new URL(sourcePath + path, cameraUrl), {
        signal: AbortSignal.timeout(2000)
      });
      if (upstream.ok) return await upstream.json();
      await upstream.body?.cancel();
    } catch {
      // The camera can be disconnected while the rest of the application runs.
    }
    return fallback;
  }

  app.get(prefix + '/status', async (_req, res) => {
    const status = await readJson('/status', {
      connected: false, busy: false, captured_at: null
    });
    res.set('Cache-Control', 'no-store').json({
      // 기본 카메라는 서비스가 꺼져 있어도 '연결 끊김'으로 보이고, 서비스가 없다고 하면 숨긴다
      enabled: Boolean(cameraUrl) && (source ? status.enabled === true : status.enabled !== false),
      position,
      connected: status.connected,
      busy: status.busy === true,
      captured_at: status.captured_at
    });
  });

  if (!source) {
    app.get(prefix + '/distance', async (_req, res) => {
      const distance = await readJson('/distance', {captured_at: null, distance_m: null});
      res.set('Cache-Control', 'no-store').json(distance);
    });
  }

  app.get(prefix + '/rgb.mjpg', async (_req, res) => {
    if (!cameraUrl) return res.status(404).json({error: '카메라가 설정되지 않았습니다.'});

    const controller = new AbortController();
    const abort = () => controller.abort();
    const timeout = setTimeout(abort, 3000);
    activeStreams.add(controller);
    res.once('close', abort);
    try {
      const upstream = await fetch(new URL(sourcePath + '/rgb.mjpg', cameraUrl), {
        signal: controller.signal
      });
      clearTimeout(timeout);
      const contentType = upstream.headers.get('content-type');
      if (!upstream.ok || !contentType?.startsWith('multipart/x-mixed-replace;')) {
        await upstream.body?.cancel();
        return res.status(503).json({error: '카메라 영상을 받을 수 없습니다.'});
      }
      res.set({'Content-Type': contentType, 'Cache-Control': 'no-store'});
      await pipeline(Readable.fromWeb(upstream.body), res);
    } catch {
      if (!res.headersSent && !res.destroyed) {
        res.status(503).json({error: '카메라 영상을 받을 수 없습니다.'});
      }
    } finally {
      clearTimeout(timeout);
      res.off('close', abort);
      activeStreams.delete(controller);
      controller.abort();
    }
  });

  return () => {
    for (const controller of activeStreams) controller.abort();
  };
}
