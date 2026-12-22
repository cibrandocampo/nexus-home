import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AppRoutes } from '../App';
import { renderWithProviders } from '../test/render';
import { apiError, healthWhile, makeUser, server, withSession } from '../test/server';
import { ever } from '../test/watch';

const FILE = {
  device_type: 'garage',
  sha256: 'a'.repeat(64),
  notes: '',
  created_at: '2026-11-20T10:00:00Z',
  uploaded_by: null,
  release_url: null,
  published_at: null,
};
const ITEMS = [
  {
    ...FILE,
    id: 1,
    version: '2.0.7',
    source: 'release',
    test: false,
    size: 84958,
    published_at: '2026-11-28T10:00:00Z',
    release_url: 'https://github.com/o/r/releases/tag/garage-v2.0.7',
  },
  {
    ...FILE,
    id: 2,
    version: '2.2.0-bench',
    source: 'upload',
    test: true,
    size: 2048,
    uploaded_by: { id: 1, name: 'Ana Pérez' },
  },
  {
    ...FILE,
    id: 3,
    version: '2.1.0-bench',
    source: 'upload',
    test: true,
    size: 1024,
    uploaded_by: { id: 9, name: null },
  },
];

function setup({ items = ITEMS, sync, upload, remove } = {}) {
  const calls = { upload: [], remove: [] };
  server.use(
    withSession(makeUser({ role: 'admin' })),
    http.get('/api/firmware', () => HttpResponse.json({ items })),
    http.post('/api/firmware/sync', () =>
      sync ? sync() : HttpResponse.json({ added: [], checked_at: '2026-11-28T10:00:00Z' }),
    ),
    http.delete('/api/firmware/:id', ({ params }) => {
      calls.remove.push(params.id);
      return remove ? remove() : new HttpResponse(null, { status: 204 });
    }),
  );
  // Node's fetch cannot send jsdom's FormData (its File is not a Node Blob): the upload is
  // answered here, from the FormData exactly as the page built it.
  const fetch = globalThis.fetch;
  vi.spyOn(globalThis, 'fetch').mockImplementation((url, init) => {
    if (String(url) !== '/api/firmware/upload') return fetch(url, init);
    const form = init.body;
    calls.upload.push({
      type: form.get('type'),
      version: form.get('version'),
      name: form.get('file').name,
      contentType: init.headers['Content-Type'],
    });
    return Promise.resolve(
      upload
        ? upload()
        : HttpResponse.json({ ...ITEMS[1], version: form.get('version') }, { status: 201 }),
    );
  });
  renderWithProviders(<AppRoutes />, { route: '/devices/firmware' });
  return calls;
}

const garage = () => screen.findByRole('region', { name: 'Garage controller' });
const field = (dialog, label) =>
  within(dialog)
    .getAllByLabelText(label)
    .find((element) => element.tagName === 'INPUT');

describe('firmware catalogue page', () => {
  afterEach(() => vi.restoreAllMocks());

  it('lists releases and uploads with their badges, notes and who uploaded them', async () => {
    setup();
    const list = await garage();
    const rows = await within(list).findAllByRole('row');

    expect(rows).toHaveLength(4);
    expect(within(rows[1]).getByText('2.0.7')).toBeInTheDocument();
    expect(within(rows[1]).getByText('Release')).toBeInTheDocument();
    expect(within(rows[1]).queryByText('Test')).toBeNull();
    expect(within(rows[1]).getByText(/83 KB/)).toBeInTheDocument();
    expect(within(rows[1]).getByRole('link', { name: 'Release notes' })).toHaveAttribute(
      'href',
      ITEMS[0].release_url,
    );
    expect(within(rows[1]).queryByRole('button')).toBeNull(); // releases are removed on GitHub
    expect(within(rows[2]).getByText('Test')).toBeInTheDocument();
    expect(within(rows[2]).getByText('Uploaded')).toBeInTheDocument();
    expect(within(rows[2]).getByText('Ana Pérez')).toBeInTheDocument();
    expect(within(rows[3]).getByText('an account with no name')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to devices' })).toHaveAttribute(
      'href',
      '/devices',
    );
  });

  it('says nothing about an empty catalogue when it could not be read', async () => {
    setup();
    server.use(http.get('/api/firmware', () => apiError(500, 'internal_error')));

    expect(await screen.findByText('Unexpected error. Please try again.')).toBeInTheDocument();
    expect(within(await garage()).queryByText(/No firmware yet/)).toBeNull();
  });

  it('says when the catalogue is empty', async () => {
    setup({ items: [] });

    expect(await within(await garage()).findByText(/No firmware yet/)).toBeInTheDocument();
  });

  it.each([
    [[], 'No new versions on GitHub.'],
    [[ITEMS[0]], '1 new version added.'],
    [[ITEMS[0], ITEMS[1]], '2 new versions added.'],
  ])('checks GitHub now (%#)', async (added, message) => {
    setup({
      sync: () => HttpResponse.json({ added, checked_at: '2026-11-28T10:00:00Z' }),
    });

    await userEvent.click(await screen.findByRole('button', { name: 'Check GitHub now' }));

    expect(await screen.findByText(message)).toBeInTheDocument();
  });

  it('shows why GitHub could not be checked', async () => {
    setup({ sync: () => apiError(502, 'github_unreachable') });

    await userEvent.click(await screen.findByRole('button', { name: 'Check GitHub now' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('GitHub did not answer.');
  });

  it('uploads a build after checking the version and the file', async () => {
    const calls = setup();
    await userEvent.click(await screen.findByRole('button', { name: 'Upload a file' }));
    const dialog = await screen.findByRole('dialog', { name: 'Upload a file' });

    await userEvent.click(within(dialog).getByRole('button', { name: 'Upload' }));
    expect(
      within(dialog).getByText('Use a version such as 2.0.7 or 2.0.7-bench.'),
    ).toBeInTheDocument();
    expect(within(dialog).getByText('Choose a file.')).toBeInTheDocument();

    await userEvent.type(field(dialog, 'Version'), ' 2.0.8-bench ');
    const input = dialog.querySelector('input[type="file"]');
    await userEvent.upload(input, new File(['x'], 'notes.txt', { type: 'text/plain' }), {
      applyAccept: false,
    });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Upload' }));
    expect(within(dialog).getByText('Choose a .ota or .bin file.')).toBeInTheDocument();

    await userEvent.upload(input, new File([new Uint8Array(2_000_000)], 'big.bin'));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Upload' }));
    expect(within(dialog).getByText('The file is too large (1 MB at most).')).toBeInTheDocument();

    await userEvent.upload(input, new File(['bin'], 'garage-2.0.8.bin'));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Upload' }));

    expect(await screen.findByText('2.0.8-bench uploaded.')).toBeInTheDocument();
    expect(calls.upload).toEqual([
      // multipart: the browser sets the Content-Type with its boundary
      { type: 'garage', version: '2.0.8-bench', name: 'garage-2.0.8.bin', contentType: undefined },
    ]);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('shows a refused upload in the dialog', async () => {
    setup({ upload: () => apiError(409, 'firmware_exists') });
    await userEvent.click(await screen.findByRole('button', { name: 'Upload a file' }));
    const dialog = await screen.findByRole('dialog', { name: 'Upload a file' });
    await userEvent.type(field(dialog, 'Version'), '2.2.0-bench');
    await userEvent.upload(dialog.querySelector('input[type="file"]'), new File(['o'], 'x.ota'));

    await userEvent.click(within(dialog).getByRole('button', { name: 'Upload' }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'This version is already uploaded.',
    );
  });

  it('deletes an upload after confirming', async () => {
    const calls = setup();

    await userEvent.click(await screen.findByRole('button', { name: 'Delete 2.2.0-bench' }));
    const dialog = await screen.findByRole('dialog', { name: 'Delete 2.2.0-bench?' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }));

    expect(await screen.findByText('2.2.0-bench deleted.')).toBeInTheDocument();
    expect(calls.remove).toEqual(['2']);
  });

  it('shows a refused deletion and lets the admin cancel', async () => {
    setup({ remove: () => apiError(404, 'firmware_not_found') });
    await userEvent.click(await screen.findByRole('button', { name: 'Delete 2.2.0-bench' }));
    const dialog = await screen.findByRole('dialog', { name: 'Delete 2.2.0-bench?' });

    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'That firmware version is no longer in the catalogue.',
    );
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('is reached from the devices page and keeps the devices tab current', async () => {
    setup();
    await garage();

    expect(screen.getByRole('link', { name: 'Devices', current: 'page' })).toBeInTheDocument();
  });
});

describe('firmware catalogue page, connection problems', () => {
  afterEach(() => vi.restoreAllMocks());

  it('waits on a catalogue that hit a connection problem, then lists it', async () => {
    setup();
    const garageSection = () => document.querySelector('section[aria-label="Garage controller"]');
    const health = healthWhile(
      () => garageSection() !== null,
      () => garageSection().querySelector('[aria-label="Loading"]') !== null,
    );
    let asked = 0;
    server.use(
      http.get('/api/firmware', () => {
        asked += 1;
        return asked === 1 ? HttpResponse.error() : HttpResponse.json({ items: ITEMS });
      }),
      health.handler,
    );
    const empty = ever.text('No firmware yet');
    const alert = ever.alert();

    expect(await within(await garage()).findAllByRole('row')).toHaveLength(4);
    // During the check the list waits (a loader), never an empty section.
    expect(health.seen).toEqual([true]);
    expect(empty.stop()).toBe(false);
    expect(alert.stop()).toBe(false);
  });
});
