let flush: (() => Promise<void>) | undefined;
export function installWorkspaceFlush(action?: () => Promise<void>) { flush = action; }
export async function flushWorkspace() {
  if (!flush) throw Error('Wait for the workspace to open before continuing.');
  await flush();
}
