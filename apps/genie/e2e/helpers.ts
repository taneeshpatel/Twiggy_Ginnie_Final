import { expect, type Page } from '@playwright/test';

/** Returns the new account's email. */
export async function fillSignUp(page: Page): Promise<string> {
  const email = `asha+${Date.now()}${Math.random().toString(36).slice(2, 6)}@example.com`;
  await page.waitForLoadState('networkidle');
  await page.fill('input[name=name]', 'Asha Test');
  await page.fill('input[name=email]', email);
  await page.fill('input[name=password]', 'correct horse battery');
  await page.click('button[type=submit]');
  return email;
}

export async function signUp(page: Page, opts: { city: string; allergen?: string; diet?: string }) {
  await page.goto('/signup');
  const email = await fillSignUp(page);
  await page.waitForURL('**/onboarding');
  await page.getByRole('radio', { name: opts.city }).click();
  if (opts.diet) await page.getByRole('radio', { name: new RegExp(opts.diet) }).click();
  if (opts.allergen) await page.getByRole('button', { name: opts.allergen, exact: true }).click();
  await page.getByRole('button', { name: 'Save and start ordering' }).click();
  await page.waitForURL((u) => u.pathname === '/');
  return email;
}

/** Presses the robot, unless the chat is open already. */
export async function openGenie(page: Page) {
  const composer = page.locator('#composer');
  await composer.waitFor({ state: 'attached' });
  if (!(await composer.isVisible())) await page.getByRole('button', { name: 'Ask Genie' }).click();
  await expect(composer).toBeVisible();
}

/** The latest chat again after a reload. If the robot had to be tapped, that is a new chat, and the old one is under Earlier chats. */
export async function openLastChat(page: Page, tapped: boolean) {
  await openGenie(page);
  if (!tapped) return;
  await page.getByRole('button', { name: 'More' }).click();
  await page.getByRole('menuitem', { name: 'Earlier chats' }).click();
  await page.getByRole('region', { name: 'Earlier chats' }).getByRole('listitem').first().getByRole('button').first().click();
}

/** The cart's link that shows on this screen: the top bar's on wide ones, the bar at the bottom on phones. */
export const cartLink = (page: Page, items: number) => page.getByRole('link', { name: new RegExp(`${items} items?\\b`) }).last();

export async function say(page: Page, text: string) {
  await openGenie(page);
  await page.fill('#composer', text);
  await page.keyboard.press('Enter');
  await expect(page.locator('#composer')).toHaveValue('');
  // Wait for the whole turn (all tool calls and text) to finish.
  await expect(page.locator('[data-busy="false"]')).toBeVisible({ timeout: 20_000 });
}
