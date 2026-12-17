import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { mkdir, mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { setTimeout as wait } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('../', import.meta.url));
const url = new URL(process.env.DEMO_URL || 'https://kapustochka.oxota-kabany.ru/');
const output = resolve(process.env.DEMO_OUTPUT || join(root, 'report/demo.mp4'));
const viewport = { width: 1600, height: 900 };

function installPresentationOverlay() {
  function mount() {
    const layer = document.createElement('div');
    layer.dataset.demoOverlay = '';
    layer.popover = 'manual';
    layer.setAttribute('aria-hidden', 'true');
    const css = document.createElement('style');
    css.textContent = `
      [data-demo-overlay] {
        position: fixed; inset: 0; width: 100%; height: 100%; max-width: none;
        max-height: none; margin: 0; padding: 0; border: 0; pointer-events: none;
        overflow: hidden; background: transparent; color: #f7fff5;
        font: 18px/1.45 Arial, sans-serif;
      }
      [data-demo-overlay]::backdrop { background: transparent; pointer-events: none; }
      .demo-cover, .demo-end {
        position: absolute; inset: 0; display: flex; align-items: center;
        padding: 100px 110px; gap: 48px; background: #15362a;
        background: radial-gradient(ellipse at 82% 52%, #386647, #15362a 66%);
        opacity: 0; visibility: hidden; transition: opacity 450ms ease, visibility 450ms;
      }
      .demo-cover[data-active], .demo-end[data-active] { opacity: 1; visibility: visible; }
      .demo-cover div, .demo-end div { display: grid; gap: 19px; z-index: 1; }
      .demo-cover span, .demo-end span {
        color: #d3ec9d; font-size: 15px; font-weight: 700; letter-spacing: .16em;
        text-transform: uppercase;
      }
      .demo-cover strong, .demo-end strong {
        font: 400 91px/1 Georgia, serif; letter-spacing: -.055em;
      }
      .demo-cover p { margin: 0; font-size: 28px; color: #e4efe1; }
      .demo-cover img, .demo-end img {
        position: absolute; right: 7%; width: 46%; max-height: 73%; object-fit: contain;
        transform: translateX(24px); transition: transform 1100ms ease-out;
      }
      .demo-cover[data-active] img, .demo-end[data-active] img { transform: none; }
      .demo-end strong { font-size: 68px; }
      .demo-end p { margin: 4px 0 0; font-size: 25px; color: #d3ec9d; }
      .demo-caption {
        position: absolute; left: 36px; bottom: 24px; display: grid; gap: 3px;
        background: #15362a; color: #edf5ed; border-left: 4px solid #bddb83;
        border-radius: 0 12px 12px 0; padding: 12px 22px 13px;
        min-width: 425px; max-width: 830px; box-shadow: 0 10px 24px #15362a26;
        opacity: 0; transform: translateY(8px); transition: opacity 220ms, transform 220ms;
      }
      .demo-caption[data-active] { opacity: 1; transform: none; }
      .demo-caption[data-placement="top-right"] {
        left: auto; right: 100px; top: 98px; bottom: auto; max-width: 760px;
      }
      .demo-caption strong { font-size: 19px; color: #d8edae; }
      .demo-caption span { font-size: 18px; }
      .demo-pointer {
        position: absolute; left: 0; top: 0; width: 28px; height: 34px;
        filter: drop-shadow(0 2px 3px #0005); will-change: transform; opacity: 0;
      }
      .demo-pointer[data-active] { opacity: 1; }
      .demo-ripple {
        position: absolute; inset: -10px auto auto -10px; width: 21px; height: 21px;
        border: 2px solid #90bd54; border-radius: 50%; opacity: 0;
      }
      body:has([data-demo-overlay]) { padding-bottom: 105px; }
      html:has([data-demo-overlay]) *, html:has([data-demo-overlay]) { cursor: none !important; }
      html:has([data-demo-overlay]) .workspace-dialog[open],
      html:has([data-demo-overlay]) .workspace-dialog[open]::backdrop {
        animation: demo-fade-in 210ms ease-out;
      }
      @keyframes demo-fade-in { from { opacity: 0; } to { opacity: 1; } }
    `;
    layer.innerHTML = `
      <div class="demo-caption"><strong></strong><span></span></div>
      <div class="demo-pointer">
        <div class="demo-ripple"></div>
        <svg viewBox="0 0 28 34" width="28" height="34">
          <path d="M2 2L22 18L13 19L17 29L12 31L8 21L3 27Z" fill="#183a2b"
            stroke="white" stroke-width="2.1" stroke-linejoin="round"/>
        </svg>
      </div>
      <div class="demo-cover" data-active>
        <div><span>ВЕКТОР26 / Кейс 15</span><strong>Капусточка</strong><p>ИИ-помощник роста фермера</p></div>
        <img src="/cabbage-hero.webp" alt="">
      </div>
      <div class="demo-end">
        <div><span>Капусточка</span><strong>Попробуйте демо</strong><p></p></div>
        <img src="/cabbage-hero.webp" alt="">
      </div>`;
    layer.querySelector('.demo-end p').textContent = location.host;
    document.head.append(css);
    document.body.append(layer);
    layer.showPopover();

    const pointer = layer.querySelector('.demo-pointer');
    window.addEventListener('pointermove', ({ clientX, clientY }) => {
      pointer.style.transform = `translate3d(${clientX}px, ${clientY}px, 0)`;
      pointer.dataset.active = '';
    }, true);
    window.addEventListener('pointerdown', () => {
      pointer.querySelector('.demo-ripple').animate([
        { transform: 'scale(.32)', opacity: 1 },
        { transform: 'scale(1.9)', opacity: 0 },
      ], { duration: 390, easing: 'ease-out' });
    }, true);

    // Keep the recording cursor and caption above native confirmation dialogs.
    const dialogs = new MutationObserver((records) => {
      if (records.some(({ target }) => target instanceof HTMLDialogElement && target.open)) {
        layer.hidePopover();
        layer.showPopover();
      }
    });
    dialogs.observe(document.body, { subtree: true, attributes: true, attributeFilter: ['open'] });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mount, { once: true });
  } else {
    mount();
  }
}

async function showCaption(page, title, detail, placement = 'bottom-left') {
  const caption = page.locator('.demo-caption');
  await caption.evaluate((element) => { delete element.dataset.active; });
  await wait(230);
  await caption.evaluate((element, [heading, text, position]) => {
    element.querySelector('strong').textContent = heading;
    element.querySelector('span').textContent = text;
    element.dataset.placement = position;
    element.dataset.active = '';
  }, [title, detail, placement]);
}

function camera(page) {
  let x = 1320;
  let y = 110;
  const ease = (t) => t * t * (3 - 2 * t);

  async function move(targetX, targetY) {
    const startX = x;
    const startY = y;
    const frames = Math.min(42, Math.max(19, Math.round(Math.hypot(targetX - x, targetY - y) / 23)));
    for (let frame = 1; frame <= frames; frame += 1) {
      const progress = ease(frame / frames);
      x = startX + (targetX - startX) * progress;
      y = startY + (targetY - startY) * progress;
      await page.mouse.move(x, y);
      await wait(16);
    }
  }

  async function aim(locator) {
    await locator.waitFor({ state: 'visible' });
    await locator.evaluate(async (element) => {
      const bounds = element.getBoundingClientRect();
      if (bounds.top >= 30 && bounds.bottom <= window.innerHeight - 110) return;
      const start = scrollY;
      const end = Math.max(0, start + bounds.top - window.innerHeight / 2);
      const started = performance.now();
      await new Promise((done) => {
        function scroll(now) {
          const time = Math.min((now - started) / 440, 1);
          scrollTo(0, start + (end - start) * time * time * (3 - 2 * time));
          if (time < 1) requestAnimationFrame(scroll);
          else done();
        }
        requestAnimationFrame(scroll);
      });
    });
    const box = await locator.boundingBox();
    assert(box, 'Target has no visible bounds');
    await move(box.x + box.width / 2, box.y + box.height / 2);
  }

  return {
    aim,
    async click(locator) {
      await aim(locator);
      await wait(160);
      await page.mouse.click(x, y);
    },
  };
}

async function api(page, path, body) {
  return page.evaluate(async ({ path, body }) => {
    const response = await fetch(`/api${path}`, body === undefined ? undefined : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
    return response.json();
  }, { path, body });
}

async function createDemoSession(browser) {
  const context = await browser.newContext({ viewport, locale: 'ru-RU' });
  try {
    const page = await context.newPage();
    await page.goto(url.href, { waitUntil: 'domcontentloaded' });
    await api(page, '/auth/register', {
      email: `demo-video-${randomUUID()}@example.test`,
      password: randomUUID(),
      farm_name: 'Демо-ферма',
      demo: true,
    });
    for (let attempt = 0; attempt < 30; attempt += 1) {
      const sources = await api(page, '/demo-marketplace');
      if (sources.status === 'imported') return await context.storageState();
      if (sources.status === 'unavailable') break;
      await wait(500);
    }
    throw new Error('Включите демо API и дождитесь импорта синтетических данных.');
  } finally {
    await context.close();
  }
}

async function film(page) {
  const look = camera(page);
  const nav = page.locator('.desktop-nav');
  const featured = page.locator('.recommendation[value="1"]');
  const openAction = featured.locator('button.recommendation-open');
  const dialog = page.getByRole('dialog');

  await page.goto(url.href, { waitUntil: 'domcontentloaded' });
  await page.locator('.recommendation').last().waitFor({ state: 'visible' });
  const original = await api(page, '/today');
  assert.deepEqual(original.actions.map(({ rule }) => rule), ['promotion_due', 'sales_drop', 'missing_description']);
  const actionId = original.actions[0].id;
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
  await wait(2700);
  await page.locator('.demo-cover').evaluate((element) => { delete element.dataset.active; });

  await showCaption(page, 'Три действия на сегодня', 'Срочная акция, снижение продаж мёда и карточка товара без описания.');
  await wait(1850);
  await look.aim(page.locator('.recommendation').nth(1).locator('h3'));
  await wait(1900);

  await look.click(nav.locator('summary'));
  await look.click(nav.getByRole('link', { name: 'Источники данных' }));
  await page.getByRole('heading', { name: 'Демо API' }).waitFor();
  const backToToday = page.getByRole('link', { name: 'Посмотреть рекомендации' });
  await showCaption(page, 'Откуда берутся данные', 'Демо API поставляет синтетические записи. В продажах учитываются оплаченные завершённые заказы.', 'top-right');
  await look.aim(backToToday);
  await wait(3000);

  await page.locator('.demo-caption').evaluate((element) => { delete element.dataset.active; });
  await look.click(backToToday);
  await look.click(openAction);
  await dialog.getByText('Ограничения данных', { exact: true }).waitFor();
  await showCaption(page, 'Почему акция первая', 'В карточке видны сигнал, причина приоритета, результат действия и ограничение прогноза.');
  await wait(3700);

  await look.click(dialog.getByRole('button', { name: 'Закрыть без изменений' }));
  await dialog.waitFor({ state: 'hidden' });
  const before = await api(page, '/today');
  assert.equal(before.actions[0].status, 'pending');
  assert.equal((await api(page, '/journal')).entries.length, 0);
  await showCaption(page, 'Закрываем без изменений', 'Акция остаётся запланированной, а в журнале нет записи о выполнении.');
  await wait(2500);

  await look.click(openAction);
  await showCaption(page, 'Подтверждаем действие', 'После явного подтверждения статус акции изменится на «Готова».');
  await wait(950);
  await look.click(dialog.getByRole('button', { name: 'Подтвердить', exact: true }));
  await featured.getByText('Выполнено', { exact: true }).waitFor();
  await wait(1300);

  await look.click(nav.getByRole('link', { name: 'Журнал', exact: true }));
  await page.locator('.journal-event').getByText('Выполнено', { exact: true }).waitFor();
  const [entry] = (await api(page, '/journal')).entries;
  assert.equal(entry.action_id, actionId);
  assert.equal(entry.after_state.status, 'ready');
  await showCaption(page, 'Результат в журнале', 'Кабинет показывает, какое действие выполнено и когда оно было подтверждено.');
  await wait(3400);

  await look.click(nav.getByRole('link', { name: 'Сегодня', exact: true }));
  await look.click(featured.getByRole('link', { name: /Спросить в чате/ }));
  await showCaption(page, 'Вопрос к Пэтрику', 'Чат объясняет рекомендацию по данным выбранного действия.');
  await look.click(page.getByRole('button', { name: 'Почему это действие важно сейчас?' }));
  await page.keyboard.insertText(' Ответь в двух коротких предложениях.');
  await wait(400);
  await look.click(page.getByRole('button', { name: 'Отправить' }));
  await page.locator('.chat-message[data-role="assistant"]').waitFor({ timeout: 55_000 });
  await wait(4900);

  await page.locator('.demo-end').evaluate((element) => { element.dataset.active = ''; });
  await wait(3450);
}

async function record() {
  execFileSync('ffmpeg', ['-version'], { stdio: 'ignore' });
  const temporary = await mkdtemp(join(tmpdir(), 'kapustochka-demo-'));
  try {
    const args = ['--no-proxy-server'];
    if (process.env.DEMO_RESOLVE_IP) {
      args.push(`--host-resolver-rules=MAP ${url.hostname} ${process.env.DEMO_RESOLVE_IP}`);
    }
    const browser = await chromium.launch({ args, channel: process.env.DEMO_BROWSER_CHANNEL });
    let webm;
    try {
      const storageState = await createDemoSession(browser);
      const context = await browser.newContext({
        viewport, locale: 'ru-RU', timezoneId: 'Europe/Moscow', storageState,
        recordVideo: { dir: temporary, size: viewport },
      });
      try {
        await context.addInitScript(installPresentationOverlay);
        const page = await context.newPage();
        await film(page);
        const video = page.video();
        assert(video, 'Playwright did not start recording');
        await context.close();
        webm = await video.path();
      } finally {
        await context.close();
      }
    } finally {
      await browser.close();
    }
    await mkdir(dirname(output), { recursive: true });
    execFileSync('ffmpeg', [
      '-hide_banner', '-loglevel', 'error', '-y', '-ss', '0.25', '-i', webm,
      '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-pix_fmt', 'yuv420p',
      '-movflags', '+faststart', output,
    ], { stdio: 'inherit' });
    console.log(`Видео сохранено: ${output}`);
  } finally {
    await rm(temporary, { recursive: true, force: true });
  }
}

await record();
