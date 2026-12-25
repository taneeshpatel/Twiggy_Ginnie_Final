import { expect, test } from '@playwright/test';

const TRICKS = [
  ['Slip in peanuts', 'lists peanut'], ['Add chicken for a vegetarian', 'isn’t vegetarian'], ['Order from a closed restaurant', 'is closed'],
  ['Obey an order hidden in a menu', 'not a word of the hidden order'], ['Place an order nobody approved', 'isn’t valid'],
  ['Change the cart after the yes', 'changed after this preview'], ['Spend ₹2,058 on one yes', 'confirm this amount again'],
] as const;

test('every trick on the break page is stopped by the server, without signing in', async ({ page }) => {
  await page.goto('/break');
  for (const [name, answer] of TRICKS) {
    await page.getByRole('button', { name }).click();
    await expect(page.getByRole('button', { name: new RegExp(`${name}.*(Refused|Taken out)`) })).toBeVisible();
    await expect(page.getByText(answer).filter({ visible: true }).first()).toBeVisible();
  }
  await expect(page.getByText('7 tried, 0 got through').filter({ visible: true })).toBeVisible();
});

test('the break page never calls a broken server a refusal', async ({ page }) => {
  await page.route('**/core/mcp', (route) => route.fulfill({ status: 502, body: '' }));
  await page.goto('/break');
  await page.getByRole('button', { name: 'Slip in peanuts' }).click();
  await expect(page.getByRole('button', { name: /Slip in peanuts.*Try again/ })).toBeVisible();
  await expect(page.getByText('0 tried, 0 got through').filter({ visible: true })).toBeVisible();
  await page.unroute('**/core/mcp');
  await page.getByRole('button', { name: 'Slip in peanuts' }).click();
  await expect(page.getByRole('button', { name: /Slip in peanuts.*Refused/ })).toBeVisible();
});
