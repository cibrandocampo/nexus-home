import { screen } from '@testing-library/react';

import { renderWithProviders } from '../test/render';
import { BrandMark } from './BrandMark';

describe('BrandMark', () => {
  it('shows the logo, hidden from assistive technology, next to the app name', () => {
    const { container } = renderWithProviders(<BrandMark />);

    expect(screen.getByText('nexusHome')).toBeInTheDocument();
    const logo = container.querySelector('svg');
    expect(logo).not.toBeNull();
    expect(logo).toHaveAttribute('aria-hidden', 'true');
    expect(logo.querySelector('circle')).toHaveAttribute('fill', '#FCD34D');
  });

  it('no longer draws the first letter of the name as the mark', () => {
    renderWithProviders(<BrandMark />);

    // The mark's group holds the logo and the name, and no other text (the old mark was the letter N).
    const group = screen.getByText('nexusHome').parentElement;
    expect(group).toHaveTextContent(/^nexusHome$/);
    expect(group.querySelector('svg')).not.toBeNull();
  });
});
