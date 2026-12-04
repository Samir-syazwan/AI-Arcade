// Quiz Showdown in 3D: a TV game-show studio. A giant LED wall shows the question and the clock,
// three AI contestants stand at lit podiums, the host works the floor, and the player answers by
// slapping one of four buzzers on the desk in front of the camera (or pressing 1-4).
// The scene never knows the answer key while a round is open: it only shows what the server sent.
import { box, confetti, createStage, cyl, figure, mat, particles, sphere, textPanel, THREE, wrapText, type Pick } from './engine'

export const OPTION_COLORS = ['#ff4f6d', '#3ea8ff', '#ffc53f', '#3fdc8a']
const OPTION_HEX = [0xff4f6d, 0x3ea8ff, 0xffc53f, 0x3fdc8a]
const LETTERS = ['A', 'B', 'C', 'D']
export const QUIZ_NAMES: Record<string, string> = { player: 'You', rookie: 'Rookie', professor: 'Professor', joker: 'Joker' }
const AI = ['rookie', 'professor', 'joker'] as const
type Persona = (typeof AI)[number]
const PODIUM_X: Record<Persona, number> = { rookie: -3.7, professor: 0, joker: 3.7 }
const PERSONA_HEX: Record<string, number> = { rookie: 0x3fdc8a, professor: 0xffc53f, joker: 0xc35bff, player: 0x3ee6ff }
const GOOD = 0x3fdc8a
const BAD = 0xff4f6d

export interface QuizQuestionView { round: number; rounds: number; topic: string; question: string; options: string[] }
export interface QuizRevealView {
  round: number
  rounds: number
  question: string
  options: string[]
  correct: number
  yours: number | null
  late: boolean
  picks: Record<string, number | null>
  points: Record<string, number>
}

type Screen =
  | { kind: 'idle'; title: string; sub: string }
  | { kind: 'question'; q: QuizQuestionView; seconds: number; total: number; chosen: number | null }
  | { kind: 'reveal'; r: QuizRevealView }
  | { kind: 'final'; ranked: [string, number][] }

export function createStudio(host: HTMLElement, onPick: (p: Pick) => void, onHover?: (p: Pick | null) => void) {
  const stage = createStage(host, {
    background: 0x05040d,
    fog: [0x05040d, 18, 38],
    camera: { position: [0, 5.0, 10.5], target: [0, 2.8, -2], fov: 50 },
    onPick, onHover,
  })
  const { scene } = stage
  const OVERVIEW: [[number, number, number], [number, number, number]] = [[0, 5.0, 10.5], [0, 2.8, -2]]

  // ---- light ----
  scene.add(new THREE.AmbientLight(0x6a5ea8, 0.95))
  const key = new THREE.DirectionalLight(0xffffff, 1.0)
  key.position.set(3, 11, 9)
  key.castShadow = true
  key.shadow.mapSize.set(2048, 2048)
  Object.assign(key.shadow.camera, { left: -10, right: 10, top: 10, bottom: -6 })
  scene.add(key)

  // ---- floor, LED rings and back wall ----
  const outer = new THREE.Mesh(new THREE.PlaneGeometry(70, 70), mat(0x07060f, { roughness: 1 }))
  outer.rotation.x = -Math.PI / 2
  outer.position.y = -0.02
  const floor = new THREE.Mesh(new THREE.CircleGeometry(9.5, 72), mat(0x15112b, { roughness: 0.22, metalness: 0.45 }))
  floor.rotation.x = -Math.PI / 2
  floor.receiveShadow = true
  scene.add(outer, floor)
  const ringMats: THREE.MeshBasicMaterial[] = []
  ;[3.3, 6.2, 9.4].forEach((r, i) => {
    const m = new THREE.MeshBasicMaterial({ color: i % 2 ? 0xff4fa3 : 0x3ee6ff, transparent: true, opacity: 0.8 })
    ringMats.push(m)
    const ring = new THREE.Mesh(new THREE.TorusGeometry(r, 0.035, 8, 120), m)
    ring.rotation.x = Math.PI / 2
    ring.position.y = 0.02
    ring.userData.noGlow = true
    scene.add(ring)
  })
  scene.add(box(30, 10, 0.3, mat(0x0c0a1c, { roughness: 0.9 }), [0, 5, -7.8]))
  const stripMats: THREE.MeshBasicMaterial[] = []
  for (let i = -7; i <= 7; i++) {
    if (Math.abs(i) < 5) continue // the screen sits here
    const m = new THREE.MeshBasicMaterial({ color: i % 2 ? 0xff4fa3 : 0x3ee6ff, transparent: true, opacity: 0.6 })
    stripMats.push(m)
    const s = new THREE.Mesh(new THREE.BoxGeometry(0.07, 7.5, 0.04), m)
    s.position.set(i * 1.25, 4.4, -7.6)
    scene.add(s)
  }
  // Steps and a truss overhead.
  scene.add(box(12, 0.25, 2.2, mat(0x1d1838, { roughness: 0.4, metalness: 0.4 }), [0, 0.12, -5.6]))
  const truss = mat(0x9a9ab0, { metalness: 0.85, roughness: 0.3 })
  scene.add(box(20, 0.18, 0.18, truss, [0, 8.4, 2.5]), box(20, 0.18, 0.18, truss, [0, 8.4, -2.5]))

  // ---- the LED wall ----
  scene.add(box(11.4, 5.9, 0.3, mat(0x1b1830, { metalness: 0.6, roughness: 0.3 }), [0, 4.6, -6.75]))
  let view: Screen = { kind: 'idle', title: 'QUIZ SHOWDOWN', sub: 'Pick a topic to start the show' }
  const screen = textPanel(11, 5.5, (ctx, W, H) => drawScreen(ctx, W, H, view), 1024)
  screen.mesh.position.set(0, 4.6, -6.58)
  scene.add(screen.mesh)
  const screenGlow = new THREE.PointLight(0x6a8cff, 6, 14)
  screenGlow.position.set(0, 4.2, -5.2)
  scene.add(screenGlow)

  // ---- light beams sweeping the studio ----
  const beams: THREE.Mesh[] = []
  ;[-7, -3.5, 3.5, 7].forEach((x, i) => {
    const m = new THREE.MeshBasicMaterial({
      color: i % 2 ? 0xff4fa3 : 0x3ee6ff, transparent: true, opacity: 0.07, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
    })
    const cone = new THREE.Mesh(new THREE.ConeGeometry(1.4, 8.4, 24, 1, true), m)
    cone.geometry.translate(0, -4.2, 0) // pivot at the tip
    cone.position.set(x, 8.4, -2.5)
    cone.userData.noGlow = true
    beams.push(cone)
    scene.add(cone)
  })
  const sparkle = particles(160, [22, 9, 14], 0xffffff, 0.035, 0.35)
  scene.add(sparkle)

  // ---- the podiums and contestants ----
  interface Podium { group: THREE.Group; strip: THREE.MeshStandardMaterial; plate: ReturnType<typeof textPanel>; person: THREE.Group; spot: THREE.SpotLight; tag: ReturnType<typeof stage.label>; mood: 'idle' | 'cheer' | 'sad'; rise: number }
  const podiums = new Map<string, Podium>()
  const shown: Record<string, number> = { player: 0, rookie: 0, professor: 0, joker: 0 }
  const scores: Record<string, number> = { player: 0, rookie: 0, professor: 0, joker: 0 }

  function drawPlate(who: string) {
    return (ctx: CanvasRenderingContext2D, W: number, H: number) => {
      ctx.fillStyle = '#0b0918'
      ctx.beginPath()
      ctx.roundRect(4, 4, W - 8, H - 8, 18)
      ctx.fill()
      ctx.lineWidth = 6
      ctx.strokeStyle = '#' + PERSONA_HEX[who]!.toString(16).padStart(6, '0')
      ctx.stroke()
      ctx.textAlign = 'center'
      ctx.fillStyle = '#ffffff'
      ctx.font = `800 ${H * 0.3}px system-ui, sans-serif`
      ctx.fillText(QUIZ_NAMES[who]!.toUpperCase(), W / 2, H * 0.4)
      ctx.fillStyle = '#ffd23f'
      ctx.font = `900 ${H * 0.36}px ui-monospace, monospace`
      ctx.fillText(String(Math.round(shown[who] ?? 0)), W / 2, H * 0.83)
    }
  }

  function makePerson(who: Persona) {
    if (who === 'rookie') {
      const p = figure(0x2fa86e, 0xf0cfb0, 1.62)
      const cap = mat(0x1f6f4a)
      p.add(cyl(0.2, 0.2, 0.1, cap, [0, 1.52, 0]), box(0.26, 0.03, 0.2, cap, [0, 1.47, 0.16]))
      return p
    }
    if (who === 'professor') {
      const p = figure(0x7a5a3a, 0xe2b896, 1.72)
      p.add(
        sphere(0.205, mat(0xd8d8d8, { roughness: 0.9 }), [0, 1.48, -0.05]),
        box(0.3, 0.06, 0.1, mat(0x111111, { metalness: 0.6 }), [0, 1.46, 0.18]),
        box(0.18, 0.08, 0.05, mat(0xb02a3a), [0, 1.12, 0.25]),
      )
      return p
    }
    const p = figure(0x6b2fa0, 0xf0cfb0, 1.68)
    for (const [side, color] of [[-1, 0xc35bff], [1, 0xffd23f]] as const) {
      const horn = new THREE.Mesh(new THREE.ConeGeometry(0.09, 0.42, 12), mat(color))
      horn.position.set(side * 0.16, 1.68, 0)
      horn.rotation.z = -side * 0.9
      const bell = sphere(0.05, mat(0xffd23f, { metalness: 0.7, roughness: 0.3 }), [side * 0.36, 1.78, 0])
      p.add(horn, bell)
    }
    return p
  }

  for (const who of AI) {
    const x = PODIUM_X[who]
    const group = new THREE.Group()
    group.position.set(x, 0, 0)
    const body = mat(0x1d1a33, { metalness: 0.55, roughness: 0.32 })
    const base = cyl(0.78, 0.9, 1.1, body, [0, 0.55, 0], 6)
    const strip = new THREE.MeshStandardMaterial({ color: PERSONA_HEX[who], emissive: PERSONA_HEX[who], emissiveIntensity: 1.4 })
    const band = cyl(0.92, 0.92, 0.07, strip, [0, 1.06, 0], 6)
    const lip = cyl(0.84, 0.8, 0.08, mat(0x2a2550, { metalness: 0.5, roughness: 0.3 }), [0, 1.14, 0], 6)
    band.userData.noGlow = true
    for (const m of [base, band, lip]) m.rotation.y = Math.PI / 6 // a flat face towards the camera
    const plate = textPanel(1.15, 0.6, drawPlate(who), 256)
    plate.mesh.position.set(0, 0.56, 0.8)
    const person = makePerson(who)
    person.position.set(0, 0, -0.62)
    const tag = stage.label('', 'tag-big')
    tag.position.set(0, 2.25, -0.62)
    tag.visible = false
    group.add(base, band, lip, plate.mesh, person, tag)
    scene.add(group)
    const spot = new THREE.SpotLight(PERSONA_HEX[who], 18, 16, 0.32, 0.6, 1.2)
    spot.position.set(x, 8.2, 3)
    spot.target.position.set(x, 1, -0.3)
    scene.add(spot, spot.target)
    stage.pickable(group, { kind: 'contestant', id: who, label: QUIZ_NAMES[who] })
    podiums.set(who, { group, strip, plate, person, spot, tag, mood: 'idle', rise: 0 })
  }

  // ---- the host ----
  const presenter = figure(0x22305e, 0xc68e64, 1.78)
  presenter.add(box(0.1, 0.34, 0.03, mat(0xffffff), [0, 1.02, 0.25]), box(0.06, 0.2, 0.03, mat(0xd9302b), [0, 1.02, 0.27]))
  const mic = new THREE.Group()
  mic.add(cyl(0.025, 0.02, 0.24, mat(0x222222, { metalness: 0.7 }), [0, 0, 0]), sphere(0.05, mat(0x888888, { metalness: 0.8, roughness: 0.3 }), [0, 0.14, 0]))
  mic.position.set(0.3, 1.1, 0.22)
  mic.rotation.x = -0.5
  presenter.add(mic)
  presenter.position.set(-6.4, 0, 1.4)
  presenter.rotation.y = 0.75
  scene.add(presenter)
  let hostTalking = false

  // ---- the player's buzzer desk ----
  const desk = new THREE.Group()
  desk.position.set(0, 0, 3.6)
  const deskMat = mat(0x1d1a33, { metalness: 0.55, roughness: 0.32 })
  desk.add(box(4.6, 1.0, 1.1, deskMat, [0, 0.5, 0]), box(4.8, 0.08, 1.25, mat(0x2a2550, { metalness: 0.5, roughness: 0.3 }), [0, 1.04, 0]))
  const deskStrip = new THREE.MeshStandardMaterial({ color: PERSONA_HEX.player, emissive: PERSONA_HEX.player, emissiveIntensity: 1.4 })
  const deskBand = box(4.82, 0.06, 1.27, deskStrip, [0, 0.94, 0])
  deskBand.userData.noGlow = true
  desk.add(deskBand)
  const playerPlate = textPanel(1.3, 0.62, drawPlate('player'), 256)
  playerPlate.mesh.position.set(0, 0.5, 0.56)
  desk.add(playerPlate.mesh)
  scene.add(desk)
  const deskSpot = new THREE.SpotLight(PERSONA_HEX.player, 14, 14, 0.4, 0.6, 1.2)
  deskSpot.position.set(0, 8.2, 6)
  deskSpot.target.position.set(0, 1, 3.6)
  scene.add(deskSpot, deskSpot.target)

  interface Buzzer { group: THREE.Group; dome: THREE.Mesh; domeMat: THREE.MeshStandardMaterial; pick: Pick; tag: ReturnType<typeof stage.label>; press: number }
  const buzzers: Buzzer[] = []
  for (let i = 0; i < 4; i++) {
    const g = new THREE.Group()
    g.position.set(-1.65 + i * 1.1, 1.08, -0.05)
    const ring = cyl(0.36, 0.38, 0.1, mat(0x0e0c1c, { metalness: 0.6, roughness: 0.3 }), [0, 0.05, 0])
    const domeMat = new THREE.MeshStandardMaterial({ color: OPTION_HEX[i], emissive: OPTION_HEX[i], emissiveIntensity: 0.35, roughness: 0.25, metalness: 0.1 })
    const dome = new THREE.Mesh(new THREE.SphereGeometry(0.3, 28, 14, 0, Math.PI * 2, 0, Math.PI / 2), domeMat)
    dome.position.y = 0.09
    dome.scale.y = 0.75
    dome.castShadow = true
    const tag = stage.label(LETTERS[i]!, 'tag-big')
    tag.position.set(0, 0.62, 0)
    g.add(ring, dome, tag)
    desk.add(g)
    const pick: Pick = { kind: 'answer', id: String(i), label: LETTERS[i] }
    stage.pickable(g, pick)
    buzzers.push({ group: g, dome, domeMat, pick, tag, press: 0 })
  }
  let buzzersLive = false
  let chosen: number | null = null

  // ---- the LED wall drawing ----
  function drawScreen(ctx: CanvasRenderingContext2D, W: number, H: number, v: Screen) {
    const bg = ctx.createLinearGradient(0, 0, 0, H)
    bg.addColorStop(0, '#120c33')
    bg.addColorStop(1, '#06051a')
    ctx.fillStyle = bg
    ctx.fillRect(0, 0, W, H)
    // faint LED grid
    ctx.fillStyle = 'rgba(255,255,255,0.035)'
    for (let x = 0; x < W; x += 8) ctx.fillRect(x, 0, 1, H)
    for (let y = 0; y < H; y += 8) ctx.fillRect(0, y, W, 1)
    ctx.textBaseline = 'alphabetic'

    if (v.kind === 'idle') {
      ctx.textAlign = 'center'
      ctx.shadowColor = '#ff4fa3'
      ctx.shadowBlur = 30
      ctx.fillStyle = '#ffffff'
      ctx.font = '900 92px system-ui, sans-serif'
      ctx.fillText(v.title, W / 2, H * 0.48)
      ctx.shadowBlur = 0
      ctx.fillStyle = '#3ee6ff'
      ctx.font = '700 34px system-ui, sans-serif'
      ctx.fillText(v.sub, W / 2, H * 0.66)
      return
    }
    if (v.kind === 'final') {
      ctx.textAlign = 'center'
      ctx.fillStyle = '#ffd23f'
      ctx.font = '900 54px system-ui, sans-serif'
      ctx.fillText('FINAL SCORES', W / 2, 74)
      const top = Math.max(1, ...v.ranked.map((r) => r[1]))
      v.ranked.forEach(([who, pts], i) => {
        const y = 120 + i * 92
        const color = '#' + (PERSONA_HEX[who] ?? 0xffffff).toString(16).padStart(6, '0')
        ctx.textAlign = 'left'
        ctx.fillStyle = '#ffffff'
        ctx.font = '800 36px system-ui, sans-serif'
        ctx.fillText(`${i + 1}. ${QUIZ_NAMES[who] ?? who}`, 60, y + 50)
        ctx.fillStyle = 'rgba(255,255,255,0.08)'
        ctx.fillRect(330, y + 14, W - 520, 50)
        ctx.fillStyle = color
        ctx.fillRect(330, y + 14, ((W - 520) * pts) / top, 50)
        ctx.textAlign = 'right'
        ctx.fillStyle = '#ffd23f'
        ctx.font = '900 40px ui-monospace, monospace'
        ctx.fillText(String(pts), W - 60, y + 52)
      })
      return
    }

    const q = v.kind === 'question' ? v.q : v.r
    // Top bar
    ctx.textAlign = 'left'
    ctx.fillStyle = '#3ee6ff'
    ctx.font = '800 26px system-ui, sans-serif'
    const topic = v.kind === 'question' ? v.q.topic.toUpperCase() : 'THE ANSWER'
    ctx.fillText(`ROUND ${q.round} / ${q.rounds}  ·  ${topic}`.slice(0, 60), 44, 50)
    if (v.kind === 'question') {
      const cx = W - 70
      const cy = 56
      const frac = v.total ? v.seconds / v.total : 0
      const low = v.seconds <= 5
      ctx.lineWidth = 10
      ctx.strokeStyle = 'rgba(255,255,255,0.12)'
      ctx.beginPath()
      ctx.arc(cx, cy, 38, 0, Math.PI * 2)
      ctx.stroke()
      ctx.strokeStyle = low ? '#ff4f6d' : '#3fdc8a'
      ctx.beginPath()
      ctx.arc(cx, cy, 38, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * frac)
      ctx.stroke()
      ctx.textAlign = 'center'
      ctx.fillStyle = low ? '#ff4f6d' : '#ffffff'
      ctx.font = '900 32px ui-monospace, monospace'
      ctx.fillText(String(v.seconds), cx, cy + 11)
    }
    // Question
    ctx.textAlign = 'left'
    ctx.fillStyle = '#ffffff'
    ctx.font = `800 ${v.kind === 'question' ? 36 : 30}px system-ui, sans-serif`
    wrapText(ctx, q.question, 44, 120, W - 88, v.kind === 'question' ? 44 : 38, 3)
    // Options, 2 x 2
    const bw = (W - 44 * 2 - 24) / 2
    const bh = 98
    q.options.forEach((opt, i) => {
      const x = 44 + (i % 2) * (bw + 24)
      const y = 262 + Math.floor(i / 2) * (bh + 22)
      const color = OPTION_COLORS[i]!
      let fill = 'rgba(255,255,255,0.07)'
      let alpha = 1
      if (v.kind === 'reveal') {
        if (i === v.r.correct) fill = 'rgba(63,220,138,0.35)'
        else alpha = 0.45
      }
      ctx.globalAlpha = alpha
      ctx.fillStyle = fill
      ctx.beginPath()
      ctx.roundRect(x, y, bw, bh, 14)
      ctx.fill()
      const mine = v.kind === 'question' ? v.chosen === i : v.r.yours === i
      ctx.lineWidth = mine ? 6 : 2
      ctx.strokeStyle = mine ? '#ffffff' : color
      ctx.stroke()
      ctx.fillStyle = color
      ctx.beginPath()
      ctx.roundRect(x, y, 64, bh, [14, 0, 0, 14])
      ctx.fill()
      ctx.fillStyle = '#0b0918'
      ctx.textAlign = 'center'
      ctx.font = '900 40px system-ui, sans-serif'
      ctx.fillText(LETTERS[i]!, x + 32, y + bh / 2 + 14)
      ctx.textAlign = 'left'
      ctx.fillStyle = '#ffffff'
      ctx.font = '700 26px system-ui, sans-serif'
      wrapText(ctx, opt, x + 80, y + 40, bw - 96, 30, 2)
      if (v.kind === 'reveal') {
        // Who picked this option
        const who = Object.entries(v.r.picks).filter(([, c]) => c === i).map(([w]) => (QUIZ_NAMES[w] ?? w).toUpperCase())
        if (who.length) {
          ctx.globalAlpha = 1
          ctx.font = '800 18px system-ui, sans-serif'
          ctx.fillStyle = '#ffd23f'
          ctx.textAlign = 'right'
          ctx.fillText(who.join(' · '), x + bw - 12, y + bh - 10)
        }
      }
      ctx.globalAlpha = 1
    })
  }
  const paint = () => screen.redraw((ctx, W, H) => drawScreen(ctx, W, H, view))

  // ---- state changes ----
  function setPodiumColor(who: string, hex: number | null) {
    const color = hex ?? PERSONA_HEX[who]!
    if (who === 'player') {
      deskStrip.color.setHex(color)
      deskStrip.emissive.setHex(color)
      deskSpot.color.setHex(color)
      return
    }
    const p = podiums.get(who)
    if (!p) return
    p.strip.color.setHex(color)
    p.strip.emissive.setHex(color)
    p.spot.color.setHex(color)
  }

  function resetRound() {
    for (const who of [...AI, 'player']) setPodiumColor(who, null)
    for (const p of podiums.values()) {
      p.mood = 'idle'
      p.tag.visible = false
    }
    chosen = null
  }

  function setScores(next: Record<string, number>) {
    for (const k of Object.keys(scores)) scores[k] = next[k] ?? 0
  }

  function setBuzzers(live: boolean, options: string[] = []) {
    buzzersLive = live
    buzzers.forEach((b, i) => {
      b.pick.label = options[i] ? `${LETTERS[i]}: ${options[i]}` : LETTERS[i]
      b.domeMat.emissiveIntensity = live ? 0.6 : 0.15
    })
  }

  function idle(title = 'QUIZ SHOWDOWN', sub = 'Pick a topic to start the show') {
    resetRound()
    for (const p of podiums.values()) p.rise = 0
    setBuzzers(false)
    hostTalking = false
    view = { kind: 'idle', title, sub }
    paint()
    stage.flyTo(...OVERVIEW)
  }

  let lastQuestionKey = ''
  function question(q: QuizQuestionView, seconds: number, total: number) {
    const keyNow = `${q.round}:${q.question}`
    if (keyNow !== lastQuestionKey) {
      lastQuestionKey = keyNow
      resetRound()
      stage.flyTo(...OVERVIEW)
    }
    hostTalking = seconds > total - 6
    setBuzzers(seconds > 0 && chosen === null, q.options)
    view = { kind: 'question', q, seconds, total, chosen }
    paint()
  }

  /** The player hit a buzzer: light it and lock the others until the server answers. */
  function press(choice: number) {
    chosen = choice
    const b = buzzers[choice]
    if (b) b.press = 1
    setBuzzers(false)
    buzzers[choice]!.domeMat.emissiveIntensity = 1.6
    if (view.kind === 'question') {
      view = { ...view, chosen }
      paint()
    }
  }

  function reveal(r: QuizRevealView) {
    lastQuestionKey = `${r.round}:${r.question}`
    hostTalking = false
    setBuzzers(false)
    buzzers.forEach((b, i) => (b.domeMat.emissiveIntensity = i === r.correct ? 1.8 : 0.08))
    for (const who of AI) {
      const p = podiums.get(who)!
      const pick = r.picks[who]
      const right = pick === r.correct
      setPodiumColor(who, right ? GOOD : BAD)
      p.mood = right ? 'cheer' : 'sad'
      const el = p.tag.element
      el.textContent = pick === null || pick === undefined ? '—' : `${LETTERS[pick]} ${right ? '✔' : '✘'}`
      el.className = `stage-label tag-big ${right ? 'tag-done' : 'tag-bad'}`
      p.tag.visible = true
    }
    setPodiumColor('player', r.yours === r.correct && !r.late ? GOOD : BAD)
    view = { kind: 'reveal', r }
    paint()
    stage.flyTo([0, 4.7, 9.4], [0, 2.7, -2])
  }

  let confettiFx: ReturnType<typeof confetti> | null = null
  function finished(final: Record<string, number>) {
    hostTalking = false
    setBuzzers(false)
    setScores(final)
    const ranked = Object.entries(final).sort((a, b) => b[1] - a[1] || (a[0] === 'player' ? -1 : 1))
    view = { kind: 'final', ranked }
    paint()
    const best = ranked[0]?.[1] ?? 0
    const winners = ranked.filter((r) => r[1] === best).map((r) => r[0])
    resetRound()
    for (const [who, p] of podiums) {
      p.rise = winners.includes(who) ? 0.45 : 0
      p.mood = winners.includes(who) ? 'cheer' : 'idle'
      if (winners.includes(who)) setPodiumColor(who, 0xffd23f)
    }
    if (winners.includes('player')) setPodiumColor('player', 0xffd23f)
    const at: [number, number, number] = winners.includes('player') ? [0, 1.6, 3.6] : [PODIUM_X[winners[0] as Persona] ?? 0, 2.4, 0]
    if (confettiFx) scene.remove(confettiFx.points)
    confettiFx = confetti(at, 320)
    scene.add(confettiFx.points)
    stage.flyTo(...OVERVIEW)
  }

  // ---- animation ----
  const sparkPos = sparkle.geometry.getAttribute('position') as THREE.BufferAttribute
  stage.onFrame((dt, t) => {
    const calm = stage.reducedMotion
    // Scores count up on the plates.
    for (const who of Object.keys(scores)) {
      const target = scores[who]!
      if (Math.round(shown[who]!) !== target) {
        shown[who] = calm ? target : shown[who]! + Math.sign(target - shown[who]!) * Math.min(Math.abs(target - shown[who]!), dt * 18)
        if (Math.abs(shown[who]! - target) < 0.05) shown[who] = target
        if (who === 'player') playerPlate.redraw()
        else podiums.get(who)?.plate.redraw()
      }
    }
    if (!calm) {
      beams.forEach((b, i) => {
        b.rotation.z = Math.sin(t * 0.6 + i * 1.7) * 0.45
        b.rotation.x = Math.cos(t * 0.45 + i) * 0.25
      })
      ringMats.forEach((m, i) => (m.opacity = 0.55 + Math.sin(t * 2 + i) * 0.3))
      stripMats.forEach((m, i) => (m.opacity = 0.35 + Math.max(0, Math.sin(t * 3 - i * 0.6)) * 0.55))
      for (let i = 0; i < sparkPos.count; i++) {
        let y = sparkPos.getY(i) - dt * 0.25
        if (y < 0) y = 9
        sparkPos.setY(i, y)
      }
      sparkPos.needsUpdate = true
    }
    for (const [, p] of podiums) {
      p.group.position.y += (p.rise - p.group.position.y) * Math.min(1, dt * 3)
      const ud = p.person.userData
      const s = ud.scale as number
      const cheer = p.mood === 'cheer'
      const armY = cheer ? 1.3 * s : 0.85 * s
      ud.armL.position.y += (armY - ud.armL.position.y) * Math.min(1, dt * 8)
      ud.armR.position.y = ud.armL.position.y
      ud.armL.rotation.z = cheer ? 0.45 + (calm ? 0 : Math.sin(t * 10) * 0.12) : 0.12
      ud.armR.rotation.z = -ud.armL.rotation.z
      const lean = p.mood === 'sad' ? 0.18 : 0
      p.person.rotation.x += (lean - p.person.rotation.x) * Math.min(1, dt * 5)
      p.person.position.y = calm ? 0 : cheer ? Math.abs(Math.sin(t * 7)) * 0.12 : Math.sin(t * 1.6 + p.group.position.x) * 0.015
    }
    const ph = presenter.userData
    ph.head.position.y = 1.42 * ph.scale + (hostTalking && !calm ? Math.sin(t * 14) * 0.015 : 0)
    ph.armR.rotation.z = hostTalking && !calm ? -0.5 + Math.sin(t * 3) * 0.25 : -0.12
    presenter.position.x = -6.4 + (calm ? 0 : Math.sin(t * 0.4) * 0.3)
    for (const b of buzzers) {
      b.press = Math.max(0, b.press - dt * 2.5)
      b.dome.position.y = 0.09 - b.press * 0.06
    }
    if (buzzersLive && !calm) buzzers.forEach((b, i) => (b.domeMat.emissiveIntensity = 0.55 + Math.max(0, Math.sin(t * 4 - i * 0.8)) * 0.35))
    if (confettiFx && !confettiFx.update(dt)) {
      scene.remove(confettiFx.points)
      confettiFx = null
    }
  })

  return {
    idle, question, press, reveal, finished, setScores,
    focusBuzzers: () => stage.flyTo([0, 3.4, 7.6], [0, 1.2, 2.4]),
    overview: () => stage.flyTo(...OVERVIEW),
    dispose: () => stage.dispose(),
  }
}
export type Studio = ReturnType<typeof createStudio>
