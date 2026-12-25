import { execFileSync } from 'node:child_process';
import { expect, test } from '@playwright/test';
import { signUp } from './helpers';

const SETTINGS = ['/settings', '/settings/addresses', '/settings/favourites', '/settings/connections', '/settings/memory', '/settings/security'];
const PAGES = ['/', '/restaurants', '/restaurants/R001', '/search', '/cart', '/orders', ...SETTINGS, '/partner', '/rider', '/admin', '/admin/orders', '/admin/riders', '/admin/restaurants', '/credits', '/privacy'];

test('every page opens without an error and stops loading', async ({ page }) => {
  test.setTimeout(150_000); // `pnpm dev` compiles each page on its first visit
  const problems: string[] = [];
  const email = await signUp(page, { city: 'Chennai' });
  execFileSync(process.env.PYTHON ?? 'python', ['-m', 'twiggy.make_admin', email], { cwd: '../api', env: { ...process.env, DATABASE_URL: process.env.DATABASE_URL ?? '' } });
  page.on('pageerror', (e) => problems.push(`${page.url()}: ${e.message}`));
  page.on('console', (m) => {
    // Map tiles and photos come from other sites, which may be out of reach where this runs.
    if (m.type() === 'error' && !m.location().url.includes('openstreetmap')) problems.push(`${page.url()}: ${m.text()} ${m.location().url}`);
  });
  for (const path of PAGES) {
    await page.goto(path);
    await expect(page.getByRole('heading').or(page.getByRole('alert')).filter({ hasText: /\S/ }).first(), path).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText(/^Loading/), path).toHaveCount(0);
    await expect(page.locator('main, body').getByRole('alert').filter({ hasText: /\S/ }), path).toHaveCount(0);
  }
  // Leaving a page runs its clean-up, which a fresh visit doesn't.
  for (const path of SETTINGS) {
    await page.goto(path);
    await page.getByRole('link', { name: 'Partner with Twiggy' }).first().click();
    await expect(page.getByRole('heading', { name: 'Run another restaurant' })).toBeVisible({ timeout: 20_000 });
  }
  expect(problems).toEqual([]);
});

test('a page that can’t load says why and offers another try', async ({ page }) => {
  await signUp(page, { city: 'Chennai' });
  await page.route('**/core/api/roles', (r) => r.fulfill({ status: 404, json: { error: 'NOT_FOUND', message: 'No such endpoint.' } }));
  await page.goto('/partner');
  await expect(page.getByRole('alert').filter({ hasText: 'couldn’t open' })).toContainText('server is older than this page');
  await page.unroute('**/core/api/roles');
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByRole('heading', { name: 'Run your restaurant on Twiggy' })).toBeVisible();
});

test('many open tabs don’t block each other, and all stay up to date', async ({ page, context }) => {
  test.setTimeout(120_000);
  await signUp(page, { city: 'Chennai' });
  const tabs = [];
  for (let i = 0; i < 8; i++) {
    const tab = await context.newPage();
    await tab.goto('/restaurants');
    await expect(tab.getByRole('heading', { name: 'Restaurants in Chennai' })).toBeVisible();
    tabs.push(tab);
  }
  // The first tab holds the live connection. When it closes, another one takes over.
  await page.close();
  await tabs[0]!.waitForTimeout(1000);
  await tabs[0]!.evaluate(async () => {
    const shops = await (await fetch('/core/api/storefront?city=Chennai')).json();
    const dish = shops.restaurants.flatMap((r: { dishes: { dish_id: string; allowed_for_you: boolean }[] }) => r.dishes).find((d: { allowed_for_you: boolean }) => d.allowed_for_you);
    const added = await fetch('/core/api/cart/items', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ dish_id: dish.dish_id, quantity: 1 }) });
    if (!added.ok) throw new Error(await added.text());
  });
  await expect(tabs[7]!.getByRole('link', { name: /1 item\b/ }).last()).toBeVisible({ timeout: 15_000 });
});
