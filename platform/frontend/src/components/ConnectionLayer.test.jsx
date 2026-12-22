import { Modal, TextInput } from '@mantine/core';
import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';

import { getConnection, suspect } from '../api/connection';
import { AppRoutes } from '../App';
import { ConnectionLayer } from './ConnectionLayer';
import { renderWithProviders } from '../test/render';
import { makeUser, server, withSession } from '../test/server';

const TITLE = 'No connection to nexusHome';
const layer = () => screen.queryByRole('dialog', { name: TITLE });

function health(answer) {
  server.use(http.get('/api/health', answer));
}

async function goDown(answer = () => HttpResponse.error()) {
  health(answer);
  await act(() => suspect());
  expect(getConnection()).toBe('down');
}

async function comeBack() {
  health(() => HttpResponse.json({ status: 'ok' }));
  await act(() => suspect());
  expect(getConnection()).toBe('ok');
}

describe('connection layer', () => {
  it('is not there while the platform answers', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />);

    await screen.findByRole('heading', { name: 'Overview' });
    expect(layer()).toBeNull();
  });

  it('covers the app while the platform cannot be reached, and goes when it answers', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />);
    await screen.findByRole('heading', { name: 'Overview' });

    await goDown();

    const dialog = layer();
    expect(dialog).toHaveAttribute('open');
    expect(dialog).toHaveAccessibleDescription(
      "Check this device's network, or whether the NAS is on. It will come back by itself.",
    );
    expect(screen.getByRole('status')).toHaveTextContent('Trying again…');
    // The page underneath is still there, waiting.
    expect(screen.getByRole('heading', { name: 'Overview', hidden: true })).toBeInTheDocument();

    await comeBack();

    await waitFor(() => expect(layer()).toBeNull());
    expect(screen.getByRole('heading', { name: 'Overview' })).toBeInTheDocument();
  });

  it('stays while the health check answers 503 (database unavailable)', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />);
    await screen.findByRole('heading', { name: 'Overview' });

    await goDown(() =>
      HttpResponse.json({ error: { code: 'database_unavailable', message: 'x' } }, { status: 503 }),
    );
    await act(() => suspect());

    expect(layer()).toHaveAttribute('open');
  });

  it('keeps what was typed underneath through an outage', async () => {
    server.use(withSession(makeUser({ first_name: '', last_name: '' })));
    renderWithProviders(<AppRoutes />);
    await userEvent.type(await screen.findByLabelText(/First name/), 'Ana');

    await goDown();
    expect(layer()).toHaveAttribute('open');
    await comeBack();

    await waitFor(() => expect(layer()).toBeNull());
    expect(screen.getByLabelText(/First name/)).toHaveValue('Ana');
  });

  it('cannot be dismissed while the platform is down', async () => {
    server.use(withSession());
    renderWithProviders(<AppRoutes />);
    await screen.findByRole('heading', { name: 'Overview' });
    await goDown();
    const dialog = layer();

    const cancel = new Event('cancel', { cancelable: true });
    dialog.dispatchEvent(cancel);
    expect(cancel.defaultPrevented).toBe(true);

    // A browser that closes it anyway (repeated close requests): it opens again.
    act(() => dialog.close());
    expect(dialog).toHaveAttribute('open');
  });

  it('covers the sign-in page too', async () => {
    renderWithProviders(<AppRoutes />, { route: '/login' });
    await screen.findByRole('heading', { name: 'Sign in' });

    await goDown();

    expect(layer()).toHaveAttribute('open');
    expect(screen.getByRole('heading', { name: 'Sign in', hidden: true })).toBeInTheDocument();
  });
});

describe('connection layer over an open modal', () => {
  function EditModal({ onClose }) {
    return (
      <Modal opened onClose={onClose} title="Edit name">
        <TextInput label="First name" />
      </Modal>
    );
  }

  it('keeps the modal and what was typed in it: keys never reach the app while down', async () => {
    const onClose = vi.fn();
    renderWithProviders(
      <>
        <ConnectionLayer />
        <EditModal onClose={onClose} />
      </>,
    );
    await userEvent.type(await screen.findByLabelText('First name'), 'Ana');

    await goDown();
    fireEvent.keyDown(document.body, { key: 'Escape' });
    fireEvent.keyDown(screen.getByLabelText('First name', { selector: 'input' }), {
      key: 'Escape',
    });
    expect(onClose).not.toHaveBeenCalled();
    await comeBack();
    await waitFor(() => expect(layer()).toBeNull());
    expect(screen.getByLabelText('First name')).toHaveValue('Ana');

    // Back to normal once the platform answers: Esc closes the modal again.
    fireEvent.keyDown(screen.getByLabelText('First name'), { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
