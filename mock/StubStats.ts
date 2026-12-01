/** Owns ONE thing: counting what was served from stubs, so tests and reports can show it. */
export class StubStats {
  private readonly served = new Map<string, { count: number; bytes: number }>();

  record(id: string, bytes: number): void {
    const entry = this.served.get(id) ?? { count: 0, bytes: 0 };
    entry.count++;
    entry.bytes += bytes;
    this.served.set(id, entry);
  }

  get totalRequests(): number {
    return [...this.served.values()].reduce((a, e) => a + e.count, 0);
  }

  get totalBytes(): number {
    return [...this.served.values()].reduce((a, e) => a + e.bytes, 0);
  }

  get ids(): string[] {
    return [...this.served.keys()];
  }

  summary(): Record<string, number> {
    return { stubsServed: this.totalRequests, stubBytes: this.totalBytes, stubKinds: this.served.size };
  }
}
