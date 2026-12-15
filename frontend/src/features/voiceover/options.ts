export const VOICES = [
  ["aidar", "Айдар"],
  ["xenia", "Ксения"],
] as const;

const voiceStorageKey = "smeshariki.voice";

export function readVoice(): string {
  const defaultVoice = VOICES[0][0];
  try {
    const voice = localStorage.getItem(voiceStorageKey);
    const selected = VOICES.find(([id]) => id === voice);
    if (selected) return selected[0];
    if (voice !== null) localStorage.setItem(voiceStorageKey, defaultVoice);
  } catch { /* Storage can be unavailable. */ }
  return defaultVoice;
}

export function saveVoice(voice: string) {
  try {
    localStorage.setItem(voiceStorageKey, voice);
  } catch {
    // The in-memory choice still works when storage is unavailable.
  }
}
