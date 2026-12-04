// A small 3D stage shared by the three games: renderer, camera moves, click picking, labels, clean-up.
// Everything is built from simple shapes in code, so no model files or textures are downloaded.
// The 3D view is decoration and a shortcut: every action it offers also exists as a normal button.
import * as THREE from 'three'
import { CSS2DObject, CSS2DRenderer } from 'three/examples/jsm/renderers/CSS2DRenderer.js'

export { THREE }

export interface Pick {
  kind: string
  id: string
  label?: string
}

export interface StageOptions {
  background?: number
  fog?: [number, number, number]
  camera: { position: [number, number, number]; target: [number, number, number]; fov?: number }
  onPick?: (pick: Pick) => void
  onHover?: (pick: Pick | null) => void
  /** Selection glow: colour and strength (default warm yellow, 0.16). Realistic scenes use less. */
  glow?: { color?: number; intensity?: number }
}

export interface Stage {
  scene: THREE.Scene
  camera: THREE.PerspectiveCamera
  renderer: THREE.WebGLRenderer
  reducedMotion: boolean
  /** Register an object (or group) the player can click. */
  pickable: (obj: THREE.Object3D, pick: Pick) => void
  unpick: (obj: THREE.Object3D) => void
  onFrame: (fn: (dt: number, t: number) => void) => () => void
  flyTo: (position: [number, number, number], target: [number, number, number], ms?: number) => Promise<void>
  label: (text: string, className?: string) => CSS2DObject
  setHighlight: (id: string | null) => void
  dispose: () => void
}

export function webglAvailable(): boolean {
  try {
    const c = document.createElement('canvas')
    return !!(window.WebGLRenderingContext && (c.getContext('webgl2') || c.getContext('webgl')))
  } catch {
    return false
  }
}

const ease = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2)

export function createStage(host: HTMLElement, opts: StageOptions): Stage {
  const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
  renderer.outputColorSpace = THREE.SRGBColorSpace
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 1.25
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFSoftShadowMap
  renderer.domElement.setAttribute('aria-hidden', 'true')
  renderer.domElement.className = 'stage-canvas'
  host.appendChild(renderer.domElement)

  const labels = new CSS2DRenderer()
  labels.domElement.className = 'stage-labels'
  host.appendChild(labels.domElement)

  const scene = new THREE.Scene()
  scene.background = new THREE.Color(opts.background ?? 0x0d0b1a)
  if (opts.fog) scene.fog = new THREE.Fog(opts.fog[0], opts.fog[1], opts.fog[2])

  const camera = new THREE.PerspectiveCamera(opts.camera.fov ?? 45, 1, 0.1, 200)
  camera.position.set(...opts.camera.position)
  const target = new THREE.Vector3(...opts.camera.target)
  camera.lookAt(target)

  let last = performance.now()
  const born = last
  const frames = new Set<(dt: number, t: number) => void>()
  const picks = new Map<THREE.Object3D, Pick>()
  const raycaster = new THREE.Raycaster()
  const pointer = new THREE.Vector2()
  let hovered: Pick | null = null
  let highlighted: string | null = null
  let flight: { from: THREE.Vector3; to: THREE.Vector3; tFrom: THREE.Vector3; tTo: THREE.Vector3; start: number; ms: number; done: () => void } | null = null
  // Gentle parallax so the scene feels alive; follows the pointer a little.
  const sway = new THREE.Vector2()
  let raf = 0

  function resize() {
    const w = host.clientWidth || 1
    const h = host.clientHeight || 1
    renderer.setSize(w, h, false)
    labels.setSize(w, h)
    camera.aspect = w / h
    camera.updateProjectionMatrix()
  }
  const ro = new ResizeObserver(resize)
  ro.observe(host)
  resize()

  function pickAt(ev: PointerEvent): Pick | null {
    const rect = renderer.domElement.getBoundingClientRect()
    pointer.set(((ev.clientX - rect.left) / rect.width) * 2 - 1, -((ev.clientY - rect.top) / rect.height) * 2 + 1)
    raycaster.setFromCamera(pointer, camera)
    const hits = raycaster.intersectObjects([...picks.keys()], true)
    for (const hit of hits) {
      let o: THREE.Object3D | null = hit.object
      while (o) {
        const p = picks.get(o)
        if (p) return p
        o = o.parent
      }
    }
    return null
  }

  function onMove(ev: PointerEvent) {
    const rect = renderer.domElement.getBoundingClientRect()
    sway.set(((ev.clientX - rect.left) / rect.width - 0.5) * 2, ((ev.clientY - rect.top) / rect.height - 0.5) * 2)
    const p = pickAt(ev)
    if (p?.id !== hovered?.id || p?.kind !== hovered?.kind) {
      hovered = p
      renderer.domElement.style.cursor = p ? 'pointer' : 'default'
      opts.onHover?.(p)
    }
  }
  let downAt: [number, number] | null = null
  const onDown = (ev: PointerEvent) => { downAt = [ev.clientX, ev.clientY] }
  function onUp(ev: PointerEvent) {
    if (!downAt || Math.hypot(ev.clientX - downAt[0], ev.clientY - downAt[1]) > 6) return
    downAt = null
    const p = pickAt(ev)
    if (p) opts.onPick?.(p)
  }
  renderer.domElement.addEventListener('pointermove', onMove)
  renderer.domElement.addEventListener('pointerdown', onDown)
  renderer.domElement.addEventListener('pointerup', onUp)

  const glow = new THREE.Color(opts.glow?.color ?? 0xffd23f)
  const glowIntensity = opts.glow?.intensity ?? 0.16
  function applyGlow(obj: THREE.Object3D, on: boolean) {
    obj.traverse((child) => {
      const mesh = child as THREE.Mesh
      const mat = mesh.material as THREE.MeshStandardMaterial | undefined
      if (!mesh.isMesh || !mat || !('emissive' in mat) || mesh.userData.noGlow) return
      if (mesh.userData.baseEmissive === undefined) {
        mesh.userData.baseEmissive = mat.emissive.getHex()
        mesh.userData.baseIntensity = mat.emissiveIntensity
      }
      if (on) {
        mat.emissive.copy(glow)
        mat.emissiveIntensity = glowIntensity
      } else {
        mat.emissive.setHex(mesh.userData.baseEmissive)
        mat.emissiveIntensity = mesh.userData.baseIntensity
      }
    })
  }

  function loop() {
    raf = requestAnimationFrame(loop)
    const now = performance.now()
    const dt = Math.min((now - last) / 1000, 0.1)
    last = now
    const t = (now - born) / 1000
    if (flight) {
      const k = Math.min(1, (performance.now() - flight.start) / flight.ms)
      const e = ease(k)
      camera.position.lerpVectors(flight.from, flight.to, e)
      target.lerpVectors(flight.tFrom, flight.tTo, e)
      if (k >= 1) {
        const done = flight.done
        flight = null
        done()
      }
    }
    for (const fn of frames) fn(dt, t)
    const look = target.clone()
    if (!reducedMotion) look.add(new THREE.Vector3(sway.x * 0.25, -sway.y * 0.12, 0))
    camera.lookAt(look)
    renderer.render(scene, camera)
    labels.render(scene, camera)
  }
  loop()

  return {
    scene, camera, renderer, reducedMotion,
    pickable(obj, pick) {
      picks.set(obj, pick)
    },
    unpick(obj) {
      picks.delete(obj)
    },
    onFrame(fn) {
      frames.add(fn)
      return () => frames.delete(fn)
    },
    flyTo(position, look, ms = 1200) {
      return new Promise((resolve) => {
        flight?.done()
        flight = {
          from: camera.position.clone(), to: new THREE.Vector3(...position),
          tFrom: target.clone(), tTo: new THREE.Vector3(...look),
          start: performance.now(), ms: reducedMotion ? 1 : ms, done: resolve,
        }
      })
    },
    label(text, className = 'tag') {
      const el = document.createElement('div')
      el.className = `stage-label ${className}`
      el.textContent = text
      return new CSS2DObject(el)
    },
    setHighlight(id) {
      if (id === highlighted) return
      for (const [obj, p] of picks) {
        if (p.id === highlighted) applyGlow(obj, false)
        if (p.id === id) applyGlow(obj, true)
      }
      highlighted = id
    },
    dispose() {
      cancelAnimationFrame(raf)
      ro.disconnect()
      renderer.domElement.removeEventListener('pointermove', onMove)
      renderer.domElement.removeEventListener('pointerdown', onDown)
      renderer.domElement.removeEventListener('pointerup', onUp)
      scene.traverse((o) => {
        const mesh = o as THREE.Mesh
        mesh.geometry?.dispose?.()
        const mats = Array.isArray(mesh.material) ? mesh.material : mesh.material ? [mesh.material] : []
        for (const m of mats) {
          for (const v of Object.values(m)) if (v instanceof THREE.Texture) v.dispose()
          m.dispose()
        }
      })
      renderer.dispose()
      renderer.domElement.remove()
      labels.domElement.remove()
    },
  }
}

// ---------------------------------------------------------------------------
// Small builders shared by the scenes
// ---------------------------------------------------------------------------
export function mat(color: number, opts: Partial<THREE.MeshStandardMaterialParameters> = {}) {
  return new THREE.MeshStandardMaterial({ color, roughness: 0.75, metalness: 0.05, ...opts })
}

export function box(w: number, h: number, d: number, material: THREE.Material, at: [number, number, number] = [0, 0, 0]) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material)
  m.position.set(...at)
  m.castShadow = true
  m.receiveShadow = true
  return m
}

export function cyl(rt: number, rb: number, h: number, material: THREE.Material, at: [number, number, number] = [0, 0, 0], seg = 24) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, seg), material)
  m.position.set(...at)
  m.castShadow = true
  m.receiveShadow = true
  return m
}

export function sphere(r: number, material: THREE.Material, at: [number, number, number] = [0, 0, 0]) {
  const m = new THREE.Mesh(new THREE.SphereGeometry(r, 24, 16), material)
  m.position.set(...at)
  m.castShadow = true
  return m
}

/** A stylised character: body, head, arms, with a colour and an optional accessory. */
export function figure(color: number, skin = 0xe0b48f, height = 1.7) {
  const g = new THREE.Group()
  const s = height / 1.7
  const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.26 * s, 0.7 * s, 6, 16), mat(color, { roughness: 0.6 }))
  body.position.y = 0.72 * s
  body.castShadow = true
  const head = sphere(0.2 * s, mat(skin, { roughness: 0.5 }), [0, 1.42 * s, 0])
  const armGeo = new THREE.CapsuleGeometry(0.07 * s, 0.5 * s, 4, 8)
  const armL = new THREE.Mesh(armGeo, mat(color, { roughness: 0.6 }))
  armL.position.set(-0.33 * s, 0.85 * s, 0)
  armL.rotation.z = 0.12
  const armR = armL.clone()
  armR.position.x = 0.33 * s
  armR.rotation.z = -0.12
  armL.castShadow = armR.castShadow = true
  const eyes = new THREE.Group()
  for (const x of [-0.07, 0.07]) eyes.add(sphere(0.025 * s, mat(0x111111, { roughness: 0.3 }), [x * s, 1.45 * s, 0.18 * s]))
  g.add(body, head, armL, armR, eyes)
  g.userData = { head, armL, armR, body, scale: s }
  return g
}

/** Text drawn onto a canvas texture, for screens, signs and score cards. */
export function textPanel(
  w: number, h: number,
  draw: (ctx: CanvasRenderingContext2D, W: number, H: number) => void,
  px = 512,
) {
  const canvas = document.createElement('canvas')
  canvas.width = px
  canvas.height = Math.round((px * h) / w)
  const ctx = canvas.getContext('2d')!
  const tex = new THREE.CanvasTexture(canvas)
  tex.colorSpace = THREE.SRGBColorSpace
  tex.anisotropy = 4
  const material = new THREE.MeshBasicMaterial({ map: tex, toneMapped: false, transparent: true })
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(w, h), material)
  mesh.userData.noGlow = true
  const redraw = (fn = draw) => {
    ctx.clearRect(0, 0, canvas.width, canvas.height)
    fn(ctx, canvas.width, canvas.height)
    tex.needsUpdate = true
  }
  redraw()
  return { mesh, redraw }
}

/** Word-wrap text into a canvas box; returns the y after the last line. */
export function wrapText(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, maxW: number, lineH: number, maxLines = 6) {
  const words = text.split(/\s+/)
  let line = ''
  let lines = 0
  for (const word of words) {
    const test = line ? `${line} ${word}` : word
    if (ctx.measureText(test).width > maxW && line) {
      ctx.fillText(line, x, y)
      y += lineH
      line = word
      if (++lines >= maxLines - 1) break
    } else {
      line = test
    }
  }
  if (line) {
    ctx.fillText(line, x, y)
    y += lineH
  }
  return y
}

/** Falling particles (rain, steam, confetti). */
export function particles(count: number, area: [number, number, number], color: number, size = 0.04, opacity = 0.6) {
  const geo = new THREE.BufferGeometry()
  const pos = new Float32Array(count * 3)
  for (let i = 0; i < count; i++) {
    pos[i * 3] = (Math.random() - 0.5) * area[0]
    pos[i * 3 + 1] = Math.random() * area[1]
    pos[i * 3 + 2] = (Math.random() - 0.5) * area[2]
  }
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  const points = new THREE.Points(geo, new THREE.PointsMaterial({ color, size, transparent: true, opacity, depthWrite: false }))
  return points
}

/** Confetti burst helper: returns an update function and the Points object. */
export function confetti(at: [number, number, number], count = 260) {
  const geo = new THREE.BufferGeometry()
  const pos = new Float32Array(count * 3)
  const col = new Float32Array(count * 3)
  const vel: THREE.Vector3[] = []
  const palette = [0xff4fa3, 0x3ee6ff, 0xffd23f, 0x4dff9a, 0xffffff].map((c) => new THREE.Color(c))
  for (let i = 0; i < count; i++) {
    pos.set(at, i * 3)
    const c = palette[i % palette.length]!
    col.set([c.r, c.g, c.b], i * 3)
    vel.push(new THREE.Vector3((Math.random() - 0.5) * 4, 3 + Math.random() * 4, (Math.random() - 0.5) * 4))
  }
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  geo.setAttribute('color', new THREE.BufferAttribute(col, 3))
  const points = new THREE.Points(geo, new THREE.PointsMaterial({ size: 0.09, vertexColors: true, transparent: true, depthWrite: false }))
  let life = 0
  const update = (dt: number) => {
    life += dt
    const p = geo.getAttribute('position') as THREE.BufferAttribute
    for (let i = 0; i < count; i++) {
      const v = vel[i]!
      v.y -= 6 * dt
      p.setXYZ(i, p.getX(i) + v.x * dt, Math.max(0, p.getY(i) + v.y * dt), p.getZ(i) + v.z * dt)
    }
    p.needsUpdate = true
    ;(points.material as THREE.PointsMaterial).opacity = Math.max(0, 1 - life / 3.5)
    return life < 3.5
  }
  return { points, update }
}
