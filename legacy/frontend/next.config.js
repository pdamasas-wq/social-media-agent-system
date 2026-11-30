/** @type {import('next').NextConfig} */
module.exports = {
  // Static export: `npm run build` writes plain HTML/JS to ./out, which FastAPI serves in production.
  output: 'export',
  reactStrictMode: true,
};
