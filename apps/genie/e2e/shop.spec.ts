import { expect, test, type Page } from '@playwright/test';
import { cartLink, fillSignUp, openGenie, say, signUp } from './helpers';

const addDish = (page: Page, name: string) => page.getByRole('button', { name: `Add ${name}`, exact: true }).first().click();
const addFromSheet = (page: Page) => page.getByRole('dialog').getByRole('button', { name: /^Add ·/ }).click();

test('nothing opens without signing in, and a new account lands on the page it wanted', async ({ page }) => {
  await page.goto('/search?q=dosa');
  await page.waitForURL(/\/login\?next=/);
  await page.getByRole('link', { name: 'Create an account' }).click();
  await page.waitForURL('**/signup');
  await fillSignUp(page);
  await page.waitForURL('**/onboarding');
  await page.getByRole('button', { name: 'Save and start ordering' }).click();
  await page.waitForURL('**/search?q=dosa');

  await addDish(page, 'Masala Dosa');
  await addFromSheet(page);
  await cartLink(page, 1).click();
  await page.waitForURL('**/cart');
  await expect(page.getByRole('button', { name: /^One more Masala Dosa/ })).toBeVisible();
  await page.getByRole('button', { name: /^Place order/ }).click();

  await page.waitForURL('**/orders/ord_*');
  await expect(page.getByRole('list', { name: 'Order progress' })).toContainText('On the way');
  await page.goto('/orders');
  await expect(page.getByRole('link', { name: 'Track order' })).toHaveCount(1);
});

test('a new account sees the top of the home page first', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 640 }); // the button at the end of the profile form needs scrolling here
  await signUp(page, { city: 'Bengaluru' });
  await expect(page.getByRole('heading', { name: 'Restaurants near you' })).toBeAttached();
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
});

test('when the session ends, signing in again finishes what was started', async ({ page }) => {
  const email = await signUp(page, { city: 'Bengaluru' });
  await page.goto('/search?q=dosa');
  await page.getByRole('button', { name: 'Add Masala Dosa', exact: true }).first().waitFor();
  await page.context().clearCookies();
  await addDish(page, 'Masala Dosa');
  await addFromSheet(page);
  await page.waitForURL(/\/login\?next=/);
  await expect(page.getByText('You were signed out')).toBeVisible();
  await page.fill('input[name=email]', email);
  await page.fill('input[name=password]', 'correct horse battery');
  await page.click('button[type=submit]');
  await page.waitForURL('**/search?q=dosa');
  await expect(cartLink(page, 1)).toBeVisible();
});

test('says so when the server is down, and opens by itself when it is back', async ({ page }) => {
  await page.route('**/core/**', (route) => route.fulfill({ status: 500, body: 'Internal Server Error' }));
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /server isn’t answering/ })).toBeVisible();
  await page.unroute('**/core/**');
  await page.waitForURL(/\/login/);
});

test('a wrong address gets a way back', async ({ page }) => {
  await page.goto('/nowhere');
  await expect(page.getByRole('link', { name: 'See restaurants' })).toBeVisible();
});

test('checkout asks twice above ₹2,000', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await page.goto('/search?q=dosa');
  await addDish(page, 'Masala Dosa');
  for (let i = 0; i < 9; i++) await page.getByRole('dialog').getByRole('button', { name: /^One more/ }).click();
  await addFromSheet(page);
  await expect(cartLink(page, 10)).toBeVisible();
  await page.goto('/cart');
  await page.getByRole('button', { name: /^Place order/ }).click();
  await expect(page.getByText(/Press again to confirm/)).toBeVisible();
  await expect(page).toHaveURL(/\/cart$/);
  await page.getByRole('button', { name: /^Yes, place it/ }).click();
  await page.waitForURL('**/orders/ord_*');
});

test('checkout asks twice over the usual budget, and a change starts it again', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await page.goto('/search?q=dosa');
  await addDish(page, 'Masala Dosa');
  await page.getByRole('dialog').getByRole('button', { name: /^One more/ }).click();
  await addFromSheet(page);
  await expect(cartLink(page, 2)).toBeVisible();
  await page.goto('/cart');
  await expect(page.getByText(/over your usual ₹500 budget/)).toBeVisible();
  await page.getByRole('button', { name: /^Place order/ }).click();
  await expect(page.getByText(/Press again to confirm/)).toBeVisible();
  await page.getByRole('button', { name: /^One more/ }).click();
  await expect(page.getByRole('button', { name: /^Place order/ })).toBeEnabled();
  await page.getByRole('button', { name: /^Place order/ }).click();
  await page.getByRole('button', { name: /^Yes, place it/ }).click();
  await page.waitForURL('**/orders/ord_*');
});

test('a dish from another restaurant asks before replacing the cart', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await page.goto('/search?q=dosa');
  await addDish(page, 'Masala Dosa');
  await addFromSheet(page);
  await expect(cartLink(page, 1)).toBeVisible();
  await page.getByRole('button', { name: 'Add Masala Dosa', exact: true }).last().click();
  await addFromSheet(page);
  await expect(page.getByRole('dialog', { name: 'Start a new cart?' })).toBeVisible();
  await page.getByRole('button', { name: 'Start new cart' }).click();
  await expect(cartLink(page, 1)).toBeVisible();
});

test('a heart is saved, also when the page is left at once, and is easy to find again', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  const save = page.getByRole('button', { name: /^Save .* to favourites/ });
  const remove = page.getByRole('button', { name: /^Remove .* from favourites/ });
  // Two different ones right after each other, and a reload without waiting.
  await save.nth(0).click();
  await save.nth(0).click();
  await expect(remove).toHaveCount(2);
  await page.reload();
  await expect(remove).toHaveCount(2);

  const filter = async () => {
    if (!(await page.getByRole('button', { name: 'Favourites', exact: true }).isVisible())) await page.getByRole('button', { name: /^Filter/ }).click();
    await page.getByRole('button', { name: 'Favourites', exact: true }).click();
  };
  await filter();
  await expect(page.locator('main article')).toHaveCount(2);
  await page.goto('/settings/favourites');
  await expect(remove).toHaveCount(2);
  await remove.first().click();
  await expect(remove).toHaveCount(1);
  await page.reload();
  await expect(remove).toHaveCount(1);

  await page.locator('main article a').first().click();
  await page.waitForURL('**/restaurants/R*');
  await expect(remove.first()).toHaveText('Saved');
  // Tapped again before the first one is saved: the last tap wins.
  await page.locator('button[aria-label*=favourites]').first().dblclick();
  await page.waitForTimeout(800);
  await page.reload();
  await expect(remove.first()).toHaveText('Saved');
});

test('a heart whose save didn’t arrive before the page was left is saved by the next page', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  const remove = page.getByRole('button', { name: /^Remove .* from favourites/ });
  let held = false; // the first save stays on its way for good
  await page.route('**/api/favourite*/*', (route) => (held ? route.continue() : void (held = true)));
  await page.getByRole('button', { name: /^Save .* to favourites/ }).first().click();
  await expect(remove).toHaveCount(1);
  await page.reload();
  await expect(remove).toHaveCount(1);
  await page.goto('/settings/favourites'); // from the server, not from what the page remembers
  await expect(remove).toHaveCount(1);
});

test('a heart that can’t be saved goes back and says so, without touching the others', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  const save = page.getByRole('button', { name: /^Save .* to favourites/ });
  const remove = page.getByRole('button', { name: /^Remove .* from favourites/ });
  await save.first().click();
  await expect(page.getByText(/is saved\. Find it/)).toBeVisible();
  await page.route('**/api/favourites/*', (route) => route.fulfill({ status: 500, body: 'Internal Server Error' }));
  await save.first().click();
  await expect(page.getByText(/Couldn’t save/)).toBeVisible();
  await expect(remove).toHaveCount(1);
});

test('a dish is saved for all its sizes, and is found and ordered again from the home page', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await page.goto('/search?q=dosa');
  const heart = page.getByRole('button', { name: /^Save Masala Dosa from .* to favourites/ }).first();
  const label = (await heart.getAttribute('aria-label'))!;
  await heart.click();
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Your favourite dishes' })).toBeVisible();
  const shelf = page.locator('section', { has: page.getByRole('heading', { name: 'Your favourite dishes' }) });
  await expect(shelf.getByRole('listitem')).toHaveCount(1);
  await shelf.getByRole('button', { name: 'Add Masala Dosa', exact: true }).click();
  await addFromSheet(page);
  await expect(cartLink(page, 1)).toBeVisible();

  await shelf.getByRole('link', { name: 'See all' }).click();
  await page.waitForURL('**/settings/favourites');
  const dishes = page.getByRole('region', { name: 'Favourite dishes' });
  await expect(dishes.getByRole('article')).toHaveCount(1);
  await dishes.getByRole('button', { name: label.replace(/^Save (.*) to favourites/, 'Remove $1 from favourites') }).click();
  await expect(dishes.getByText('Tap the heart on a dish')).toBeVisible();
  await page.reload();
  await expect(dishes.getByText('Tap the heart on a dish')).toBeVisible();
});

test('the whole robot shows above the open chat, on small laptops too', async ({ page, isMobile }) => {
  test.skip(isMobile, 'a phone’s chat covers the top bar');
  await signUp(page, { city: 'Bengaluru' });
  for (const [width, height] of [[1370, 734], [1280, 600], [1920, 950], [800, 700]] as const) {
    await page.setViewportSize({ width, height });
    await openGenie(page);
    await page.waitForTimeout(400);
    const robot = (await page.locator('aside[aria-label=Genie] > svg').boundingBox())!;
    const bar = (await page.locator('header').first().boundingBox())!;
    expect(robot.y).toBeGreaterThanOrEqual(bar.y + bar.height);
  }
});

test('saved addresses stay on the account', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await page.goto('/settings/addresses');
  await page.getByRole('button', { name: 'Add an address' }).click();
  await page.getByLabel('Flat, building and street').fill('4 Test Street');
  await page.getByRole('button', { name: 'Work', exact: true }).click();
  await page.getByRole('button', { name: 'Save and deliver here' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.reload();
  await expect(page.getByText('4 Test Street').last()).toBeVisible();
});

test('a link tapped right after typing a search still opens', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await page.goto('/search');
  await expect(page.getByText('Loading')).toHaveCount(0);
  await page.getByRole('textbox', { name: 'Search dishes or restaurants' }).fill('dosa');
  await page.locator('main a[href^="/restaurants/"]').first().click();
  await page.waitForURL('**/restaurants/R*');
  await page.goBack();
  await expect(page).toHaveURL(/\/search\?q=dosa$/);
});

test('Genie waits as a robot: its chat pops up, stays closed after a reload, and old links open it', async ({ page, isMobile }) => {
  await signUp(page, { city: 'Bengaluru' });
  const composer = page.locator('#composer');
  await expect(composer).toBeHidden();
  await openGenie(page);
  await page.getByRole('button', { name: 'Close Genie' }).click();
  await expect(composer).toBeHidden();
  await page.reload();
  await expect(page.getByRole('button', { name: 'Ask Genie' })).toBeVisible();
  await expect(composer).toBeHidden();
  await page.goto('/chat?ask=pani%20puri');
  await expect(composer).toHaveValue('pani puri');
  await expect(composer).toBeVisible();
  // At checkout the chat closes, so that nothing lies over the button that places the order.
  await say(page, 'masala dosa');
  if (isMobile) await page.getByRole('complementary', { name: 'Genie' }).or(page.getByRole('dialog', { name: 'Genie' })).getByRole('link', { name: /1 item/ }).click();
  else await page.goto('/cart');
  await page.waitForURL('**/cart');
  await expect(composer).toBeHidden();
});

test('looking at the cart page does not cancel the order Genie is showing', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await say(page, 'masala dosa');
  await page.goto('/cart');
  await expect(page.getByRole('region', { name: 'Items' })).toBeVisible();
  await openGenie(page);
  const genie = page.getByRole('region', { name: 'Order preview' }).last();
  await genie.getByRole('button', { name: /^Place order/ }).click();
  await expect(page.getByRole('region', { name: /^Order ord_/ })).toBeVisible();
});

test('a closed restaurant says so, and promises no opening time', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  const card = page.getByRole('article').filter({ has: page.getByRole('link', { name: 'Spice Junction 13' }) });
  await expect(card.getByText('Closed', { exact: true })).toBeVisible();
  await expect(card.getByText('Not taking orders')).toBeVisible();
  await expect(page.getByText(/^Opens /)).toHaveCount(0);
  await card.getByRole('link').click();
  await expect(page.getByText('Not taking orders. Its usual hours are 10:00 to 23:00.')).toBeVisible();
});
