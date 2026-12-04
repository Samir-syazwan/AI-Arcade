// The lobby in 3D: a neon arcade hall with one cabinet per game. Each cabinet plays an attract
// screen drawn in code; clicking a cabinet (or the Play button under it) opens that game.
import { box, createStage, cyl, mat, particles, sphere, textPanel, THREE, type Pick } from './engine'

export interface CabinetInfo { id: string; title: string; tagline: string; rules: string }

const THEME: Record<string, { body: number; trim: number; screen: [string, string] }> = {
  mystery: { body: 0x1b1638, trim: 0x9b7bff, screen: ['#0b0a24', '#2a1d52'] },
  kitchen: { body: 0x2a1410, trim: 0xff8a3d, screen: ['#2a0f08', '#5a2410'] },
  quiz: { body: 0x0f1d33, trim: 0x3ee6ff, screen: ['#081430', '#14306a'] },
}

function drawArt(ctx: CanvasRenderingContext2D, W: number, H: number, id: string, t: number) {
  const th = THEME[id]!
  const g = ctx.createLinearGradient(0, 0, 0, H)
  g.addColorStop(0, th.screen[1])
  g.addColorStop(1, th.screen[0])
  ctx.fillStyle = g
  ctx.fillRect(0, 0, W, H)
  ctx.save()
  if (id === 'mystery') {
    ctx.fillStyle = '#f3efd0'
    ctx.beginPath()
    ctx.arc(W * 0.72, H * 0.24, 34, 0, Math.PI * 2)
    ctx.fill()
    ctx.fillStyle = '#05040c'
    ctx.beginPath()
    ctx.moveTo(W * 0.12, H * 0.72)
    ctx.lineTo(W * 0.12, H * 0.46)
    ctx.lineTo(W * 0.3, H * 0.32)
    ctx.lineTo(W * 0.48, H * 0.46)
    ctx.lineTo(W * 0.62, H * 0.38)
    ctx.lineTo(W * 0.88, H * 0.5)
    ctx.lineTo(W * 0.88, H * 0.72)
    ctx.fill()
    // One window lit, flickering
    ctx.fillStyle = Math.sin(t * 7) > -0.6 ? '#ffd27a' : '#5a4320'
    ctx.fillRect(W * 0.26, H * 0.5, 18, 22)
    ctx.fillStyle = '#ffd27a'
    ctx.fillRect(W * 0.7, H * 0.56, 16, 18)
    if (Math.sin(t * 1.3) > 0.97) {
      ctx.fillStyle = 'rgba(220,230,255,0.5)'
      ctx.fillRect(0, 0, W, H)
    }
  } else if (id === 'kitchen') {
    // A pan with dancing flames
    for (let i = 0; i < 7; i++) {
      const x = W * 0.3 + i * (W * 0.4) / 6
      const h = 40 + Math.sin(t * 9 + i * 1.7) * 14
      ctx.fillStyle = i % 2 ? '#ffb13d' : '#ff5a2a'
      ctx.beginPath()
      ctx.moveTo(x - 14, H * 0.66)
      ctx.quadraticCurveTo(x, H * 0.66 - h * 1.6, x + 14, H * 0.66)
      ctx.fill()
    }
    ctx.fillStyle = '#222'
    ctx.beginPath()
    ctx.ellipse(W * 0.5, H * 0.52, W * 0.26, 22, 0, 0, Math.PI * 2)
    ctx.fill()
    ctx.fillRect(W * 0.74, H * 0.5, W * 0.18, 10)
    const foods = ['#ffd23f', '#3fdc8a', '#ff4f6d', '#ffffff']
    foods.forEach((c, i) => {
      ctx.fillStyle = c
      ctx.beginPath()
      ctx.arc(W * 0.38 + i * 34, H * 0.5 - Math.abs(Math.sin(t * 4 + i)) * 46, 10, 0, Math.PI * 2)
      ctx.fill()
    })
  } else {
    // Four buzzers and a big question mark
    ctx.fillStyle = '#ffffff'
    ctx.font = `900 ${H * 0.4}px system-ui, sans-serif`
    ctx.textAlign = 'center'
    ctx.shadowColor = '#3ee6ff'
    ctx.shadowBlur = 24
    ctx.fillText('?', W / 2, H * 0.52 + Math.sin(t * 3) * 6)
    ctx.shadowBlur = 0
    ;['#ff4f6d', '#3ea8ff', '#ffc53f', '#3fdc8a'].forEach((c, i) => {
      const on = Math.floor(t * 3) % 4 === i
      ctx.fillStyle = c
      ctx.globalAlpha = on ? 1 : 0.45
      ctx.beginPath()
      ctx.arc(W * 0.2 + i * W * 0.2, H * 0.66, on ? 22 : 18, Math.PI, 0)
      ctx.fill()
    })
    ctx.globalAlpha = 1
  }
  ctx.restore()
  // Scanlines and the blinking prompt
  ctx.fillStyle = 'rgba(0,0,0,0.18)'
  for (let y = 0; y < H; y += 4) ctx.fillRect(0, y, W, 2)
  ctx.textAlign = 'center'
  if (Math.floor(t * 2) % 2 === 0) {
    ctx.fillStyle = '#ffd23f'
    ctx.font = `800 ${H * 0.075}px ui-monospace, monospace`
    ctx.fillText('CLICK TO PLAY', W / 2, H * 0.9)
  }
}

export function createLobby(host: HTMLElement, games: CabinetInfo[], onPick: (p: Pick) => void, onHover?: (p: Pick | null) => void) {
  let hovered: string | null = null
  const stage = createStage(host, {
    background: 0x07051a,
    fog: [0x07051a, 14, 30],
    camera: { position: [0, 2.5, 6.4], target: [0, 1.75, 0], fov: 50 },
    onPick, onHover: (p) => {
      hovered = p?.id ?? null // lit from above in onFrame; no colour tint on the cabinet itself
      onHover?.(p)
    },
  })
  const { scene } = stage
  scene.add(new THREE.AmbientLight(0x7a6ac8, 1.0))
  const key = new THREE.DirectionalLight(0xffffff, 0.8)
  key.position.set(2, 9, 7)
  key.castShadow = true
  key.shadow.mapSize.set(1024, 1024)
  Object.assign(key.shadow.camera, { left: -8, right: 8, top: 8, bottom: -3 })
  scene.add(key)

  // ---- the hall: patterned carpet, back wall with neon sign, ceiling lights ----
  const carpetCanvas = document.createElement('canvas')
  carpetCanvas.width = carpetCanvas.height = 256
  const cc = carpetCanvas.getContext('2d')!
  cc.fillStyle = '#140f2e'
  cc.fillRect(0, 0, 256, 256)
  const shapes = ['#ff4fa3', '#3ee6ff', '#ffd23f', '#7b5bff']
  for (let i = 0; i < 40; i++) {
    cc.strokeStyle = shapes[i % 4]!
    cc.lineWidth = 2
    cc.globalAlpha = 0.45
    const x = (i * 97) % 256
    const y = (i * 53) % 256
    cc.beginPath()
    if (i % 3 === 0) cc.arc(x, y, 8, 0, Math.PI * 2)
    else if (i % 3 === 1) cc.strokeRect(x, y, 12, 12)
    else { cc.moveTo(x, y); cc.lineTo(x + 14, y + 6); cc.lineTo(x + 2, y + 14) }
    cc.stroke()
  }
  const carpetTex = new THREE.CanvasTexture(carpetCanvas)
  carpetTex.wrapS = carpetTex.wrapT = THREE.RepeatWrapping
  carpetTex.repeat.set(6, 4)
  carpetTex.colorSpace = THREE.SRGBColorSpace
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(40, 30), new THREE.MeshStandardMaterial({ map: carpetTex, roughness: 0.95 }))
  floor.rotation.x = -Math.PI / 2
  floor.receiveShadow = true
  scene.add(floor)
  scene.add(box(40, 9, 0.3, mat(0x0d0a22, { roughness: 0.9 }), [0, 4.5, -3.2]))
  const sign = textPanel(6.4, 1.1, (ctx, W, H) => {
    ctx.textAlign = 'center'
    ctx.font = `900 ${H * 0.62}px system-ui, sans-serif`
    ctx.shadowColor = '#ff4fa3'
    ctx.shadowBlur = 26
    ctx.fillStyle = '#ffe1f1'
    ctx.fillText('AI ARCADE', W / 2, H * 0.72)
  }, 1024)
  sign.mesh.position.set(0, 4.3, -3.0)
  scene.add(sign.mesh)
  const signLight = new THREE.PointLight(0xff4fa3, 8, 10)
  signLight.position.set(0, 4.2, -2.2)
  scene.add(signLight)
  const tubes: THREE.MeshBasicMaterial[] = []
  for (const [x, c] of [[-7.5, 0x3ee6ff], [7.5, 0xff4fa3]] as const) {
    const m = new THREE.MeshBasicMaterial({ color: c })
    tubes.push(m)
    const tube = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 6, 8), m)
    tube.position.set(x, 3.6, -3.0)
    scene.add(tube)
  }
  const dust = particles(220, [20, 7, 10], 0xb9a8ff, 0.03, 0.35)
  scene.add(dust)

  // ---- the cabinets ----
  interface Cabinet {
    group: THREE.Group; screen: ReturnType<typeof textPanel>; marquee: THREE.MeshBasicMaterial; spot: THREE.SpotLight
    overhead: THREE.SpotLight; beam: THREE.MeshBasicMaterial; pool: THREE.MeshBasicMaterial; info: ReturnType<typeof stage.label>
    id: string; lift: number
  }
  const cabinets: Cabinet[] = []
  const xs = [-2.6, 0, 2.6]
  games.forEach((game, i) => {
    const th = THEME[game.id] ?? THEME.quiz!
    const g = new THREE.Group()
    g.position.set(xs[i] ?? 0, 0, 0)
    g.rotation.y = (i - 1) * -0.18
    const body = mat(th.body, { roughness: 0.55, metalness: 0.2 })
    const trim = new THREE.MeshStandardMaterial({ color: th.trim, emissive: th.trim, emissiveIntensity: 0.9 })
    // Body: base, slanted control deck, screen housing, top box.
    g.add(box(1.5, 1.0, 1.1, body, [0, 0.5, 0]))
    const deck = box(1.5, 0.12, 0.6, body, [0, 1.1, 0.3])
    deck.rotation.x = 0.25
    g.add(deck)
    g.add(box(1.5, 1.5, 0.75, body, [0, 1.95, -0.18]))
    g.add(box(1.6, 0.42, 0.9, body, [0, 2.92, -0.1]))
    for (const x of [-0.78, 0.78]) {
      const edge = box(0.04, 2.9, 0.04, trim, [x, 1.5, 0.56])
      edge.userData.noGlow = true
      g.add(edge)
    }
    // Screen (slightly tilted back) and the marquee.
    const screen = textPanel(1.34, 1.04, (ctx, W, H) => drawArt(ctx, W, H, game.id, 0), 384)
    screen.mesh.position.set(0, 1.98, 0.205)
    screen.mesh.rotation.x = -0.08
    g.add(screen.mesh)
    const marquee = textPanel(1.5, 0.36, (ctx, W, H) => {
      ctx.fillStyle = '#' + th.trim.toString(16).padStart(6, '0')
      ctx.fillRect(0, 0, W, H)
      ctx.fillStyle = '#0b0918'
      ctx.textAlign = 'center'
      let size = H * 0.5
      ctx.font = `900 ${size}px system-ui, sans-serif`
      const text = game.title.toUpperCase()
      while (ctx.measureText(text).width > W * 0.9 && size > 10) ctx.font = `900 ${(size -= 2)}px system-ui, sans-serif`
      ctx.fillText(text, W / 2, H / 2 + size * 0.36)
    }, 512)
    marquee.mesh.position.set(0, 2.92, 0.36)
    g.add(marquee.mesh)
    // Controls: joystick and three buttons.
    const stick = new THREE.Group()
    stick.add(cyl(0.025, 0.025, 0.2, mat(0x222222, { metalness: 0.6 }), [0, 0.1, 0]), sphere(0.06, mat(0xff4f6d, { roughness: 0.3 }), [0, 0.22, 0]))
    stick.position.set(-0.35, 1.17, 0.3)
    g.add(stick)
    ;[0xffd23f, 0x3ee6ff, 0x3fdc8a].forEach((c, k) => g.add(cyl(0.06, 0.06, 0.05, mat(c, { emissive: c, emissiveIntensity: 0.4 }), [0.12 + k * 0.18, 1.18, 0.32 - k * 0.02])))
    scene.add(g)
    const spot = new THREE.SpotLight(th.trim, 10, 10, 0.42, 0.6, 1.2)
    spot.position.set((xs[i] ?? 0) * 1.05, 6.5, 3)
    spot.target.position.set(xs[i] ?? 0, 1.2, 0)
    scene.add(spot, spot.target)
    // Hover light: a white spotlight straight down from the ceiling, its visible beam and the pool
    // of light on the carpet. All three fade in while the pointer is on the cabinet.
    const x = xs[i] ?? 0
    const overhead = new THREE.SpotLight(0xfff4e0, 0, 12, 0.36, 0.45, 1.1)
    overhead.position.set(x, 7.5, 0.4)
    overhead.target.position.set(x, 0, 0.2)
    overhead.castShadow = true
    overhead.shadow.mapSize.set(512, 512)
    scene.add(overhead, overhead.target)
    const beamMat = new THREE.MeshBasicMaterial({
      color: 0xfff1d6, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
    })
    const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 1.25, 7.4, 32, 1, true), beamMat)
    beam.position.set(x, 3.7, 0.25)
    scene.add(beam)
    const poolMat = new THREE.MeshBasicMaterial({ color: 0xfff1d6, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending })
    const pool = new THREE.Mesh(new THREE.CircleGeometry(1.25, 48), poolMat)
    pool.rotation.x = -Math.PI / 2
    pool.position.set(x, 0.01, 0.25)
    scene.add(pool)
    // What the game is, shown above the cabinet while it is hovered.
    const info = stage.label('', 'cab-info')
    const card = document.createElement('div')
    card.className = 'cab-info-card'
    const h = document.createElement('strong')
    h.textContent = game.title
    const tag = document.createElement('span')
    tag.className = 'cab-tagline'
    tag.textContent = game.tagline
    const rules = document.createElement('span')
    rules.className = 'cab-rules'
    rules.textContent = game.rules
    const cta = document.createElement('span')
    cta.className = 'cab-cta'
    cta.textContent = '▶ Click to play'
    card.append(h, tag, rules, cta)
    info.element.append(card)
    info.position.set(0, 3.25, 0)
    info.visible = false
    g.add(info)
    stage.pickable(g, { kind: 'cabinet', id: game.id, label: game.title })
    cabinets.push({ group: g, screen, marquee: marquee.mesh.material as THREE.MeshBasicMaterial, spot, overhead,
      beam: beamMat, pool: poolMat, info, id: game.id, lift: 0 })
  })

  let lastPaint = 0
  stage.onFrame((dt, t) => {
    const calm = stage.reducedMotion
    // Attract screens repaint about 12 times a second (enough for the loops, cheap on the GPU).
    if (t - lastPaint > 1 / 12) {
      lastPaint = t
      for (const c of cabinets) c.screen.redraw((ctx, W, H) => drawArt(ctx, W, H, c.id, calm ? 0 : t))
    }
    for (const c of cabinets) {
      const target = hovered === c.id ? 1 : 0
      c.lift += (target - c.lift) * Math.min(1, dt * 8)
      c.group.position.y = c.lift * 0.08
      c.spot.intensity = 10 - c.lift * 4
      c.overhead.intensity = c.lift * 70
      c.beam.opacity = c.lift * 0.11
      c.pool.opacity = c.lift * 0.22
      c.info.visible = c.lift > 0.15
      c.info.element.style.opacity = String(Math.min(1, c.lift * 1.4))
      c.marquee.color.setScalar(0.75 + c.lift * 0.25 + (calm ? 0 : Math.sin(t * 3 + c.group.position.x) * 0.05))
    }
    if (!calm) {
      tubes.forEach((m, i) => m.color.setHSL((t * 0.05 + i * 0.5) % 1, 0.9, 0.6))
      signLight.intensity = 7 + Math.sin(t * 2) * 1.5
      const p = dust.geometry.getAttribute('position') as THREE.BufferAttribute
      for (let i = 0; i < p.count; i++) p.setY(i, (p.getY(i) + dt * 0.08) % 7)
      p.needsUpdate = true
    }
  })

  return {
    hover(id: string | null) {
      hovered = id
    },
    focus(id: string) {
      const i = games.findIndex((g) => g.id === id)
      if (i >= 0) return stage.flyTo([(xs[i] ?? 0) * 0.9, 2.3, 3.2], [xs[i] ?? 0, 1.9, 0], 700)
      return Promise.resolve()
    },
    dispose: () => stage.dispose(),
  }
}
export type Lobby = ReturnType<typeof createLobby>
