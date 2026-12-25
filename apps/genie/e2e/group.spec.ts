import { expect, test } from '@playwright/test';
import { say, signUp } from './helpers';

test('group order: friend joins from the link, host places one order with both lines', async ({ browser }) => {
  const hostCtx = await browser.newContext();
  const host = await hostCtx.newPage();
  await signUp(host, { city: 'Bengaluru' });
  await say(host, 'paneer for dinner');
  await say(host, 'the first one');
  await host.goto('/cart');
  await host.getByRole('button', { name: 'Order with friends' }).click();
  await host.waitForURL('**/group/grp_*');
  const link = (await host.locator('code').first().textContent())!.trim();
  expect(link).toMatch(/\/join\/twg_inv_/);

  const friendCtx = await browser.newContext();
  const friend = await friendCtx.newPage();
  await signUp(friend, { city: 'Mumbai' });
  await friend.goto(link);
  await friend.waitForURL('**/group/grp_*');
  await expect(friend.getByText(/is hosting and will place the order/)).toBeVisible();
  await friend.getByRole('button', { name: 'Add', exact: true }).first().click();
  await expect(friend.getByText('You', { exact: true })).toBeVisible();

  // The host sees the friend's line within a poll.
  await expect(host.getByText('Asha', { exact: true })).toBeVisible({ timeout: 10_000 });
  await host.getByRole('button', { name: 'Review and place' }).click();
  await expect(host.locator('[data-busy="false"]')).toBeVisible({ timeout: 20_000 });
  await host.getByRole('button', { name: /^Place order/ }).last().click();
  // Two people's food is more than one person's usual budget, so Genie asks once more.
  await host.getByRole('button', { name: /^Confirm .* again/ }).click();
  await expect(host.getByRole('region', { name: /^Order ord_/ })).toBeVisible();

  await friend.reload();
  await expect(friend.getByText(/placed the order/)).toBeVisible();
  await hostCtx.close();
  await friendCtx.close();
});

test('group order: the host can take someone out, and stop sharing', async ({ browser }) => {
  const host = await (await browser.newContext()).newPage();
  await signUp(host, { city: 'Bengaluru' });
  await say(host, 'paneer for dinner');
  await say(host, 'the first one');
  await host.goto('/cart');
  await host.getByRole('button', { name: 'Order with friends' }).click();
  await host.waitForURL('**/group/grp_*');
  const friend = await (await browser.newContext()).newPage();
  await signUp(friend, { city: 'Bengaluru' });
  const join = async () => {
    await friend.goto((await host.locator('code').first().textContent())!.trim());
    await friend.waitForURL('**/group/grp_*');
  };
  await join();
  await friend.getByRole('button', { name: 'Add', exact: true }).first().click();
  await expect(host.getByText('No dishes yet')).toHaveCount(0);
  await host.getByRole('button', { name: 'Remove Asha' }).click();
  await host.getByRole('dialog').getByRole('button', { name: 'Remove', exact: true }).click();
  await expect(host.getByText(/1 person/)).toBeVisible();
  await expect(friend.getByRole('heading', { name: 'This group order is over' })).toBeVisible({ timeout: 10_000 });

  await host.getByRole('button', { name: 'Create a new link' }).click();
  await join();
  await host.getByRole('button', { name: 'Stop sharing' }).click();
  await host.getByRole('dialog').getByRole('button', { name: 'Stop sharing' }).click();
  await expect(host.getByRole('heading', { name: 'This group order is over' })).toBeVisible();
  await expect(friend.getByRole('heading', { name: 'This group order is over' })).toBeVisible({ timeout: 10_000 });
  await host.getByRole('link', { name: 'Open my cart' }).click();
  await expect(host.getByRole('button', { name: 'Place order' })).toBeVisible();
  await host.context().close();
  await friend.context().close();
});
