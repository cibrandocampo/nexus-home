import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../test/render';
import { InstallSheet } from './InstallSheet';

function open(platform) {
  const onClose = vi.fn();
  renderWithProviders(<InstallSheet platform={platform} opened onClose={onClose} />);
  return onClose;
}

const steps = (dialog) =>
  within(dialog)
    .getAllByRole('listitem')
    .map((item) => item.textContent.replace(/^\d/, ''));

describe('install steps', () => {
  it('on iOS: Share, Add to Home Screen, Add, and the separate session', async () => {
    open('ios');
    const dialog = await screen.findByRole('dialog', { name: 'Add nexusHome to your home screen' });
    expect(
      within(dialog).getByText('It installs from the browser, no app store needed.'),
    ).toBeVisible();
    expect(steps(dialog)).toEqual([
      'Tap Share (in Safari it may be under ⋯)',
      'Tap Add to Home Screen (scroll or tap View More if it is not there)',
      'Keep Open as Web App on and tap Add',
    ]);
    expect(
      within(dialog).getByText(
        "The installed app signs in on its own: Safari's session is not shared.",
      ),
    ).toBeInTheDocument();
  });

  it.each([
    [
      'android-chromium',
      'Tap Install app (or Add to Home screen → Install)',
      'Open the browser menu',
    ],
    ['firefox-android', 'Tap Install', 'Open the browser menu'],
    ['other', 'Tap Add to Home Screen or Install', 'Open your browser menu'],
    [undefined, 'Tap Add to Home Screen or Install', 'Open your browser menu'],
  ])('on %s: the browser menu', async (platform, second, first) => {
    open(platform);
    const dialog = await screen.findByRole('dialog', { name: 'Install nexusHome' });
    expect(steps(dialog)).toEqual([first, second, 'Confirm']);
    expect(within(dialog).queryByText(/Safari's session/)).toBeNull();
  });

  it('closes with its button and with Esc', async () => {
    const user = userEvent.setup();
    const onClose = open('ios');
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(onClose).toHaveBeenCalledTimes(1);
    await user.keyboard('{Escape}');
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(2));
  });
});
