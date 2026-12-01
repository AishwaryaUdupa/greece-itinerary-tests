import http from 'http';
import type { AddressInfo } from 'net';
import { StubCatalog } from './StubCatalog';

/**
 * Owns ONE thing: a local HTTP server that serves the stubs in a catalog at /stub/<id>.
 *
 * SINGLETON: there is exactly one per process. Playwright runs each worker as its own
 * process, so each worker gets its own server on its own free port; tests in that worker
 * share it instead of every test starting another. start() is idempotent and safe to call
 * concurrently; stop() is called once by the worker-scoped fixture.
 */
export class MockServer {
  private static current: MockServer | undefined;

  /** The one instance. The catalog is only used by the first caller. */
  static instance(catalog: StubCatalog = new StubCatalog()): MockServer {
    MockServer.current ??= new MockServer(catalog);
    return MockServer.current;
  }

  private server: http.Server | undefined;
  private starting: Promise<string> | undefined;

  private constructor(private readonly catalog: StubCatalog) {}

  /** Start once; every later call returns the same base URL. */
  start(): Promise<string> {
    this.starting ??= new Promise<string>((resolve, reject) => {
      const server = http.createServer((req, res) => this.handle(req, res));
      server.once('error', reject);
      server.listen(0, '127.0.0.1', () => {
        this.server = server;
        resolve(`http://127.0.0.1:${(server.address() as AddressInfo).port}`);
      });
    });
    return this.starting;
  }

  async stop(): Promise<void> {
    const server = this.server;
    this.server = undefined;
    this.starting = undefined;
    if (server) await new Promise<void>((resolve) => server.close(() => resolve()));
  }

  get running(): boolean {
    return this.server !== undefined;
  }

  private handle(req: http.IncomingMessage, res: http.ServerResponse): void {
    const id = /^\/stub\/([a-z0-9-]+)$/.exec(req.url ?? '')?.[1];
    const rule = id ? this.catalog.get(id) : undefined;
    if (!rule) {
      res.writeHead(404, { 'content-type': 'text/plain' }).end('no such stub');
      return;
    }
    res.writeHead(200, { 'content-type': 'application/javascript; charset=utf-8', 'cache-control': 'no-store' }).end(rule.script);
  }
}
