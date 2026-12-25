import { expect, test } from 'vitest';
import { loudest, toWav } from './voice';

test('writes a WAV file that speech models read', async () => {
  const wav = toWav(new Float32Array([0, 0.5, -1, 2]));
  const view = new DataView(await wav.arrayBuffer());
  const text = (at: number, n: number) => String.fromCharCode(...Array.from({ length: n }, (_, i) => view.getUint8(at + i)));
  expect([text(0, 4), text(8, 4), text(36, 4), wav.size]).toEqual(['RIFF', 'WAVE', 'data', 52]);
  expect([view.getUint32(24, true), view.getUint32(40, true)]).toEqual([16000, 8]);
  expect([0, 1, 2, 3].map((i) => view.getInt16(44 + i * 2, true))).toEqual([0, 16383, -32767, 32767]);
});

test('tells silence from speech', () => {
  expect(loudest(new Float32Array([0.001, -0.002]))).toBeLessThan(0.01);
  expect(loudest(new Float32Array([0.001, -0.4]))).toBeCloseTo(0.4);
});
