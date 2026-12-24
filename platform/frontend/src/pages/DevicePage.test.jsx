import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { AppRoutes } from '../App';
import { makeDevice, page } from '../test/devices';
import { renderWithProviders } from '../test/render';
import { ever } from '../test/watch';
import { apiError, makeUser, noUpdate, server, slowHealth, withSession } from '../test/server';

function showDevice(device = makeDevice()) {
  server.use(http.get(`/api/devices/${device.id}`, () => HttpResponse.json(device)));
}

function rows(section) {
  return within(section)
    .getAllByRole('term')
    .map((term) => [term.textContent, term.nextElementSibling.textContent]);
}

describe('device page', () => {
  it('shows the door, the light, the sensors and the device', async () => {
    server.use(withSession(makeUser({ timezone: 'Europe/Madrid' })));
    showDevice();
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    expect(await screen.findByRole('heading', { name: 'Garage', level: 1 })).toBeInTheDocument();
    expect(
      within(screen.getByRole('region', { name: 'Door' })).getByText('Closed'),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole('region', { name: 'Light' })).getByText('Light off'),
    ).toBeInTheDocument();
    expect(rows(screen.getByRole('region', { name: 'Sensors' }))).toEqual([
      ['Door problem', 'None'],
      ['Night', 'Day'],
      ['Light level', '420'],
    ]);
    await waitFor(() =>
      expect(rows(screen.getByRole('region', { name: 'Information' }))).toEqual([
        ['Last seen', 'Nov 27, 2026, 11:00 AM'],
        ['Running for', '1 hr, 1 min'],
        ['Tracking', 'Polled every 2 s'],
        ['Firmware', '2.0.6'],
        ['WiFi module', '0.6.0'],
        ['IP address', '10.1.3.103'],
        ['MAC address', 'B4:3A:45:35:62:D4'],
        ['WiFi signal', 'Good (-60 dBm)'],
        ['Model', 'Garage IoT Controller (UNO R4 WiFi)'],
        ['Device id', 'garage-3562d4'],
        ['Last restart', 'power'],
      ]),
    );
  });

  it('has no notices while all is well', async () => {
    server.use(withSession());
    showDevice();
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    await screen.findByRole('heading', { name: 'Garage', level: 1 });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('tells a user what is wrong with the device, the token first', async () => {
    server.use(withSession());
    showDevice(makeDevice({ token_refused: true, firmware_outdated: true }));
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    const [token, firmware, ...others] = await screen.findAllByRole('alert');
    expect(others).toEqual([]);
    expect(token).toHaveAccessibleName('The device refuses its access token');
    expect(token).toHaveTextContent('Ask an administrator to enter it again.');
    expect(firmware).toHaveAccessibleName('Firmware update needed');
    expect(firmware).toHaveTextContent('its history is not kept until it is updated');
    expect(firmware).toHaveTextContent('Ask an administrator to update it.');
    for (const alert of [token, firmware]) {
      expect(within(alert).queryByRole('link')).not.toBeInTheDocument();
    }
  });

  it('keeps an admin at the notices when the settings cannot be loaded', async () => {
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/devices/1/settings', () => apiError(409, 'device_token_invalid')),
      http.get('/api/devices/1/firmware', () => apiError(500, 'internal_error')),
    );
    showDevice(makeDevice({ token_refused: true }));
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    for (const name of ['Stored on the device', 'Firmware']) {
      const section = await screen.findByRole('region', { name });
      const alert = await within(section).findByRole('alert');
      expect(alert).not.toHaveFocus(); // the focus scrolls the page to it
    }
  });

  it.each([
    ['token_refused', 'Enter the token again', '/devices/1#connection', 'Access token'],
    ['firmware_outdated', 'Go to its firmware', '/devices/1#firmware', 'Firmware'],
  ])('takes an admin to what solves %s, again too', async (flag, name, href, section) => {
    const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView').mockImplementation(() => {});
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/devices/1/settings', () => apiError(409, 'device_token_invalid')),
      http.get('/api/firmware', () => HttpResponse.json({ items: [] })),
    );
    showDevice(makeDevice({ [flag]: true }));
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    const link = await screen.findByRole('link', { name });
    expect(link).toHaveAttribute('href', href);
    const target = await screen.findByRole('region', { name: section });
    scrolled.mockClear();
    for (const times of [1, 2]) {
      await userEvent.click(link);
      await waitFor(() => expect(scrolled).toHaveBeenCalledTimes(times));
      expect(scrolled.mock.contexts.at(-1)).toBe(target);
    }
    scrolled.mockRestore();
  });

  it('shows a failed close and the night', async () => {
    server.use(withSession());
    showDevice(makeDevice({ state: { door: { state: 'open', close_failed: true }, night: true } }));
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    const sensors = await screen.findByRole('region', { name: 'Sensors' });
    expect(rows(sensors)).toContainEqual(['Door problem', 'The door did not close']);
    expect(rows(sensors)).toContainEqual(['Night', 'Night']);
  });

  it.each([
    ['Usual time', ''],
    ['10 minutes', '{"duration":600}'],
    ['1 hour', '{"duration":3600}'],
    ['Until turned off', '{"duration":0}'],
  ])('turns the light on for "%s"', async (choice, body) => {
    let sent;
    server.use(
      withSession(),
      http.post('/api/devices/1/entities/light/on', async ({ request }) => {
        sent = await request.text();
        return HttpResponse.json({ result: 'ok', state: makeDevice().state });
      }),
    );
    showDevice();
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    const light = await screen.findByRole('region', { name: 'Light' });
    const [input] = within(light)
      .getAllByLabelText('Keep the light on')
      .filter((element) => element.tagName === 'INPUT');
    await userEvent.click(input);
    await userEvent.click(await screen.findByRole('option', { name: choice }));
    await userEvent.click(within(light).getByRole('button', { name: 'Turn on' }));
    await vi.waitFor(() => expect(sent).toBe(body));
  });

  it('shows unknown readings and leaves out what the device does not report', async () => {
    server.use(withSession());
    const device = makeDevice({
      last_seen_at: null,
      uptime_s: null,
      modem_fw: '',
      mac: '',
      reset_reason: '',
    });
    device.state = { rev: 1, door: { state: 'closed' } };
    showDevice(device);
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    const sensors = await screen.findByRole('region', { name: 'Sensors' });
    expect(rows(sensors)).toContainEqual(['Light level', 'Unknown']);
    // No IP, network or signal before the board reports them: the registered address stands in.
    expect(rows(screen.getByRole('region', { name: 'Information' })).map(([k]) => k)).toEqual([
      'Tracking',
      'Firmware',
      'Registered address',
      'Model',
      'Device id',
    ]);
  });

  it('shows a device without sensors', async () => {
    server.use(withSession());
    const bare = makeDevice({ entities: makeDevice().entities.slice(0, 2) });
    bare.state = null;
    showDevice(bare);
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    expect(await screen.findByRole('region', { name: 'Door' })).toHaveTextContent('Unknown');
    expect(screen.queryByRole('region', { name: 'Sensors' })).not.toBeInTheDocument();
  });

  it("shows the board's IP and the registered name when they differ, and the network", async () => {
    server.use(withSession());
    showDevice(
      makeDevice({
        host: 'sim-garage-a',
        state: { wifi: { ip: '10.1.3.103', rssi: -81, ssid: 'casa' } },
      }),
    );
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    const about = await screen.findByRole('region', { name: 'Information' });
    expect(rows(about)).toContainEqual(['IP address', '10.1.3.103']);
    expect(rows(about)).toContainEqual(['Registered address', 'sim-garage-a']);
    expect(rows(about)).toContainEqual(['Network', 'casa']);
    expect(rows(about)).toContainEqual(['WiFi signal', 'Poor (-81 dBm)']);
  });

  it('refreshes the device on demand and shows the answer', async () => {
    let calls = 0;
    let answer = () => HttpResponse.json(makeDevice({ uptime_s: 7200 }));
    server.use(
      withSession(),
      http.post('/api/devices/1/refresh', async () => {
        calls += 1;
        await new Promise((resolve) => setTimeout(resolve, 50));
        return answer();
      }),
    );
    showDevice();
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });
    const button = await screen.findByRole('button', { name: 'Refresh' });

    await userEvent.click(button);
    await waitFor(() => expect(button).toHaveAttribute('data-loading', 'true'));
    const about = screen.getByRole('region', { name: 'Information' });
    await waitFor(() => expect(rows(about)).toContainEqual(['Running for', '2 hr']));
    expect(calls).toBe(1);

    answer = () => apiError(502, 'device_unreachable');
    await userEvent.click(button);
    expect(
      await screen.findByText('The device did not answer. Try again in a moment.'),
    ).toBeInTheDocument();
  });

  it('names a yes/no sensor it has no words for', async () => {
    server.use(withSession());
    const device = makeDevice({
      entities: [{ id: 'leak', type: 'binary_sensor', state: 'leak' }],
      state: { rev: 1, leak: true },
    });
    showDevice(device);
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    expect(rows(await screen.findByRole('region', { name: 'Sensors' }))).toEqual([['leak', 'Yes']]);
  });

  it('says when the device does not exist', async () => {
    server.use(
      withSession(),
      http.get('/api/devices/9', () => apiError(404, 'device_not_found')),
    );
    renderWithProviders(<AppRoutes />, { route: '/devices/9' });

    expect(await screen.findByRole('heading', { name: 'Device not found' })).toBeInTheDocument();
    expect(screen.queryByText('The device no longer exists.')).not.toBeInTheDocument(); // no toast
    expect(screen.getByRole('link', { name: 'Go to the home page' })).toHaveAttribute('href', '/');
  });

  it('is reached from the dashboard and keeps the devices tab current', async () => {
    server.use(
      withSession(),
      http.get('/api/devices', () => HttpResponse.json(page([makeDevice()]))),
    );
    showDevice();
    renderWithProviders(<AppRoutes />);

    // The card's whole header is the link, named by the device.
    await userEvent.click(await screen.findByRole('link', { name: 'Garage' }));
    expect(await screen.findByRole('heading', { name: 'Garage', level: 1 })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Devices' })).toHaveAttribute('aria-current', 'page');
  });
});

describe('device page firmware notice', () => {
  it('shows admins that an update is available next to the version', async () => {
    server.use(
      withSession(makeUser({ role: 'admin' })),
      http.get('/api/devices/1/settings', () => apiError(409, 'device_offline')),
      http.get('/api/devices/1/firmware', () =>
        HttpResponse.json(noUpdate({ latest_version: '2.0.7', update_available: true })),
      ),
    );
    showDevice();
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    const about = await screen.findByRole('region', { name: 'Information' });
    expect(await within(about).findByText('Update available: 2.0.7')).toBeInTheDocument();
  });

  it('does not ask on behalf of a user', async () => {
    const asked = [];
    server.use(
      withSession(makeUser()),
      http.get('/api/devices/1/firmware', () => {
        asked.push('firmware');
        return HttpResponse.json(noUpdate({ latest_version: '2.0.7', update_available: true }));
      }),
    );
    showDevice();
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    await screen.findByRole('region', { name: 'Information' });
    expect(screen.queryByText('Update available: 2.0.7')).not.toBeInTheDocument();
    expect(asked).toEqual([]);
  });
});

describe('device page, connection problems', () => {
  beforeEach(() => {
    server.use(slowHealth());
  });

  it('keeps the device on screen through one failed poll and goes on polling', async () => {
    const device = makeDevice();
    let asked = 0;
    server.use(
      withSession(),
      http.get('/api/devices/1', () => {
        asked += 1;
        if (asked === 2) return HttpResponse.error(); // the phone switching networks
        return HttpResponse.json(
          asked >= 3 ? makeDevice({ state: { ...device.state, door: { state: 'open' } } }) : device,
        );
      }),
    );
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });
    await screen.findByRole('heading', { name: 'Garage', level: 1 });
    const notFound = ever.text('Device not found');

    // The failed poll, the health check (200 from the test server), the recovery and a fresh answer.
    await waitFor(
      () =>
        expect(
          within(screen.getByRole('region', { name: 'Door' })).getByText('Open'),
        ).toBeInTheDocument(),
      { timeout: 10_000 },
    );
    await waitFor(() => expect(asked).toBeGreaterThanOrEqual(4), { timeout: 10_000 }); // polling goes on
    expect(notFound.stop()).toBe(false);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument(); // no toast
  });

  it('waits on a first load that hit a connection problem instead of saying not found', async () => {
    let asked = 0;
    server.use(
      withSession(),
      http.get('/api/devices/1', () => {
        asked += 1;
        return asked === 1
          ? new HttpResponse('<h1>502 Bad Gateway</h1>', { status: 502 })
          : HttpResponse.json(makeDevice());
      }),
    );
    const notFound = ever.text('Device not found');
    renderWithProviders(<AppRoutes />, { route: '/devices/1' });

    expect(await screen.findByRole('heading', { name: 'Garage', level: 1 })).toBeInTheDocument();
    expect(notFound.stop()).toBe(false);
  });
});
