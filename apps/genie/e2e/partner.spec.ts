import { execFileSync } from 'node:child_process';
import { expect, test, type Browser, type Page } from '@playwright/test';
import { say, signUp } from './helpers';

/** A person with their own browser. */
async function person(browser: Browser, city: string) {
  const page = await (await browser.newContext()).newPage();
  const email = await signUp(page, { city, diet: 'Non-veg' });
  return { page, email };
}

/** The first admin is made on the server's own command line, never through the website. */
function makeAdmin(email: string) {
  execFileSync(process.env.PYTHON ?? 'python', ['-m', 'twiggy.make_admin', email], { cwd: '../api', env: { ...process.env, DATABASE_URL: process.env.DATABASE_URL ?? '' } });
}

/** Asks for the first restaurant in the city that nobody runs yet, and gets it approved. */
async function claimRestaurant(owner: Page, admin: Page, email: string): Promise<string> {
  await owner.goto('/partner');
  const choices = owner.getByRole('radio');
  await choices.first().waitFor();
  for (let i = 0; ; i++) {
    await choices.nth(i).check();
    await owner.getByRole('button', { name: 'Ask to run this restaurant' }).click();
    if (await owner.getByText('waiting for an admin').waitFor({ timeout: 2000 }).then(() => true, () => false)) break;
  }
  await admin.goto('/admin');
  await admin.getByRole('listitem').filter({ hasText: email }).getByRole('button', { name: 'Approve' }).click();
  const link = owner.getByRole('link', { name: 'Closed' });
  await link.click();
  await owner.waitForURL('**/partner/R*');
  return owner.url().split('/').pop()!;
}

test('a restaurant takes a real order from new to ready, and the customer follows it', async ({ browser }, info) => {
  const city = info.project.name === 'mobile' ? 'Mumbai' : 'Chennai';
  const [admin, owner, customer] = [await person(browser, city), await person(browser, city), await person(browser, city)];
  makeAdmin(admin.email);
  const id = await claimRestaurant(owner.page, admin.page, owner.email);
  await owner.page.getByRole('switch', { name: 'Take orders' }).click();
  await expect(owner.page.getByRole('switch', { name: 'Take orders' })).toBeChecked();

  // A dish of the restaurant's own, with its allergens decided.
  await owner.page.getByRole('link', { name: 'Menu', exact: true }).click();
  await owner.page.getByRole('button', { name: 'Add a dish' }).click();
  await owner.page.getByLabel('Name').fill('Ragi Dosa');
  await owner.page.getByLabel('Price in rupees').fill('120');
  await owner.page.getByLabel('Minutes to cook').fill('12');
  await expect(owner.page.getByRole('button', { name: 'Add to menu' })).toBeDisabled();
  await owner.page.getByRole('button', { name: 'None of these' }).click();
  await owner.page.getByRole('button', { name: 'Add to menu' }).click();
  await expect(owner.page.getByRole('switch', { name: 'Ragi Dosa in stock' })).toBeChecked();
  await owner.page.getByRole('link', { name: /^Orders/ }).click();

  await customer.page.goto(`/restaurants/${id}`);
  await customer.page.getByRole('button', { name: 'Add Ragi Dosa', exact: true }).click();
  await customer.page.goto('/cart');
  await customer.page.getByLabel('Note for the kitchen').fill('Extra crisp');
  await customer.page.getByRole('button', { name: /^Place order/ }).click();
  await customer.page.waitForURL('**/orders/ord_*');

  const fresh = owner.page.getByRole('region', { name: 'New' });
  await expect(fresh.getByText('“Extra crisp”')).toBeVisible();
  await expect(fresh.getByText('Shivajinagar')).toHaveCount(0);
  await fresh.getByRole('button', { name: /^Accept/ }).click();
  await expect(customer.page.getByRole('heading', { name: /has your order/ })).toBeVisible();
  await owner.page.getByRole('button', { name: 'Start cooking' }).click();
  await expect(customer.page.getByRole('button', { name: 'Cancel order' })).toHaveCount(0);
  await owner.page.getByRole('button', { name: 'Food is ready' }).click();
  // Nobody is riding here, so the simulator delivers.
  await expect(customer.page.getByRole('heading', { name: 'Your food is on its way' })).toBeVisible({ timeout: 30_000 });
  await expect(customer.page.getByText('the delivery is simulated')).toBeVisible();
  await owner.page.getByRole('switch', { name: 'Take orders' }).click();
});

test('three people on three screens complete one order', async ({ browser }, info) => {
  const city = info.project.name === 'mobile' ? 'Pune' : 'Delhi';
  const [admin, owner, customer, rider] = [await person(browser, city), await person(browser, city), await person(browser, city), await person(browser, city)];
  makeAdmin(admin.email);
  const id = await claimRestaurant(owner.page, admin.page, owner.email);
  await owner.page.getByRole('switch', { name: 'Take orders' }).click();
  await expect(owner.page.getByRole('switch', { name: 'Take orders' })).toBeChecked();

  await rider.page.goto('/rider');
  await rider.page.getByRole('button', { name: 'Ask to deliver' }).click();
  await expect(rider.page.getByText('waiting for an admin')).toBeVisible();
  await admin.page.getByRole('listitem').filter({ hasText: rider.email }).getByRole('button', { name: 'Approve' }).click();
  await rider.page.getByRole('radio', { name: 'Simulate the ride' }).check();
  await rider.page.getByRole('button', { name: 'Go online' }).click();
  await expect(rider.page.getByRole('heading', { name: 'Waiting for a delivery' })).toBeVisible();

  await customer.page.goto(`/restaurants/${id}`);
  await customer.page.getByRole('button', { name: /^Add / }).first().click();
  const options = customer.page.getByRole('dialog');
  if (await options.waitFor({ timeout: 1500 }).then(() => true, () => false)) await options.getByRole('button', { name: /^Add/ }).last().click();
  await customer.page.goto('/cart');
  await customer.page.getByRole('button', { name: /^Place order/ }).click();
  await customer.page.waitForURL('**/orders/ord_*');

  await owner.page.getByRole('button', { name: /^Accept/ }).click();
  await owner.page.getByRole('button', { name: 'Start cooking' }).click();
  await rider.page.getByRole('button', { name: 'Take it' }).click();
  const riderCard = customer.page.getByRole('region', { name: 'Your rider' });
  await expect(riderCard).toContainText('going to the restaurant');
  await rider.page.getByRole('button', { name: 'I’m at the restaurant' }).click();
  await expect(rider.page.getByRole('button', { name: 'Waiting for the kitchen' })).toBeDisabled();
  await owner.page.getByRole('button', { name: 'Food is ready' }).click();
  await rider.page.getByRole('button', { name: 'I have the food' }).click();
  await expect(customer.page.getByRole('heading', { name: 'Asha is on the way' })).toBeVisible();
  await expect(customer.page.getByTestId('rider-dot')).toBeVisible();
  const before = await customer.page.getByTestId('rider-dot').getAttribute('style');
  await expect(customer.page.getByTestId('rider-dot')).not.toHaveAttribute('style', before!, { timeout: 10_000 });

  await say(customer.page, 'where is my order');
  await expect(customer.page.getByText(/Asha \(scooter\) has your food/)).toBeVisible();

  const label = await riderCard.getByLabel(/^Delivery code/).getAttribute('aria-label');
  const code = label!.replace(/\D/g, '');
  await rider.page.getByRole('checkbox', { name: /I collected the cash/ }).check();
  await rider.page.getByLabel('Delivery code').fill(code === '0000' ? '1111' : '0000');
  await rider.page.getByRole('button', { name: 'Mark as delivered' }).click();
  await expect(rider.page.getByText('That code doesn’t match.')).toBeVisible();
  await rider.page.getByLabel('Delivery code').fill(code);
  await rider.page.getByRole('button', { name: 'Mark as delivered' }).click();
  await expect(customer.page.getByRole('heading', { name: 'Delivered. Enjoy your meal' })).toBeVisible();
  await expect(rider.page.getByRole('region', { name: 'Deliveries' }).getByRole('listitem')).toHaveCount(1);

  await rider.page.getByRole('switch', { name: 'Online' }).click();
  await expect(rider.page.getByRole('heading', { name: 'You’re offline' })).toBeVisible();
  await owner.page.getByRole('switch', { name: 'Take orders' }).click();
});

/** The website's own request, for steps that other tests already do by hand. */
const send = (page: Page, method: string, path: string, body?: object) =>
  page.evaluate(async ([m, p, b]) => {
    const r = await fetch(`/core/api${p}`, { method: m as string, headers: b ? { 'content-type': 'application/json' } : undefined, body: b ? JSON.stringify(b) : undefined });
    if (!r.ok) throw new Error(`${m} ${p}: ${r.status} ${await r.text()}`);
    return r.json();
  }, [method, path, body] as const);

test('an admin sorts out a delivery that got stuck', async ({ browser }, info) => {
  test.setTimeout(120_000); // the simulated kitchen and delivery take their time
  const city = info.project.name === 'mobile' ? 'Pune' : 'Delhi';
  const [admin, rider, customer] = [await person(browser, city), await person(browser, city), await person(browser, city)];
  makeAdmin(admin.email);
  await send(rider.page, 'POST', '/applications/rider', { city, vehicle: 'Bicycle' });
  await admin.page.goto('/admin');
  await admin.page.getByRole('listitem').filter({ hasText: rider.email }).getByRole('button', { name: 'Approve' }).click();
  await expect(admin.page.getByRole('listitem').filter({ hasText: rider.email })).toHaveCount(0);

  // The kitchen is simulated here, and the rider is real.
  await rider.page.goto('/rider');
  await rider.page.getByRole('radio', { name: 'Simulate the ride' }).check();
  await rider.page.getByRole('button', { name: 'Go online' }).click();
  await say(customer.page, 'dal makhani');
  await say(customer.page, 'yes');
  await rider.page.getByRole('button', { name: 'Take it' }).click({ timeout: 30_000 });
  await rider.page.getByRole('button', { name: 'I’m at the restaurant' }).click();
  await rider.page.getByRole('button', { name: 'I have the food' }).click({ timeout: 30_000 });
  await rider.page.getByRole('button', { name: 'Report a problem' }).click();
  await rider.page.getByRole('button', { name: 'My vehicle broke down' }).click();
  await expect(rider.page.getByText('Reported: My vehicle broke down.')).toBeVisible();

  await admin.page.getByRole('link', { name: /^Stuck orders/ }).click();
  await admin.page.getByRole('listitem').filter({ hasText: 'My vehicle broke down' }).filter({ hasText: city }).last().getByRole('button', { name: 'Sort it out' }).click();
  await admin.page.getByRole('button', { name: 'Give it to another rider' }).click();
  await admin.page.getByRole('button', { name: 'Let the simulator deliver it' }).click();
  await expect(admin.page.getByRole('dialog')).toHaveCount(0);
  await expect(rider.page.getByRole('heading', { name: 'Waiting for a delivery' })).toBeVisible();
  await admin.page.getByRole('link', { name: 'Riders' }).click();
  await expect(admin.page.getByRole('listitem').filter({ hasText: `Bicycle, ${city}` }).filter({ hasText: 'Online' }).first()).toBeVisible();
  await rider.page.getByRole('switch', { name: 'Online' }).click();

  await customer.page.goto('/orders');
  await expect(customer.page.getByRole('button', { name: 'Reorder' })).toBeVisible({ timeout: 60_000 });
});

test('an owner adds staff with their team code, and an admin can take the restaurant back', async ({ browser }, info) => {
  const city = info.project.name === 'mobile' ? 'Hyderabad' : 'Bengaluru';
  const [admin, owner, staff] = [await person(browser, city), await person(browser, city), await person(browser, city)];
  makeAdmin(admin.email);
  const id = await claimRestaurant(owner.page, admin.page, owner.email);
  await staff.page.goto('/partner');
  const code = (await staff.page.getByTestId('team-code').textContent())!;

  await owner.page.goto(`/partner/${id}/details`);
  await owner.page.getByLabel('Email of a new staff member').fill(staff.email);
  await owner.page.getByLabel('Their team code').fill('AAAAAAAA');
  await owner.page.getByRole('button', { name: 'Add staff' }).click();
  await expect(owner.page.getByRole('main').getByRole('alert')).toBeVisible();
  await owner.page.getByLabel('Their team code').fill(code);
  await owner.page.getByRole('button', { name: 'Add staff' }).click();
  await expect(owner.page.getByRole('region', { name: 'Team' }).getByRole('listitem')).toHaveCount(2);

  await admin.page.getByRole('link', { name: 'Restaurants' }).click();
  const row = admin.page.getByRole('listitem').filter({ hasText: owner.email });
  await row.getByRole('button', { name: /^Remove/ }).click();
  await admin.page.getByRole('dialog').getByRole('button', { name: 'Remove', exact: true }).click();
  await expect(row).toHaveCount(0);
  await staff.page.goto('/partner');
  await expect(staff.page.getByRole('link', { name: 'Closed' })).toHaveCount(0);
});
