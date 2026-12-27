export type EasterEggKey =
  | 'video'
  | 'phone'
  | 'search'
  | 'menu'
  | 'emoji'
  | 'attach'
  | 'mic';

export const EASTER_EGG_MESSAGES: Record<EasterEggKey, string[]> = {
  video: [
    "Face-to-face delivery talks aren't in this simulation — try texting a slot instead! 😉",
    "Our courier isn't camera-ready yet (stuck in traffic). This is just a simulation!",
  ],
  phone: [
    "Ringing… just kidding! We skipped voice calls on purpose — chat rescues orders at ~₹0.03 each. 📞",
    "No real calls here — this is a simulation. Text works faster anyway!",
  ],
  search: [
    "Plot twist: this thread is short enough to read with your eyes! (Simulation button.)",
    "Search is taking a break — try scrolling through the chat instead. 😊",
  ],
  menu: [
    "No secret menu — though asking for a 20% discount triggers our favourite guardrail. 😉",
    "Nothing hidden in here — just clean state-machine logic and zero double-bookings.",
  ],
  emoji: [
    "Emoji sent… in spirit! 😊 (Simulation only — you can also type real emojis directly.)",
    "👍 Consider that stamped on a parcel! This button is just for show in the simulation.",
  ],
  attach: [
    "📸 Simulated image upload! No photo needed — our courier trusts your landmark. (No file actually sent.)",
    "📎 Just a simulation! Your doorstep photo stays safely right on your device.",
  ],
  mic: [
    "🎤 Simulated voice note (0:03): 'deliver tomorrow evening!' Just kidding — type it in EN, Hinglish, HI, or TA!",
    "🎙️ Mic is on a chai break — this is a simulation. Text works in 4 languages though!",
  ],
};

export function pickEasterEgg(key: EasterEggKey, count: number): string {
  const pool = EASTER_EGG_MESSAGES[key];
  return pool[Math.abs(count) % pool.length];
}
