// Records whether something ever appeared in the page, even for a moment between two renders (a
// findBy/queryBy only sees the page when it looks). `stop()` ends the watch and says what was seen.
export function watchPage(matches) {
  let seen = false;
  const look = () => {
    if (!seen && matches(document.body)) seen = true;
  };
  const observer = new MutationObserver(look);
  observer.observe(document.body, {
    childList: true,
    subtree: true,
    characterData: true,
    attributes: true,
  });
  look();
  return {
    stop: () => {
      look();
      observer.disconnect();
      return seen;
    },
  };
}

export const ever = {
  text: (text) => watchPage((body) => body.textContent.includes(text)),
  alert: () => watchPage((body) => body.querySelector('[role="alert"]') !== null),
};
