// One message about a device's firmware, or null: what is running, the update there is, or that it needs one
// (older than the platform can keep the history of). `firmware` is what only admins can read.
export function updateMessage(t, { device, firmware }) {
  const outdated = device.firmware_outdated;
  if (firmware?.in_progress) {
    return {
      kind: 'running',
      title: t('firmware.updating', { version: firmware.last_update?.to_version ?? '' }),
      detail: t('firmware.updatingText'),
    };
  }
  if (firmware?.update_available) {
    return {
      kind: 'available',
      title: t('firmware.available', { version: firmware.latest_version }),
      detail: outdated ? t('firmware.neededText') : null,
    };
  }
  if (outdated) {
    return { kind: 'needed', title: t('firmware.needed'), detail: t('firmware.neededText') };
  }
  return null;
}
