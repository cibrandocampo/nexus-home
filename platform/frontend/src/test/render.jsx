import { render } from '@testing-library/react';
import { useEffect } from 'react';
import { MemoryRouter, useLocation, useNavigationType } from 'react-router';

import { createQueryClient } from '../api/queryClient';
import { Providers } from '../Providers';

function LocationSpy({ onLocation }) {
  const location = useLocation();
  const type = useNavigationType();
  useEffect(() => {
    onLocation(location, type);
  }, [location, type, onLocation]);
  return null;
}

// `router.location` is the current location, for tests that check where the app navigated, and
// `router.type` how it got there (PUSH, REPLACE).
export function renderWithProviders(ui, { route = '/', env = 'test' } = {}) {
  const queryClient = createQueryClient();
  const router = { location: null, type: null };
  return {
    queryClient,
    router,
    ...render(
      <Providers queryClient={queryClient} env={env}>
        <MemoryRouter initialEntries={[route]}>
          {ui}
          <LocationSpy onLocation={(location, type) => Object.assign(router, { location, type })} />
        </MemoryRouter>
      </Providers>,
    ),
  };
}
