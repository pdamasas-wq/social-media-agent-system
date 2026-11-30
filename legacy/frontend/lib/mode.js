// "browser" = no backend: agents run in the browser with the user's own HF token (free static hosting).
// "server"  = the FastAPI backend does the work (local dev, Docker).
export const BROWSER_MODE = process.env.NEXT_PUBLIC_MODE === 'browser';
