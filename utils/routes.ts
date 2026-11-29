/**
 * Shared contract between the three test agents (UI, API, performance) and the
 * full-stack e2e tests. Every path under test lives here so that when the site
 * moves a page, it is fixed once. Owned jointly; change with care.
 */
export const routes = {
  planner: '/tp/88375/greece-trip-planner',
  crete: '/tp/9628/kreta-trip-planner',
  guides: '/guides/88375/greece-itineraries-and-travel-guides',
  sevenDayItinerary: '/view/tplfdvudmy/greece-guide--7-day-itinerary',
  unknownTrip: '/tp/0/this-trip-does-not-exist',
} as const;

export type RouteName = keyof typeof routes;
