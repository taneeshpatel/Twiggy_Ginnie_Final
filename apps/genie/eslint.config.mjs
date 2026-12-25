import next from 'eslint-config-next/core-web-vitals';
import typescript from 'eslint-config-next/typescript';

const config = [
  { ignores: ['.next/**', 'next-env.d.ts', 'playwright-report/**', 'test-results/**'] },
  ...next,
  ...typescript,
  {
    rules: {
      // Both are for the React Compiler, which this site doesn't use. Pages load their data in an effect when they open,
      // and a countdown has to read the clock.
      'react-hooks/set-state-in-effect': 'off',
      'react-hooks/purity': 'off',
    },
  },
];

export default config;
