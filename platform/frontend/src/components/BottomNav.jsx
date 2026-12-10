import { History, LayoutDashboard, Router, Settings, UserRound } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, matchPath, useLocation } from 'react-router';

import { useAuth } from '../auth/useAuth';
import { useKeyboardOpen } from '../hooks/useKeyboardOpen';
import classes from './BottomNav.module.css';

// Tabs: `match` are the routes that keep a tab current (its own sub-pages included); `except` wins.
const TABS = [
  { to: '/', icon: LayoutDashboard, label: 'nav.overview', match: ['/'], min: 'user' },
  {
    to: '/devices',
    icon: Router,
    label: 'nav.devices',
    match: ['/devices/*'],
    except: ['/devices/:id/history'],
    min: 'user',
  },
  {
    to: '/history',
    icon: History,
    label: 'nav.history',
    match: ['/history', '/devices/:id/history'],
    min: 'user',
  },
  { to: '/profile', icon: UserRound, label: 'nav.profile', match: ['/profile'], min: 'none' },
  { to: '/settings', icon: Settings, label: 'nav.settings', match: ['/settings/*'], min: 'user' },
];
const LEVEL = { none: 0, user: 1, admin: 2 };

const matches = (paths = [], pathname) => paths.some((path) => matchPath(path, pathname));

// Bottom navigation (nudge's bar, T151): equal slots whose icon and label never move or resize; one
// tile slides under the current tab by index, so nothing is measured and nothing else moves.
export function BottomNav() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { pathname } = useLocation();
  const keyboardOpen = useKeyboardOpen();

  const tabs = TABS.filter((tab) => LEVEL[user.role] >= LEVEL[tab.min]);
  const current = tabs.findIndex(
    ({ match, except }) => matches(match, pathname) && !matches(except, pathname),
  );

  // A single tab is not navigation (accounts waiting for access only have their profile).
  if (tabs.length < 2 || keyboardOpen) return null;

  return (
    <nav className={classes.nav} aria-label={t('nav.label')} data-bottom-nav>
      <div className={classes.bar} style={{ '--tabs': tabs.length }}>
        <span
          aria-hidden
          className={classes.indicator}
          data-nav-indicator
          data-hidden={current < 0 || undefined}
          style={{ '--tab': Math.max(current, 0) }}
        />
        <ul className={classes.list}>
          {tabs.map(({ to, icon: Icon, label }, index) => (
            <li key={to} className={classes.slot}>
              <Link
                to={to}
                className={classes.tab}
                data-current={index === current || undefined}
                aria-current={index === current ? 'page' : undefined}
              >
                <Icon size={24} strokeWidth={index === current ? 2.5 : 2} aria-hidden />
                <span className={classes.label}>{t(label)}</span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </nav>
  );
}
