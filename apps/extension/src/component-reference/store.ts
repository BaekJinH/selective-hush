import { readReferences, type SoundReference } from '../../../../packages/engine/src/reference-mask';

export const referenceKey = 'componentReferences';

export async function editReferences(update: (current: SoundReference[]) => SoundReference[]) {
  await navigator.locks.request(referenceKey, async () => {
    const stored = await chrome.storage.local.get(referenceKey);
    const next = update(readReferences(stored[referenceKey]));
    await chrome.storage.local.set({[referenceKey]: next});
  });
}
