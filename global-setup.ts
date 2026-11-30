/**
 * Rate-limit courtesy for a third-party site: when the suite is sharded across
 * runners, each shard waits SHARD_INDEX * 1.5 s before its first request, so
 * the runners do not all open connections in the same instant.
 */
export default async function globalSetup(): Promise<void> {
  const index = Number(process.env.SHARD_INDEX ?? 1) - 1;
  if (index > 0) await new Promise((resolve) => setTimeout(resolve, index * 1500));
}
