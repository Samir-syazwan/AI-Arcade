// Fridge Wars in 3D: a bistro kitchen. Open the fridge and click ingredients to put them on the
// counter, click the allergy magnets on the fridge door, then watch the crew work: the inspector
// checks the pantry, the chef cooks at the stove, the critic raises a score card.
import { box, confetti, createStage, cyl, figure, mat, particles, sphere, textPanel, THREE, type Pick } from './engine'

export const PANTRY = [
  'eggs', 'rice', 'spinach', 'tomato', 'cheese', 'chicken', 'onion', 'garlic',
  'carrot', 'mushroom', 'pasta', 'bell pepper', 'milk', 'tofu', 'bread', 'potato',
] as const
export const ALLERGIES = ['dairy', 'egg', 'peanut', 'tree nut', 'gluten', 'fish', 'shellfish', 'soy', 'sesame', 'mustard'] as const

export type KitchenStage = 'idle' | 'queued' | 'inspecting' | 'cooking' | 'judging' | 'served' | 'refused' | 'failed'

/** A recognisable little model for each pantry item; anything else becomes a labelled jar. */
function ingredientModel(name: string): THREE.Group {
  const g = new THREE.Group()
  const n = name.toLowerCase()
  const add = (...m: THREE.Object3D[]) => g.add(...m)
  if (/egg/.test(n)) {
    for (const [x, z] of [[-0.07, 0], [0.07, 0], [0, 0.09]] as const) {
      const e = sphere(0.06, mat(0xf6efe0, { roughness: 0.4 }), [x, 0.07, z])
      e.scale.y = 1.3
      add(e)
    }
  } else if (/rice/.test(n)) {
    add(cyl(0.11, 0.13, 0.26, mat(0xe8dcc0, { roughness: 1 }), [0, 0.13, 0]))
    add(cyl(0.05, 0.11, 0.06, mat(0xd8c8a0, { roughness: 1 }), [0, 0.29, 0]))
  } else if (/spinach|lettuce|kale|herb/.test(n)) {
    for (let i = 0; i < 5; i++) {
      const leaf = sphere(0.08, mat(0x2f8a3e, { roughness: 0.7 }), [Math.cos(i) * 0.06, 0.05 + i * 0.015, Math.sin(i) * 0.06])
      leaf.scale.set(1.3, 0.3, 0.8)
      add(leaf)
    }
  } else if (/tomato/.test(n)) {
    add(sphere(0.1, mat(0xd9302b, { roughness: 0.35 }), [0, 0.1, 0]))
    add(cyl(0.02, 0.02, 0.04, mat(0x2f7a2e), [0, 0.21, 0]))
  } else if (/cheese/.test(n)) {
    const wedge = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.16, 0.12, 3, 1), mat(0xf2c94c, { roughness: 0.5 }))
    wedge.position.y = 0.06
    wedge.castShadow = true
    add(wedge)
  } else if (/chicken|meat|beef|pork/.test(n)) {
    const leg = new THREE.Mesh(new THREE.CapsuleGeometry(0.07, 0.14, 4, 10), mat(0xd9a066, { roughness: 0.6 }))
    leg.rotation.z = Math.PI / 2.4
    leg.position.y = 0.09
    add(leg, cyl(0.015, 0.015, 0.1, mat(0xf5efe6), [0.12, 0.15, 0]))
  } else if (/onion|garlic/.test(n)) {
    const big = /onion/.test(n)
    add(sphere(big ? 0.09 : 0.06, mat(big ? 0xb26a9a : 0xf1ece1, { roughness: 0.5 }), [0, big ? 0.09 : 0.06, 0]))
    const tip = new THREE.Mesh(new THREE.ConeGeometry(0.025, 0.07, 8), mat(0xc9b38a))
    tip.position.y = big ? 0.2 : 0.14
    add(tip)
  } else if (/carrot/.test(n)) {
    const c = new THREE.Mesh(new THREE.ConeGeometry(0.045, 0.3, 12), mat(0xf07a1f, { roughness: 0.5 }))
    c.rotation.z = Math.PI / 2
    c.position.y = 0.05
    c.castShadow = true
    add(c)
  } else if (/mushroom/.test(n)) {
    add(cyl(0.03, 0.035, 0.09, mat(0xf0e6d6), [0, 0.045, 0]))
    const cap = sphere(0.08, mat(0x9a6b4a, { roughness: 0.6 }), [0, 0.1, 0])
    cap.scale.y = 0.55
    add(cap)
  } else if (/pasta|noodle|spaghetti/.test(n)) {
    add(box(0.22, 0.3, 0.07, mat(0x2a5bd7), [0, 0.15, 0]))
    add(box(0.12, 0.18, 0.072, mat(0xf2d27a), [0, 0.14, 0]))
  } else if (/pepper|capsicum|chili/.test(n)) {
    add(sphere(0.09, mat(0x2f9a3e, { roughness: 0.3 }), [0, 0.09, 0]))
    add(cyl(0.015, 0.02, 0.05, mat(0x2a5a1e), [0, 0.19, 0]))
  } else if (/milk|cream|yog/.test(n)) {
    add(box(0.12, 0.26, 0.12, mat(0xf7f7f7, { roughness: 0.4 }), [0, 0.13, 0]))
    add(box(0.122, 0.08, 0.122, mat(0x3a7bd5), [0, 0.18, 0]))
  } else if (/tofu/.test(n)) {
    add(box(0.16, 0.1, 0.16, mat(0xf3eedd, { roughness: 0.7 }), [0, 0.05, 0]))
  } else if (/bread|toast|bun/.test(n)) {
    const loaf = new THREE.Mesh(new THREE.CapsuleGeometry(0.08, 0.18, 4, 10), mat(0xc2843f, { roughness: 0.8 }))
    loaf.rotation.z = Math.PI / 2
    loaf.position.y = 0.08
    loaf.castShadow = true
    add(loaf)
  } else if (/potato/.test(n)) {
    const p = sphere(0.09, mat(0xb08350, { roughness: 0.9 }), [0, 0.07, 0])
    p.scale.set(1.3, 0.8, 1)
    add(p)
  } else {
    // A jar with a coloured lid, tinted from the name so each custom item looks different.
    let h = 0
    for (const ch of n) h = (h * 31 + ch.charCodeAt(0)) >>> 0
    const color = new THREE.Color().setHSL((h % 360) / 360, 0.55, 0.55)
    add(cyl(0.08, 0.08, 0.2, new THREE.MeshStandardMaterial({ color: 0xdfe8ea, transparent: true, opacity: 0.55, roughness: 0.1 }), [0, 0.1, 0]))
    add(cyl(0.06, 0.06, 0.14, mat(color.getHex()), [0, 0.08, 0]))
    add(cyl(0.085, 0.085, 0.04, mat(0x333333), [0, 0.22, 0]))
  }
  return g
}

export function createKitchen(host: HTMLElement, onPick: (p: Pick) => void, onHover?: (p: Pick | null) => void) {
  const stage = createStage(host, {
    background: 0x1a1420,
    camera: { position: [0, 4.4, 9], target: [0, 1.3, 0], fov: 42 },
    onPick, onHover,
  })
  const { scene } = stage

  // ---- light ----
  scene.add(new THREE.HemisphereLight(0xfff4e0, 0x3a2a40, 0.9))
  const sun = new THREE.DirectionalLight(0xfff0d8, 1.4)
  sun.position.set(4, 9, 6)
  sun.castShadow = true
  sun.shadow.mapSize.set(2048, 2048)
  Object.assign(sun.shadow.camera, { left: -8, right: 8, top: 7, bottom: -4 })
  scene.add(sun)
  const pendant = new THREE.PointLight(0xffd59a, 10, 8, 1.6)
  pendant.position.set(0, 3.2, 0.4)
  scene.add(pendant)

  // ---- room ----
  const tiles = textPanel(1, 1, (ctx, W, H) => {
    ctx.fillStyle = '#e9e4da'
    ctx.fillRect(0, 0, W, H)
    ctx.strokeStyle = '#c9c1b2'
    ctx.lineWidth = 3
    for (let i = 0; i <= 8; i++) {
      ctx.beginPath(); ctx.moveTo((i * W) / 8, 0); ctx.lineTo((i * W) / 8, H); ctx.stroke()
      ctx.beginPath(); ctx.moveTo(0, (i * H) / 8); ctx.lineTo(W, (i * H) / 8); ctx.stroke()
    }
  }, 256)
  const tileTex = (tiles.mesh.material as THREE.MeshBasicMaterial).map!
  tileTex.wrapS = tileTex.wrapT = THREE.RepeatWrapping
  tileTex.repeat.set(4, 2)
  const backWall = new THREE.Mesh(new THREE.PlaneGeometry(16, 6), new THREE.MeshStandardMaterial({ map: tileTex, roughness: 0.4 }))
  backWall.position.set(0, 3, -1.6)
  backWall.receiveShadow = true
  const floorTex = tileTex.clone()
  floorTex.repeat.set(8, 5)
  floorTex.needsUpdate = true
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(16, 10), new THREE.MeshStandardMaterial({ map: floorTex, color: 0x8a6f5a, roughness: 0.6 }))
  floor.rotation.x = -Math.PI / 2
  floor.receiveShadow = true
  scene.add(backWall, floor)
  // Window with a sunny sky.
  const win = new THREE.Mesh(new THREE.PlaneGeometry(2.4, 1.4), new THREE.MeshBasicMaterial({ color: 0x9ed8ff }))
  win.position.set(0.6, 3.1, -1.58)
  win.userData.noGlow = true
  scene.add(win, box(2.6, 0.08, 0.1, mat(0xf4f1ea), [0.6, 2.36, -1.55]), box(0.08, 1.5, 0.08, mat(0xf4f1ea), [0.6, 3.1, -1.55]))

  // Counter, cutting board and the stove.
  const counterMat = mat(0x3b4a5c, { roughness: 0.6 })
  const topMat = mat(0xf2efe8, { roughness: 0.25, metalness: 0.05 })
  scene.add(box(5.6, 0.95, 1.1, counterMat, [0.4, 0.475, -0.9]), box(5.8, 0.06, 1.2, topMat, [0.4, 0.98, -0.9]))
  const boardMesh = box(2.2, 0.05, 0.8, mat(0xb78a5a, { roughness: 0.7 }), [-0.6, 1.035, -0.85])
  scene.add(boardMesh)
  const stoveTop = box(1.2, 0.04, 0.9, mat(0x1f1f22, { metalness: 0.5, roughness: 0.3 }), [2.3, 1.03, -0.9])
  const pan = new THREE.Group()
  pan.add(cyl(0.38, 0.32, 0.1, mat(0x2b2b2f, { metalness: 0.7, roughness: 0.35 }), [0, 0.06, 0]))
  pan.add(box(0.6, 0.04, 0.07, mat(0x111111), [0.6, 0.09, 0]))
  pan.position.set(2.3, 1.05, -0.9)
  const flames = new THREE.Group()
  for (let i = 0; i < 10; i++) {
    const f = new THREE.Mesh(new THREE.ConeGeometry(0.05, 0.16, 6), new THREE.MeshBasicMaterial({ color: i % 2 ? 0x3ec8ff : 0xffa63e, transparent: true, opacity: 0.9 }))
    const a = (i / 10) * Math.PI * 2
    f.position.set(Math.cos(a) * 0.28, 0.06, Math.sin(a) * 0.28)
    f.userData.noGlow = true
    flames.add(f)
  }
  flames.position.set(2.3, 1.02, -0.9)
  flames.visible = false
  const stoveLight = new THREE.PointLight(0xff9a3e, 0, 3, 1.5)
  stoveLight.position.set(2.3, 1.3, -0.6)
  const steam = particles(stage.reducedMotion ? 0 : 160, [0.6, 1.4, 0.6], 0xffffff, 0.08, 0.35)
  steam.position.set(2.3, 1.15, -0.9)
  steam.visible = false
  scene.add(stoveTop, pan, flames, stoveLight, steam)
  const stoveGroup = new THREE.Group()
  stoveGroup.add(new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.4, 1), new THREE.MeshBasicMaterial({ visible: false })))
  stoveGroup.position.set(2.3, 1.2, -0.9)
  scene.add(stoveGroup)
  stage.pickable(stoveGroup, { kind: 'stove', id: 'stove', label: 'Start cooking' })

  // Bin for rejected items.
  const bin = cyl(0.32, 0.27, 0.75, mat(0x56606b, { metalness: 0.6, roughness: 0.4 }), [3.7, 0.38, 0.2])
  scene.add(bin)

  // ---- the fridge ----
  const fridge = new THREE.Group()
  fridge.position.set(-3.9, 0, -0.7)
  const white = mat(0xeef2f4, { roughness: 0.25, metalness: 0.15 })
  // A hollow cabinet (open at the front) so the shelves and food inside can be seen.
  const inside = mat(0xdde6ea, { roughness: 0.6 })
  fridge.add(
    box(1.5, 2.6, 0.08, white, [0, 1.3, -0.51]), box(0.08, 2.6, 1.1, white, [-0.71, 1.3, 0]),
    box(0.08, 2.6, 1.1, white, [0.71, 1.3, 0]), box(1.5, 0.08, 1.1, white, [0, 2.56, 0]), box(1.5, 0.1, 1.1, white, [0, 0.05, 0]),
    box(1.34, 2.4, 0.02, inside, [0, 1.3, -0.46]),
  )
  const fridgeLight = new THREE.PointLight(0xe6f5ff, 0, 3, 1.4)
  fridgeLight.position.set(0, 1.8, 0.9)
  fridge.add(fridgeLight)
  const shelves = [0.5, 1.05, 1.6, 2.15]
  for (const y of shelves) fridge.add(box(1.34, 0.03, 0.9, new THREE.MeshStandardMaterial({ color: 0xffffff, transparent: true, opacity: 0.5, roughness: 0.05 }), [0, y, 0.05]))
  const door = new THREE.Group() // hinge on the left edge
  door.position.set(-0.75, 0, 0.56)
  const doorMesh = box(1.5, 2.6, 0.12, white, [0.75, 1.3, 0.06])
  door.add(doorMesh, box(0.06, 0.9, 0.08, mat(0x9aa4ad, { metalness: 0.8, roughness: 0.2 }), [1.35, 1.5, 0.17]))
  fridge.add(door)
  scene.add(fridge)
  stage.pickable(doorMesh, { kind: 'fridge', id: 'fridge', label: 'Fridge' })

  // Pantry items inside the fridge (four shelves of four).
  const pantryItems = new Map<string, THREE.Group>()
  PANTRY.forEach((name, i) => {
    const item = ingredientModel(name)
    const shelf = Math.floor(i / 4)
    item.position.set(-0.5 + (i % 4) * 0.33, shelves[shelf]! + 0.02, 0.15)
    item.scale.setScalar(1.25)
    fridge.add(item)
    pantryItems.set(name, item)
    stage.pickable(item, { kind: 'ingredient', id: name, label: name })
  })

  // Allergy magnets on the outside of the door (visible when it is closed or open).
  const magnets = new Map<string, THREE.Mesh>()
  const magnetColors = [0x3ea6ff, 0xffd23f, 0xc9853a, 0x8a5a2a, 0xe0b04a, 0x3e7bd7, 0xff7a5c, 0x6ac46a, 0xd7c08a, 0xe5c22a]
  ALLERGIES.forEach((a, i) => {
    const m = textPanel(0.62, 0.2, (ctx, W, H) => {
      ctx.fillStyle = '#' + magnetColors[i]!.toString(16).padStart(6, '0')
      ctx.beginPath()
      ctx.roundRect(2, 2, W - 4, H - 4, 18)
      ctx.fill()
      ctx.fillStyle = '#1a1420'
      ctx.font = `700 ${H * 0.5}px system-ui, sans-serif`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(`No ${a}`, W / 2, H / 2 + 2)
    }, 256)
    m.mesh.position.set(0.42 + (i % 2) * 0.68, 2.25 - Math.floor(i / 2) * 0.27, 0.125)
    door.add(m.mesh)
    magnets.set(a, m.mesh)
    stage.pickable(m.mesh, { kind: 'allergy', id: a, label: `No ${a}` })
  })

  // ---- the crew ----
  const inspector = figure(0x4a5560, 0xd9b08c)
  inspector.add(cyl(0.21, 0.21, 0.08, mat(0x222831), [0, 1.62, 0]), cyl(0.15, 0.15, 0.12, mat(0x222831), [0, 1.7, 0]))
  const chef = figure(0xf5f5f5, 0xe2b896)
  chef.add(cyl(0.18, 0.15, 0.36, mat(0xffffff, { roughness: 0.9 }), [0, 1.78, 0]), sphere(0.2, mat(0xffffff, { roughness: 0.9 }), [0, 1.98, 0]))
  const nutritionist = figure(0x3f9a7a, 0xc68e64)
  nutritionist.add(box(0.22, 0.3, 0.02, mat(0xb78a5a), [0.15, 0.95, 0.28]))
  const critic = figure(0x2b2340, 0xf0cfb0, 1.6)
  critic.add(box(0.3, 0.06, 0.12, mat(0x111111, { metalness: 0.6 }), [0, 1.36, 0.18])) // spectacles
  for (const f of [inspector, chef, nutritionist]) { f.visible = false; scene.add(f) }
  // Critic sits at a little dining table on the right.
  const diner = new THREE.Group()
  diner.position.set(4.6, 0, 1.6)
  diner.add(cyl(0.7, 0.7, 0.06, mat(0xf4f1ea, { roughness: 0.5 }), [0, 0.86, 0]), cyl(0.08, 0.3, 0.84, mat(0x2b2b2f), [0, 0.42, 0]))
  critic.position.set(0.3, 0, -0.85)
  diner.add(critic)
  critic.rotation.y = -0.45 // face the camera (towards the front-left of the room)
  scene.add(diner)
  const scoreCard = textPanel(0.7, 0.5, () => {}, 256)
  scoreCard.mesh.visible = false
  scoreCard.mesh.position.set(0.1, 1.75, -0.6)
  diner.add(scoreCard.mesh)
  const plate = new THREE.Group()
  plate.add(cyl(0.32, 0.26, 0.04, mat(0xffffff, { roughness: 0.3 }), [0, 0.02, 0]))
  const food = sphere(0.2, mat(0xd98c3a, { roughness: 0.6 }), [0, 0.08, 0])
  food.scale.y = 0.45
  plate.add(food, sphere(0.06, mat(0x2f8a3e), [0.08, 0.15, 0.03]), sphere(0.05, mat(0xd9302b), [-0.07, 0.15, -0.04]))
  plate.visible = false
  plate.position.set(0, 0.9, 0.1)
  diner.add(plate)

  // ---- counter items (the order) ----
  const counterItems = new Map<string, THREE.Group>()
  let confettiFx: ReturnType<typeof confetti> | null = null
  const flying: { obj: THREE.Object3D; from: THREE.Vector3; to: THREE.Vector3; t: number; done?: () => void }[] = []

  function layout(names: string[]) {
    names.forEach((name, i) => {
      const g = counterItems.get(name)
      if (!g) return
      const cols = 6
      g.userData.home = new THREE.Vector3(-1.5 + (i % cols) * 0.36, 1.06, -1.12 + Math.floor(i / cols) * 0.32)
      if (!flying.some((f) => f.obj === g)) g.position.copy(g.userData.home)
    })
  }

  function setOrder(names: string[]) {
    for (const [name, g] of counterItems) {
      if (!names.includes(name)) {
        scene.remove(g)
        stage.unpick(g)
        counterItems.delete(name)
      }
    }
    for (const name of names) {
      if (counterItems.has(name)) continue
      const g = ingredientModel(name)
      g.scale.setScalar(1.45)
      scene.add(g)
      counterItems.set(name, g)
      stage.pickable(g, { kind: 'counter', id: name, label: name })
      // Fly from the fridge to the board.
      const from = new THREE.Vector3(-3.6, 1.6, 0)
      g.position.copy(from)
      flying.push({ obj: g, from, to: new THREE.Vector3(), t: 0 })
    }
    layout(names)
    for (const f of flying) if (f.obj.userData.home && f.t === 0) f.to.copy(f.obj.userData.home)
    for (const [name, item] of pantryItems) item.visible = !names.includes(name)
  }

  function setAllergies(list: string[]) {
    for (const [a, m] of magnets) {
      m.scale.setScalar(list.includes(a) ? 1.18 : 1)
      ;(m.material as THREE.MeshBasicMaterial).opacity = list.includes(a) ? 1 : 0.5
      m.position.z = list.includes(a) ? 0.15 : 0.125
    }
  }
  setAllergies([])

  let fridgeOpen = false
  let current: KitchenStage = 'idle'
  function setFridge(open: boolean) {
    fridgeOpen = open
  }

  function showScore(score: number | null, pass: number, status: 'pass' | 'fail' | 'none') {
    if (score === null) {
      scoreCard.mesh.visible = false
      return
    }
    scoreCard.mesh.visible = true
    scoreCard.redraw((ctx, W, H) => {
      ctx.fillStyle = '#fffdf6'
      ctx.beginPath()
      ctx.roundRect(4, 4, W - 8, H - 8, 16)
      ctx.fill()
      ctx.lineWidth = 8
      ctx.strokeStyle = status === 'pass' ? '#2fbf71' : status === 'fail' ? '#e04848' : '#333'
      ctx.stroke()
      ctx.fillStyle = '#1a1420'
      ctx.textAlign = 'center'
      ctx.font = `900 ${H * 0.55}px system-ui, sans-serif`
      ctx.fillText(String(score), W / 2, H * 0.62)
      ctx.font = `700 ${H * 0.13}px system-ui, sans-serif`
      ctx.fillText(`out of 10 · pass ${pass}`, W / 2, H * 0.86)
    })
  }

  function setStage(s: KitchenStage, info: { score?: number | null; pass?: number; rejected?: string[]; setAside?: string[] } = {}) {
    const changed = s !== current
    current = s
    inspector.visible = s === 'inspecting'
    chef.visible = s === 'cooking' || s === 'judging' || s === 'served'
    nutritionist.visible = s === 'cooking'
    inspector.position.set(-1.2, 0, 0.4)
    inspector.lookAt(-0.6, 0, -0.9)
    if (s === 'served') {
      // The chef presents the dish, standing beside the critic's table.
      chef.position.set(5.75, 0, 1.0)
      chef.lookAt(1.2, 0, 8.2)
    } else {
      chef.position.set(2.3, 0, 0.1)
      chef.lookAt(2.3, 0, -1)
    }
    nutritionist.position.set(1.0, 0, 0.5)
    nutritionist.lookAt(1.8, 0, -0.9)
    const hot = s === 'cooking' || s === 'judging'
    flames.visible = hot
    steam.visible = hot
    stoveLight.intensity = hot ? 4 : 0
    plate.visible = s === 'served'
    const pass = info.pass ?? 7
    if (s === 'judging' || s === 'served' || s === 'refused') showScore(info.score ?? null, pass, info.score == null ? 'none' : info.score >= pass ? 'pass' : 'fail')
    else showScore(null, pass, 'none')
    // Rejected or set-aside items go in the bin.
    for (const name of [...(info.rejected ?? []), ...(info.setAside ?? [])]) {
      const g = counterItems.get(name)
      if (g && g.visible && !flying.some((f) => f.obj === g)) {
        flying.push({ obj: g, from: g.position.clone(), to: new THREE.Vector3(3.7, 0.6, 0.2), t: 0, done: () => { g.visible = false } })
      }
    }
    if (changed && s === 'served') {
      confettiFx = confetti([4.6, 1.2, 1.6])
      scene.add(confettiFx.points)
      stage.flyTo([1.2, 3.2, 8.2], [4.4, 1.2, 1.2])
    } else if (changed && (s === 'cooking' || s === 'inspecting')) {
      stage.flyTo([0.6, 3.4, 6.2], [0.6, 1.2, -0.6])
    } else if (changed && s === 'judging') {
      stage.flyTo([1.6, 3.0, 7.6], [4.0, 1.3, 0.8])
    } else if (changed && (s === 'idle' || s === 'refused' || s === 'failed')) {
      stage.flyTo([0, 4.4, 9], [0, 1.3, 0])
    }
  }

  // ---- animation ----
  stage.onFrame((dt, t) => {
    const targetAngle = fridgeOpen ? -Math.PI * 0.72 : 0
    door.rotation.y += (targetAngle - door.rotation.y) * Math.min(1, dt * 6)
    fridgeLight.intensity = fridgeOpen ? 5 : 0
    for (const [, item] of pantryItems) item.rotation.y = fridgeOpen ? Math.sin(t * 1.5 + item.position.x * 9) * 0.25 : 0
    for (let i = flying.length - 1; i >= 0; i--) {
      const f = flying[i]!
      f.t = Math.min(1, f.t + dt * 1.8)
      f.obj.position.lerpVectors(f.from, f.to, f.t)
      f.obj.position.y += Math.sin(f.t * Math.PI) * 0.8
      if (f.t >= 1) {
        f.done?.()
        flying.splice(i, 1)
      }
    }
    if (flames.visible) flames.children.forEach((fl, i) => { fl.scale.y = 0.7 + Math.abs(Math.sin(t * 12 + i)) * 0.7 })
    if (steam.visible) {
      const p = steam.geometry.getAttribute('position') as THREE.BufferAttribute
      for (let i = 0; i < p.count; i++) {
        let y = p.getY(i) + dt * 0.6
        if (y > 1.4) y = 0
        p.setY(i, y)
      }
      p.needsUpdate = true
    }
    if (current === 'cooking' && !stage.reducedMotion) {
      pan.rotation.z = Math.sin(t * 6) * 0.06
      const { armR } = chef.userData
      armR.rotation.x = -0.9 + Math.sin(t * 6) * 0.3
    } else pan.rotation.z = 0
    if (current === 'inspecting' && !stage.reducedMotion) inspector.rotation.y = Math.sin(t * 1.2) * 0.4
    if (scoreCard.mesh.visible) scoreCard.mesh.position.y = 1.75 + Math.sin(t * 2) * 0.03
    if (confettiFx && !confettiFx.update(dt)) {
      scene.remove(confettiFx.points)
      confettiFx = null
    }
  })

  return {
    stage, setOrder, setAllergies, setFridge, setStage,
    get fridgeOpen() { return fridgeOpen },
    focusFridge: () => stage.flyTo([-3.1, 1.9, 2.9], [-3.9, 1.35, -0.6]),
    overview: () => stage.flyTo([0, 4.4, 9], [0, 1.3, 0]),
    dispose: () => stage.dispose(),
  }
}

export type Kitchen = ReturnType<typeof createKitchen>
