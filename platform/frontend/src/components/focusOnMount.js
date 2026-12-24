// A ref for a field that appears in a step the user just reached, ready to type: the control they used
// has left the page, so nothing holds the focus. When a dialog opens its trigger still holds it, and
// the dialog has to see that to give it back: its own focus trap moves it then.
export const focusOnMount = (node) => {
  if (document.activeElement === document.body) node?.focus();
};
