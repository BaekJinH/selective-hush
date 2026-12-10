import { fileURLToPath } from 'node:url';
import { configDefaults, defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    // Offline rebuilds create full project copies in these local directories.
    exclude: [...configDefaults.exclude, '.pnpm-store/**', 'work/**'],
  },
  resolve: {
    alias: { '@selective-hush/engine': fileURLToPath(new URL('./packages/engine/src/index.ts', import.meta.url)) },
  },
});
