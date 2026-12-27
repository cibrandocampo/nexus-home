import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';

import { AppRoutes } from '../App';
import { makeDevice } from '../test/devices';
import { renderWithProviders } from '../test/render';
import { apiError, makeUser, server, withSession } from '../test/server';

const OPENING = makeDevice({
  state: { door: { state: 'opening', moving: true, last_source: 'api', since_s: 0 } },
}).state;
const OPENED = () => HttpResponse.json({ result: 'ok', state: OPENING });
const refused = (status, code, extra = {}) =>
  HttpResponse.json({ error: { code, message: 'x', ...extra } }, { status });

// The dashboard with one closed door. `door` and `pin` answer the commands and the PIN requests, in
// turn; returns the bodies they received.
async function dashboard({ user = {}, door = [OPENED], pin = [] } = {}) {
  const me = makeUser(user);
  const sent = { door: [], pin: [], codes: 0 };
  const next = (answers, number) => answers[Math.min(number, answers.length) - 1];
  server.use(
    withSession(me),
    http.get('/api/devices', () =>
      HttpResponse.json({ items: [makeDevice()], total: 1, page: 1, size: 100 }),
    ),
    http.post('/api/devices/1/entities/door/:command', async ({ request, params }) => {
      sent.door.push([params.command, await request.json()]);
      return next(door, sent.door.length)();
    }),
    http.put('/api/auth/pin', async ({ request }) => {
      sent.pin.push(await request.json());
      const answer = next(pin, sent.pin.length);
      return answer ? answer() : HttpResponse.json({ ...me, pin: 'set' });
    }),
    http.post('/api/auth/pin/code', () => {
      sent.codes += 1;
      return new HttpResponse(null, { status: 204 });
    }),
  );
  renderWithProviders(<AppRoutes />, { route: '/' });
  return sent;
}

async function openDoor() {
  await userEvent.click(await screen.findByRole('button', { name: 'Open' }));
  return within(await screen.findByRole('dialog', { name: 'Open the door of Garage?' }));
}

const closed = () => waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
const press = (dialog, name) => userEvent.click(dialog.getByRole('button', { name }));

describe('opening with the PIN', () => {
  it('opens with the fourth digit, once, and closes the dialog', async () => {
    const sent = await dashboard();
    const dialog = await openDoor();
    const field = dialog.getByLabelText('PIN');
    expect(field).toHaveFocus();

    await userEvent.type(field, '40x7');
    expect(field).toHaveValue('407');
    expect(sent.door).toEqual([]);
    await userEvent.type(field, '1');

    await closed();
    expect(await screen.findByText('Opening')).toBeInTheDocument();
    expect(sent.door).toEqual([['open', { pin: '4071' }]]);
  });

  it('is a field the browser neither saves nor fills in', async () => {
    await dashboard();
    const field = (await openDoor()).getByLabelText('PIN');

    expect(field).toHaveAttribute('type', 'text');
    expect(field).toHaveAttribute('inputmode', 'numeric');
    expect(field).toHaveAttribute('autocomplete', 'off');
    expect(field.closest('form')).toBeNull();
  });

  it('waits for the answer: the dialog stays and nothing else is sent', async () => {
    let answer;
    const waiting = new Promise((resolve) => (answer = resolve));
    const sent = await dashboard({ door: [() => waiting.then(OPENED)] });
    const dialog = await openDoor();

    await userEvent.type(dialog.getByLabelText('PIN'), '4071');
    await waitFor(() => expect(sent.door).toHaveLength(1));
    await userEvent.type(dialog.getByLabelText('PIN'), '{Backspace}1');
    await userEvent.keyboard('{Escape}');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(dialog.getByRole('button', { name: 'Cancel' })).toBeDisabled();

    answer();
    await closed();
    expect(sent.door).toHaveLength(1);
  });

  it('sends one command for two keys faster than the page', async () => {
    const sent = await dashboard();
    const field = (await openDoor()).getByLabelText('PIN');

    act(() => {
      for (const value of ['4071', '407', '4072']) fireEvent.change(field, { target: { value } });
    });

    await closed();
    expect(sent.door).toEqual([['open', { pin: '4071' }]]);
  });

  it('explains a wrong PIN and is ready for another', async () => {
    const wrong = (left) => () => refused(403, 'pin_wrong', { attempts_left: left });
    const sent = await dashboard({ door: [wrong(2), wrong(1), OPENED] });
    const dialog = await openDoor();
    const field = dialog.getByLabelText('PIN');

    await userEvent.type(field, '1111');
    expect(await dialog.findByText('Wrong PIN. 2 attempts left.')).toBeInTheDocument();
    expect(field).toHaveValue('');
    expect(field).toHaveFocus();
    expect(field).toBeInvalid();
    await userEvent.type(field, '2222');
    expect(await dialog.findByText('Wrong PIN. 1 attempt left.')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument(); // no toast repeats it

    await userEvent.type(field, '4071');
    await closed();
    expect(sent.door.map(([, body]) => body.pin)).toEqual(['1111', '2222', '4071']);
  });

  it.each([
    [() => refused(409, 'door_busy'), /door is moving or was just triggered/],
    [() => refused(429, 'rate_limited'), /Too many attempts/],
    [() => refused(500, 'internal_error'), /Unexpected error/],
    [() => HttpResponse.error(), /the door may be moving/],
  ])('explains any other failure in the dialog, sending nothing again (%#)', async (door, text) => {
    const sent = await dashboard({ door: [door] });
    const dialog = await openDoor();

    await userEvent.type(dialog.getByLabelText('PIN'), '4071');

    expect(await dialog.findByRole('alert')).toHaveTextContent(text);
    expect(screen.getAllByRole('alert')).toHaveLength(1);
    expect(dialog.getByLabelText('PIN')).toHaveValue('');
    expect(sent.door).toHaveLength(1);
  });

  it('sends nothing on Cancel or Escape', async () => {
    const sent = await dashboard();
    await userEvent.type((await openDoor()).getByLabelText('PIN'), '407');
    await userEvent.keyboard('{Escape}');
    await closed();

    const dialog = await openDoor();
    expect(dialog.getByLabelText('PIN')).toHaveValue('');
    await press(dialog, 'Cancel');
    await closed();
    expect(sent.door).toEqual([]);
  });

  it('keeps the toast of the commands without a PIN', async () => {
    server.use(http.post('/api/devices/1/entities/light/on', () => apiError(409, 'door_busy')));
    await dashboard();

    await userEvent.click(await screen.findByRole('button', { name: 'Turn on' }));

    expect(await screen.findByText(/door is moving or was just triggered/)).toBeInTheDocument();
  });
});

describe('creating and changing the PIN', () => {
  it('creates the first one from the door, and then asks for it', async () => {
    const wrong = () => refused(403, 'pin_wrong', { attempts_left: 4 });
    const sent = await dashboard({ user: { pin: 'none' }, door: [wrong, OPENED] });
    const dialog = await openDoor();
    expect(dialog.getByText(/Create a PIN of 4 digits/)).toBeInTheDocument();

    expect(dialog.getByLabelText('New PIN')).toHaveFocus();
    await userEvent.keyboard('4071');
    expect(dialog.getByRole('status')).toHaveTextContent('Enter it again');
    expect(dialog.getByLabelText('New PIN again')).toHaveFocus();
    await userEvent.keyboard('4072');
    expect(dialog.getByText('The two PINs are not the same. Start again.')).toBeInTheDocument();
    expect(sent.pin).toEqual([]);
    await userEvent.keyboard('40714071');

    expect(await dialog.findByText(/^PIN saved\. Enter it/)).toBeInTheDocument();
    expect(sent.pin).toEqual([{ pin: '4071' }]);
    expect(sent.door).toEqual([]); // it never opens by itself
    expect(dialog.getByLabelText('PIN')).toHaveFocus();
    await userEvent.keyboard('4072');
    expect(await dialog.findByText('Wrong PIN. 4 attempts left.')).toBeInTheDocument();
    expect(dialog.queryByText(/^PIN saved/)).not.toBeInTheDocument();
    await userEvent.keyboard('4071');
    await closed();
    expect(sent.door.map(([, body]) => body.pin)).toEqual(['4072', '4071']);
  });

  it('creates one when the platform says there is none', async () => {
    await dashboard({ door: [() => refused(409, 'pin_not_set')] });
    const dialog = await openDoor();

    await userEvent.type(dialog.getByLabelText('PIN'), '4071');

    expect(await dialog.findByText(/Create a PIN of 4 digits/)).toBeInTheDocument();
  });

  it('changes a blocked one with the password, explaining a wrong one', async () => {
    const sent = await dashboard({
      user: { auth_method: 'password' },
      door: [() => refused(409, 'pin_blocked')],
      pin: [() => refused(400, 'invalid_credentials'), () => refused(429, 'locked')],
    });
    const dialog = await openDoor();
    await userEvent.type(dialog.getByLabelText('PIN'), '1111');
    expect(await dialog.findByText(/Your PIN is blocked/)).toBeInTheDocument();

    await userEvent.keyboard('50825082');
    const password = await dialog.findByLabelText('Password');
    expect(password).toHaveFocus();
    await press(dialog, 'Save PIN');
    expect(sent.pin).toEqual([]); // nothing typed yet
    await userEvent.type(password, 'secret');
    await press(dialog, 'Save PIN');
    const alert = await dialog.findByRole('alert');
    expect(alert).toHaveTextContent('That is not correct.');
    expect(alert).toHaveFocus();
    await press(dialog, 'Save PIN');
    await waitFor(() =>
      expect(dialog.getByRole('alert')).toHaveTextContent(/Try again in 15 minutes/),
    );
    expect(sent.pin).toEqual(Array(2).fill({ pin: '5082', password: 'secret' }));
  });

  it.each(['otp', 'sso'])('changes a forgotten one with an emailed code: %s', async (method) => {
    const sent = await dashboard({ user: { auth_method: method } });
    const dialog = await openDoor();
    await press(dialog, 'Change my PIN');
    expect(dialog.getByText('Choose a new PIN of 4 digits.')).toBeInTheDocument();
    await userEvent.keyboard('50825082');

    expect(dialog.queryByRole('button', { name: 'Save PIN' })).not.toBeInTheDocument();
    expect(dialog.getByRole('button', { name: 'Send me a code' })).toHaveFocus();
    await press(dialog, 'Send me a code');
    const code = await dialog.findByLabelText('Code');
    expect(code).toHaveFocus();
    expect(dialog.getByRole('status')).toHaveTextContent('We have sent a code to ana@example.com');
    await press(dialog, 'Send another');
    await waitFor(() => expect(sent.codes).toBe(2));
    await userEvent.click(code);
    await userEvent.paste(' 123 456 ');
    await press(dialog, 'Save PIN');

    expect(await dialog.findByText(/^PIN saved\. Enter it/)).toBeInTheDocument();
    expect(sent.pin).toEqual([{ pin: '5082', code: '123456' }]);
  });

  it.each([
    ['otp', /Ask an administrator, who can give your account a password\.$/],
    ['sso', /^Email is not set up on this platform\. Ask an administrator\.$/],
  ])('says when no code can be sent: %s', async (method, message) => {
    await dashboard({ user: { auth_method: method } });
    server.use(http.post('/api/auth/pin/code', () => refused(503, 'email_not_configured')));
    const dialog = await openDoor();
    await press(dialog, 'Change my PIN');
    await userEvent.keyboard('50825082');
    await press(dialog, 'Send me a code');

    expect(await dialog.findByRole('alert')).toHaveTextContent(message);
    expect(dialog.queryByLabelText('Code')).not.toBeInTheDocument();
  });

  it('asks for the proof when one was created on another device', async () => {
    const sent = await dashboard({
      user: { pin: 'none', auth_method: 'password' },
      pin: [() => refused(403, 'proof_required')],
    });
    const dialog = await openDoor();
    await userEvent.type(dialog.getByLabelText('New PIN'), '4071');
    await userEvent.keyboard('4071');

    expect(await dialog.findByLabelText('Password')).toHaveFocus();
    expect(sent.pin).toEqual([{ pin: '4071' }]);
  });

  it('starts again when the first one could not be saved', async () => {
    await dashboard({ user: { pin: 'none' }, pin: [() => refused(500, 'internal_error')] });
    const dialog = await openDoor();
    await userEvent.type(dialog.getByLabelText('New PIN'), '4071');
    await userEvent.keyboard('4071');

    expect(await dialog.findByRole('alert')).toHaveTextContent(/Unexpected error/);
    expect(await dialog.findByLabelText('New PIN')).toHaveValue('');
    await press(dialog, 'Cancel');
    await closed();
  });
});

describe('the PIN in the profile', () => {
  const profile = (user, answer) => {
    server.use(
      withSession(makeUser(user)),
      http.put('/api/auth/pin', answer ?? (() => HttpResponse.json(makeUser(user)))),
    );
    renderWithProviders(<AppRoutes />, { route: '/profile' });
  };

  it('creates it', async () => {
    profile({ pin: 'none' }, () => HttpResponse.json(makeUser({ pin: 'set' })));
    await userEvent.click(await screen.findByRole('button', { name: 'Create' }));
    await screen.findByRole('dialog', { name: 'PIN to open the door' });
    await userEvent.type(screen.getByLabelText('New PIN'), '4071');
    await userEvent.keyboard('4071');

    expect(await screen.findByText('PIN saved.')).toBeInTheDocument();
    await closed();
    expect(screen.getByText(/^Asked every time/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Change' })).toHaveFocus());
  });

  it('says when it is blocked, and offers to change it', async () => {
    profile({ pin: 'blocked' });
    expect(await screen.findByText(/^Blocked after too many/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Change' }));
    await press(within(await screen.findByRole('dialog')), 'Cancel');
    await closed();
  });
});
