import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';

import { makeDevice } from '../test/devices';
import { renderWithProviders } from '../test/render';
import { apiError, server } from '../test/server';
import { Tracking } from './Tracking';

function show(overrides, { admin = false } = {}) {
  const device = makeDevice(overrides);
  return renderWithProviders(<Tracking device={device} admin={admin} />);
}

const PUSHING = { push_capable: true, push_state: 'ok', push_target: 'own' };

describe('tracking row', () => {
  it('says a pushing device is read at the heartbeat', async () => {
    show(PUSHING);

    expect(await screen.findByText('Push (heartbeat every 60 s)')).toBeInTheDocument();
  });

  it('says push before the status arrives', () => {
    show(PUSHING);

    expect(screen.getByText('Push')).toBeInTheDocument();
  });

  it('says polled, without the reason, to a user', async () => {
    show({ push_capable: true, push_state: 'failing', push_target: 'own' });

    expect(await screen.findByText('Polled every 2 s')).toBeInTheDocument();
    expect(screen.queryByText('Its pushes are failing')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Take over' })).not.toBeInTheDocument();
  });

  it('says polled before the status arrives', () => {
    show({});

    expect(screen.getByText('Polled')).toBeInTheDocument();
  });

  it.each([
    [{ push_capable: false }, 'Its firmware does not push its state (2.1.0 and later do)'],
    [
      { push_capable: true, push_target: 'none' },
      'The address for the boards is not set, or is not an IP address',
    ],
    [
      { push_capable: true, push_target: 'elsewhere', push_state: 'ok' },
      'It pushes to another platform',
    ],
    [{ push_capable: true, push_target: 'own', push_state: 'failing' }, 'Its pushes are failing'],
    [{ push_capable: true, push_target: 'own', push_state: 'off' }, 'Waiting for its first push'],
    [{ push_capable: true, push_target: 'own', push_state: null }, 'Waiting for its first push'],
    [{ ...PUSHING, push_confirmed: false }, 'Waiting for its first push'], // at a new address
  ])('tells an admin why it is polled (%o)', async (overrides, reason) => {
    show(overrides, { admin: true });

    expect(await screen.findByText(reason)).toBeInTheDocument();
  });

  it('offers take over only to admins and only when it pushes elsewhere', () => {
    show({ push_capable: true, push_target: 'own', push_state: 'failing' }, { admin: true });
    expect(screen.queryByRole('button', { name: 'Take over' })).not.toBeInTheDocument();
  });

  it('takes a board over after confirming', async () => {
    let calls = 0;
    server.use(
      http.post('/api/devices/1/push/take-over', () => {
        calls += 1;
        return HttpResponse.json(makeDevice(PUSHING));
      }),
    );
    const { queryClient } = show(
      { push_capable: true, push_target: 'elsewhere', push_state: 'ok' },
      { admin: true },
    );

    await userEvent.click(screen.getByRole('button', { name: 'Take over' }));
    const dialog = await screen.findByRole('dialog', { name: 'Take over Garage?' });
    expect(dialog).toHaveTextContent('The other platform stops receiving it');
    expect(calls).toBe(0);
    await userEvent.click(screen.getAllByRole('button', { name: 'Take over' }).at(-1));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(calls).toBe(1);
    expect(queryClient.getQueryData(['devices', 'detail', '1']).push_target).toBe('own');
  });

  it('can be cancelled', async () => {
    show({ push_capable: true, push_target: 'elsewhere', push_state: 'ok' }, { admin: true });

    await userEvent.click(screen.getByRole('button', { name: 'Take over' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('shows a failed take over in the dialog', async () => {
    server.use(http.post('/api/devices/1/push/take-over', () => apiError(409, 'push_unavailable')));
    show({ push_capable: true, push_target: 'elsewhere', push_state: 'ok' }, { admin: true });

    await userEvent.click(screen.getByRole('button', { name: 'Take over' }));
    await screen.findByRole('dialog');
    await userEvent.click(screen.getAllByRole('button', { name: 'Take over' }).at(-1));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Push is not available for this device',
    );
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });
});
