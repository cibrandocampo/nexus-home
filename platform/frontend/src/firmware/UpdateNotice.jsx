import { CircleArrowUp } from 'lucide-react';
import { useId } from 'react';
import { Link } from 'react-router';

import classes from './UpdateNotice.module.css';

// The amber tile. `children`: its action, an `UpdateLink` or an `UpdateButton`.
export function UpdateNotice({ title, detail, children }) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={id} className={classes.tile}>
      <CircleArrowUp aria-hidden className={classes.icon} />
      <div className={classes.text}>
        <p id={id} className={classes.title}>
          {title}
        </p>
        {detail && <p className={classes.detail}>{detail}</p>}
      </div>
      {children}
    </div>
  );
}

export function UpdateLink(props) {
  return <Link className={classes.action} {...props} />;
}

export function UpdateButton(props) {
  return <button type="button" className={classes.action} {...props} />;
}
