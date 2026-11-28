// Semantic-version order, as the platform sorts (backend app/firmware/store.py version_key):
// 2.1.0-rc1 < 2.1.0 < 2.1.1; pre-release parts compare as numbers when both are numbers.
const VERSION = /^([0-9]+)\.([0-9]+)\.([0-9]+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$/;

function parts(pre) {
  return pre ? pre.split('.') : [];
}

function comparePre(a, b) {
  if (!a && !b) return 0;
  if (!a) return 1; // a release sorts after its pre-releases
  if (!b) return -1;
  const x = parts(a);
  const y = parts(b);
  for (let i = 0; i < Math.max(x.length, y.length); i += 1) {
    if (x[i] === undefined) return -1;
    if (y[i] === undefined) return 1;
    const nx = /^[0-9]+$/.test(x[i]);
    const ny = /^[0-9]+$/.test(y[i]);
    if (nx && ny && Number(x[i]) !== Number(y[i])) return Number(x[i]) - Number(y[i]);
    if (nx !== ny) return nx ? -1 : 1; // numbers before words
    if (x[i] !== y[i]) return x[i] < y[i] ? -1 : 1;
  }
  return 0;
}

// Negative when a is older than b; versions that are not semver compare as equal.
export function compareVersions(a, b) {
  const x = VERSION.exec(a ?? '');
  const y = VERSION.exec(b ?? '');
  if (!x || !y) return 0;
  for (let i = 1; i <= 3; i += 1) {
    if (Number(x[i]) !== Number(y[i])) return Number(x[i]) - Number(y[i]);
  }
  return comparePre(x[4], y[4]);
}

export const VERSION_PATTERN = VERSION;
