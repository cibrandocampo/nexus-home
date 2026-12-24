import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { delay, http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';

import { AppRoutes } from '../../App';
import { renderWithProviders } from '../../test/render';
import {
  apiError,
  makeUser,
  networkSettings,
  server,
  systemStatus,
  withSession,
} from '../../test/server';

const URL = '/api/settings/devices';
const board = (status, id = 1, name = 'Garage') => ({ id, name, status });
const SAVED = networkSettings({
  scan_ranges: ['10.1.2.0/23', '192.168.1.5'],
  device_base_url: 'http://10.1.0.10:9100',
  address_problem: null,
  boards: [board('sending')],
});

// The settings page with `settings` stored; returns the bodies the API received.
async function show(settings = SAVED, user = {}) {
  const sent = [];
  let stored = settings;
  server.use(
    withSession(makeUser({ role: 'admin', ...user })),
    http.get(URL, () => HttpResponse.json(stored)),
    http.patch(URL, async ({ request }) => {
      const body = await request.json();
      sent.push(body);
      stored = {
        ...stored,
        ...body,
        device_base_url: (body.device_base_url ?? stored.device_base_url) || null,
      };
      return HttpResponse.json(stored);
    }),
  );
  renderWithProviders(<AppRoutes />, { route: '/settings' });
  await screen.findByText(/^(Address for the boards|Enderezo para as placas)$/);
  return sent;
}

const press = (name) => userEvent.click(screen.getByRole('button', { name }));
const refuse = (error, status = 422) =>
  server.use(http.patch(URL, () => HttpResponse.json({ error }, { status })));
const row = (name) => screen.getByText(name, { selector: 'li p' }).closest('li');
const lines = (name) => [...row(name).querySelectorAll('p')].slice(1).map((p) => p.textContent);

async function edit(name, label, text) {
  await press(name);
  const field = await screen.findByRole('textbox', { name: label });
  await waitFor(() => expect(field).toHaveFocus());
  if (text !== undefined) {
    await userEvent.clear(field);
    if (text) await userEvent.type(field, text);
  }
  return field;
}
const editNetworks = (text) => edit('Edit the networks to scan', 'Networks', text);
const editAddress = (text) => edit('Edit the address for the boards', 'Address of this app', text);

describe('networks to scan', () => {
  it('shows them and saves only them, and reads the status again', async () => {
    let scans = 0;
    const sent = await show();
    server.use(
      http.get('/api/system/status', () => {
        scans += 1;
        return HttpResponse.json(systemStatus());
      }),
    );
    expect(lines('Networks to scan')).toEqual(['10.1.2.0/23, 192.168.1.5']);

    const field = await editNetworks();
    expect(field).toHaveValue('10.1.2.0/23, 192.168.1.5');
    await userEvent.clear(field);
    await userEvent.type(field, ' 10.1.3.0/24 ,, 10.1.4.7,');
    await press('Save changes');

    expect(await screen.findByText('Settings saved.')).toBeInTheDocument();
    expect(sent).toEqual([{ scan_ranges: ['10.1.3.0/24', '10.1.4.7'] }]);
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(lines('Networks to scan')).toEqual(['10.1.3.0/24, 10.1.4.7']);
    await waitFor(() => expect(scans).toBe(1));
  });

  it('says when there are none, and wants one at least', async () => {
    const sent = await show(networkSettings());
    expect(lines('Networks to scan')).toEqual(['Not set']);

    const field = await editNetworks(' , ');
    await press('Save changes');
    expect(field).toHaveAccessibleDescription(/Enter at least one network\./);
    expect(field).toHaveFocus();
    expect(sent).toEqual([]);

    await userEvent.type(field, '1');
    expect(field).not.toHaveAccessibleDescription(/at least one/);
    await press('Cancel');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it.each([
    ['invalid_scan_ranges', /such as 10\.1\.2\.0\/23/],
    ['validation_error', /such as 10\.1\.2\.0\/23/],
    ['scan_too_large', /more than 1024 addresses/],
  ])('shows a refusal on the field (%s)', async (code, text) => {
    await show();
    refuse({ code, message: 'x' }, 400);

    const field = await editNetworks('nope');
    await press('Save changes');

    await waitFor(() => expect(field).toHaveAccessibleDescription(text));
    expect(field).toHaveFocus();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('shows any other failure in the dialog', async () => {
    await show();
    refuse({ code: 'internal_error', message: 'x' }, 500);

    await editNetworks('10.1.3.0/24');
    await press('Save changes');

    expect(await screen.findByRole('alert')).toHaveTextContent(/Unexpected error/);
  });
});

describe('address for the boards', () => {
  it('says what saving means before saving, and saves only the address', async () => {
    const sent = await show({
      ...SAVED,
      boards: [
        board('sending'),
        board('offline', 2, 'Gate'),
        board('polled', 3, 'Old'),
        board('elsewhere', 4, 'Shed'),
      ],
    });

    await editAddress(' 10.1.0.11:9100/ ');
    await press('Continue');

    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveTextContent('The boards will use 10.1.0.11:9100/ to reach this app.');
    expect(dialog).toHaveTextContent('send their access token there: Garage and Gate.');
    expect(dialog).toHaveTextContent('Until then its firmware cannot be updated.');
    expect(dialog).not.toHaveTextContent('another platform');
    await waitFor(() => expect(dialog).toContainElement(document.activeElement));
    expect(sent).toEqual([]);

    await press('Back');
    expect(screen.getByRole('textbox', { name: 'Address of this app' })).toHaveFocus();
    await press('Continue');
    await press('Use this address');

    expect(await screen.findByText('Settings saved.')).toBeInTheDocument();
    expect(sent).toEqual([{ device_base_url: '10.1.0.11:9100/' }]);
  });

  it.each(['off', 'offline'])(
    'does not promise what it cannot know of a board (%s)',
    async (status) => {
      await show(networkSettings({ boards: [board(status), board('polled', 3, 'Old')] }));

      await editAddress('10.1.0.11:9100');
      await press('Continue');

      const dialog = screen.getByRole('dialog');
      expect(dialog).toHaveTextContent('send their access token there: Garage.');
      expect(dialog).toHaveTextContent(
        'A board that already sends its state to another platform is left as it is.',
      );
    },
  );

  it('empties it in its own words', async () => {
    const sent = await show();

    await editAddress('');
    await press('Continue');
    expect(screen.getByText(/The boards will stop sending their state/)).toBeInTheDocument();
    expect(screen.queryByText(/access token there/)).not.toBeInTheDocument();
    await press('Remove the address');

    await screen.findByText('Settings saved.');
    expect(sent).toEqual([{ device_base_url: '' }]);
  });

  it('proposes port 80 for an imported address without one', async () => {
    await show({ ...SAVED, device_base_url: 'http://10.1.0.10', boards: [] });
    expect(await editAddress()).toHaveValue('http://10.1.0.10:80');
    await press('Continue');
    expect(screen.queryByText(/access token there/)).not.toBeInTheDocument(); // no board to tell
    await press('Close');
  });

  it('starts empty when there is none', async () => {
    await show(networkSettings());

    expect(await editAddress()).toHaveValue('');
  });

  it.each([
    ['nas.lan:9100', /The boards cannot use names/],
    ['https://10.1.0.10:9100', /The boards cannot use names/],
    ['10.1.0.256:9100', /The boards cannot use names/],
    ['8.8.8.8:9100', /your own network/],
    ['172.32.0.1:9100', /your own network/],
    ['192.169.0.1:9100', /your own network/],
    ['10.1.0.10', /from 1 to 65535/],
    ['172.16.0.1:0', /from 1 to 65535/],
    ['192.168.0.1:65536', /from 1 to 65535/],
    ['10.1.0.10:9100/app', /from 1 to 65535/],
    ['10.1.0.10:91:00', /from 1 to 65535/],
  ])('explains an address it cannot use (%s)', async (typed, text) => {
    const sent = await show();

    const field = await editAddress(typed);
    await press('Continue');

    expect(field).toHaveAccessibleDescription(text);
    expect(field).toHaveFocus();
    await userEvent.type(field, '1');
    expect(field).not.toHaveAccessibleDescription(text);
    expect(sent).toEqual([]);
  });

  it('goes back to the field with what the platform refused', async () => {
    await show();
    refuse({ code: 'invalid_device_address', message: 'x', reason: 'not_private' });

    await editAddress();
    await press('Continue');
    await press('Use this address');

    const field = await screen.findByRole('textbox', { name: 'Address of this app' });
    expect(field).toHaveAccessibleDescription(/your own network/);
    expect(field).toHaveFocus();
  });

  it('shows any other failure where it was confirmed', async () => {
    await show();
    refuse({ code: 'internal_error', message: 'x' }, 500);

    await editAddress();
    await press('Continue');
    await press('Use this address');

    expect(await screen.findByRole('alert')).toHaveTextContent(/Unexpected error/);
  });

  it('says what each board does with it, with a way to the ones to look at', async () => {
    await show({
      ...SAVED,
      boards: [
        board('sending', 1, 'A'),
        board('checking', 2, 'B'),
        board('failing', 3, 'C & D'),
        board('refused', 4, 'E'),
        board('elsewhere', 5, 'F'),
        board('offline', 6, 'G'),
        board('polled', 7, 'H'),
      ],
    });

    expect(lines('Address for the boards')).toEqual([
      'http://10.1.0.10:9100',
      '1 of 6 boards send their state',
      'Waiting for B to get through…',
      'C & D cannot reach this address',
      "E refuses the platform's access token",
      'F sends its state to another platform',
      'G is offline',
    ]);
    const status = within(row('Address for the boards')).getByRole('status');
    expect(within(status).getByRole('link', { name: 'C & D' })).toHaveAttribute(
      'href',
      '/devices/3',
    );
  });

  it.each([
    [
      { device_base_url: null, address_problem: 'device_base_url_missing', boards: [board('off')] },
      ['Not set: the boards do not send their state and their firmware cannot be updated.'],
    ],
    [
      {
        device_base_url: 'http://nas.lan:80',
        address_problem: 'device_base_url_not_ipv4',
        boards: [board('off')],
      },
      ['http://nas.lan:80', 'The boards need an IP address, not a name, to send their state.'],
    ],
    [
      { address_problem: 'device_base_url_not_private' },
      [
        'http://10.1.0.10:9100',
        'This address is outside your network, and the boards send their access token there.',
        '1 of 1 board sends its state',
      ],
    ],
    [{ boards: [board('polled')] }, ['http://10.1.0.10:9100']],
  ])('says what is wrong with it (%#)', async (values, expected) => {
    await show({ ...SAVED, ...values });

    expect(lines('Address for the boards')).toEqual(expected);
  });

  it('asks often while a board has not got through', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let asked = 0;
      await show();
      server.use(
        http.get(URL, () => {
          asked += 1;
          const status = asked < 3 ? 'checking' : 'sending';
          return HttpResponse.json({ ...SAVED, boards: [board(status)] });
        }),
      );

      await act(() => vi.advanceTimersByTimeAsync(30_000));
      expect(await screen.findByText(/Waiting for/)).toBeInTheDocument();
      await act(() => vi.advanceTimersByTimeAsync(2_000));
      await act(() => vi.advanceTimersByTimeAsync(2_000));
      expect(await screen.findByText('1 of 1 board sends its state')).toBeInTheDocument();
      expect(asked).toBe(3);
      await act(() => vi.advanceTimersByTimeAsync(20_000));
      expect(asked).toBe(3);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe('networks and address, loading', () => {
  it('waits, then says on the page that they cannot be read', async () => {
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get(URL, async () => {
        await delay(50);
        return apiError(500, 'internal_error');
      }),
    );
    renderWithProviders(<AppRoutes />, { route: '/settings' });

    const section = await screen.findByRole('region', { name: 'Services' });
    expect(await within(section).findByRole('alert')).toHaveTextContent(/Unexpected error/);
    expect(within(section).queryByRole('button', { name: /networks/ })).not.toBeInTheDocument();
  });

  it('asks again after a failed read', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      await show({ ...SAVED, boards: [board('checking')] });
      let asked = 0;
      server.use(
        http.get(URL, () => {
          asked += 1;
          return asked === 1 ? apiError(500, 'internal_error') : HttpResponse.json(SAVED);
        }),
      );
      await act(() => vi.advanceTimersByTimeAsync(2_000));
      await waitFor(() => expect(asked).toBe(1));
      expect(screen.getByText(/Waiting for/)).toBeInTheDocument();
      await act(() => vi.advanceTimersByTimeAsync(30_000));
      expect(await screen.findByText('1 of 1 board sends its state')).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('is not there for a user, who never asks for it', async () => {
    let asked = false;
    server.use(
      withSession(makeUser()),
      http.get(URL, () => {
        asked = true;
        return apiError(403, 'forbidden');
      }),
    );
    renderWithProviders(<AppRoutes />, { route: '/settings' });

    await screen.findByRole('region', { name: 'Platform status' });
    expect(screen.queryByText('Networks to scan')).not.toBeInTheDocument();
    expect(asked).toBe(false);
  });

  it('speaks Galician', async () => {
    await show(SAVED, { language: 'gl' });

    expect(screen.getByText('1 de 1 placa envía o seu estado')).toBeInTheDocument();
  });
});
