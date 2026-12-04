// Midnight Mansion in 3D: a cut-away country house on a stormy night.
// Four rooms along the back (click to search), the grand hall in front with the five suspects
// (click to question) and an evidence table holding the four possible weapons (click to choose).
import { box, createStage, cyl, mat, particles, sphere, textPanel, THREE, type Pick } from './engine'
import { lookFor, person } from './people'

/** A chalk outline of a body. */
function chalk() {
  const tex = painted((ctx, S) => {
    ctx.clearRect(0, 0, S, S)
    ctx.strokeStyle = 'rgba(240,240,235,0.85)'
    ctx.lineWidth = S / 90
    ctx.lineJoin = 'round'
    ctx.beginPath()
    ctx.arc(S * 0.2, S * 0.45, S * 0.07, 0, Math.PI * 2)
    ctx.moveTo(S * 0.27, S * 0.4)
    ctx.lineTo(S * 0.42, S * 0.22); ctx.lineTo(S * 0.47, S * 0.27); ctx.lineTo(S * 0.36, S * 0.4)
    ctx.lineTo(S * 0.62, S * 0.38); ctx.lineTo(S * 0.85, S * 0.25); ctx.lineTo(S * 0.88, S * 0.31); ctx.lineTo(S * 0.68, S * 0.45)
    ctx.lineTo(S * 0.9, S * 0.6); ctx.lineTo(S * 0.86, S * 0.66); ctx.lineTo(S * 0.62, S * 0.54)
    ctx.lineTo(S * 0.38, S * 0.56); ctx.lineTo(S * 0.4, S * 0.75); ctx.lineTo(S * 0.34, S * 0.76); ctx.lineTo(S * 0.28, S * 0.52)
    ctx.closePath()
    ctx.stroke()
  })
  tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping
  return tex
}

/** A dark oil portrait: a shadowy head-and-shoulders on a dark ground. */
function portrait(bg: string) {
  const tex = painted((ctx, S) => {
    const g = ctx.createRadialGradient(S / 2, S * 0.4, S * 0.05, S / 2, S / 2, S * 0.7)
    g.addColorStop(0, '#6a5038'); g.addColorStop(1, bg)
    ctx.fillStyle = g; ctx.fillRect(0, 0, S, S)
    ctx.fillStyle = '#1a120c'; ctx.beginPath(); ctx.ellipse(S / 2, S * 0.95, S * 0.36, S * 0.32, 0, 0, Math.PI * 2); ctx.fill()
    ctx.fillStyle = '#c8a07a'; ctx.beginPath(); ctx.ellipse(S / 2, S * 0.42, S * 0.13, S * 0.17, 0, 0, Math.PI * 2); ctx.fill()
    ctx.fillStyle = '#2a1a10'; ctx.beginPath(); ctx.ellipse(S / 2, S * 0.3, S * 0.14, S * 0.08, 0, Math.PI, 0); ctx.fill()
  })
  tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping
  tex.repeat.set(1, 1)
  return tex
}

/** A repeating texture painted on a canvas: parquet, wallpaper, tiles, rugs. Nothing is downloaded. */
function painted(draw: (ctx: CanvasRenderingContext2D, S: number) => void, repeat: [number, number] = [1, 1], size = 512) {
  const c = document.createElement('canvas')
  c.width = c.height = size
  draw(c.getContext('2d')!, size)
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  tex.repeat.set(...repeat)
  tex.anisotropy = 8
  return tex
}

function grain(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, base: [number, number, number], horizontal: boolean) {
  const j = (Math.random() - 0.5) * 22
  ctx.fillStyle = `rgb(${base[0] + j},${base[1] + j * 0.8},${base[2] + j * 0.6})`
  ctx.fillRect(x, y, w, h)
  ctx.strokeStyle = 'rgba(0,0,0,0.12)'
  ctx.lineWidth = 1
  for (let k = 0; k < 5; k++) {
    ctx.beginPath()
    if (horizontal) { const yy = y + Math.random() * h; ctx.moveTo(x, yy); ctx.bezierCurveTo(x + w / 3, yy + 2, x + (2 * w) / 3, yy - 2, x + w, yy) }
    else { const xx = x + Math.random() * w; ctx.moveTo(xx, y); ctx.bezierCurveTo(xx + 2, y + h / 3, xx - 2, y + (2 * h) / 3, xx, y + h) }
    ctx.stroke()
  }
  ctx.strokeStyle = 'rgba(20,10,5,0.55)'
  ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1)
}

/** Polished floorboards: long planks with staggered joints and grain. */
const parquet = (base: [number, number, number], repeat: [number, number]) => painted((ctx, S) => {
  const rows = 8, H = S / rows
  for (let r = 0; r < rows; r++) {
    let x = -((r * 0.37) % 1) * (S / 2)
    while (x < S) {
      const w = S * (0.35 + Math.random() * 0.3)
      grain(ctx, x, r * H, w, H, base, true)
      x += w
    }
  }
  const sheen = ctx.createLinearGradient(0, 0, S, S)
  sheen.addColorStop(0, 'rgba(255,240,220,0.05)'); sheen.addColorStop(0.5, 'rgba(255,240,220,0)'); sheen.addColorStop(1, 'rgba(255,240,220,0.04)')
  ctx.fillStyle = sheen; ctx.fillRect(0, 0, S, S)
}, repeat)

/** Damask-style wallpaper: stripes with a repeating ornament. */
const wallpaper = (bg: string, fg: string, repeat: [number, number]) => painted((ctx, S) => {
  ctx.fillStyle = bg
  ctx.fillRect(0, 0, S, S)
  ctx.fillStyle = fg
  for (let i = 0; i < 4; i++) ctx.fillRect(i * (S / 4) + S / 8 - 3, 0, 6, S)
  for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) {
    const cx = i * (S / 4), cy = j * (S / 4) + ((i % 2) * S) / 8
    ctx.beginPath()
    ctx.ellipse(cx, cy, S / 22, S / 13, 0, 0, Math.PI * 2)
    ctx.moveTo(cx - S / 14, cy)
    ctx.quadraticCurveTo(cx, cy - S / 9, cx + S / 14, cy)
    ctx.quadraticCurveTo(cx, cy + S / 9, cx - S / 14, cy)
    ctx.fill()
  }
}, repeat)

const tiles = (a: string, b: string, repeat: [number, number]) => painted((ctx, S) => {
  const n = 8
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    ctx.fillStyle = (i + j) % 2 ? a : b
    ctx.fillRect((i * S) / n, (j * S) / n, S / n, S / n)
    ctx.strokeStyle = 'rgba(0,0,0,0.25)'
    ctx.strokeRect((i * S) / n, (j * S) / n, S / n, S / n)
  }
}, repeat)

/** A Persian-style rug with border, field and medallion. */
const rug = () => painted((ctx, S) => {
  ctx.fillStyle = '#5a1420'; ctx.fillRect(0, 0, S, S)
  ctx.strokeStyle = '#d9b46a'; ctx.lineWidth = S / 40; ctx.strokeRect(S * 0.04, S * 0.04, S * 0.92, S * 0.92)
  ctx.fillStyle = '#1d2a4a'; ctx.fillRect(S * 0.09, S * 0.09, S * 0.82, S * 0.82)
  ctx.fillStyle = '#7a1f2b'; ctx.fillRect(S * 0.14, S * 0.14, S * 0.72, S * 0.72)
  ctx.fillStyle = '#d9b46a'
  for (let i = 0; i < 24; i++) { const a = (i / 24) * Math.PI * 2; ctx.beginPath(); ctx.ellipse(S / 2 + Math.cos(a) * S * 0.18, S / 2 + Math.sin(a) * S * 0.18, S * 0.03, S * 0.012, a, 0, Math.PI * 2); ctx.fill() }
  ctx.fillStyle = '#1d2a4a'; ctx.beginPath(); ctx.arc(S / 2, S / 2, S * 0.12, 0, Math.PI * 2); ctx.fill()
  ctx.fillStyle = '#e8d8b0'; ctx.beginPath(); ctx.arc(S / 2, S / 2, S * 0.05, 0, Math.PI * 2); ctx.fill()
  for (const [x, y] of [[0.22, 0.22], [0.78, 0.22], [0.22, 0.78], [0.78, 0.78]]) { ctx.beginPath(); ctx.arc(S * x!, S * y!, S * 0.05, 0, Math.PI * 2); ctx.fillStyle = '#d9b46a'; ctx.fill() }
  for (let k = 0; k < 4000; k++) { ctx.fillStyle = `rgba(0,0,0,${Math.random() * 0.08})`; ctx.fillRect(Math.random() * S, Math.random() * S, 2, 2) }
})

export interface MansionData {
  suspects: { id: string; name: string; role: string }[]
  rooms: { id: string; name: string; searched: boolean }[]
  weapons: { id: string; name: string }[]
}

const ROOM_X: Record<string, number> = { study: -6.3, kitchen: -2.1, conservatory: 2.1, library: 6.3 }

export function createMansion(host: HTMLElement, data: MansionData, onPick: (p: Pick) => void, onHover?: (p: Pick | null) => void) {
  const stage = createStage(host, {
    background: 0x07060f,
    fog: [0x07060f, 18, 40],
    camera: { position: [0, 7.2, 13.2], target: [0, 1, -0.2], fov: 42 },
    glow: { color: 0xfff0d0, intensity: 0.05 },
    onPick, onHover,
  })
  const { scene } = stage

  // ---- light: cold moonlight, warm candles, lightning ----
  const ambient = new THREE.AmbientLight(0x4a4e72, 0.55)
  const sky = new THREE.HemisphereLight(0x6f7cb0, 0x2a1a12, 0.5)
  const moon = new THREE.DirectionalLight(0xa9bdff, 1.5)
  moon.position.set(-8, 14, 10)
  moon.castShadow = true
  moon.shadow.mapSize.set(2048, 2048)
  Object.assign(moon.shadow.camera, { left: -14, right: 14, top: 12, bottom: -8 })
  const lightning = new THREE.DirectionalLight(0xdfe8ff, 0)
  lightning.position.set(6, 12, 8)
  scene.add(ambient, sky, moon, lightning)

  // ---- grounds and hall floor ----
  const lawn = new THREE.Mesh(new THREE.PlaneGeometry(80, 80), mat(0x101a14, { roughness: 1 }))
  lawn.rotation.x = -Math.PI / 2
  lawn.position.y = -0.02
  lawn.receiveShadow = true
  scene.add(lawn)

  const hallFloor = new THREE.Mesh(new THREE.PlaneGeometry(17, 7), new THREE.MeshStandardMaterial({ map: parquet([120, 78, 44], [4, 1.6]), roughness: 0.42, metalness: 0.05 }))
  hallFloor.rotation.x = -Math.PI / 2
  hallFloor.position.set(0, 0.01, 2)
  hallFloor.receiveShadow = true
  scene.add(hallFloor)
  const hallRug = new THREE.Mesh(new THREE.PlaneGeometry(9, 4.2), new THREE.MeshStandardMaterial({ map: rug(), roughness: 1 }))
  hallRug.rotation.x = -Math.PI / 2
  hallRug.position.set(0, 0.02, 2.4)
  hallRug.receiveShadow = true
  scene.add(hallRug)

  // Hall side walls with tall windows, and the storm outside.
  const wallMat = new THREE.MeshStandardMaterial({ map: wallpaper('#3a1f2a', '#4d2a37', [3, 1.5]), roughness: 0.9 })
  const panelWood = mat(0x3a2416, { roughness: 0.55 })
  for (const side of [-1, 1]) {
    scene.add(box(0.25, 3.4, 7, wallMat, [side * 8.6, 1.7, 2]))
    scene.add(box(0.06, 1.0, 7, panelWood, [side * 8.45, 0.5, 2]))
    scene.add(box(0.1, 0.06, 7, mat(0x5b3a22, { roughness: 0.4 }), [side * 8.43, 1.02, 2]))
    // Two gilt-framed family portraits either side of the window.
    for (const z of [0.2, 3.8]) {
      const frame = box(0.06, 1.0, 0.8, mat(0xb08d3c, { metalness: 0.7, roughness: 0.35 }), [side * 8.44, 2.05, z])
      const art = new THREE.Mesh(new THREE.PlaneGeometry(0.66, 0.86), new THREE.MeshStandardMaterial({ map: portrait(z > 1 ? '#3b2a1a' : '#1f2a3a'), roughness: 0.8 }))
      art.position.set(side * 8.4, 2.05, z)
      art.rotation.y = -side * Math.PI / 2
      scene.add(frame, art)
    }
    const win = new THREE.Mesh(new THREE.PlaneGeometry(1.6, 2.1), new THREE.MeshStandardMaterial({ color: 0x1b2a55, emissive: 0x0d1840, emissiveIntensity: 0.8, transparent: true, opacity: 0.85 }))
    win.position.set(side * 8.45, 1.8, 2)
    win.rotation.y = -side * Math.PI / 2
    win.userData.noGlow = true
    scene.add(win)
  }
  // Grandfather clock against the left wall.
  const clockCase = new THREE.Group()
  clockCase.add(box(0.55, 2.2, 0.35, mat(0x3a2012, { roughness: 0.45 }), [0, 1.1, 0]))
  clockCase.add(box(0.62, 0.2, 0.4, mat(0x2a160c, { roughness: 0.45 }), [0, 2.3, 0]))
  const face = cyl(0.2, 0.2, 0.02, mat(0xefe4c8, { roughness: 0.6 }), [0, 1.85, 0.18])
  face.rotation.x = Math.PI / 2
  clockCase.add(face, box(0.012, 0.15, 0.01, mat(0x111111), [0, 1.9, 0.2]), box(0.1, 0.012, 0.01, mat(0x111111), [0.04, 1.85, 0.2]))
  const pendulum = new THREE.Group()
  pendulum.add(box(0.015, 0.6, 0.01, mat(0xc9a14a, { metalness: 0.9, roughness: 0.3 }), [0, -0.3, 0]), cyl(0.07, 0.07, 0.02, mat(0xc9a14a, { metalness: 0.9, roughness: 0.3 }), [0, -0.62, 0]).rotateX(Math.PI / 2))
  pendulum.position.set(0, 1.55, 0.19)
  clockCase.add(pendulum)
  clockCase.position.set(-8.1, 0, 4.6)
  clockCase.rotation.y = Math.PI / 2
  scene.add(clockCase)

  const rain = particles(stage.reducedMotion ? 0 : 1600, [40, 16, 30], 0x8fa6ff, 0.05, 0.5)
  rain.position.set(0, 0, 0)
  scene.add(rain)

  // Chandelier with flickering candles.
  const chandelier = new THREE.Group()
  chandelier.add(cyl(0.02, 0.02, 1.6, mat(0x222222), [0, 0.8, 0]))
  chandelier.add(new THREE.Mesh(new THREE.TorusGeometry(0.75, 0.04, 8, 32), mat(0xb08d3c, { metalness: 0.8, roughness: 0.3 })).rotateX(Math.PI / 2))
  const candleLights: THREE.PointLight[] = []
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2
    const c = cyl(0.04, 0.04, 0.2, mat(0xf3ead2), [Math.cos(a) * 0.75, 0.1, Math.sin(a) * 0.75])
    const flame = sphere(0.035, new THREE.MeshBasicMaterial({ color: 0xffb347 }), [Math.cos(a) * 0.75, 0.24, Math.sin(a) * 0.75])
    chandelier.add(c, flame)
  }
  const chandLight = new THREE.PointLight(0xffb066, 22, 14, 1.6)
  chandLight.position.y = 0.2
  chandLight.castShadow = true
  chandelier.add(chandLight)
  candleLights.push(chandLight)
  chandelier.position.set(0, 3.4, 2.2)
  scene.add(chandelier)

  // ---- the four rooms ----
  const roomGroups = new Map<string, THREE.Group>()
  const roomMarks = new Map<string, { ring: THREE.Mesh; tick: ReturnType<typeof stage.label> }>()
  for (const room of data.rooms) {
    const x = ROOM_X[room.id] ?? 0
    const g = new THREE.Group()
    g.position.set(x, 0, -3)
    const floorMap: Record<string, THREE.Texture> = {
      study: parquet([104, 66, 38], [1, 1]), library: parquet([82, 50, 28], [1, 1]),
      kitchen: tiles('#d8d2c2', '#2b2b2b', [1, 1]), conservatory: tiles('#8c8578', '#6e675c', [1.5, 1.5]),
    }
    g.add(box(4, 0.12, 4, new THREE.MeshStandardMaterial({ map: floorMap[room.id] ?? null, color: floorMap[room.id] ? 0xffffff : 0x444444, roughness: room.id === 'kitchen' ? 0.3 : 0.6 }), [0, 0.06, 0]))
    const papers: Record<string, [string, string]> = { study: ['#24382c', '#2e4636'], library: ['#4a1a22', '#5a222c'], kitchen: ['#d9d3c0', '#cfc8b2'] }
    const paper = papers[room.id]
    const wall = room.id === 'conservatory'
      ? mat(0x8fb5a8, { transparent: true, opacity: 0.35, roughness: 0.1 })
      : new THREE.MeshStandardMaterial({ map: wallpaper(paper![0], paper![1], [2, 1.5]), roughness: 0.9 })
    g.add(box(4, 3, 0.15, wall, [0, 1.5, -2]))
    g.add(box(0.15, 3, 4, wall, [-2, 1.5, 0]))
    g.add(box(0.15, 3, 4, wall, [2, 1.5, 0]))
    furnish(room.id, g)
    const lamp = new THREE.PointLight(room.id === 'conservatory' ? 0x9fd8ff : 0xffa14d, 6, 6, 1.8)
    lamp.position.set(0, 2.4, 0)
    g.add(lamp)
    candleLights.push(lamp)
    // Sign over the doorway.
    const sign = textPanel(2.2, 0.45, (ctx, W, H) => {
      ctx.fillStyle = '#1c1420'
      ctx.fillRect(0, 0, W, H)
      ctx.strokeStyle = '#b08d3c'
      ctx.lineWidth = 6
      ctx.strokeRect(4, 4, W - 8, H - 8)
      ctx.fillStyle = '#f3e6c4'
      ctx.font = `600 ${H * 0.5}px Georgia, serif`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(room.name.replace(/^The /, ''), W / 2, H / 2)
    })
    sign.mesh.position.set(0, 3.25, 1.9)
    g.add(sign.mesh)
    // Search marker: a slowly turning golden ring while unsearched.
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.28, 0.04, 8, 32), new THREE.MeshBasicMaterial({ color: 0xffd23f }))
    ring.position.set(0, 2.4, 1.2)
    ring.userData.noGlow = true
    g.add(ring)
    const tick = stage.label('✓ searched', 'tag tag-done')
    tick.position.set(0, 2.5, 1.2)
    g.add(tick)
    roomMarks.set(room.id, { ring, tick })
    scene.add(g)
    roomGroups.set(room.id, g)
    stage.pickable(g, { kind: 'room', id: room.id, label: room.name })
  }

  function furnish(id: string, g: THREE.Group) {
    const wood = mat(0x5b3a22, { roughness: 0.6 })
    const dark = mat(0x2b1d14, { roughness: 0.7 })
    if (id === 'study') {
      g.add(box(1.8, 0.1, 0.9, wood, [0, 0.85, -0.6]), box(0.1, 0.8, 0.8, dark, [-0.8, 0.45, -0.6]), box(0.1, 0.8, 0.8, dark, [0.8, 0.45, -0.6]))
      g.add(box(0.5, 0.06, 0.5, mat(0x7a1f2b), [0, 0.5, 0.1]), box(0.5, 0.6, 0.06, mat(0x7a1f2b), [0, 0.8, 0.35]))
      const clock = cyl(0.3, 0.3, 0.06, mat(0xd8c7a0, { metalness: 0.4 }), [1.2, 2.1, -1.9])
      clock.rotation.x = Math.PI / 2
      g.add(clock, cyl(0.06, 0.06, 0.14, mat(0xf2f2f2), [0.3, 0.97, -0.6]))
      g.add(box(1.6, 0.02, 1.2, mat(0x6a2232, { roughness: 1 }), [0, 0.13, 0.6]))
      // Where Lord Ashcombe was found: a chalk outline on the rug, and the fallen teacup.
      const outline = new THREE.Mesh(new THREE.PlaneGeometry(1.2, 0.9), new THREE.MeshBasicMaterial({ map: chalk(), transparent: true, depthWrite: false }))
      outline.rotation.x = -Math.PI / 2
      outline.position.set(0.1, 0.145, 0.75)
      outline.userData.noGlow = true
      g.add(outline)
    } else if (id === 'kitchen') {
      g.add(box(3.6, 0.9, 0.7, mat(0xd9d4c7), [0, 0.45, -1.55]), box(0.9, 0.9, 0.7, mat(0x2d2d2d, { metalness: 0.6, roughness: 0.4 }), [1.2, 0.46, -1.54]))
      g.add(box(1.4, 0.08, 0.9, wood, [-0.3, 0.8, 0.4]))
      for (const [x, z] of [[-0.9, 0.05], [0.3, 0.05], [-0.9, 0.75], [0.3, 0.75]] as const) g.add(box(0.08, 0.75, 0.08, dark, [x, 0.4, z]))
      g.add(cyl(0.2, 0.18, 0.25, mat(0x8a8f99, { metalness: 0.8, roughness: 0.3 }), [1.2, 1.05, -1.5]))
      g.add(cyl(0.08, 0.06, 0.12, mat(0xf4efe4), [-0.5, 0.9, 0.4]), cyl(0.1, 0.1, 0.01, mat(0xf4efe4), [-0.5, 0.85, 0.4]))
    } else if (id === 'conservatory') {
      const leaf = mat(0x2f7a46, { roughness: 0.8 })
      for (const [x, z, s] of [[-1.3, -1.2, 1], [1.3, -1.3, 1.2], [-1.3, 1, 0.8], [1.2, 0.9, 0.9]] as const) {
        g.add(cyl(0.22, 0.17, 0.35, mat(0x9c5b3b), [x, 0.3, z]))
        g.add(sphere(0.45 * s, leaf, [x, 0.85 * s + 0.3, z]))
      }
      g.add(box(1.4, 0.08, 0.45, wood, [0, 0.5, -0.4]))
      const fern = new THREE.Mesh(new THREE.ConeGeometry(0.3, 1.1, 8), leaf)
      fern.position.set(0, 0.7, 0.6)
      g.add(fern)
    } else if (id === 'library') {
      const colors = [0x7a1f2b, 0x1f4a7a, 0x2f6b3a, 0x8a6a2a, 0x5a2a6a]
      for (const x of [-1.2, 0, 1.2]) {
        g.add(box(1.1, 2.6, 0.35, dark, [x, 1.3, -1.75]))
        for (let shelf = 0; shelf < 4; shelf++) for (let b = 0; b < 7; b++) {
          g.add(box(0.11, 0.42, 0.25, mat(colors[(b + shelf + Math.round(x)) % colors.length]!), [x - 0.42 + b * 0.14, 0.35 + shelf * 0.6, -1.6]))
        }
      }
      g.add(box(0.8, 0.5, 0.8, mat(0x6a2232), [0.9, 0.3, 0.6]), box(0.8, 0.7, 0.2, mat(0x6a2232), [0.9, 0.7, 0.95]))
      g.add(box(1.2, 0.08, 0.6, wood, [-0.6, 0.6, 0.5]))
    }
  }

  // ---- suspects in the hall ----
  const suspectGroups = new Map<string, THREE.Group>()
  const n = data.suspects.length
  data.suspects.forEach((s, i) => {
    const f = person(lookFor(s.role, s.name))
    const a = (-0.5 + i / Math.max(1, n - 1)) * 1.9
    f.position.set(Math.sin(a) * 5.2, 0, 2.6 - Math.cos(a) * 2.2)
    f.lookAt(0, 0, 9)
    const tag = stage.label(s.name, 'tag')
    tag.position.set(0, i % 2 ? 2.3 : 2.0, 0)
    f.add(tag)
    scene.add(f)
    suspectGroups.set(s.id, f)
    stage.pickable(f, { kind: 'suspect', id: s.id, label: s.name })
  })
  const spot = new THREE.SpotLight(0xfff4e6, 0, 14, 0.3, 0.7, 1.2)
  spot.position.set(0, 7, 6)
  spot.castShadow = true
  scene.add(spot, spot.target)

  // ---- evidence table with the four weapons ----
  const table = new THREE.Group()
  table.position.set(0, 0, 4.2)
  table.add(box(3.4, 0.1, 1, mat(0x4a2c1a, { roughness: 0.5 }), [0, 0.9, 0]))
  for (const [x, z] of [[-1.55, -0.4], [1.55, -0.4], [-1.55, 0.4], [1.55, 0.4]] as const) table.add(box(0.1, 0.9, 0.1, mat(0x2b1d14), [x, 0.45, z]))
  table.add(box(3.2, 0.01, 0.85, mat(0x1d4d2e, { roughness: 1 }), [0, 0.96, 0]))
  scene.add(table)
  const weaponGroups = new Map<string, THREE.Group>()
  const brass = mat(0xc9a14a, { metalness: 0.85, roughness: 0.25 })
  const steel = mat(0xc9ced6, { metalness: 0.9, roughness: 0.2 })
  data.weapons.forEach((w, i) => {
    const g = new THREE.Group()
    const id = w.id
    if (/candle/i.test(w.name)) {
      g.add(cyl(0.12, 0.16, 0.05, brass, [0, 0.03, 0]), cyl(0.03, 0.03, 0.4, brass, [0, 0.25, 0]), cyl(0.07, 0.05, 0.05, brass, [0, 0.46, 0]))
      g.add(cyl(0.035, 0.035, 0.18, mat(0xf3ead2), [0, 0.57, 0]))
    } else if (/opener|knife/i.test(w.name)) {
      const blade = box(0.05, 0.015, 0.42, steel, [0, 0.03, 0.08])
      g.add(blade, box(0.06, 0.04, 0.16, brass, [0, 0.03, -0.2]))
      g.rotation.y = 0.6
    } else if (/tea|draught|poison/i.test(w.name)) {
      g.add(cyl(0.16, 0.16, 0.012, mat(0xf4efe4), [0, 0.01, 0]))
      g.add(cyl(0.085, 0.065, 0.12, mat(0xf4efe4), [0, 0.08, 0]))
      const handle = new THREE.Mesh(new THREE.TorusGeometry(0.04, 0.012, 6, 16), mat(0xf4efe4))
      handle.position.set(0.1, 0.09, 0)
      g.add(handle, cyl(0.075, 0.075, 0.005, mat(0x6b3d1d, { roughness: 0.2 }), [0, 0.13, 0]))
    } else {
      const stick = cyl(0.02, 0.02, 0.9, mat(0x3a2414, { roughness: 0.4 }), [0, 0.03, 0])
      stick.rotation.z = Math.PI / 2
      const hook = new THREE.Mesh(new THREE.TorusGeometry(0.08, 0.022, 8, 16, Math.PI), brass)
      hook.position.set(0.45, 0.1, 0)
      g.add(stick, hook)
    }
    g.position.set(-1.2 + i * 0.8, 0.97, 0)
    const tag = stage.label(w.name.replace(/ in the tea$/i, ''), 'tag tag-small')
    tag.position.set(0, i % 2 ? 0.95 : 0.55, 0)
    g.add(tag)
    table.add(g)
    weaponGroups.set(id, g)
    stage.pickable(g, { kind: 'weapon', id, label: w.name })
  })

  // ---- animation ----
  let talking: string | null = null
  let flashUntil = 0
  let nextFlash = 4 + Math.random() * 6
  let nowT = 0
  stage.onFrame((dt, t) => {
    nowT = t
    // Rain falls and wraps.
    const p = rain.geometry.getAttribute('position') as THREE.BufferAttribute
    for (let i = 0; i < p.count; i++) {
      let y = p.getY(i) - 14 * dt
      if (y < 0) y += 16
      p.setY(i, y)
    }
    p.needsUpdate = true
    // Candles flicker.
    candleLights.forEach((l, i) => { l.intensity = (i === 0 ? 22 : 6) * (0.88 + 0.12 * Math.sin(t * 9 + i * 3) * Math.sin(t * 13.7 + i)) })
    // Lightning now and then.
    if (!stage.reducedMotion && t > nextFlash) {
      flashUntil = t + 0.18
      nextFlash = t + 7 + Math.random() * 9
    }
    lightning.intensity = t < flashUntil ? 3.5 * Math.random() : Math.max(0, lightning.intensity - dt * 8)
    if (!stage.reducedMotion) pendulum.rotation.z = Math.sin(t * Math.PI) * 0.18
    // Unsearched rooms: turning rings.
    for (const { ring } of roomMarks.values()) ring.rotation.y += dt * 1.6
    // Suspects breathe; the one talking gestures.
    for (const [id, f] of suspectGroups) {
      const { head, armR, body } = f.userData
      const k = id.charCodeAt(1)
      body.scale.y = 1 + Math.sin(t * 1.8 + k) * 0.012
      if (id === talking && !stage.reducedMotion) {
        head.rotation.x = Math.sin(t * 7) * 0.08
        armR.rotation.x = -0.6 + Math.sin(t * 5) * 0.35
      } else {
        head.rotation.x *= 0.9
        armR.rotation.x *= 0.9
      }
    }
    // Weapons hover gently.
    for (const [, g] of weaponGroups) g.position.y = 0.97 + Math.sin(t * 2 + g.position.x) * 0.015
  })

  // ---- controller ----
  let selectedSuspect: string | null = null
  let selectedWeapon: string | null = null
  function refreshHighlight() {
    stage.setHighlight(selectedWeapon ?? selectedSuspect)
  }
  function setRooms(rooms: MansionData['rooms']) {
    for (const r of rooms) {
      const mark = roomMarks.get(r.id)
      if (!mark) continue
      mark.ring.visible = !r.searched
      mark.tick.visible = r.searched
      mark.tick.element.style.display = r.searched ? '' : 'none'
    }
  }
  setRooms(data.rooms)

  return {
    stage,
    setRooms,
    selectSuspect(id: string | null) {
      selectedSuspect = id
      const f = id ? suspectGroups.get(id) : null
      spot.intensity = f ? 9 : 0
      if (f) spot.target.position.copy(f.position)
      refreshHighlight()
    },
    selectWeapon(id: string | null) {
      selectedWeapon = id
      refreshHighlight()
    },
    talking(id: string | null) {
      talking = id
    },
    focus(where: string) {
      if (ROOM_X[where] !== undefined) return stage.flyTo([ROOM_X[where]!, 3.2, 3.2], [ROOM_X[where]!, 1, -3.2])
      const f = suspectGroups.get(where)
      if (f) return stage.flyTo([f.position.x * 0.6, 2.2, f.position.z + 4.2], [f.position.x, 1.35, f.position.z])
      if (where === 'table') return stage.flyTo([0, 3.4, 8.2], [0, 0.9, 4.2])
      return stage.flyTo([0, 7.2, 13.2], [0, 1, -0.2])
    },
    verdict(status: 'won' | 'lost', suspectId: string | undefined) {
      flashUntil = nowT + 0.4
      spot.color.set(status === 'won' ? 0x9dffbf : 0xff6b6b)
      if (suspectId) this.selectSuspect(suspectId)
      // Frame the accused right of centre: the verdict banner sits bottom-left.
      const f = suspectId ? suspectGroups.get(suspectId) : undefined
      if (f) stage.flyTo([f.position.x - 1.9, 2.5, f.position.z + 4.8], [f.position.x - 1.3, 1.35, f.position.z])
      spot.intensity = 40
      nextFlash = 0
    },
    dispose: () => stage.dispose(),
  }
}

export type Mansion = ReturnType<typeof createMansion>
