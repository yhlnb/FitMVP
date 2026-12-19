import type { Entrance, SseEvent, VoteValue } from '../types';

export const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
export const ALLOWED_IMAGE_TYPES = new Set([
  'image/jpeg',
  'image/png',
  'image/webp',
]);

export async function validateImageFile(
  file: File,
): Promise<{ ok: true; url: string } | { ok: false; error: string }> {
  if (!ALLOWED_IMAGE_TYPES.has(file.type)) {
    return { ok: false, error: '请选择 JPG、PNG 或 WebP 格式的图片' };
  }
  if (file.size > MAX_IMAGE_BYTES) {
    return { ok: false, error: '图片大小不能超过 10 MiB' };
  }
  // CSP 仅允许同源和 data: 图片。预览只保留小图，提交仍使用原始文件。
  let bitmap: ImageBitmap | undefined;
  try {
    bitmap = await createImageBitmap(file);
    const scale = Math.min(1, 480 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error();
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return { ok: true, url: canvas.toDataURL() };
  } catch {
    return { ok: false, error: '图片无法打开或已损坏，请换一张' };
  } finally {
    bitmap?.close();
  }
}

type RequestLogin = () => Promise<void>;

async function sessionFetch(url: string, init: RequestInit, requestLogin?: RequestLogin) {
  const response = await fetch(url, init);
  if (response.status !== 401 || !requestLogin) return response;
  // 后端在处理请求前返回 401，重新登录后只重试一次。
  await requestLogin();
  return fetch(url, init);
}

export async function login(passphrase: string): Promise<void> {
  const response = await fetch('/api/session', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ passphrase }),
  });
  if (!response.ok) throw new Error(await readErrorMessage(response));
}

export async function fetchEntrances(signal?: AbortSignal, requestLogin?: RequestLogin): Promise<Entrance[]> {
  const res = await sessionFetch('/api/entrances', { signal }, requestLogin);
  if (!res.ok) {
    throw new Error('场景入口加载失败');
  }
  const data = (await res.json()) as unknown;
  if (!Array.isArray(data)) {
    throw new Error('场景入口格式异常');
  }
  return (data as Entrance[]).slice(0, 16);
}

export async function sendFeedback(
  messageId: string,
  vote: VoteValue,
  requestLogin?: RequestLogin,
): Promise<void> {
  const res = await sessionFetch('/api/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message_id: messageId, vote }),
  }, requestLogin);
  if (!res.ok) {
    throw new Error('反馈未保存，请重试');
  }
}

async function readErrorMessage(res: Response): Promise<string> {
  try {
    const data = (await res.json()) as { detail?: unknown; message?: unknown };
    if (typeof data.detail === 'string' && data.detail.trim()) {
      return data.detail.trim();
    }
    if (typeof data.message === 'string' && data.message.trim()) {
      return data.message.trim();
    }
  } catch {
    // ignore json parse failure
  }
  if (res.status === 413) return '图片不能超过 10 MiB。';
  if (res.status === 415) return '请上传有效的 JPG、PNG 或 WebP 图片。';
  if (res.status === 422) return '请写下穿搭需求或上传一张图片。';
  return '请求没有成功，请稍后重试。';
}

function parseSseBlock(block: string): SseEvent | null {
  const lines = block.split(/\r?\n/);
  let eventName = 'message';
  const dataLines: string[] = [];
  for (const line of lines) {
    if (!line || line.startsWith(':')) continue;
    if (line.startsWith('event:')) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trimStart());
    }
  }
  if (dataLines.length === 0) return null;
  const rawData = dataLines.join('\n');
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawData);
  } catch {
    return null;
  }
  if (
    eventName === 'meta' ||
    eventName === 'status' ||
    eventName === 'delta' ||
    eventName === 'cards' ||
    eventName === 'done' ||
    eventName === 'error'
  ) {
    return { type: eventName, data: parsed } as SseEvent;
  }
  return null;
}

export interface StreamChatParams {
  message: string;
  image?: File | null;
  conversationId?: string | null;
  signal?: AbortSignal;
  requestLogin?: RequestLogin;
  onEvent: (event: SseEvent) => void;
}

export async function streamChat({
  message,
  image,
  conversationId,
  signal,
  requestLogin,
  onEvent,
}: StreamChatParams): Promise<{ resetConversation: boolean }> {
  const postForm = async (cid: string | null | undefined) => {
    const form = new FormData();
    form.append('message', message);
    if (cid) {
      form.append('conversation_id', cid);
    }
    if (image) {
      form.append('image', image);
    }
    return sessionFetch('/api/chat', {
      method: 'POST',
      body: form,
      signal,
    }, requestLogin);
  };

  let resetConversation = false;
  let res: Response;
  try {
    res = await postForm(conversationId);

    // 续聊时传了未知的 conversation_id 返回 404，按新对话处理
    if (res.status === 404 && conversationId) {
      resetConversation = true;
      res = await postForm(null);
    }
  } catch {
    if (signal?.aborted) {
      return { resetConversation };
    }
    onEvent({
      type: 'error',
      data: { message: '网络暂时无法连接，请检查网络后重试。' },
    });
    return { resetConversation };
  }

  if (!res.ok) {
    const errMsg = await readErrorMessage(res);
    onEvent({ type: 'error', data: { message: errMsg } });
    return { resetConversation };
  }

  if (!res.body) {
    onEvent({
      type: 'error',
      data: { message: '连接中断，这次回答没有完成，请重试。' },
    });
    return { resetConversation };
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let sawTerminal = false;

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() ?? '';
      for (const part of parts) {
        const ev = parseSseBlock(part);
        if (!ev) continue;
        if (ev.type === 'done' || ev.type === 'error') {
          sawTerminal = true;
        }
        onEvent(ev);
      }
    }
    const tail = buffer + decoder.decode();
    if (tail.trim()) {
      const ev = parseSseBlock(tail);
      if (ev) {
        if (ev.type === 'done' || ev.type === 'error') {
          sawTerminal = true;
        }
        onEvent(ev);
      }
    }
  } catch (err) {
    if (signal?.aborted) {
      return { resetConversation };
    }
    onEvent({
      type: 'error',
      data: { message: '连接中断，这次回答没有完成，请重试。' },
    });
    return { resetConversation };
  } finally {
    reader.releaseLock();
  }

  if (!sawTerminal && !signal?.aborted) {
    onEvent({
      type: 'error',
      data: { message: '连接中断，这次回答没有完成，请重试。' },
    });
  }

  return { resetConversation };
}
