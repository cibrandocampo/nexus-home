import { TextInput } from '@mantine/core';
import { useMergedRef } from '@mantine/hooks';

import { focusOnMount } from './focusOnMount';
import classes from './PinField.module.css';

const PIN_LENGTH = 4;

// Four digits, with the phone's number pad. A text field masked with CSS and not a password one: the
// browser must not offer to save the PIN, nor fill it in, or it would no longer slow anybody down.
// `onFull` gets the PIN with its last digit.
export function PinField({ value, onChange, onFull, busy = false, ref, ...props }) {
  const input = useMergedRef(ref, focusOnMount);
  const change = (event) => {
    if (busy) return;
    const digits = event.currentTarget.value.replace(/\D/g, '').slice(0, PIN_LENGTH);
    onChange(digits);
    if (digits.length === PIN_LENGTH && digits !== value) onFull(digits);
  };
  return (
    <TextInput
      ref={input}
      type="text"
      size="md"
      inputMode="numeric"
      autoComplete="off"
      data-1p-ignore
      data-lpignore="true"
      data-autofocus
      classNames={{ input: classes.input }}
      value={value}
      onChange={change}
      // Not disabled while it is checked: it would lose the focus, and the phone its number pad.
      aria-busy={busy}
      {...props}
    />
  );
}
