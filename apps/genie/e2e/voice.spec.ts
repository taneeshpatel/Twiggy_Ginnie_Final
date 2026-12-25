import { expect, test, type Page } from '@playwright/test';
import { openGenie, openLastChat, say, signUp } from './helpers';

// Chromium's pretend microphone beeps once a second.
test.use({
  permissions: ['microphone'],
  launchOptions: {
    ...(process.env.PW_CHROME_PATH ? { executablePath: process.env.PW_CHROME_PATH } : {}),
    args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'],
  },
});

/** The server's speech model is scripted; everything before and after it is real. */
async function hears(page: Page, text: string) {
  const recordings: Buffer[] = [];
  await page.route('**/core/api/voice', async (route) => {
    if (route.request().method() === 'GET') return route.fulfill({ json: { ready: true } });
    recordings.push(route.request().postDataBuffer()!);
    return route.fulfill({ json: { text } });
  });
  return recordings;
}

test('voice: one press listens, the next one sends, and no transcript shows in between', async ({ page }) => {
  await signUp(page, { city: 'Hyderabad' });
  const recordings = await hears(page, 'masala dosa');
  await openGenie(page);
  await page.fill('#composer', 'half written');
  await page.getByRole('button', { name: 'Speak your order' }).click();
  await expect(page.getByText('Listening. Press to send')).toBeVisible();
  // It keeps listening until the button is pressed.
  await page.waitForTimeout(2500);
  await expect(page.getByText('Listening. Press to send')).toBeVisible();
  expect(recordings).toHaveLength(0);
  await page.getByRole('button', { name: 'Stop and send' }).click();

  await expect(page.locator('[data-busy="false"]')).toBeVisible({ timeout: 20_000 });
  await expect(page.locator('aside[aria-label=Genie]').getByText('masala dosa', { exact: true }).first()).toBeVisible();
  await expect(page.locator('#composer')).toHaveValue('half written');
  expect(recordings).toHaveLength(1);
  const wav = recordings[0]!;
  expect(wav.toString('latin1', 0, 4) + wav.toString('latin1', 8, 12)).toBe('RIFFWAVE');
  expect(wav.readUInt32LE(24)).toBe(16_000);
  expect(wav.length / 32_000).toBeGreaterThan(2);
});

test('voice: cancelling sends nothing, and unheard speech says so', async ({ page }) => {
  await signUp(page, { city: 'Hyderabad' });
  const recordings = await hears(page, '');
  await openGenie(page);
  const mic = page.getByRole('button', { name: 'Speak your order' });
  await mic.click();
  await expect(page.getByText('Listening. Press to send')).toBeVisible();
  await page.getByRole('button', { name: 'Cancel voice message' }).click();
  await expect(page.locator('#composer')).toBeVisible();
  expect(recordings).toHaveLength(0);

  await mic.click();
  await page.waitForTimeout(1500);
  await page.getByRole('button', { name: 'Stop and send' }).click();
  await expect(page.getByText('I didn’t catch that')).toBeVisible();
  expect(recordings).toHaveLength(1);
});

test('voice: without an AI key the browser listens, through pauses, and still shows no transcript', async ({ page }) => {
  await page.addInitScript(() => {
    class Pretend {
      onresult: ((e: unknown) => void) | null = null;
      onend: (() => void) | null = null;
      onerror = null;
      static words = ['masala', 'dosa'];
      start() {
        // Says one word, then ends by itself, as browsers do at a pause.
        const word = Pretend.words.shift();
        if (!word) return;
        setTimeout(() => {
          this.onresult?.({ resultIndex: 0, results: [Object.assign([{ transcript: word }], { isFinal: true })] });
          this.onend?.();
        }, 200);
      }
      stop() { setTimeout(() => this.onend?.(), 50); }
      abort() { this.stop(); }
    }
    Object.assign(window, { SpeechRecognition: Pretend, webkitSpeechRecognition: Pretend });
  });
  await signUp(page, { city: 'Hyderabad' });
  await page.route('**/core/api/voice', (route) => route.fulfill({ json: { ready: false } }));
  await openGenie(page);
  await page.getByRole('button', { name: 'Speak your order' }).click();
  await page.waitForTimeout(1000);
  const genie = page.locator('aside[aria-label=Genie]');
  await expect(page.getByText('Listening. Press to send')).toBeVisible();
  await expect(genie.getByText('masala', { exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'Stop and send' }).click();
  await expect(page.locator('aside[aria-label=Genie]').getByText('masala dosa', { exact: true }).first()).toBeVisible();
});

test('one message at a time: nothing can be sent until the whole answer is there', async ({ page }) => {
  await signUp(page, { city: 'Hyderabad' });
  await openGenie(page);
  let go = () => {};
  const held = new Promise<void>((done) => { go = done; });
  await page.route('**/core/api/chat', async (route) => { await held; await route.continue(); });
  await page.fill('#composer', 'What’s in my cart?');
  await page.keyboard.press('Enter');
  await expect(page.locator('#composer')).toHaveAttribute('placeholder', 'Genie is answering…');
  await expect(page.locator('#composer')).not.toBeEditable();
  await expect(page.getByRole('button', { name: 'Speak your order' })).toBeDisabled();
  go();
  await expect(page.locator('#composer')).toBeEditable({ timeout: 20_000 });
});

test('each step of an order shows once, with the demo’s own speed', async ({ page }) => {
  await signUp(page, { city: 'Hyderabad' });
  await openGenie(page);
  for (const text of ['masala dosa', 'yes']) {
    await page.fill('#composer', text);
    await page.keyboard.press('Enter');
    await expect(page.locator('#composer')).toBeEditable({ timeout: 20_000 });
  }
  const genie = page.locator('aside[aria-label=Genie]');
  await expect(genie.getByText('This demo runs fast')).toBeVisible();
  await expect(genie.getByRole('status').filter({ hasText: 'Preparing' })).toBeVisible({ timeout: 45_000 });
  await expect(genie.getByRole('status').filter({ hasText: 'Accepted' })).toHaveCount(1);
});

test('an old server is named as the problem, and chat works again after a restart', async ({ page }) => {
  let old = true;
  await page.route('**/healthz', (route) => (old ? route.fulfill({ json: { ok: true } }) : route.continue()));
  await signUp(page, { city: 'Hyderabad' });
  await openGenie(page);
  await expect(page.getByText('Restart Twiggy’s server')).toBeVisible();
  await expect(page.locator('#composer')).toBeDisabled();
  old = false;
  await page.getByRole('button', { name: 'I restarted it' }).click();
  await expect(page.locator('#composer')).toBeEnabled();
});

test('voice: closing the chat turns the microphone off and sends nothing', async ({ page }) => {
  await signUp(page, { city: 'Hyderabad' });
  const recordings = await hears(page, 'masala dosa');
  await openGenie(page);
  await page.getByRole('button', { name: 'Speak your order' }).click();
  await expect(page.getByText('Listening. Press to send')).toBeVisible();
  await page.getByRole('button', { name: 'Close Genie' }).click();
  await page.waitForTimeout(800);
  await openGenie(page);
  await expect(page.locator('#composer')).toBeVisible();
  expect(recordings).toHaveLength(0);
});

test('a reply is read aloud once, and not again after an update, another page or a reload', async ({ page }) => {
  await page.addInitScript(() => {
    const read = (text: string) => sessionStorage.setItem('read', JSON.stringify([...JSON.parse(sessionStorage.getItem('read') ?? '[]'), text]));
    Object.defineProperty(window, 'speechSynthesis', { value: { cancel() {}, speak: (u: SpeechSynthesisUtterance) => read(u.text) } });
  });
  const read = () => page.evaluate(() => JSON.parse(sessionStorage.getItem('read') ?? '[]') as string[]);
  await signUp(page, { city: 'Hyderabad' });
  await say(page, 'thanks');
  await page.getByRole('button', { name: 'More' }).click();
  await page.getByRole('menuitemcheckbox', { name: 'Read replies aloud' }).click();
  expect(await read()).toHaveLength(0);

  await say(page, 'masala dosa');
  await say(page, 'yes');
  await expect.poll(read).toHaveLength(2);
  const genie = page.locator('aside[aria-label=Genie]');
  await expect(genie.getByRole('status').filter({ hasText: 'Accepted' })).toBeVisible({ timeout: 45_000 });
  await page.getByRole('button', { name: 'Close Genie' }).click();
  await page.getByRole('link', { name: 'Orders' }).first().click();
  await page.waitForURL('**/orders');
  await page.reload();
  await openLastChat(page, true);
  await expect(genie.getByRole('region', { name: /^Order ord_/ })).toBeVisible();
  await page.waitForTimeout(1500);
  expect(await read()).toHaveLength(2);
  await say(page, 'thanks');
  await expect.poll(read).toHaveLength(3);
});

test('a new message ends the reading, and only the newest reply is read', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('twiggy.speak', '1');
    const log: string[] = [];
    Object.assign(window, { heard: log });
    // A voice that never finishes by itself, and queues like the real one.
    Object.defineProperty(window, 'speechSynthesis', { value: { cancel() { log.push('stop'); }, speak: (u: SpeechSynthesisUtterance) => log.push(u.text) } });
  });
  const heard = () => page.evaluate(() => (window as unknown as { heard: string[] }).heard);
  await signUp(page, { city: 'Hyderabad' });
  await say(page, 'something sweet');
  await expect.poll(async () => (await heard()).at(-1)).toContain('Which one would you like?');
  const first = (await heard()).at(-1)!;

  // While the next answer is still on its way, the old one is already silent.
  let answer = () => {};
  const held = new Promise<void>((go) => { answer = go; });
  await page.route('**/api/chat', async (route) => { await held; await route.continue(); });
  await page.locator('#composer').fill('something spicy');
  await page.keyboard.press('Enter');
  await expect.poll(async () => (await heard()).at(-1)).toBe('stop');
  answer();
  await expect.poll(async () => (await heard()).at(-1)).toContain('Which one would you like?');
  const all = await heard();
  expect(all.at(-1)).not.toBe(first);
  expect(all.filter((x) => x === first)).toHaveLength(1);
});
