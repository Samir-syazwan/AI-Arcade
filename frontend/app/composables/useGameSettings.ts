// Player preferences for the game overlays: sound effects, music and the typewriter text.
// Stored in localStorage on this device only. Sound starts OFF until the player turns it on
// (or clicks once, for effects), music is always off by default, and reduced-motion players
// get text shown at once.
export interface GameSettings {
  sound: boolean
  music: boolean
  typewriter: boolean
  volume: number
}

const KEY = 'arcade-game-settings'
const DEFAULTS: GameSettings = { sound: true, music: false, typewriter: true, volume: 0.5 }

function load(): GameSettings {
  if (typeof localStorage === 'undefined') return { ...DEFAULTS }
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? '{}') as Partial<GameSettings>
    return {
      sound: typeof raw.sound === 'boolean' ? raw.sound : DEFAULTS.sound,
      music: typeof raw.music === 'boolean' ? raw.music : DEFAULTS.music,
      typewriter: typeof raw.typewriter === 'boolean' ? raw.typewriter : DEFAULTS.typewriter,
      volume: typeof raw.volume === 'number' && raw.volume >= 0 && raw.volume <= 1 ? raw.volume : DEFAULTS.volume,
    }
  } catch {
    return { ...DEFAULTS }
  }
}

export function prefersReducedMotion(): boolean {
  return typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches
}

export function useGameSettings() {
  const settings = useState<GameSettings>('game-settings', load)
  const save = () => {
    try {
      localStorage.setItem(KEY, JSON.stringify(settings.value))
    } catch {
      /* private mode: keep the setting for this visit only */
    }
  }
  function set<K extends keyof GameSettings>(key: K, value: GameSettings[K]) {
    settings.value = { ...settings.value, [key]: value }
    save()
  }
  /** Typewriter text only when the player wants it and has not asked the system for less motion. */
  const animateText = computed(() => settings.value.typewriter && !prefersReducedMotion())
  return { settings, set, animateText }
}
