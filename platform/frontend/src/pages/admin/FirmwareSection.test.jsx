import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';

import { AppRoutes } from '../../App';
import { makeDevice } from '../../test/devices';
import { renderWithProviders } from '../../test/render';
import { apiError, healthWhile, makeUser, noUpdate, server, withSession } from '../../test/server';
import { watchPage } from '../../test/watch';

const FILE = {
  device_type: 'garage',
  size: 84958,
  sha256: 'a'.repeat(64),
  notes: '',
  published_at: '2026-11-28T10:00:00Z',
  uploaded_by: null,
  created_at: '2026-11-28T10:00:00Z',
  release_url: null,
};
const CATALOGUE = [
  { ...FILE, id: 1, version: '2.0.7', source: 'release', test: false },
  { ...FILE, id: 2, version: '2.0.5', source: 'release', test: false },
  { ...FILE, id: 3, version: '2.1.0-rc1', source: 'release', test: true },
  { ...FILE, id: 4, version: '2.2.0-bench', source: 'upload', test: true },
];
const AVAILABLE = noUpdate({
  latest_version: '2.0.7',
  update_available: true,
  release_summary: 'Fixes the light.',
  release_url: 'https://github.com/o/r/releases/tag/garage-v2.0.7',
});
const UPDATE = {
  id: 7,
  from_version: '2.0.6',
  to_version: '2.0.7',
  source: 'release',
  started_at: '2026-11-28T10:00:00Z',
  finished_at: null,
  result: null,
  by: { id: 1, name: 'Ana Pérez' },
};

// `answers`: the firmware answers in turn (the last one repeats); each a fresh Response.
function setup({ answers = [AVAILABLE], device = makeDevice(), install } = {}) {
  const sent = [];
  let call = 0;
  server.use(
    withSession(makeUser({ role: 'admin' })),
    http.get('/api/devices/1', () => HttpResponse.json(device)),
    http.get('/api/devices/1/settings', () => apiError(409, 'update_in_progress')),
    http.get('/api/devices/1/firmware', () => {
      const answer = answers[Math.min(call, answers.length - 1)];
      call += 1;
      return typeof answer === 'function' ? answer() : HttpResponse.json(answer);
    }),
    http.get('/api/firmware', () => HttpResponse.json({ items: CATALOGUE })),
    http.post('/api/devices/1/firmware', async ({ request }) => {
      sent.push(await request.json());
      return install ? install() : HttpResponse.json(UPDATE, { status: 202 });
    }),
  );
  renderWithProviders(<AppRoutes />, { route: '/devices/1' });
  return sent;
}

const section = () => screen.findByRole('region', { name: 'Firmware' });

async function openDialog() {
  await userEvent.click(
    await within(await section()).findByRole('button', { name: 'Install a version…' }),
  );
  return screen.findByRole('dialog', { name: 'Install firmware on Garage' });
}

const versionField = (dialog) =>
  within(dialog)
    .getAllByLabelText('Version')
    .find((element) => element.tagName === 'INPUT');

async function choose(dialog, name) {
  await userEvent.click(versionField(dialog));
  await userEvent.click(await screen.findByRole('option', { name }));
}

const unproved = (can_accept) =>
  HttpResponse.json(
    { error: { code: 'device_base_url_unconfirmed', message: 'x', can_accept } },
    { status: 409 },
  );

describe('an update from an address nobody has proved', () => {
  it('waits when the board can prove it, with a way to the address', async () => {
    const sent = setup({ install: () => unproved(false) });
    const dialog = await openDialog();

    await userEvent.click(await within(dialog).findByRole('button', { name: 'Install 2.0.7' }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      /Wait until it gets through/,
    );
    expect(
      within(dialog).getByRole('link', { name: 'See the address in Settings' }),
    ).toHaveAttribute('href', '/settings');
    expect(within(dialog).queryByRole('button', { name: 'Install anyway' })).toBeNull();
    expect(sent).toHaveLength(1);
  });

  it('may be installed anyway on a board that cannot, for that version only', async () => {
    const answers = [
      () => unproved(true),
      () => unproved(true),
      () => HttpResponse.json(UPDATE, { status: 202 }),
    ];
    const sent = setup({ install: () => answers.shift()() });
    const dialog = await openDialog();
    const button = (name) => within(dialog).findByRole('button', { name });

    await userEvent.click(await button('Install 2.0.7'));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(/until its power is cut/);
    await button('Install anyway');
    expect(within(dialog).queryByRole('button', { name: 'Install 2.0.7' })).toBeNull();

    await choose(dialog, '2.0.5');
    expect(within(dialog).queryByRole('button', { name: 'Install anyway' })).toBeNull();
    await userEvent.click(await button('Install 2.0.5'));
    await userEvent.click(await button('Install anyway'));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(sent).toEqual([
      { version: '2.0.7', source: 'release' },
      { version: '2.0.5', source: 'release' },
      { version: '2.0.5', source: 'release', unconfirmed_address: true },
    ]);
  });
});

describe('firmware section of the device settings', () => {
  it('shows the installed and latest versions with the release notes', async () => {
    setup();
    const firmware = await section();

    expect(await within(firmware).findByText('Installed: 2.0.6')).toBeInTheDocument();
    expect(within(firmware).getByText('Update available: 2.0.7')).toBeInTheDocument();
    expect(within(firmware).queryByText(/Latest release/)).toBeNull(); // said once
    expect(within(firmware).getByText('Fixes the light.')).toBeInTheDocument();
    expect(within(firmware).getByRole('link', { name: 'Release notes' })).toHaveAttribute(
      'href',
      'https://github.com/o/r/releases/tag/garage-v2.0.7',
    );
  });

  it('updates from the notice: the latest release is the one chosen', async () => {
    const sent = setup();
    const notice = await within(await section()).findByRole('group', {
      name: 'Update available: 2.0.7',
    });

    await userEvent.click(within(notice).getByRole('button', { name: 'Update' }));
    const dialog = await screen.findByRole('dialog', { name: 'Install firmware on Garage' });
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Install 2.0.7' }));

    expect(sent).toEqual([{ version: '2.0.7', source: 'release' }]);
  });

  it('has nothing to press in the notice of an offline device', async () => {
    setup({ device: makeDevice({ online: false }) });
    const notice = await within(await section()).findByRole('group', {
      name: 'Update available: 2.0.7',
    });

    expect(notice).toHaveTextContent('The device is offline: updates wait until it is back.');
    expect(within(notice).queryByRole('button')).toBeNull();
    expect(screen.getAllByText(/The device is offline: updates wait/)).toHaveLength(1);
  });

  it('says an old firmware needs an update when no release is known', async () => {
    setup({
      answers: [noUpdate({ latest_version: null })],
      device: makeDevice({ firmware_outdated: true }),
    });
    const notice = await within(await section()).findByRole('group', {
      name: 'Firmware update needed',
    });

    expect(notice).toHaveTextContent('Its history is not kept until it is updated.');
    expect(within(notice).queryByRole('button')).toBeNull();
  });

  it('says when there is no release and no known version', async () => {
    setup({ answers: [noUpdate({ installed_version: null, latest_version: null })] });
    const firmware = await section();

    expect(await within(firmware).findByText('Installed: unknown')).toBeInTheDocument();
    expect(within(firmware).getByText(/No release published yet/)).toBeInTheDocument();
    expect(within(firmware).queryByRole('link', { name: 'Release notes' })).toBeNull();
  });

  it('offers releases first and test versions apart, the latest release chosen', async () => {
    setup();
    const dialog = await openDialog();

    await waitFor(() => expect(versionField(dialog)).toHaveValue('2.0.7'));
    await userEvent.click(versionField(dialog));
    const groups = within(await screen.findByRole('listbox')).getAllByRole('group');
    expect(groups.map((g) => g.textContent)).toEqual([
      'Releases2.0.72.0.5',
      'Test versions2.1.0-rc12.2.0-bench (uploaded)',
    ]);
    expect(within(dialog).queryByText('Test version')).toBeNull();
    expect(within(dialog).getByRole('button', { name: 'Install 2.0.7' })).toBeEnabled();
  });

  it('warns before a test version and before an older one', async () => {
    setup();
    const dialog = await openDialog();
    await waitFor(() => expect(versionField(dialog)).toHaveValue('2.0.7'));

    await choose(dialog, '2.2.0-bench (uploaded)');
    expect(within(dialog).getByText('Test version')).toBeInTheDocument();
    expect(within(dialog).queryByText('Older version')).toBeNull();

    await choose(dialog, '2.0.5');
    expect(within(dialog).getByText('Older version')).toBeInTheDocument();
    expect(within(dialog).getByText(/2.0.5 is older than the installed 2.0.6/)).toBeInTheDocument();
    expect(within(dialog).queryByText('Test version')).toBeNull();
  });

  it('says a reinstall of the installed version is one', async () => {
    setup({ answers: [noUpdate({ installed_version: '2.0.7', latest_version: '2.0.7' })] });
    const dialog = await openDialog();

    expect(
      await within(dialog).findByText('2.0.7 is already installed: it is installed again.'),
    ).toBeInTheDocument();
  });

  it('installs, follows the update and says how it ended', async () => {
    const running = noUpdate({ ...AVAILABLE, in_progress: true, last_update: UPDATE });
    const done = noUpdate({
      installed_version: '2.0.7',
      latest_version: '2.0.7',
      last_update: { ...UPDATE, result: 'ok', finished_at: '2026-11-28T10:01:00Z' },
    });
    const sent = setup({ answers: [AVAILABLE, running, done] });
    const dialog = await openDialog();
    await choose(dialog, '2.2.0-bench (uploaded)');

    await userEvent.click(within(dialog).getByRole('button', { name: 'Install 2.2.0-bench' }));

    expect(sent).toEqual([{ version: '2.2.0-bench', source: 'upload' }]);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    // The trigger is disabled while it runs: the focus is on the version line, not lost.
    await waitFor(() => expect(screen.getByText(/^Installed: /)).toHaveFocus());
    const firmware = await section();
    const status = await within(firmware).findByRole('status');
    await waitFor(() => expect(status).toHaveTextContent(/Installing 2.0.7/));
    expect(within(firmware).queryByRole('group')).toBeNull(); // the status says it
    expect(within(firmware).getByRole('button', { name: 'Install a version…' })).toBeDisabled();
    await waitFor(() => expect(status).toHaveTextContent('Installed 2.0.7 (was 2.0.6).'));
    expect(status).toHaveTextContent('by Ana Pérez');
  });

  it('shows a refusal in the dialog', async () => {
    setup({ install: () => apiError(409, 'door_busy') });
    const dialog = await openDialog();
    await waitFor(() => expect(versionField(dialog)).toHaveValue('2.0.7'));

    await userEvent.click(within(dialog).getByRole('button', { name: 'Install 2.0.7' }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(/The door is moving/);
  });

  it.each([
    ['failed:verify_failed', 'Not installed: the downloaded file was damaged.'],
    ['failed:door_busy', 'Not installed: The door is moving or was just triggered.'],
    ['failed:something_new', 'Not installed: Unexpected error. Please try again.'],
    ['wrong_version', 'The device restarted, but not on 2.0.7. Check it.'],
    ['timeout', /did not come back with 2.0.7 in 3 minutes/],
    ['interrupted', /the platform restarted during the update/],
    ['mystery', 'Not installed: Unexpected error. Please try again.'],
  ])('words the result %s', async (result, text) => {
    setup({
      answers: [
        noUpdate({
          last_update: { ...UPDATE, result, by: null, finished_at: '2026-11-28T10:01:00Z' },
        }),
      ],
    });
    const status = await within(await section()).findByRole('status');

    await waitFor(() => expect(status).toHaveTextContent(text));
    expect(status).toHaveTextContent('by a removed account');
  });

  it('waits for an offline device and links an empty catalogue', async () => {
    server.use(http.get('/api/firmware', () => HttpResponse.json({ items: [] })));
    setup({ device: makeDevice({ online: false }) });
    const firmware = await section();

    expect(
      await within(firmware).findByText('The device is offline: updates wait until it is back.'),
    ).toBeInTheDocument();
    expect(within(firmware).getByRole('button', { name: 'Install a version…' })).toBeDisabled();
  });

  it('links the catalogue when there is nothing to install', async () => {
    setup();
    server.use(http.get('/api/firmware', () => HttpResponse.json({ items: [] })));
    const dialog = await openDialog();

    expect(await within(dialog).findByText(/No firmware for this device yet/)).toBeInTheDocument();
    expect(within(dialog).getByRole('link', { name: 'Firmware catalogue' })).toHaveAttribute(
      'href',
      '/devices/firmware',
    );
    expect(within(dialog).getByRole('button', { name: 'Install' })).toBeDisabled();
  });

  it('shows why the firmware could not be read', async () => {
    setup({ answers: [() => apiError(404, 'device_not_found')] });

    expect(await within(await section()).findByRole('alert')).toHaveTextContent(
      'The device no longer exists.',
    );
  });
});

describe('firmware section, who updated', () => {
  it('names an account with no name as such, not as removed', async () => {
    setup({
      answers: [
        noUpdate({
          last_update: {
            ...UPDATE,
            result: 'ok',
            by: { id: 3, name: null },
            finished_at: '2026-11-28T10:01:00Z',
          },
        }),
      ],
    });

    const status = await within(await section()).findByRole('status');
    await waitFor(() => expect(status).toHaveTextContent('by an account with no name'));
  });
});

describe('firmware section, connection problems', () => {
  it('keeps the firmware on screen through a poll that hit a connection problem', async () => {
    let call = 0;
    const answers = [AVAILABLE, 'lost', AVAILABLE];
    // Only this section: the stored settings answer a 409 on purpose.
    const health = healthWhile(
      () => true,
      () => ({
        alert: document.querySelector('#firmware [role="alert"]') !== null,
        shown: document.getElementById('firmware').textContent.includes('Installed: 2.0.6'),
      }),
    );
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/devices/1', () => HttpResponse.json(makeDevice())),
      http.get('/api/devices/1/settings', () => apiError(409, 'update_in_progress')),
      http.get('/api/devices/1/firmware', () => {
        const answer = answers[Math.min(call, answers.length - 1)];
        call += 1;
        return answer === 'lost' ? HttpResponse.error() : HttpResponse.json(answer);
      }),
      http.get('/api/firmware', () => HttpResponse.json({ items: CATALOGUE })),
      health.handler,
    );
    const { queryClient } = renderWithProviders(<AppRoutes />, { route: '/devices/1' });
    expect(await within(await section()).findByText('Installed: 2.0.6')).toBeInTheDocument();
    const alert = watchPage((body) => body.querySelector('#firmware [role="alert"]') !== null);

    // The minute poll, failing on the connection: the check runs, then the recovery asks again.
    // Inside act: the failed answer and the check it starts update the page while this await runs.
    await act(() => queryClient.refetchQueries({ queryKey: ['firmware', 'device', '1'] }));

    await waitFor(() => expect(health.seen).toEqual([{ alert: false, shown: true }])); // during the check
    await waitFor(() => expect(call).toBe(3));
    // The third answer is counted before it renders: wait until nothing is in flight.
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    expect(within(await section()).getByText('Installed: 2.0.6')).toBeInTheDocument();
    expect(alert.stop()).toBe(false);
  });
});
