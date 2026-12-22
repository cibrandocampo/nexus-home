import { navigationPlugins } from './navigationPlugins';

const shell = { shell: true };

function plugin() {
  const matchPrecache = vi.fn().mockResolvedValue(shell);
  return { matchPrecache, ...navigationPlugins(matchPrecache)[0] };
}

describe('navigationPlugins', () => {
  it.each([502, 503, 504])('rejects a %s from the proxy, so the shell answers', async (status) => {
    const { fetchDidSucceed } = plugin();

    await expect(
      fetchDidSucceed({ response: new Response('Bad Gateway', { status }) }),
    ).rejects.toThrow(String(status));
  });

  it.each([200, 404, 500])('keeps a %s as the network answered it', async (status) => {
    const { fetchDidSucceed } = plugin();
    const response = new Response('page', { status });

    await expect(fetchDidSucceed({ response })).resolves.toBe(response);
  });

  it('answers a failed navigation with the precached index.html', async () => {
    const { handlerDidError, matchPrecache } = plugin();

    await expect(handlerDidError()).resolves.toBe(shell);
    expect(matchPrecache).toHaveBeenCalledWith('/index.html');
  });
});
