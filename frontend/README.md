# Frontend

React frontend for the Regulatory Compliance Assistant.

## Stack

- [Vite](https://vitejs.dev/) + React + TypeScript
- [React Router](https://reactrouter.com/) for client-side routing
- Plain CSS with CSS custom properties (variables) - no Tailwind, no
  component library

## Structure

```
src/
  api/          client.ts (the only file that calls fetch), dto.ts (wire
                shapes), mappers.ts (snake_case -> camelCase, and nowhere
                else), auth.ts (in-memory bearer token)
  components/   shared UI (e.g. Layout)
  pages/        one file per route
  types/        shared domain types, including the ComplianceResponse /
                AnswerResponse contract in types/api.ts
  main.tsx      app entry point
  App.tsx       routes + top-level jurisdiction state
  index.css     global styles and CSS variables
```

Jurisdiction (FSANZ / FDA / EFSA) is held in `App`'s state and passed down
to each page as a prop - it is never hardcoded in a page component.

## Setup

```bash
cd frontend
npm install
```

Copy `.env.example` to `.env.local` and set `VITE_API_URL` if the API isn't
same origin (it is cross origin in local development: Vite on 5173, FastAPI
on 8000).

## Run (development)

```bash
npm run dev
```

Starts the Vite dev server (default: http://localhost:5173) with hot
module reloading.

## Build

```bash
npm run build
```

Type-checks the project and produces a production build in `dist/`.

## Preview a production build

```bash
npm run preview
```

## Forcing an error state (dev only)

The eight structured error codes the API can return are hard to reproduce on
demand from a real backend. In development, add `?devError=<CODE>` to the URL
and the next request any page makes will fail with that code instead of
hitting the API, going through the exact same `ApiError` handling a real
failure would.

```
http://localhost:5173/label-check?devError=QUOTA_EXCEEDED
```

Supported values: `UNAUTHENTICATED`, `TOKEN_EXPIRED`, `USER_INACTIVE`,
`QUOTA_EXCEEDED`, `INVALID_REQUEST`, `MODEL_UNAVAILABLE`,
`RETRIEVAL_UNAVAILABLE`, `DATABASE_UNAVAILABLE`, plus `UNKNOWN_CODE` (an
unrecognised code, to check the UI falls back to a generic message) and
`PLAIN_STRING` (a non-structured `{"detail": "..."}` body, the FastAPI
default, to check parsing it doesn't throw).

This only exists in `import.meta.env.DEV` builds: `npm run build` tree-shakes
it out entirely, so it is not something a production deploy can trigger.
See `src/api/devErrors.ts`.
