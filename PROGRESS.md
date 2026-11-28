# NovaShip implementation progress

The full scope is the original project brief. It was built in phases; all five are now implemented. What has and hasn't been
verified is stated honestly below.

## Status

| Phase | State | Verified by |
|---|---|---|
| 1. Core intelligent AI agent (multimodal LLM, tools, memory, context) | Done | 83 automated tests; **6/6 live checks with Gemini** on the author's machine |
| 2. E-commerce (catalogue, recommendations, visual search, cart, orders, inventory) | Done | Service, API and agent-flow tests; visual search tests with a mocked model |
| 3. Shipments (tracking, scheduling, rescheduling, modifications, support) | Done | Service and agent-flow tests |
| 4. Professional frontend (customer site, chat with images, responsive, RTL) | Done | Playwright: 31 pages × 7 viewports, 217/217 clean; screenshots inspected |
| 5. Advanced (RAG, personalisation, notifications, admin, security, monitoring, evals, Docker, docs) | Done | Tests; eval runner dry-run; compose config validated |

## Live LLM history (Gemini, user's Windows machine, 2026-11-28)
* Key worked; greeting answered naturally without tools.
* First runs exposed and led to fixing: Gemini 3 thought signatures not echoed back (400), 429 retries ignoring the
  provider's delay, a failure reply wrongly saying "Nothing was changed" after a cart change, a too-weak injection check,
  hidden provider error messages, no model fallback, empty tool lists.
* After switching to `gemini-3.6-flash` with fallbacks: **6/6 live smoke checks passed** (greeting, search then "add the
  second one in medium", Arabizi two-part request, photo to similar products, prompt-injection image ignored, no order
  without confirmation). Reported by the user; full transcripts not reviewed.

## Not yet verified
* **The 169-conversation evaluation set has not been run against a live model.** Run `python -m evals.run_evals --judge`
  with your key (about 30 to 45 minutes on a free tier because of rate-limit pauses) and add the report from `evals/results/`.
* The new frontend has not been used with a live model in a browser yet (only with the stress fixture). It uses the same API
  the live smoke test exercises.
* Docker images were not built (Docker Hub blocked on the build machine); `docker compose config` passes.

## Known issues
See "Known limitations" in `README.md`.
