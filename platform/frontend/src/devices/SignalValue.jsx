import { Signal, SignalHigh, SignalLow, SignalMedium } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { signalQuality } from './format';
import classes from './SignalValue.module.css';

const BARS = { 1: SignalLow, 2: SignalMedium, 3: SignalHigh, 4: Signal };

// A WiFi signal in bars and words ("Good (-60 dBm)"); `brief` leaves the dBm out.
export function SignalValue({ rssi, brief = false }) {
  const { t } = useTranslation();
  const { word, bars } = signalQuality(rssi);
  const Icon = BARS[bars];
  const quality = t(`device.signal.${word}`);
  return (
    <>
      <span className={classes.icon}>
        <Icon aria-hidden size={16} />
      </span>
      {brief ? quality : t('device.signal.value', { quality, rssi })}
    </>
  );
}
