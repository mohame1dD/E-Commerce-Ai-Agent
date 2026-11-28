# Frontend visual testing report

Date: 2026-11-28. Tool: Playwright (Chromium, headless) driving the built app (`vite preview`) against the real FastAPI
backend and a seeded PostgreSQL database. Script: `frontend/visual-tests/run_visual.py`.

## What was tested

**31 pages × 7 viewports = 217 page/size combinations**, at 1920×1080, 1366×768, 1280×800, 1024×768, 768×1024, 390×844 and 360×800.

* Customer: home, catalog, filtered catalog, product detail (with the deliberately very long product name), login, cart,
  checkout, orders, order detail, returns & support, profile, notifications, full-page assistant, assistant drawer over the
  shop, home and assistant in Arabic (right-to-left), 404 page.
* Admin and support: overview, products, inventory, customers, orders, order detail, shipments, delivery slots, knowledge
  base, agent configuration, support inbox, ticket with handoff summary, monitoring, audit log.
* **Chat stress test** (scenario 12): a conversation built by `python -m scripts.make_ui_fixture` with very long messages,
  multiple paragraphs and bullet lists, six product cards, a comparison table, a long Arabic reply, a mixed Arabic/English
  reply, a Markdown table, delivery slots, a shipment timeline, an order summary ticket with confirm buttons, and an
  unbroken 150-character word plus a long URL. The fixture uses the scripted test double to call the **real tools**, so
  every card, table and ticket contains real data; the text is not model output.

## Automated checks (run inside the page for every combination)

| Check | What it catches |
|---|---|
| Horizontal overflow | Page wider than the viewport (unwanted sideways scrolling) |
| Beyond viewport | Any element sticking out of the screen that isn't inside a scrollable container |
| Clipped text | Text cut off by `overflow: hidden` without an intentional ellipsis/line clamp |
| Text overlap | Two separate pieces of text drawn on top of each other (measured on the visible, unclipped area; with a modal open only the modal is checked) |
| Squeezed text | Boxes so narrow their text breaks letter by letter |
| Broken words | Ordinary words split across lines (measured with text ranges) |
| Unnamed controls | Buttons, links and inputs with no accessible name |
| Messages under input | Chat content hidden behind the message box |
| JavaScript errors | Uncaught errors on the page |

## Results

**Final run: 217 of 217 combinations pass every automated check, with no JavaScript errors.**

Problems found and fixed during testing (all of them real, found by the checks or by looking at screenshots):

| Problem | Where | Fix |
|---|---|---|
| Floating "Ask Nova" button covered content (e.g. the order total on phones) | All customer pages | Moved into the header; nothing floats over content any more |
| Admin tables crushed to one letter per line on phones | All admin tables | Replaced the global `overflow-wrap: anywhere` with `break-word`; tables now scroll sideways with sensible column widths. `anywhere` kept only for chat bubbles and code |
| Category names broken mid-word ("Accessori/es") | Home, 360 to 768 px | Tiles stack image above label on small screens; 4 columns only from 1024 px |
| "Sign in" wrapped onto two lines | Header, 360 px | Icon button on phones, text from 640 px |
| Hero image mosaic spilled into an uneven extra row | Home | Shows exactly three images in the 2×2 layout |
| Product image links had no accessible name | Product cards | `aria-label` with the product name |
| Raw status code shown to customers ("pending cod") | Order detail | Plain-language payment status |
| Photo search results would have rendered inside the toolbar | Catalog | Split into a toolbar button and a full-width results panel |

The checker itself was also corrected along the way: early runs reported overlaps for chat messages that were scrolled out
of view or sitting behind the open chat drawer, and reported hyphenated file names as broken words. Those were false
positives in the test, not layout problems, and the checks now measure only what is actually visible.

## Manual inspection

Automated checks can't judge everything, so screenshots were also opened and inspected by eye. Inspected in detail:
home (1366, 360), assistant stress test (1920, 390), Arabic assistant (390), chat drawer over the shop (1366), checkout (390),
order detail (360), product detail (768), admin overview (1366) and admin shipments (390), before and after the fixes.
**The other combinations were covered by the automated checks only.** A representative set of 28 screenshots is in
`docs/screenshots/`; run the script to regenerate all 217 (about 43 MB).

## How to rerun

```
cd backend && python -m seed.seed --reset && python -m scripts.make_ui_fixture && uvicorn app.main:app --port 8000
cd frontend && npm run build && npm run preview -- --port 5173
python frontend/visual-tests/run_visual.py                       # all pages, 7 sizes
python frontend/visual-tests/run_visual.py --only home --sizes 360x800
```
Requires `pip install playwright` and `python -m playwright install chromium`.

## Limitations
* Chromium only; Firefox and Safari were not tested.
* The chat was tested with the stress fixture, not with live model replies (no API access from the build machine); the
  layout components are the same either way.
* Colour contrast was checked by design choice of the palette (ink #172033 on white, white on ink/signal/harbor) rather
  than with an automated contrast audit.
