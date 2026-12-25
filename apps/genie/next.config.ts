import type { NextConfig } from 'next';

// Both are fixed when the site is built. Without this check a hosted site would build fine and then reach nothing.
if (process.env.VERCEL && !process.env.CORE_URL) throw new Error('Set CORE_URL to the address of the Twiggy server (docs/DEPLOYMENT.md).');
const CORE_URL = (process.env.CORE_URL || 'http://127.0.0.1:4000').trim().replace(/\/+$/, '');

// Only this site's own files run or load, apart from the map's pictures. Next puts small scripts in the page itself.
const dev = process.env.NODE_ENV === 'development';
const CSP = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ''}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob: https://tile.openstreetmap.org",
  "media-src 'self' blob:",
  `connect-src 'self'${dev ? ' ws: wss:' : ''}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join('; ');

const nextConfig: NextConfig = {
  // The address Settings > Connect an assistant tells people to use.
  env: { NEXT_PUBLIC_CORE_URL: process.env.NEXT_PUBLIC_CORE_URL || CORE_URL },
  transpilePackages: ['@twiggy/contracts'],
  reactStrictMode: true,
  poweredByHeader: false,
  // The development badge covers the phone's bottom bar. Errors still open their own window.
  devIndicators: false,
  // Same-origin proxy to the FastAPI server (apps/api), so the session cookie works without CORS.
  async rewrites() {
    return [{ source: '/core/:path*', destination: `${CORE_URL}/:path*` }];
  },
  // Next closes proxied requests after 30 s by default. A chat turn may take 55 s.
  experimental: { proxyTimeout: 70_000 },
  async headers() {
    return [
      // The browser keeps the dish photos for a week, so a slow phone fetches each one once.
      { source: '/dishes/:path*', headers: [{ key: 'Cache-Control', value: 'public, max-age=604800, stale-while-revalidate=2592000' }] },
      {
        source: '/(.*)',
        headers: [
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          { key: 'Content-Security-Policy', value: CSP },
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'Permissions-Policy', value: 'camera=(), geolocation=(self), microphone=(self)' },
        ],
      },
    ];
  },
};

export default nextConfig;
