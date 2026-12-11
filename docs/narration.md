# Narration script (about 4:56; slide captions carry the same text)
1. (0:00) This is the Greece itinerary test framework, built with three coding agents, and Meko as its context layer.
2. (0:14) Real traveller journeys are tested, but slow pages cost money, so the same framework measures weight, timing and third-party cost on every CI run.
3. (0:40) Three agents own three layers: UI, API and performance. A boundary check in CI keeps them in their lanes. New: API integration tests and a pricing end-to-end test.
4. (1:08) Nine CI runs give a stable baseline: 14.3 seconds LCP on Slow 4G. With the LCP image first, the promo video lazy and third parties mocked it is about 5.9 seconds.
5. (1:40) Each third party is a node in a hashmap; its dependencies are an adjacency list. New nodes and edges are learned, never failures.
6. (2:10) A local mock server stands in for payments, replay and analytics: 81 requests instead of 93.
7. (2:34) Integration tests check the pieces together: every route is served by the site itself, canonical URLs point back at it, and every graph host the catalog can stub gets a working stub from the mock server.
8. (3:02) A transparent pricing model, cost-plus with a season factor and a margin floor, not machine learning. On assumed costs, a 1,030 euro itinerary is priced 1,133 with a flat markup, and 1,109, 1,204 and 1,445 euros in off-peak, shoulder and peak. The costs are assumptions until real prices are collected.
9. (3:36) Meko stores the artifacts, findings and a 1 KB context pack. Agents search Meko first, run tests, and store the pack back.
10. (4:10) Honest results: measured savings are 0.64 MB and about 1 s per view. Dollar figures and the itinerary costs are labelled assumptions. Meko itself earns nothing measurable; the savings go to the site.
11. (4:40) Four commands to try it. Repo is public, and CI is green on every push.
