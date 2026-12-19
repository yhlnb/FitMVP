import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { ReadingView } from '../components/ReadingView';
import { login, streamChat } from '../lib/api';
import {
  MAX_DRAFT_LENGTH,
  appendDraftPrompt,
  countDraftChars,
  fillEntrancePrompt,
  getDraftLimitState,
  getItemDisplayLink,
  getItemDisplayPrice,
  shouldUseFullLayout,
} from '../lib/format';
import { pickPlacesForCount } from '../lib/orbitPlaces';
import type { CardsPayload, Entrance, ItemCard } from '../types';

const SAMPLE_ENTRANCES: Entrance[] = [
  {
    id: 'weekend',
    title: '城市周末',
    subtitle: '复古工装，适合 10–18℃',
    look_id: '061',
    image: {
      w480: '/api/images/480/aaa.webp',
      w1200: '/api/images/1200/aaa.webp',
      alt: '城市周末搭配',
    },
    prompt: '帮我搭一套 {场景} 穿搭，{温区}',
    chips: { 场景: '城市周末', 温区: '10–18℃' },
  },
  {
    id: 'office',
    title: '通勤办公',
    subtitle: '灰阶叠穿，适合 0–8℃',
    look_id: '071',
    image: null,
    prompt: '帮我搭一套 {场景} 穿搭，{温区}',
    chips: { 场景: '通勤办公', 温区: '0–8℃' },
  },
];

function makeSseResponse(chunks: string[]): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk));
      }
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { 'Content-Type': 'text/event-stream' },
  });
}

function sse(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

describe('format & layout helpers', () => {
  it('replaces entrance prompt placeholders and appends without losing existing draft', () => {
    const filled = fillEntrancePrompt(SAMPLE_ENTRANCES[0]);
    expect(filled).toBe('帮我搭一套 城市周末 穿搭，10–18℃');

    const res = appendDraftPrompt('想穿宽松外套', filled);
    expect(res).toEqual({
      ok: true,
      value: '想穿宽松外套，帮我搭一套 城市周末 穿搭，10–18℃',
    });
  });

  it('picks foreground places in descending scale order and caps at 16', () => {
    const three = pickPlacesForCount(3);
    expect(three).toHaveLength(3);
    expect(three[0][2]).toBeGreaterThanOrEqual(three[1][2]);
    expect(three[1][2]).toBeGreaterThanOrEqual(three[2][2]);
    expect(pickPlacesForCount(30)).toHaveLength(16);
  });

  it('switches between v0.1 and full layout per look based on from_look and image presence', () => {
    const baseItem: ItemCard = {
      id: 'item-1',
      role: 'item',
      category: '外套',
      name: '牛仔工装夹克',
      brand: 'BrandA',
      price_amount: '1290',
      price_currency: 'CNY',
      price_label: '1290 CNY',
      product_url: 'https://example.com/jacket',
      link_kind: 'product',
      link_label: '商品页',
      image: { w480: '/a.webp', w1200: '/a-lg.webp' },
    };

    // Independent images on all items -> full layout
    expect(shouldUseFullLayout([baseItem])).toBe(true);

    // Any item with from_look -> v0.1 layout
    expect(
      shouldUseFullLayout([
        baseItem,
        {
          ...baseItem,
          id: 'item-2',
          image: { w480: '/b.webp', w1200: '/b-lg.webp', from_look: '061' },
        },
      ]),
    ).toBe(false);

    // Any item missing image -> v0.1 layout
    expect(shouldUseFullLayout([{ ...baseItem, image: null }])).toBe(false);
    expect(shouldUseFullLayout([])).toBe(false);
  });

  it('formats all four price and link combinations accurately', () => {
    const template: ItemCard = {
      id: 'i',
      role: 'item',
      category: '上衣',
      name: '羊毛针织衫',
      brand: null,
      price_amount: null,
      price_currency: null,
      price_label: null,
      product_url: null,
      link_kind: null,
      link_label: null,
      image: null,
    };

    // 1. 有价、有商品页
    const c1: ItemCard = {
      ...template,
      price_amount: '890',
      price_currency: 'CNY',
      price_label: '890 CNY',
      product_url: 'https://shop.example.com/p/1',
      link_kind: 'product',
      link_label: '商品页',
    };
    expect(getItemDisplayPrice(c1)).toBe('890 CNY');
    expect(getItemDisplayLink(c1)).toEqual({
      label: '商品页',
      url: 'https://shop.example.com/p/1',
      host: 'shop.example.com',
    });

    // 2. 缺价、只有品牌页
    const c2: ItemCard = {
      ...template,
      price_label: '价格待补',
      product_url: 'https://brand.example.org/lookbook',
      link_kind: 'look_page',
      link_label: '品牌页（同款待找）',
    };
    expect(getItemDisplayPrice(c2)).toBe('价格待补');
    expect(getItemDisplayLink(c2)).toEqual({
      label: '品牌页（同款待找）',
      url: 'https://brand.example.org/lookbook',
      host: 'brand.example.org',
    });

    // 3. 有价、缺链接
    const c3: ItemCard = {
      ...template,
      price_label: '120 USD',
      product_url: null,
      link_label: '链接待补',
    };
    expect(getItemDisplayPrice(c3)).toBe('120 USD');
    expect(getItemDisplayLink(c3)).toEqual({
      label: '链接待补',
      url: null,
      host: null,
    });

    // 4. 均缺
    const c4: ItemCard = { ...template };
    expect(getItemDisplayPrice(c4)).toBe('价格待补');
    expect(getItemDisplayLink(c4)).toEqual({
      label: '链接待补',
      url: null,
      host: null,
    });
  });

  it('tracks the 1000-char draft limit by trimmed Unicode code points', () => {
    expect(MAX_DRAFT_LENGTH).toBe(1000);
    expect(countDraftChars('  😀a  ')).toBe(2);

    const normal = getDraftLimitState('短需求');
    expect(normal.showCounter).toBe(false);
    expect(normal.isOver).toBe(false);

    const near = getDraftLimitState('字'.repeat(950));
    expect(near.showCounter).toBe(true);
    expect(near.isOver).toBe(false);
    expect(near.remaining).toBe(50);
    expect(near.label).toBe('剩余 50 字');

    const exact = getDraftLimitState(`  ${'字'.repeat(1000)}  `);
    expect(exact.showCounter).toBe(true);
    expect(exact.isOver).toBe(false);
    expect(exact.remaining).toBe(0);
    expect(exact.label).toBe('剩余 0 字');

    const over = getDraftLimitState('字'.repeat(1002));
    expect(over.showCounter).toBe(true);
    expect(over.isOver).toBe(true);
    expect(over.remaining).toBe(-2);
    expect(over.label).toBe('已超出 2 字');

    const appendedOk = appendDraftPrompt('字'.repeat(990), '短');
    expect(appendedOk.ok).toBe(true);
    const appendedOver = appendDraftPrompt('字'.repeat(999), '长一点');
    expect(appendedOver.ok).toBe(false);
  });
});

describe('App SSE flows & v0.1 / full rendering', () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('handles recommendation SSE sequence, appends delta after cards, renders 4 price/link cases, and supports feedback', async () => {
    const cardsPayload: CardsPayload = {
      looks: [
        {
          id: '061',
          title: '复古工装周末套',
          image: { w480: '/api/images/480/l1.webp', w1200: '/api/images/1200/l1.webp' },
          source_page_url: 'https://source.example.com/look-61',
          temp_mark: '10-18',
          item_ids: ['i1', 'i2', 'i3', 'i4'],
        },
        {
          id: '062',
          title: '独立单品图完整版套',
          image: { w480: '/api/images/480/l2.webp', w1200: '/api/images/1200/l2.webp' },
          source_page_url: 'https://source.example.com/look-62',
          temp_mark: '15-22',
          item_ids: ['i5'],
        },
      ],
      items: [
        {
          id: 'i1',
          role: 'item',
          category: '外套',
          name: '牛仔工装夹克',
          brand: 'WorkBrand',
          price_amount: '1280',
          price_currency: 'CNY',
          price_label: '1280 CNY',
          product_url: 'https://shop.example.com/jacket',
          link_kind: 'product',
          link_label: '商品页',
          image: {
            w480: '/api/images/480/l1.webp',
            w1200: '/api/images/1200/l1.webp',
            from_look: '061',
          },
        },
        {
          id: 'i2',
          role: 'alt',
          category: '下装',
          name: '高腰直筒牛仔裤',
          brand: null,
          price_amount: null,
          price_currency: null,
          price_label: '价格待补',
          product_url: 'https://brand.example.com/look61',
          link_kind: 'look_page',
          link_label: '品牌页（同款待找）',
          image: {
            w480: '/api/images/480/l1.webp',
            w1200: '/api/images/1200/l1.webp',
            from_look: '061',
          },
        },
        {
          id: 'i3',
          role: 'anchor',
          category: '鞋履',
          name: '压纹便士乐福鞋',
          brand: 'ShoeLab',
          price_amount: '680',
          price_currency: 'CNY',
          price_label: '680 CNY',
          product_url: null,
          link_kind: null,
          link_label: '链接待补',
          image: {
            w480: '/api/images/480/l1.webp',
            w1200: '/api/images/1200/l1.webp',
            from_look: '061',
          },
        },
        {
          id: 'i4',
          role: 'item',
          category: '配饰',
          name: '细皮带',
          brand: null,
          price_amount: null,
          price_currency: null,
          price_label: '价格待补',
          product_url: null,
          link_kind: null,
          link_label: '链接待补',
          image: null,
        },
        {
          id: 'i5',
          role: 'item',
          category: '外套',
          name: '独立图西装外套',
          brand: 'TailorCo',
          price_amount: '1500',
          price_currency: 'CNY',
          price_label: '1500 CNY',
          product_url: 'https://shop.example.com/blazer',
          link_kind: 'product',
          link_label: '商品页',
          image: {
            w480: '/api/images/480/i5.webp',
            w1200: '/api/images/1200/i5.webp',
          },
        },
      ],
      gaps: [],
    };

    fetchMock.mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/entrances') {
        return Promise.resolve(
          new Response(JSON.stringify(SAMPLE_ENTRANCES), { status: 200 }),
        );
      }
      if (url === '/api/chat') {
        return Promise.resolve(
          makeSseResponse([
            sse('meta', { conversation_id: 'conv-1', message_id: 'msg-1' }),
            sse('status', { stage: 'understanding' }),
            sse('delta', { text: '好的，帮你找 **10–18℃ 城市周末** 的工装搭配。' }),
            sse('status', { stage: 'matching' }),
            sse('status', { stage: 'checking' }),
            sse('cards', cardsPayload),
            sse('status', { stage: 'writing' }),
            sse('delta', { text: '\n\n这套用短款工装夹克拉高腰线，下装配直筒裤。' }),
            sse('done', { message_id: 'msg-1' }),
          ]),
        );
      }
      if (url === '/api/feedback') {
        return Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 }));
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    // Click scene entrance card -> appends to draft without auto-submitting
    const weekendBtn = await screen.findByRole('button', {
      name: /城市周末/,
    });
    await user.click(weekendBtn);
    const input = screen.getByPlaceholderText('今天想怎么穿？') as HTMLInputElement;
    expect(input.value).toBe('帮我搭一套 城市周末 穿搭，10–18℃');

    // Submit form
    await user.click(screen.getByRole('button', { name: '发送需求' }));

    // Wait for reduced-motion transition to reveal reading view and both deltas to render
    await waitFor(() => {
      expect(screen.getByRole('button', { name: '返回编辑' })).toBeVisible();
      expect(screen.getByText(/短款工装夹克拉高腰线/)).toBeVisible();
    });
    expect(screen.getByText('10–18℃ 城市周末')).toBeInTheDocument();

    // Look 1 has from_look items -> v0.1 layout
    const resultBox = document.querySelector('[data-layout-mode]') as HTMLElement;
    expect(resultBox.dataset.layoutMode).toBe('v0.1');

    // Check all 4 price & link rows
    expect(screen.getByText('1280 CNY')).toBeInTheDocument();
    expect(screen.getByText('商品页')).toBeInTheDocument();
    expect(screen.getByText('品牌页（同款待找）')).toBeInTheDocument();
    expect(screen.getByText('680 CNY')).toBeInTheDocument();
    expect(screen.getAllByText('价格待补').length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText('链接待补').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText('近似色')).toBeInTheDocument();
    expect(screen.getByText('对应你的单品')).toBeInTheDocument();

    // Open item detail for v0.1 from_look item -> shows caption, hides 查看整套搭配
    await user.click(screen.getByRole('button', { name: /牛仔工装夹克/ }));
    const detailDialog = document.getElementById('product') as HTMLElement;
    expect(within(detailDialog).getByText('搭配原图，单品图待补')).toBeInTheDocument();
    expect(within(detailDialog).queryByText('查看整套搭配')).not.toBeInTheDocument();
    expect(
      within(detailDialog).getByRole('link', { name: /商品页/ }),
    ).toHaveAttribute('href', 'https://shop.example.com/jacket');
    await user.click(within(detailDialog).getByRole('button', { name: '关闭单品详情' }));

    // Open item detail for missing-link item -> plain text 链接待补, not a link
    await user.click(screen.getByRole('button', { name: /细皮带/ }));
    expect(within(detailDialog).queryByRole('link', { name: /链接待补/ })).not.toBeInTheDocument();
    expect(within(detailDialog).getByText('链接待补')).toBeInTheDocument();
    await user.click(within(detailDialog).getByRole('button', { name: '关闭单品详情' }));

    // Paginate to Look 2 (all items have independent image) -> switches to full layout
    await user.click(screen.getByRole('button', { name: '下一套' }));
    expect(document.querySelector('[data-layout-mode]')?.getAttribute('data-layout-mode')).toBe(
      'full',
    );
    expect(screen.getByText('2/2')).toBeInTheDocument();

    // Open item detail for full layout item -> shows 查看整套搭配
    await user.click(screen.getByRole('button', { name: /独立图西装外套/ }));
    expect(within(detailDialog).getByText('查看整套搭配')).toBeInTheDocument();
    await user.click(within(detailDialog).getByRole('button', { name: '关闭单品详情' }));

    // Feedback vote works after done
    const upBtn = screen.getByRole('button', { name: '赞' });
    await user.click(upBtn);
    await waitFor(() => {
      expect(upBtn).toHaveAttribute('aria-pressed', 'true');
    });
  });

  it('handles smalltalk SSE sequence without rendering empty cards or false gaps', async () => {
    fetchMock.mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/entrances') {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url === '/api/chat') {
        return Promise.resolve(
          makeSseResponse([
            sse('meta', { conversation_id: 'conv-chat', message_id: 'msg-chat' }),
            sse('status', { stage: 'understanding' }),
            sse('delta', { text: '你好！告诉我你想去的场合和温度，我来帮你挑搭配。' }),
            sse('cards', { looks: [], items: [], gaps: [] }),
            sse('done', { message_id: 'msg-chat' }),
          ]),
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    const input = screen.getByPlaceholderText('今天想怎么穿？');
    await user.type(input, '你好呀');
    await user.click(screen.getByRole('button', { name: '发送需求' }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: '返回编辑' })).toBeVisible();
      expect(screen.getByText(/告诉我你想去的场合和温度/)).toBeVisible();
    });

    expect(document.querySelector('[data-layout-mode]')).toBeNull();
    expect(document.querySelector('.gap')).toBeNull();
    expect(screen.getByRole('button', { name: '赞' })).toBeInTheDocument();
  });

  it('preserves user input on SSE error and allows retry to succeed', async () => {
    let chatAttempts = 0;
    fetchMock.mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/entrances') {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url === '/api/chat') {
        chatAttempts += 1;
        if (chatAttempts === 1) {
          return Promise.resolve(
            makeSseResponse([
              sse('meta', { conversation_id: 'conv-err', message_id: 'msg-err' }),
              sse('status', { stage: 'understanding' }),
              sse('error', { message: '这次搭配没能完成，请稍后重试。' }),
            ]),
          );
        }
        return Promise.resolve(
          makeSseResponse([
            sse('meta', { conversation_id: 'conv-ok', message_id: 'msg-ok' }),
            sse('delta', { text: '重试成功，这是为你准备的建议。' }),
            sse('cards', { looks: [], items: [], gaps: [] }),
            sse('done', { message_id: 'msg-ok' }),
          ]),
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    const input = screen.getByPlaceholderText('今天想怎么穿？');
    await user.type(input, '周末降温怎么穿');
    await user.click(screen.getByRole('button', { name: '发送需求' }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: '返回编辑' })).toBeVisible();
      expect(screen.getByText(/这次搭配没能完成，请稍后重试/)).toBeVisible();
    });

    // Incomplete turn has no vote buttons and preserves user request
    expect(screen.queryByRole('button', { name: '赞' })).not.toBeInTheDocument();
    expect(screen.getByText('周末降温怎么穿')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '修改需求' })).toBeInTheDocument();

    // Retry succeeds
    await user.click(screen.getByRole('button', { name: '重试' }));
    await waitFor(() => {
      expect(screen.getByText(/重试成功，这是为你准备的建议/)).toBeInTheDocument();
    });
    expect(chatAttempts).toBe(2);
    expect(screen.getByRole('button', { name: '赞' })).toBeInTheDocument();
  });

  it('retries as a new conversation on 404 follow-up, reverts failed feedback, and never renders raw HTML', async () => {
    let chatCalls = 0;
    let feedbackCalls = 0;
    fetchMock.mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/entrances') {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url === '/api/chat') {
        chatCalls += 1;
        const form = init?.body as FormData | undefined;
        const cid = form?.get('conversation_id');
        if (chatCalls === 1) {
          return Promise.resolve(
            makeSseResponse([
              sse('meta', { conversation_id: 'conv-stale', message_id: 'm1' }),
              sse('delta', { text: '安全正文 <img src=x onerror=alert(1)> **加粗重点**' }),
              sse('cards', { looks: [], items: [], gaps: [] }),
              sse('done', { message_id: 'm1' }),
            ]),
          );
        }
        if (cid === 'conv-stale') {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: '找不到这段对话。' }), { status: 404 }),
          );
        }
        return Promise.resolve(
          makeSseResponse([
            sse('meta', { conversation_id: 'conv-fresh', message_id: 'm2' }),
            sse('delta', { text: '已作为新对话继续回答。' }),
            sse('cards', { looks: [], items: [], gaps: [] }),
            sse('done', { message_id: 'm2' }),
          ]),
        );
      }
      if (url === '/api/feedback') {
        feedbackCalls += 1;
        return Promise.resolve(new Response(JSON.stringify({ detail: 'err' }), { status: 500 }));
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByPlaceholderText('今天想怎么穿？'), '第一轮');
    await user.click(screen.getByRole('button', { name: '发送需求' }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: '返回编辑' })).toBeVisible();
      expect(screen.getByText('加粗重点')).toBeVisible();
    });

    // Raw HTML is escaped as text, never rendered as an <img>
    expect(document.querySelector('img[src="x"]')).toBeNull();
    expect(screen.getByText(/<img src=x/)).toBeInTheDocument();

    // Feedback failure reverts vote and displays error message
    const upBtn = screen.getByRole('button', { name: '赞' });
    await user.click(upBtn);
    await waitFor(() => {
      expect(screen.getByText('反馈未保存，请重试')).toBeInTheDocument();
    });
    expect(upBtn).toHaveAttribute('aria-pressed', 'false');
    expect(feedbackCalls).toBe(1);

    // Follow-up hits 404 with stale conversation_id and automatically retries without it
    const followInput = screen.getByPlaceholderText('想调整哪里？');
    await user.type(followInput, '追问一句');
    await user.click(screen.getByRole('button', { name: '发送追问' }));

    await waitFor(() => {
      expect(screen.getByText('已作为新对话继续回答。')).toBeInTheDocument();
    });
    expect(chatCalls).toBe(3);
  });

  it('emits an error event and allows retry when fetch rejects offline, and stays silent on abort', async () => {
    let chatCalls = 0;
    fetchMock.mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/entrances') {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url === '/api/chat') {
        chatCalls += 1;
        if (chatCalls === 1) {
          return Promise.reject(new TypeError('Failed to fetch'));
        }
        return Promise.resolve(
          makeSseResponse([
            sse('meta', { conversation_id: 'conv-net', message_id: 'm-net' }),
            sse('delta', { text: '网络恢复后回答成功。' }),
            sse('cards', { looks: [], items: [], gaps: [] }),
            sse('done', { message_id: 'm-net' }),
          ]),
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByPlaceholderText('今天想怎么穿？'), '断网测试');
    await user.click(screen.getByRole('button', { name: '发送需求' }));

    await waitFor(() => {
      expect(screen.getByText(/网络暂时无法连接/)).toBeVisible();
    });
    expect(screen.queryByText('正在理解需求')).not.toBeInTheDocument();

    // Retry succeeds after network recovers
    await user.click(screen.getByRole('button', { name: '重试' }));
    await waitFor(() => {
      expect(screen.getByText('网络恢复后回答成功。')).toBeInTheDocument();
    });

    // Aborted POST resolves cleanly without emitting error event
    const ac = new AbortController();
    fetchMock.mockImplementationOnce(() => {
      ac.abort();
      return Promise.reject(new DOMException('Aborted', 'AbortError'));
    });
    const events: unknown[] = [];
    await streamChat({
      message: '中断测试',
      signal: ac.signal,
      onEvent: (ev) => events.push(ev),
    });
    expect(events).toEqual([]);
  });

  it('only shows retry on the latest failed turn and disables retry while streaming', async () => {
    let chatCalls = 0;
    let releaseThirdStream = () => {};

    fetchMock.mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/entrances') {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url === '/api/chat') {
        chatCalls += 1;
        if (chatCalls === 1) {
          return Promise.resolve(
            makeSseResponse([
              sse('meta', { conversation_id: 'conv-hist', message_id: 'm1' }),
              sse('delta', { text: '第一轮成功。' }),
              sse('cards', { looks: [], items: [], gaps: [] }),
              sse('done', { message_id: 'm1' }),
            ]),
          );
        }
        if (chatCalls === 2) {
          return Promise.resolve(
            makeSseResponse([
              sse('meta', { conversation_id: 'conv-hist', message_id: 'm2' }),
              sse('error', { message: '第二轮失败。' }),
            ]),
          );
        }
        const encoder = new TextEncoder();
        const stream = new ReadableStream<Uint8Array>({
          start(controller) {
            controller.enqueue(
              encoder.encode(
                sse('meta', { conversation_id: 'conv-hist', message_id: 'm3' }) +
                  sse('status', { stage: 'understanding' }),
              ),
            );
            releaseThirdStream = () => {
              controller.enqueue(
                encoder.encode(
                  sse('delta', { text: '第三轮完成。' }) +
                    sse('cards', { looks: [], items: [], gaps: [] }) +
                    sse('done', { message_id: 'm3' }),
                ),
              );
              controller.close();
            };
          },
        });
        return Promise.resolve(
          new Response(stream, {
            status: 200,
            headers: { 'Content-Type': 'text/event-stream' },
          }),
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByPlaceholderText('今天想怎么穿？'), '第一轮');
    await user.click(screen.getByRole('button', { name: '发送需求' }));
    await waitFor(() => {
      expect(screen.getByText('第一轮成功。')).toBeVisible();
    });

    // Second turn fails -> retry is available on the latest turn
    const followInput = screen.getByPlaceholderText('想调整哪里？');
    await user.type(followInput, '第二轮失败追问');
    await user.click(screen.getByRole('button', { name: '发送追问' }));
    await waitFor(() => {
      expect(screen.getByText(/第二轮失败。（回答未完成）/)).toBeVisible();
    });
    expect(screen.getByRole('button', { name: '重试' })).toBeEnabled();

    // Start a third turn while second turn failed -> earlier turn no longer shows Retry
    await user.type(followInput, '第三轮新追问');
    await user.click(screen.getByRole('button', { name: '发送追问' }));
    await waitFor(() => {
      expect(screen.getByText('正在理解需求')).toBeVisible();
    });
    expect(screen.queryByRole('button', { name: '重试' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: '修改需求' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '发送追问' })).toBeDisabled();

    // Complete third turn -> follow-up input becomes usable again
    releaseThirdStream();
    await waitFor(() => {
      expect(screen.getByText('第三轮完成。')).toBeVisible();
    });
    expect(screen.getByRole('button', { name: '发送追问' })).toBeEnabled();
  });

  it('disables retry button on ReadingView when isStreaming is true', () => {
    render(
      <ReadingView
        visible
        isStreaming
        turns={[
          {
            localId: 't-1',
            messageId: null,
            userText: '失败问题',
            userImageUrl: null,
            userImageFile: null,
            answerText: '',
            stage: null,
            cards: null,
            activeLookIndex: 0,
            status: 'error',
            errorMessage: '已中断',
            vote: null,
            votePending: false,
            voteError: null,
            firstDeltaVisibleAt: null,
          },
        ]}
        followDraft=""
        followImage={null}
        followWarning={null}
        onFollowDraftChange={vi.fn()}
        onFollowImageChange={vi.fn()}
        onFollowWarning={vi.fn()}
        onSubmitFollowUp={vi.fn()}
        onReturnToEdit={vi.fn()}
        onChangeLookIndex={vi.fn()}
        onOpenItemDetail={vi.fn()}
        onOpenLightbox={vi.fn()}
        onVote={vi.fn()}
        onRetryTurn={vi.fn()}
        onEditFailedTurn={vi.fn()}
      />,
    );
    expect(screen.getByRole('button', { name: '重试' })).toBeDisabled();
  });

  it('shows exact 429, 409, and 422 messages on homepage without clearing input', async () => {
    let mode: '429' | '429-no-header' | '409' | '422' = '429';
    fetchMock.mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/entrances') {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url === '/api/chat') {
        if (mode === '429') {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: '提问太频繁，请稍后再试。' }), {
              status: 429,
              headers: { 'Retry-After': '12' },
            }),
          );
        }
        if (mode === '429-no-header') {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: '提问太频繁，请稍后再试。' }), {
              status: 429,
            }),
          );
        }
        if (mode === '409') {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: '上一条还在回答，请稍等。' }), {
              status: 409,
            }),
          );
        }
        return Promise.resolve(
          new Response(JSON.stringify({ detail: '需求请控制在 1000 字以内。' }), {
            status: 422,
          }),
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    const input = screen.getByPlaceholderText('今天想怎么穿？') as HTMLInputElement;
    await user.type(input, '周末 15℃ 复古工装');

    // 429 with Retry-After
    await user.click(screen.getByRole('button', { name: '发送需求' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('提问太频繁，请 12 秒后再试');
    });
    expect(input.value).toBe('周末 15℃ 复古工装');
    expect(document.getElementById('receipt')).toHaveAttribute('hidden');

    // 429 without Retry-After falls back to backend detail
    mode = '429-no-header';
    await user.click(screen.getByRole('button', { name: '发送需求' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('提问太频繁，请稍后再试。');
    });
    expect(input.value).toBe('周末 15℃ 复古工装');

    // 409 concurrent reply
    mode = '409';
    await user.click(screen.getByRole('button', { name: '发送需求' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('上一条还在回答，请稍等');
    });
    expect(input.value).toBe('周末 15℃ 复古工装');

    // 422 shows backend detail verbatim
    mode = '422';
    await user.click(screen.getByRole('button', { name: '发送需求' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('需求请控制在 1000 字以内。');
    });
    expect(input.value).toBe('周末 15℃ 复古工装');
  });

  it('shows 429, 409, and 422 messages on follow-up without clearing draft or appending failed turns', async () => {
    let chatCall = 0;
    fetchMock.mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/entrances') {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url === '/api/chat') {
        chatCall += 1;
        if (chatCall === 1) {
          return Promise.resolve(
            makeSseResponse([
              sse('meta', { conversation_id: 'conv-guard', message_id: 'm1' }),
              sse('delta', { text: '第一轮正常回答。' }),
              sse('cards', { looks: [], items: [], gaps: [] }),
              sse('done', { message_id: 'm1' }),
            ]),
          );
        }
        if (chatCall === 2) {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: '提问太频繁，请稍后再试。' }), {
              status: 429,
              headers: { 'Retry-After': '8' },
            }),
          );
        }
        if (chatCall === 3) {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: '上一条还在回答，请稍等。' }), {
              status: 409,
            }),
          );
        }
        return Promise.resolve(
          new Response(JSON.stringify({ detail: '需求文案不符合要求，请调整。' }), {
            status: 422,
          }),
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByPlaceholderText('今天想怎么穿？'), '第一轮');
    await user.click(screen.getByRole('button', { name: '发送需求' }));
    await waitFor(() => {
      expect(screen.getByText('第一轮正常回答。')).toBeVisible();
    });

    const followInput = screen.getByPlaceholderText('想调整哪里？') as HTMLInputElement;
    await user.type(followInput, '把裤子换成深灰西裤');

    // 429
    await user.click(screen.getByRole('button', { name: '发送追问' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('提问太频繁，请 8 秒后再试');
    });
    expect(followInput.value).toBe('把裤子换成深灰西裤');
    expect(document.querySelectorAll('#thread article')).toHaveLength(1);

    // 409
    await user.click(screen.getByRole('button', { name: '发送追问' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('上一条还在回答，请稍等');
    });
    expect(followInput.value).toBe('把裤子换成深灰西裤');
    expect(document.querySelectorAll('#thread article')).toHaveLength(1);

    // 422
    await user.click(screen.getByRole('button', { name: '发送追问' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('需求文案不符合要求，请调整。');
    });
    expect(followInput.value).toBe('把裤子换成深灰西裤');
    expect(document.querySelectorAll('#thread article')).toHaveLength(1);
  });

  it('enforces 1000-char limit in UI and allows direct retry after timeout error event', async () => {
    let chatCalls = 0;
    fetchMock.mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/entrances') {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url === '/api/chat') {
        chatCalls += 1;
        if (chatCalls === 1) {
          return Promise.resolve(
            makeSseResponse([
              sse('meta', { conversation_id: 'conv-timeout', message_id: 'm-t1' }),
              sse('status', { stage: 'understanding' }),
              sse('error', { message: '回答超时，请重试。' }),
            ]),
          );
        }
        return Promise.resolve(
          makeSseResponse([
            sse('meta', { conversation_id: 'conv-timeout', message_id: 'm-t2' }),
            sse('delta', { text: '重发后回答成功。' }),
            sse('cards', { looks: [], items: [], gaps: [] }),
            sse('done', { message_id: 'm-t2' }),
          ]),
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    const input = screen.getByPlaceholderText('今天想怎么穿？') as HTMLInputElement;
    const sendBtn = screen.getByRole('button', { name: '发送需求' });

    fireEvent.change(input, { target: { value: '字'.repeat(950) } });
    expect(screen.getByText('剩余 50 字')).toBeVisible();
    expect(sendBtn).toBeEnabled();

    fireEvent.change(input, { target: { value: '字'.repeat(1001) } });
    expect(screen.getByText('已超出 1 字')).toBeVisible();
    expect(sendBtn).toBeDisabled();
    fireEvent.submit(input.closest('form')!);
    expect(chatCalls).toBe(0);
    expect(screen.getByRole('alert')).toHaveTextContent('需求请控制在 1000 字以内。');

    fireEvent.change(input, { target: { value: '字'.repeat(1000) } });
    expect(screen.getByText('剩余 0 字')).toBeVisible();
    expect(sendBtn).toBeEnabled();

    await user.click(sendBtn);
    await waitFor(() => {
      expect(screen.getByText(/回答超时，请重试。/)).toBeVisible();
    });
    expect(screen.getByText('字'.repeat(1000))).toBeInTheDocument();

    // Direct retry succeeds
    await user.click(screen.getByRole('button', { name: '重试' }));
    await waitFor(() => {
      expect(screen.getByText('重发后回答成功。')).toBeVisible();
    });
    expect(chatCalls).toBe(2);
  });

  it('keeps backend detail on login 429 and formats chat Retry-After in seconds, minutes, and hours', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: '尝试次数过多，请稍后再试。' }), {
        status: 429,
        headers: { 'Retry-After': '900' },
      }),
    );
    await expect(login('wrong')).rejects.toThrow('尝试次数过多，请稍后再试。');

    const cases: Array<[string, string]> = [
      ['12', '提问太频繁，请 12 秒后再试'],
      ['59', '提问太频繁，请 59 秒后再试'],
      ['60', '提问太频繁，请 1 分钟后再试'],
      ['61', '提问太频繁，请 2 分钟后再试'],
      ['3600', '提问太频繁，请 1 小时后再试'],
      ['52133', '提问太频繁，请 15 小时后再试'],
    ];

    for (const [retryAfter, expected] of cases) {
      fetchMock.mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: '提问太频繁，请稍后再试。' }), {
          status: 429,
          headers: { 'Retry-After': retryAfter },
        }),
      );
      const events: unknown[] = [];
      const result = await streamChat({
        message: '测限流单位',
        onEvent: (ev) => events.push(ev),
      });
      expect(result.rejectedStatus).toBe(429);
      expect(result.errorMessage).toBe(expected);
      expect(events).toEqual([{ type: 'error', data: { message: expected } }]);
    }
  });

  it('shows sending feedback, locks scene cards, and cancels with Esc on delayed response', async () => {
    let chatCalls = 0;
    let firstSignal: AbortSignal | undefined;
    let releaseFollowUp = () => {};

    fetchMock.mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/entrances') {
        return Promise.resolve(
          new Response(JSON.stringify(SAMPLE_ENTRANCES), { status: 200 }),
        );
      }
      if (url === '/api/chat') {
        chatCalls += 1;
        if (chatCalls === 1) {
          firstSignal = init?.signal ?? undefined;
          return new Promise<Response>((_, reject) => {
            firstSignal?.addEventListener('abort', () => {
              reject(new DOMException('Aborted', 'AbortError'));
            });
          });
        }
        if (chatCalls === 2) {
          return Promise.resolve(
            makeSseResponse([
              sse('meta', { conversation_id: 'conv-delay', message_id: 'm1' }),
              sse('delta', { text: '首轮完成。' }),
              sse('cards', { looks: [], items: [], gaps: [] }),
              sse('done', { message_id: 'm1' }),
            ]),
          );
        }
        return new Promise<Response>((resolve) => {
          releaseFollowUp = () => {
            resolve(
              makeSseResponse([
                sse('meta', { conversation_id: 'conv-delay', message_id: 'm2' }),
                sse('delta', { text: '追问完成。' }),
                sse('cards', { looks: [], items: [], gaps: [] }),
                sse('done', { message_id: 'm2' }),
              ]),
            );
          };
        });
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    const weekendCard = await screen.findByRole('button', { name: /城市周末/ });
    const ideaInput = screen.getByPlaceholderText('今天想怎么穿？') as HTMLInputElement;
    const sendBtn = screen.getByRole('button', { name: '发送需求' });

    await user.type(ideaInput, '原始需求');
    await user.click(sendBtn);

    // 等待期间显示「正在发送…」，输入、发送和场景卡片都锁定
    await waitFor(() => {
      expect(screen.getByText('正在发送…')).toBeVisible();
    });
    expect(ideaInput).toBeDisabled();
    expect(sendBtn).toBeDisabled();
    expect(weekendCard).toBeDisabled();
    await user.click(weekendCard);
    expect(ideaInput.value).toBe('原始需求');

    // Esc 取消发送，恢复输入框并保留原内容
    await user.keyboard('{Escape}');
    await waitFor(() => {
      expect(ideaInput).toBeEnabled();
    });
    expect(firstSignal?.aborted).toBe(true);
    expect(ideaInput.value).toBe('原始需求');
    expect(sendBtn).toBeEnabled();
    expect(weekendCard).toBeEnabled();
    expect(screen.queryByText('正在发送…')).not.toBeInTheDocument();

    // 重发进入阅读页
    await user.click(sendBtn);
    await waitFor(() => {
      expect(screen.getByText('首轮完成。')).toBeVisible();
    });

    // 追问延迟响应时，追问框外也有可见「正在发送…」提示且保留草稿
    const followInput = screen.getByPlaceholderText('想调整哪里？') as HTMLInputElement;
    await user.type(followInput, '换一件深色外套');
    await user.click(screen.getByRole('button', { name: '发送追问' }));

    await waitFor(() => {
      expect(screen.getByText('正在发送…')).toBeVisible();
    });
    expect(followInput.value).toBe('换一件深色外套');
    expect(followInput).toBeDisabled();

    releaseFollowUp();
    await waitFor(() => {
      expect(screen.getByText('追问完成。')).toBeVisible();
    });
    expect(screen.queryByText('正在发送…')).not.toBeInTheDocument();
  });
});
