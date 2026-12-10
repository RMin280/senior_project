This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

## Connecting to the API

The dashboard reads data from the Flask API, which queries Supabase PostgreSQL
for air-quality and ZIP data. Start and configure the backend first (see
[backend/README.md](../backend/README.md)). Without it, ZIP pages show an error
screen.

## Pages

- `/`: landing page with ZIP search, which goes to the map
- `/map/<zip>`: Texas AQI heatmap (`features/map`) with the ZIP's forecast, the AQI scale and nearby counties, plus a link to the dashboard (which has the pollutant trends and history). Hovering a dot shows that monitor's pollutant. Uses Leaflet with OpenStreetMap tiles; the Texas outline is `public/texas.json`.
- `/zipcodes/<zip>`: full dashboard: forecast and trend chart, per-pollutant trends for the last 30 days, and the daily history calendar
- `/accuracy`: how the data and forecast work, and how accurate the model is

ZIPs that can't be Texas ones (not 5 digits, or another state's prefix) get a real 404 from `proxy.ts`, which also sends `/?zip=` searches made before the page's script loads on to `/map/<zip>`.

The frontend looks for the API at `http://127.0.0.1:5000` (not `localhost`, which adds ~200ms per call on Windows). To use a different address, copy `.env.example` to `.env.local` and change `API_URL`.

All API calls live in `lib/api.ts`. It imports `server-only`, so it can't end up in a Client Component and `API_URL` never reaches the browser. Each call times out after 10 seconds, which shows the error screen instead of an endless loading skeleton.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.
