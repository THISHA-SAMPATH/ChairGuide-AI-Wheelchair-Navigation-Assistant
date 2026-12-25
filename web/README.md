# ChairGuide web app

The pages of ChairGuide: React, TypeScript, Tailwind CSS and Three.js, built with Vite. The Python server in the parent
folder serves the built app and all data. Three.js only draws what the simulator calculated.

| Command | What it does |
| :--- | :--- |
| `npm ci` | Install the exact versions from `package-lock.json` |
| `npm run dev` | Start a development server on port 5173 (also start `python run.py` in the parent folder) |
| `npm run build` | Check types and build into `dist/` |
| `npm test` | Run the tests |
| `npm run lint` | Run the linter |
| `npm run a11y` | Accessibility check in Chrome, with the app running |
| `npm run screenshots` | Take the pictures for the guides, with the app running |

`src/components` has one file for each page or part of it, `src/hooks` the page address, joystick, speech and live
connection, and `src/api/client.ts` every request. `src/__tests__/fixtures.json` holds real server answers. After changing
the server, renew them with `python scripts/export_web_fixtures.py`.
