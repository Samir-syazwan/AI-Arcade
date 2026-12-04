// Small synthesized sound effects and an optional ambient music bed, made with the Web Audio API
// (no audio files to download). Nothing plays before the player has interacted with the page:
// the AudioContext is only created inside a click/key handler, and every sound checks the
// player's settings first.
export type Cue = 'click' | 'open' | 'close' | 'type' | 'discover' | 'success' | 'fail' | 'tick' | 'buzz' | 'reveal' | 'sizzle' | 'thunder'
export type MusicMood = 'mansion' | 'kitchen' | 'quiz'

let ctx: AudioContext | null = null
let master: GainNode | null = null
let unlocked = false
let music: { stop: () => void; mood: MusicMood } | null = null
let wantedMood: MusicMood | null = null

function context(): AudioContext | null {
  if (!unlocked || typeof window === 'undefined') return null
  if (!ctx) {
    const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (!AC) return null
    ctx = new AC()
    master = ctx.createGain()
    master.connect(ctx.destination)
  }
  if (ctx.state === 'suspended') void ctx.resume()
  return ctx
}

function tone(freq: number, dur: number, opts: { type?: OscillatorType; gain?: number; delay?: number; slide?: number } = {}) {
  const c = context()
  if (!c || !master) return
  const t0 = c.currentTime + (opts.delay ?? 0)
  const osc = c.createOscillator()
  const g = c.createGain()
  osc.type = opts.type ?? 'sine'
  osc.frequency.setValueAtTime(freq, t0)
  if (opts.slide) osc.frequency.exponentialRampToValueAtTime(Math.max(30, freq * opts.slide), t0 + dur)
  g.gain.setValueAtTime(0.0001, t0)
  g.gain.exponentialRampToValueAtTime(opts.gain ?? 0.2, t0 + 0.012)
  g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur)
  osc.connect(g).connect(master)
  osc.start(t0)
  osc.stop(t0 + dur + 0.05)
}

function noise(dur: number, opts: { gain?: number; filter?: number; delay?: number } = {}) {
  const c = context()
  if (!c || !master) return
  const t0 = c.currentTime + (opts.delay ?? 0)
  const buf = c.createBuffer(1, Math.ceil(c.sampleRate * dur), c.sampleRate)
  const data = buf.getChannelData(0)
  for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / data.length)
  const src = c.createBufferSource()
  src.buffer = buf
  const f = c.createBiquadFilter()
  f.type = 'lowpass'
  f.frequency.value = opts.filter ?? 1200
  const g = c.createGain()
  g.gain.value = opts.gain ?? 0.15
  src.connect(f).connect(g).connect(master)
  src.start(t0)
}

const CUES: Record<Cue, () => void> = {
  click: () => tone(660, 0.06, { type: 'triangle', gain: 0.08 }),
  open: () => { tone(440, 0.12, { type: 'sine', gain: 0.1 }); tone(660, 0.14, { type: 'sine', gain: 0.08, delay: 0.06 }) },
  close: () => tone(520, 0.12, { type: 'sine', gain: 0.08, slide: 0.6 }),
  type: () => tone(1800 + Math.random() * 300, 0.015, { type: 'square', gain: 0.012 }),
  discover: () => [523, 659, 784, 1046].forEach((f, i) => tone(f, 0.35, { type: 'triangle', gain: 0.1, delay: i * 0.08 })),
  success: () => [523, 659, 784, 1046, 1318].forEach((f, i) => tone(f, 0.4, { type: 'triangle', gain: 0.12, delay: i * 0.09 })),
  fail: () => { tone(330, 0.35, { type: 'sawtooth', gain: 0.06, slide: 0.7 }); tone(247, 0.5, { type: 'sawtooth', gain: 0.06, delay: 0.25, slide: 0.7 }) },
  tick: () => tone(1200, 0.04, { type: 'square', gain: 0.04 }),
  buzz: () => tone(180, 0.22, { type: 'square', gain: 0.09 }),
  reveal: () => { tone(392, 0.2, { type: 'triangle', gain: 0.1 }); tone(587, 0.4, { type: 'triangle', gain: 0.1, delay: 0.15 }) },
  sizzle: () => noise(0.6, { gain: 0.08, filter: 4000 }),
  thunder: () => noise(1.8, { gain: 0.25, filter: 300 }),
}

// A soft looping chord per game: slow-moving sine pads. Quiet, and only when the player asks.
const MOODS: Record<MusicMood, number[][]> = {
  mansion: [[110, 130.8, 164.8], [98, 116.5, 146.8], [103.8, 123.5, 155.6], [92.5, 110, 138.6]],
  kitchen: [[196, 246.9, 293.7], [220, 277.2, 329.6], [174.6, 220, 261.6], [196, 246.9, 293.7]],
  quiz: [[261.6, 329.6, 392], [293.7, 370, 440], [246.9, 311.1, 370], [261.6, 329.6, 392]],
}

function startMusic(mood: MusicMood, volume: number) {
  const c = context()
  if (!c || !master) return
  stopMusic()
  const bus = c.createGain()
  bus.gain.value = 0.0001
  bus.gain.exponentialRampToValueAtTime(0.05 * volume + 0.0001, c.currentTime + 2)
  bus.connect(master)
  const chords = MOODS[mood]
  let step = 0
  let alive = true
  const voices: OscillatorNode[] = []
  const play = () => {
    if (!alive) return
    const now = c.currentTime
    for (const f of chords[step % chords.length]!) {
      const o = c.createOscillator()
      const g = c.createGain()
      o.type = 'sine'
      o.frequency.value = f
      g.gain.setValueAtTime(0.0001, now)
      g.gain.exponentialRampToValueAtTime(0.3, now + 1.2)
      g.gain.exponentialRampToValueAtTime(0.0001, now + 4.2)
      o.connect(g).connect(bus)
      o.start(now)
      o.stop(now + 4.4)
      voices.push(o)
      o.onended = () => voices.splice(voices.indexOf(o), 1)
    }
    step++
  }
  play()
  const timer = setInterval(play, 4000)
  music = {
    mood,
    stop: () => {
      alive = false
      clearInterval(timer)
      bus.gain.cancelScheduledValues(c.currentTime)
      bus.gain.setTargetAtTime(0.0001, c.currentTime, 0.3)
      setTimeout(() => { voices.forEach((v) => { try { v.stop() } catch { /* already stopped */ } }); bus.disconnect() }, 1200)
    },
  }
}

function stopMusic() {
  music?.stop()
  music = null
}

export function useGameAudio() {
  const { settings } = useGameSettings()

  function applyVolume() {
    if (master && ctx) master.gain.value = settings.value.volume
  }

  /** Call from a user gesture (click/key). Until then every cue is silent. */
  function unlock() {
    if (unlocked) return
    unlocked = true
    context()
    applyVolume()
    if (wantedMood && settings.value.music) startMusic(wantedMood, settings.value.volume)
  }

  function play(cue: Cue) {
    if (!settings.value.sound || !unlocked) return
    applyVolume()
    CUES[cue]()
  }

  /** The page's music mood. Plays only if the player turned music on and has interacted. */
  function setMood(mood: MusicMood | null) {
    wantedMood = mood
    if (!mood || !settings.value.music) return stopMusic()
    if (unlocked && music?.mood !== mood) startMusic(mood, settings.value.volume)
  }

  watch(() => settings.value.music, (on) => {
    if (on && wantedMood) {
      unlocked = true // the toggle itself is the player's gesture
      startMusic(wantedMood, settings.value.volume)
    } else stopMusic()
  })
  watch(() => settings.value.volume, applyVolume)

  return { play, unlock, setMood, stopMusic }
}

/** Page helper: unlock audio on the first click or key press and set the music mood. */
export function useGameAudioPage(mood: MusicMood) {
  const audio = useGameAudio()
  const first = () => audio.unlock()
  onMounted(() => {
    audio.setMood(mood)
    window.addEventListener('pointerdown', first, { once: true })
    window.addEventListener('keydown', first, { once: true })
  })
  onBeforeUnmount(() => {
    window.removeEventListener('pointerdown', first)
    window.removeEventListener('keydown', first)
    audio.setMood(null)
  })
  return audio
}
