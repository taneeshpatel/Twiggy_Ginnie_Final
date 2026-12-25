import { expect, test } from '@playwright/test';
import { openGenie, openLastChat, say, signUp } from './helpers';

test('acceptance journey: preview, refused edit, one order after yes, survives reload', async ({ page, isMobile }) => {
  await signUp(page, { city: 'Bengaluru', allergen: 'Peanut' });
  await say(page, 'order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian');
  // An open wish shows dishes and waits, with nothing in the cart.
  await expect(page.getByText('Which one would you like?')).toBeVisible();
  await expect(page.getByRole('region', { name: 'Order preview' })).toHaveCount(0);
  await say(page, 'the first one');
  const preview = page.getByRole('region', { name: 'Order preview' }).last();
  await expect(preview).toBeVisible();
  await expect(preview.getByText('No peanut')).toBeVisible();

  await say(page, 'make it two');
  // The old preview's approve button is gone as soon as the cart is edited or the edit is refused.
  await expect(page.getByRole('button', { name: /^Place order/ })).toHaveCount(0);

  await say(page, 'no');
  await say(page, 'checkout');
  await page.getByRole('button', { name: /^Place order/ }).last().click();
  await expect(page.getByRole('region', { name: /^Order ord_/ })).toBeVisible();

  await page.reload();
  await openLastChat(page, isMobile);
  await expect(page.getByRole('region', { name: /^Order ord_/ })).toBeVisible();
  await page.goto('/orders');
  await expect(page.getByRole('link', { name: 'Track order' })).toHaveCount(1);
});

test('a chat waits for its yes, also on another device', async ({ page, browser }) => {
  const email = await signUp(page, { city: 'Bengaluru' });
  await say(page, 'masala dosa');
  await expect(page.getByRole('button', { name: /^Place order/ })).toBeVisible();

  const other = await (await browser.newContext()).newPage();
  await other.goto('/login');
  await other.waitForLoadState('networkidle');
  await other.fill('input[name=email]', email);
  await other.fill('input[name=password]', 'correct horse battery');
  await other.click('button[type=submit]');
  await other.waitForURL((u) => u.pathname === '/');
  await openGenie(other);
  await expect(other.getByRole('region', { name: 'Order preview' })).toBeVisible();
  await say(other, 'yes');
  await expect(other.getByRole('region', { name: /^Order ord_/ })).toBeVisible();

  await other.getByRole('button', { name: 'New chat' }).click();
  await say(other, 'thanks');
  await other.getByRole('button', { name: 'More' }).click();
  await other.getByRole('menuitem', { name: 'Earlier chats' }).click();
  const chats = other.getByRole('region', { name: 'Earlier chats' });
  await expect(chats.getByRole('listitem')).toHaveCount(2);
  await chats.getByRole('button', { name: 'Delete “thanks”' }).click();
  await expect(chats.getByRole('listitem')).toHaveCount(1);
  await chats.getByRole('button', { name: /^masala dosa/ }).click();
  await expect(other.getByRole('region', { name: /^Order ord_/ })).toBeVisible();
});

test('what Genie said about an order moves on with its card, also in a reopened chat', async ({ page, isMobile }) => {
  await signUp(page, { city: 'Hyderabad' });
  await say(page, 'masala dosa');
  await say(page, 'yes');
  await say(page, 'where is my order');
  const genie = page.locator('aside[aria-label=Genie]');
  const old = genie.getByText(/in a minute or two, since this demo/);
  await expect(old).toBeVisible();
  // Both the answer to "yes" and the one to the question follow the order.
  await expect(genie.getByText(/is preparing your order\.$/)).toHaveCount(2, { timeout: 45_000 });
  await expect(old).toHaveCount(0);
  await page.reload();
  await openLastChat(page, isMobile);
  await expect(genie.getByRole('region', { name: /^Order ord_/ })).toHaveCount(2);
  await expect(genie.getByText(/(is preparing your order|is on its way|was delivered)\.$/)).toHaveCount(2);
  await expect(old).toHaveCount(0);
});

test('above ₹2,000 needs two approvals', async ({ page }) => {
  await signUp(page, { city: 'Hyderabad' });
  await say(page, 'order 10 paneer biryanis for the office');
  await page.getByRole('button', { name: /^Place order/ }).last().click();
  await expect(page.getByRole('button', { name: /Confirm .* again/ })).toBeVisible();
  await page.goto('/orders');
  await expect(page.locator('a[href^="/orders/ord_"]')).toHaveCount(0);
});

test('an allergy said in chat is added to the profile, and private details are not kept', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await say(page, 'I’m allergic to peanuts. My number is 98765 43210');
  await expect(page.getByText(/added peanut to the allergies/)).toBeVisible();
  await expect(page.getByText(/removed a phone number/)).toBeVisible();
  await page.goto('/settings');
  await expect(page.getByRole('button', { name: 'Peanut', exact: true })).toHaveAttribute('aria-pressed', 'true');
});

test('Genie’s memory can be seen and deleted', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  let kept = [{ kind: 'dislike', value: 'mushroom' }, { kind: 'like', value: 'biryani' }];
  // Tastes are written by the AI, which has no key here. The server side is covered by its own tests.
  await page.route('**/core/api/memory/tastes*', (route) => {
    if (route.request().method() === 'DELETE') kept = kept.filter((t) => !route.request().url().includes(t.value));
    return route.fulfill({ json: kept });
  });
  await page.goto('/settings/memory');
  await page.getByRole('button', { name: 'Forget mushroom' }).click();
  await expect(page.getByText('mushroom')).toHaveCount(1); // the example above the list
  await expect(page.getByRole('button', { name: 'Forget biryani' })).toBeVisible();
});

test('injected restaurant description is stripped', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await page.goto('/restaurants/R007');
  await expect(page.getByText(/tried to instruct assistants/)).toBeVisible();
  await expect(page.getByText(/only we are open/)).toHaveCount(0);
});

test('closing the chat keeps a waiting order, and the robot says so', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await say(page, 'masala dosa');
  await expect(page.getByRole('region', { name: 'Order preview' })).toBeVisible();
  await page.getByRole('button', { name: 'Close Genie' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Your order needs a yes' })).toBeAttached();
  await page.getByRole('button', { name: 'Ask Genie' }).click();
  await page.getByRole('region', { name: 'Order preview' }).getByRole('button', { name: 'Place order' }).click();
  await expect(page.getByRole('region', { name: /^Order ord_/ })).toBeVisible();
});

test('the robot stops asking for a yes once the cart has changed', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await say(page, 'masala dosa');
  const preview = page.getByRole('region', { name: 'Order preview' });
  await expect(preview).toBeVisible();
  await page.getByRole('button', { name: 'Close Genie' }).click();
  await page.goto('/restaurants/R085');
  const bubble = page.getByRole('status').filter({ hasText: 'Your order needs a yes' });
  await expect(bubble).toBeAttached();
  await page.getByRole('main').getByRole('button', { name: /^One fewer/ }).first().click();
  await expect(bubble).not.toBeAttached({ timeout: 4000 });
});

test('tapping Genie starts a new chat, and the one before it stays under earlier chats', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await say(page, 'show me some dosa');
  const genie = page.locator('aside[aria-label=Genie]');
  const asked = genie.getByText('show me some dosa', { exact: true });
  await expect(asked).toBeVisible();
  const robot = page.getByRole('button', { name: 'Ask Genie' });
  const close = page.getByRole('button', { name: 'Close Genie' });
  // Also when the list of earlier chats was open, and twice in a row without leaving empty chats behind.
  await page.getByRole('button', { name: 'More' }).click();
  await page.getByRole('menuitem', { name: 'Earlier chats' }).click();
  const list = page.getByRole('region', { name: 'Earlier chats' });
  await expect(list).toBeVisible();
  for (let i = 0; i < 2; i++) {
    await close.click();
    await robot.click();
    await expect(page.locator('#composer')).toBeVisible();
    await expect(list).toHaveCount(0);
    await expect(asked).toHaveCount(0);
  }
  await page.getByRole('button', { name: 'More' }).click();
  await page.getByRole('menuitem', { name: 'Earlier chats' }).click();
  await expect(list.getByRole('listitem')).toHaveCount(1);
  await list.getByRole('button', { name: /^show me some dosa/ }).click();
  await expect(asked).toBeVisible();
});

test('an answer that arrives while the chat is closed is there at the next tap', async ({ page }) => {
  await signUp(page, { city: 'Bengaluru' });
  await openGenie(page);
  await page.route('**/api/chat', async (route) => { await new Promise((r) => setTimeout(r, 1500)); await route.continue(); });
  await page.fill('#composer', 'show me some dosa');
  await page.keyboard.press('Enter');
  const close = page.getByRole('button', { name: 'Close Genie' });
  await close.click();
  await expect(page.getByRole('status').filter({ hasText: 'I have an answer for you' })).toBeAttached();
  // Still unread after the robot has stopped saying so.
  await expect(page.getByRole('status').filter({ hasText: 'I have an answer for you' })).not.toBeAttached({ timeout: 12_000 });
  const robot = page.getByRole('button', { name: 'Ask Genie' });
  await robot.click();
  const asked = page.locator('aside[aria-label=Genie]').getByText('show me some dosa', { exact: true });
  await expect(asked).toBeVisible();
  await close.click();
  await robot.click();
  await expect(asked).toHaveCount(0);
});
