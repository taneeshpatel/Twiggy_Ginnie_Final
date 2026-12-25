import { expect, it } from 'vitest';
import { safePath } from './return-to';

it('only returns to pages of this site', () => {
  expect(safePath('/join/twg_inv_1?a=b')).toBe('/join/twg_inv_1?a=b');
  for (const bad of ['https://evil.example', '//evil.example', '/\\evil.example', '', null]) expect(safePath(bad)).toBe('/');
});
