import { expect, test } from '@playwright/test';
import { cartLink, say, signUp } from './helpers';

test('saving the diet form keeps an allergy added meanwhile, and takes other allergies', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru', diet: 'Non-veg' });
  await page.goto('/settings');
  await page.getByRole('button', { name: '₹800' }).click();
  // From another tab, or an assistant.
  await page.evaluate(() => fetch('/core/api/me', { method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ allergens: ['peanut'] }) }));
  await page.getByLabel('Something else?').fill('Sesame, prawns');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByRole('button', { name: 'Saved' })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('button', { name: /Peanut/ })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('button', { name: /Shellfish/ })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('button', { name: 'Take sesame off the list' })).toBeVisible();
  await expect(page.getByRole('textbox', { name: 'Custom budget in rupees' })).toHaveValue('800');
});

test('says so when the settings can’t be saved', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await page.goto('/settings');
  await page.route('**/core/api/me', (route) => (route.request().method() === 'PATCH' ? route.fulfill({ status: 502, body: '' }) : route.continue()));
  await page.getByRole('button', { name: '₹800' }).click();
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByText(/Your changes aren’t saved/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save changes' })).toBeEnabled();
});

test('the next person on this computer finds nothing of the last one', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await say(page, 'masala dosa');
  await expect(cartLink(page, 1)).toBeVisible();
  await page.goto('/settings');
  await page.getByRole('button', { name: 'Sign out' }).click();
  await page.waitForURL('**/login');
  await signUp(page, { city: 'Mumbai' });
  await expect(cartLink(page, 1)).toHaveCount(0);
  await page.goto('/orders');
  // Genie's own breakfast idea names the dish too, so it doesn't count.
  await expect(page.getByText(/masala dosa/i).filter({ hasNotText: 'in 30 minutes' })).toHaveCount(0);
});

test('changing the password signs other browsers out, and an account can be deleted', async ({ page, browser }) => {
  const email = await signUp(page, { city: 'Bengaluru' });
  const other = await (await browser.newContext()).newPage();
  const signIn = async (password: string) => {
    await other.goto('/login');
    await other.waitForLoadState('networkidle');
    await other.fill('input[name=email]', email);
    await other.fill('input[name=password]', password);
    await other.click('button[type=submit]');
  };
  await signIn('correct horse battery');
  await other.waitForURL((u) => u.pathname === '/');

  await page.goto('/settings/security');
  await expect(page.getByText('This browser and 1 other.')).toBeVisible();
  await page.getByLabel('Your password now').fill('correct horse battery');
  await page.getByLabel('New password').fill('a better horse battery');
  await page.getByRole('button', { name: 'Change password' }).click();
  await expect(page.getByText('Only in this browser.')).toBeVisible();
  await other.goto('/orders');
  await other.waitForURL(/\/login/);

  await page.getByRole('button', { name: 'Delete my account' }).click();
  await page.getByLabel('Your password', { exact: true }).fill('wrong wrong wrong');
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: 'Delete for good' }).click();
  await expect(page.getByRole('main').getByRole('alert')).toBeVisible();
  await page.getByLabel('Your password', { exact: true }).fill('a better horse battery');
  await page.getByRole('button', { name: 'Delete for good' }).click();
  await page.waitForURL('**/login');
  await signIn('a better horse battery');
  await expect(other.getByRole('alert').filter({ hasText: /./ })).toBeVisible();
  await other.context().close();
});

test('an order goes through once even when its answer gets lost', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await say(page, 'masala dosa');
  let lost = 0;
  await page.route('**/core/api/checkout/place', async (route) => {
    if (lost) return route.continue();
    lost++;
    await route.fetch();
    await route.fulfill({ status: 502, body: '' });
  });
  await page.goto('/cart');
  await page.getByRole('button', { name: 'Place order' }).click();
  await page.waitForURL('**/orders/ord_*');
  expect(lost).toBe(1);
  await page.goto('/orders');
  await expect(page.getByRole('link', { name: 'Track order' })).toHaveCount(1);
});
