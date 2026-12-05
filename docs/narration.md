# Narration script (about 4:30; slide captions carry the same text)
1. (0:00) This is the Greece itinerary test framework, built with three coding agents, and Meko as its context layer.
2. (0:14) Real traveller journeys are tested, but slow pages cost money, so the same framework measures weight, timing and third-party cost on every CI run.
3. (0:46) Three agents own three layers: UI, API and performance. A boundary check in CI keeps them in their lanes.
4. (1:18) Nine CI runs give a stable baseline: 14.3 seconds LCP on Slow 4G. With the LCP image first, the promo video lazy and third parties mocked it is about 5.9 seconds.
5. (1:56) Each third party is a node in a hashmap; its dependencies are an adjacency list. New nodes and edges are learned, never failures.
6. (2:32) A local mock server stands in for payments, replay and analytics: 81 requests instead of 93.
7. (2:58) Meko stores the artifacts, findings and a 1 KB context pack. Agents search Meko first, run tests, and store the pack back.
8. (3:40) Honest results: measured savings are 0.64 MB and about 1 s per view. Dollar figures are labelled assumptions. Meko itself earns nothing measurable; the savings go to the site.
9. (4:14) Four commands to try it. Repo is public.
