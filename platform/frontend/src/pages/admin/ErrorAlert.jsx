import { Alert } from '@mantine/core';
import { useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';

import { errorText } from './errorText';

// Why something about users or their access failed (users.errors.<code>).
export function ErrorAlert({ error }) {
  const { t } = useTranslation();
  const ref = useRef(null);
  // The button that failed was disabled while loading and lost focus: move it to the explanation.
  useEffect(() => {
    if (error) ref.current?.focus();
  }, [error]);
  if (!error) return null;
  return (
    <Alert color="red" role="alert" ref={ref} tabIndex={-1}>
      {errorText(t, error)}
    </Alert>
  );
}
