/**
 * WHAT can be stubbed. Pure data and lookup, no I/O, no server, no browser.
 *
 * Each rule maps a third-party host to a tiny script that defines the globals the real
 * script would, so the page keeps working without downloading or parsing the real thing.
 * Only third-party, non-essential scripts belong here. The site's own bundles must not
 * be stubbed: replacing them would break the application.
 */
export type StubRule = {
  id: string;
  /** matches the full request URL of the real third-party resource */
  match: RegExp;
  /** body served for script requests */
  script: string;
};

const noop = 'function(){}';

export const defaultRules: StubRule[] = [
  {
    id: 'stripe',
    match: /js\.stripe\.com/i,
    script:
      `window.Stripe=function(){return{elements:function(){return{create:function(){return{mount:${noop},on:${noop},unmount:${noop},destroy:${noop}}},getElement:${noop}}},` +
      `createToken:function(){return Promise.resolve({})},confirmCardPayment:function(){return Promise.resolve({})},` +
      `paymentRequest:function(){return{canMakePayment:function(){return Promise.resolve(null)},on:${noop}}}}};`,
  },
  {
    id: 'logrocket',
    match: /lr-ingest\.io|logrocket/i,
    script:
      `window.LogRocket={init:${noop},identify:${noop},track:${noop},log:${noop},captureException:${noop},startNewSession:${noop},` +
      `getSessionURL:function(cb){cb&&cb('')},reduxMiddleware:function(){return function(){return function(n){return function(a){return n(a)}}}}};`,
  },
  {
    id: 'google-tag',
    match: /googletagmanager|google-analytics|doubleclick/i,
    script: 'window.dataLayer=window.dataLayer||[];window.gtag=window.gtag||function(){window.dataLayer.push(arguments)};',
  },
  {
    id: 'meta-pixel',
    match: /facebook\.net|connect\.facebook/i,
    script: `window.fbq=window.fbq||${noop};`,
  },
  {
    id: 'other-analytics',
    match: /clarity\.ms|hotjar|bugsnag|segment\.(io|com)|mixpanel|amplitude/i,
    script: '/* analytics stub */',
  },
];

export class StubCatalog {
  constructor(private readonly rules: StubRule[] = defaultRules) {}

  match(url: string): StubRule | undefined {
    return this.rules.find((r) => r.match.test(url));
  }

  get(id: string): StubRule | undefined {
    return this.rules.find((r) => r.id === id);
  }

  ids(): string[] {
    return this.rules.map((r) => r.id);
  }
}
