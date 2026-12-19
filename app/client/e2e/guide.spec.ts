import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { expect, test, type Page } from '@playwright/test';

const screenshotDir = process.env.E2E_SCREENSHOT_DIR
  ? path.resolve(process.env.E2E_SCREENSHOT_DIR)
  : null;

async function captureIfRequested(page: Page, filename: string): Promise<void> {
  if (!screenshotDir) return;
  fs.mkdirSync(screenshotDir, { recursive: true });
  await page.screenshot({
    path: path.join(screenshotDir, filename),
    fullPage: false,
  });
}

function crc32(buf: Buffer): number {
  let crc = 0xffffffff;
  for (let i = 0; i < buf.length; i++) {
    crc ^= buf[i];
    for (let bit = 0; bit < 8; bit++) {
      crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
    }
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function pngChunk(type: string, data: Buffer): Buffer {
  const typeBuf = Buffer.from(type, 'ascii');
  const lenBuf = Buffer.alloc(4);
  lenBuf.writeUInt32BE(data.length, 0);
  const crcBuf = Buffer.alloc(4);
  crcBuf.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0);
  return Buffer.concat([lenBuf, typeBuf, data, crcBuf]);
}

/**
 * 生成合法的合成参考图 PNG（深靛蓝夹克色块），无需落盘或引入外部图片文件。
 */
function createReferenceJacketPng(width = 120, height = 160): Buffer {
  const signature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 2; // RGB
  ihdr[10] = 0;
  ihdr[11] = 0;
  ihdr[12] = 0;

  const rowSize = 1 + width * 3;
  const raw = Buffer.alloc(rowSize * height);
  for (let y = 0; y < height; y++) {
    const rowOffset = y * rowSize;
    raw[rowOffset] = 0; // filter: None
    for (let x = 0; x < width; x++) {
      const px = rowOffset + 1 + x * 3;
      const inJacket = x >= 24 && x < width - 24 && y >= 24 && y < height - 28;
      const inCollar = x >= 42 && x < width - 42 && y >= 18 && y < 34;
      if (inCollar) {
        raw[px] = 0x5b;
        raw[px + 1] = 0x3a;
        raw[px + 2] = 0x29;
      } else if (inJacket) {
        raw[px] = 0x1f;
        raw[px + 1] = 0x2e;
        raw[px + 2] = 0x4a;
      } else {
        raw[px] = 0xea;
        raw[px + 1] = 0xe6;
        raw[px + 2] = 0xdf;
      }
    }
  }

  const idat = zlib.deflateSync(raw);
  return Buffer.concat([
    signature,
    pngChunk('IHDR', ihdr),
    pngChunk('IDAT', idat),
    pngChunk('IEND', Buffer.alloc(0)),
  ]);
}

function attachConsoleErrorGuard(page: Page): string[] {
  const errors: string[] = [];
  page.on('pageerror', (err) => {
    errors.push(`pageerror: ${err.message}`);
  });
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      errors.push(`console.error: ${msg.text()}`);
    }
  });
  return errors;
}

function assertNoProtocolLeaks(text: string): void {
  expect(text).not.toContain('===QUERY===');
  expect(text).not.toContain('===ANSWER===');
  expect(text).not.toMatch(/ITM-\d+/);
}

async function enterPassphrase(page: Page, value = '浏览器测试口令') {
  await page.getByLabel('访问口令').fill(value);
  await page.getByRole('button', { name: '进入', exact: true }).click();
}

test('口令错误可重试，刷新保持登录，过期后登录继续发送原提问', async ({ page, context }) => {
  await page.goto('/');
  await expect(page.getByLabel('访问口令')).toHaveAttribute('type', 'password');
  await expect(page.locator('#idea')).toBeHidden();
  await enterPassphrase(page, '错误口令');
  await expect(page.getByRole('alert')).toContainText('口令不正确');
  await enterPassphrase(page);
  await expect(page.locator('#field .sceneOrbitCard')).toHaveCount(10);
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain('浏览器测试口令');
  await page.reload();
  await expect(page.locator('#field .sceneOrbitCard')).toHaveCount(10);
  const logout = await page.evaluate(async () => (await fetch('/api/session', { method: 'DELETE' })).status);
  expect(logout).toBe(200);
  expect((await context.cookies()).some((cookie) => cookie.name === '__Host-fitmvp')).toBe(false);
  await page.locator('#idea').fill('周末 15℃ 怎么穿？');
  await page.getByRole('button', { name: '发送需求' }).click();
  await enterPassphrase(page);
  await expect(page.locator('#thread .request')).toHaveText('周末 15℃ 怎么穿？');
  await expect(page.locator('#thread .answer')).toContainText('落肩短款牛仔工装夹克');
});

test.describe('FitMVP v0.1 主流程浏览器端到端回归', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
    await enterPassphrase(page);
    await expect(page.locator('#field .sceneOrbitCard')).toHaveCount(10);
  });

  test('入口进入对话、翻页查看「价格待补」「链接待补」与赞/踩改票', async ({ page }) => {
    const errors = attachConsoleErrorGuard(page);

    await page.goto('/');

    // 1. 首页加载 10 张漂浮场景入口卡，且真实编译的 WebP 图片正常解码渲染
    const orbitCards = page.locator('#field .sceneOrbitCard');
    await expect(orbitCards).toHaveCount(10);
    await expect
      .poll(async () =>
        orbitCards
          .first()
          .locator('img.scenePhoto')
          .evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0),
      )
      .toBe(true);

    await captureIfRequested(page, '01-home-orbit.png');

    // 2. 从侧栏「风格与场景」入口选「城市周末」，验证只填入草稿不自动提交
    await page.getByRole('button', { name: '风格与场景' }).click();
    const scenesDialog = page.locator('dialog#scenes');
    await expect(scenesDialog).toBeVisible();
    await scenesDialog.getByRole('button', { name: /城市周末/ }).click();
    await expect(scenesDialog).toBeHidden();

    const ideaInput = page.locator('#idea');
    await expect(ideaInput).toHaveValue('帮我搭一套 城市周末 穿搭，10–18℃');
    await expect(page.locator('#receipt')).toBeHidden();

    // 3. 发送需求，经过真实收牌转场进入浅色阅读区
    await page.getByRole('button', { name: '发送需求' }).click();

    const receipt = page.locator('#receipt');
    await expect(receipt).toBeVisible();
    await expect(page).toHaveURL(/\/$/);

    const firstTurn = page.locator('#thread article').first();
    const upvoteBtn = firstTurn.getByRole('button', { name: '赞' });
    const downvoteBtn = firstTurn.getByRole('button', { name: '踩' });
    await expect(upvoteBtn).toBeVisible();
    await expect(downvoteBtn).toBeVisible();

    // 等待切入最终浅色阅读完成态（2.45s 动画收尾后 body 含 done 类）
    await expect(page.locator('body')).toHaveClass(/\bdone\b/);

    // 4. 核对首套推荐（#061）：标题、正文、穿法说明、Look 原图、「价格待补」与真实价格并存
    await expect(firstTurn.locator('h2.request')).toHaveText(
      '帮我搭一套 城市周末 穿搭，10–18℃',
    );
    await expect(firstTurn.locator('.answer')).toContainText('落肩短款牛仔工装夹克');
    await expect(firstTurn.locator('.styling')).toContainText('短款牛仔夹克衣长到胯');

    await expect
      .poll(async () =>
        firstTurn
          .locator('.lookButton img')
          .evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0),
      )
      .toBe(true);

    const look1Rows = firstTurn.locator('.rows .row');
    await expect(look1Rows).toHaveCount(3);
    await expect(look1Rows.nth(0)).toContainText('落肩短款牛仔工装夹克');
    await expect(look1Rows.nth(0)).toContainText('价格待补');
    await expect(look1Rows.nth(0)).toContainText('品牌页（同款待找）');

    await expect(look1Rows.nth(1)).toContainText('细针提花圆领开衫');
    await expect(look1Rows.nth(1)).toContainText('1280 CNY');
    await expect(look1Rows.nth(1)).toContainText('商品页');

    // 5. 赞 / 踩互斥投票与改票（落真实 SQLite 存储）
    await expect(upvoteBtn).toHaveAttribute('aria-pressed', 'false');
    await upvoteBtn.click();
    await expect(upvoteBtn).toHaveAttribute('aria-pressed', 'true');
    await expect(downvoteBtn).toHaveAttribute('aria-pressed', 'false');

    await downvoteBtn.click();
    await expect(downvoteBtn).toHaveAttribute('aria-pressed', 'true');
    await expect(upvoteBtn).toHaveAttribute('aria-pressed', 'false');

    await upvoteBtn.click();
    await expect(upvoteBtn).toHaveAttribute('aria-pressed', 'true');

    await captureIfRequested(page, '02-recommendation-reading.png');

    // 6. 翻到第 2 套（#063），核对列表与单品详情弹窗中的「价格待补」与「链接待补」
    const switcher = firstTurn.getByRole('navigation', { name: '切换搭配' });
    await expect(switcher).toContainText('1/2');
    await switcher.getByRole('button', { name: '下一套' }).click();
    await expect(switcher).toContainText('2/2');
    await expect(firstTurn.locator('.styling')).toContainText('做旧皮革飞行员夹克');

    const look2Rows = firstTurn.locator('.rows .row');
    await expect(look2Rows).toHaveCount(2);
    await expect(look2Rows.nth(0)).toContainText('宽松落肩飞行员皮夹克');
    await expect(look2Rows.nth(0)).toContainText('价格待补');
    await expect(look2Rows.nth(0)).toContainText('链接待补');

    await look2Rows.nth(0).click();
    const detailDialog = page.locator('dialog#product');
    await expect(detailDialog).toBeVisible();
    await expect(detailDialog.locator('#productTitle')).toContainText(
      '宽松落肩飞行员皮夹克',
    );
    await expect(detailDialog.locator('#price')).toHaveText('价格待补');
    await expect(detailDialog.locator('#destination .linkPending')).toHaveText(
      '链接待补',
    );
    await expect(detailDialog.locator('#destination a')).toHaveCount(0);
    await expect(detailDialog.locator('.mediaCaption')).toHaveText(
      '搭配原图，单品图待补',
    );
    await expect(
      detailDialog.getByRole('button', { name: '查看整套搭配' }),
    ).toHaveCount(0);

    await captureIfRequested(page, '03-pending-price-and-link.png');

    await page.keyboard.press('Escape');
    await expect(detailDialog).toBeHidden();

    assertNoProtocolLeaks((await receipt.textContent()) || '');
    expect(errors).toEqual([]);
  });

  test('直接文字提问与多轮追问修正', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const errors = attachConsoleErrorGuard(page);

    await page.goto('/');

    // 1. 直接在首页输入框输入文字需求并回车提交
    const ideaInput = page.locator('#idea');
    await ideaInput.fill('周末 15℃ 去逛街喝咖啡怎么穿？');
    await ideaInput.press('Enter');

    const turns = page.locator('#thread article');
    await expect(turns).toHaveCount(1);
    await expect(turns.nth(0).getByRole('button', { name: '赞' })).toBeVisible();
    await expect(turns.nth(0).locator('h2.request')).toHaveText(
      '周末 15℃ 去逛街喝咖啡怎么穿？',
    );
    await expect(turns.nth(0).locator('.rows .row').first()).toContainText(
      '落肩短款牛仔工装夹克',
    );

    // 2. 在底部追问框发送不含温区/品类关键词的追问，严格验证会话历史传到了后端
    const followInput = page.locator('#question');
    await expect(followInput).toBeEnabled();
    await followInput.fill('那冷一点的时候呢？');
    await page.getByRole('button', { name: '发送追问' }).click();

    await expect(turns).toHaveCount(2);
    const secondTurn = turns.nth(1);
    await expect(secondTurn.getByRole('button', { name: '赞' })).toBeVisible();
    await expect(secondTurn.locator('h2.request')).toHaveText('那冷一点的时候呢？');
    await expect(secondTurn.locator('.answer')).toContainText('已承接前 1 轮对话');
    await expect(secondTurn.locator('.answer')).toContainText(
      '炭灰立领落肩长毛呢大衣',
    );

    const refinedRows = secondTurn.locator('.rows .row');
    await expect(refinedRows).toHaveCount(2);
    await expect(refinedRows.nth(0)).toContainText('立领落肩长毛呢大衣');
    await expect(refinedRows.nth(0)).toContainText('价格待补');
    await expect(refinedRows.nth(1)).toContainText('打褶宽阔腿法兰绒西裤');
    await expect(refinedRows.nth(1)).toContainText('1580 CNY');

    // 验证上一轮对话仍完整保留在同一线程中
    await expect(turns.nth(0).locator('h2.request')).toHaveText(
      '周末 15℃ 去逛街喝咖啡怎么穿？',
    );

    await captureIfRequested(page, '04-follow-up-refinement.png');

    assertNoProtocolLeaks((await page.locator('#receipt').textContent()) || '');
    expect(errors).toEqual([]);
  });

  test('上传图片提问与锚点单品识别显示', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const errors = attachConsoleErrorGuard(page);

    // Vite 预览不经过后端中间件。对 HTML 应用与生产站点相同的 CSP。
    const health = await page.request.get('/api/health');
    const csp = health.headers()['content-security-policy'];
    expect(csp).toBeTruthy();
    await page.route('/', async (route) => {
      const response = await route.fetch();
      await route.fulfill({ response, headers: { ...response.headers(), 'content-security-policy': csp } });
    });
    await page.goto('/');

    const ideaInput = page.locator('#idea');
    await expect(ideaInput).toHaveAttribute('placeholder', '今天想怎么穿？');

    // 1. 上传合成 PNG 参考图，检查缩略图预览与占位提示变化
    const pngBuffer = createReferenceJacketPng();
    await page.locator('#photo').setInputFiles({
      name: 'denim-jacket.png',
      mimeType: 'image/png',
      buffer: pngBuffer,
    });

    await expect(page.locator('#picks .mini img')).toBeVisible();
    await expect(ideaInput).toHaveAttribute('placeholder', '想怎么搭配？');

    await ideaInput.fill('我有一件深靛蓝牛仔工装夹克，秋天怎么搭？');
    await page.getByRole('button', { name: '发送需求' }).click();

    // 2. 验证阅读区展示上传图片缩略图及「对应你的单品」锚点标签
    const turn = page.locator('#thread article').first();
    await expect(turn.getByRole('button', { name: '赞' })).toBeVisible();

    const uploadedThumb = turn.locator('h2.request img[alt="上传的参考图"]');
    await expect(uploadedThumb).toBeVisible();
    await expect(turn.locator('.answer')).toContainText('已收到你上传的牛仔夹克参考图');

    const rows = turn.locator('.rows .row');
    await expect(rows).toHaveCount(3);
    const anchorRow = rows.filter({ hasText: '落肩短款牛仔工装夹克' });
    await expect(anchorRow.locator('.roleTag')).toHaveText('对应你的单品');

    await captureIfRequested(page, '05-image-upload-query.png');

    assertNoProtocolLeaks((await page.locator('#receipt').textContent()) || '');
    expect(errors).toEqual([]);
  });

  test('库内缺口的显示（无匹配候选缺口与色系缺口近似色替代）', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const errors = attachConsoleErrorGuard(page);

    await page.goto('/');

    // 1. 完全无匹配候选：显示「当前库内缺口」，不渲染空卡片或翻页控件，保留赞/踩与追问
    await page.locator('#idea').fill('盛夏 40℃ 高温出门穿什么？');
    await page.getByRole('button', { name: '发送需求' }).click();

    const turns = page.locator('#thread article');
    const gapTurn = turns.nth(0);
    await expect(gapTurn.getByRole('button', { name: '赞' })).toBeVisible();
    await expect(gapTurn.locator('.gap')).toHaveText(
      '当前库内缺口：没有找到符合这些条件的搭配。',
    );
    await expect(gapTurn.locator('.answer')).toContainText('0–28℃');
    await expect(gapTurn.locator('.result')).toHaveCount(0);
    await expect(
      gapTurn.getByRole('navigation', { name: '切换搭配' }),
    ).toHaveCount(0);

    await captureIfRequested(page, '06-catalog-gap.png');

    // 2. 通过追问测试指定色系无单品时的单品库缺口与「近似色」标签显示
    await page.locator('#question').fill('那换成 15℃ 想找一件粉紫色外套呢？');
    await page.getByRole('button', { name: '发送追问' }).click();

    await expect(turns).toHaveCount(2);
    const altTurn = turns.nth(1);
    await expect(altTurn.getByRole('button', { name: '赞' })).toBeVisible();
    await expect(altTurn.locator('.gap')).toHaveText(
      '当前单品库缺口：没有符合指定色系的单品，列出的是近似色。',
    );
    const altRow = altTurn.locator('.rows .row').first();
    await expect(altRow).toContainText('落肩短款牛仔工装夹克');
    await expect(altRow.locator('.roleTag')).toHaveText('近似色');

    assertNoProtocolLeaks((await page.locator('#receipt').textContent()) || '');
    expect(errors).toEqual([]);
  });

  test('输入框与追问框 1000 字限长、计数提示与超限拦截', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const errors = attachConsoleErrorGuard(page);

    let chatRequests = 0;
    page.on('request', (req) => {
      if (req.url().includes('/api/chat') && req.method() === 'POST') {
        chatRequests += 1;
      }
    });

    await page.goto('/');

    const ideaInput = page.locator('#idea');
    const sendBtn = page.getByRole('button', { name: '发送需求' });

    // 接近上限显示剩余字数
    await ideaInput.fill('穿'.repeat(950));
    await expect(page.locator('#dock .charCount')).toHaveText('剩余 50 字');
    await expect(sendBtn).toBeEnabled();

    // 超出上限：提示已超出、禁用发送、回车不触发请求
    await ideaInput.fill('穿'.repeat(1001));
    await expect(page.locator('#dock .charCount')).toHaveText('已超出 1 字');
    await expect(sendBtn).toBeDisabled();
    await ideaInput.press('Enter');
    await expect(page.locator('#hint')).toHaveText('需求请控制在 1000 字以内。');
    expect(chatRequests).toBe(0);

    // 删回 1000 字可正常发送进入阅读页
    await ideaInput.fill('穿'.repeat(1000));
    await expect(page.locator('#dock .charCount')).toHaveText('剩余 0 字');
    await expect(sendBtn).toBeEnabled();
    await sendBtn.click();

    await expect(page.locator('#receipt')).toBeVisible();
    const firstTurn = page.locator('#thread article').first();
    await expect(firstTurn.getByRole('button', { name: '赞' })).toBeVisible();
    expect(chatRequests).toBe(1);

    // 追问框同样校验 1000 字上限
    const followInput = page.locator('#question');
    const askBtn = page.getByRole('button', { name: '发送追问' });

    await followInput.fill('搭'.repeat(980));
    await expect(page.locator('#receipt .charCount')).toHaveText('剩余 20 字');
    await expect(askBtn).toBeEnabled();

    await followInput.fill('搭'.repeat(1001));
    await expect(page.locator('#receipt .charCount')).toHaveText('已超出 1 字');
    await expect(askBtn).toBeDisabled();
    await followInput.press('Enter');
    await expect(page.locator('#warning')).toHaveText('需求请控制在 1000 字以内。');
    expect(chatRequests).toBe(1);

    await followInput.fill('那换成冷一点的天气呢？');
    await expect(page.locator('#receipt .charCount')).toHaveCount(0);
    await expect(askBtn).toBeEnabled();

    expect(errors).toEqual([]);
  });
});
