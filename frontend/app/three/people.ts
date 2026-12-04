// Realistic-proportioned people built from shapes in code: legs, jointed arms with hands, a shaped torso,
// a face (eyes, brows, nose, mouth, ears) and hair, dressed by role. No model files to download or license.
// userData keeps the same handles as engine.figure ({ head, armL, armR, body }) so scenes can animate them.
import { THREE, mat } from './engine'

import { lookFor, type Look } from '~/utils/portraits'

export { lookFor, type Look }

interface Outfit {
  female: boolean
  skin: number
  hair: number
  hairStyle: 'short' | 'bun' | 'bob' | 'updo' | 'slick' | 'grey-short'
  coat: number
  trousers?: number // none = long skirt
  skirt?: number
  shirt: number
  tie?: number
  shoes: number
  height: number
  extras: ('apron' | 'cap' | 'medals' | 'moustache' | 'glasses' | 'pearls' | 'waistcoat' | 'epaulettes' | 'sash')[]
}

const OUTFITS: Record<Look, Outfit> = {
  housekeeper: { female: true, skin: 0xe9c6a5, hair: 0x8d8a86, hairStyle: 'bun', coat: 0x1d1b22, skirt: 0x1d1b22, shirt: 0xf2efe8, shoes: 0x141414, height: 1.66, extras: ['apron', 'cap'] },
  colonel: { female: false, skin: 0xe2b494, hair: 0xb9b6b0, hairStyle: 'grey-short', coat: 0x7a1d1d, trousers: 0x1f2433, shirt: 0xf2efe8, tie: 0x1f2433, shoes: 0x0f0f0f, height: 1.82, extras: ['medals', 'moustache', 'epaulettes', 'sash'] },
  doctor: { female: true, skin: 0xd9a983, hair: 0x2a1c14, hairStyle: 'bob', coat: 0x2f3a33, skirt: 0x2f3a33, shirt: 0xeae6dc, shoes: 0x1a1210, height: 1.7, extras: ['glasses'] },
  heir: { female: false, skin: 0xf0cfb2, hair: 0x5a3a1f, hairStyle: 'slick', coat: 0x6b5a3e, trousers: 0x4e4330, shirt: 0xf4f1ea, tie: 0x6b1d2a, shoes: 0x3a2414, height: 1.8, extras: ['waistcoat'] },
  lady: { female: true, skin: 0xf3d8c2, hair: 0x2e1a10, hairStyle: 'updo', coat: 0x5c1426, skirt: 0x5c1426, shirt: 0x5c1426, shoes: 0x1a0d10, height: 1.72, extras: ['pearls'] },
  gentleman: { female: false, skin: 0xe2b896, hair: 0x2a2018, hairStyle: 'short', coat: 0x24262e, trousers: 0x24262e, shirt: 0xf2efe8, tie: 0x5a2f6b, shoes: 0x111111, height: 1.78, extras: [] },
}

const shadowed = <T extends THREE.Mesh>(m: T) => { m.castShadow = true; m.receiveShadow = true; return m }

function mesh(geo: THREE.BufferGeometry, material: THREE.Material, at: [number, number, number] = [0, 0, 0]) {
  const m = shadowed(new THREE.Mesh(geo, material))
  m.position.set(...at)
  return m
}

function scaled<T extends THREE.Object3D>(o: T, x: number, y: number, z: number) {
  o.scale.set(x, y, z)
  return o
}

/** A lathe (turned) shape from [radius, y] points: torsos, skirts, sleeves. */
function lathe(points: [number, number][], material: THREE.Material, segments = 28) {
  return mesh(new THREE.LatheGeometry(points.map(([r, y]) => new THREE.Vector2(r, y)), segments), material)
}

export function person(look: Look) {
  const o = OUTFITS[look]
  const s = o.height / 1.75
  const g = new THREE.Group()
  const skin = mat(o.skin, { roughness: 0.55 })
  const cloth = mat(o.coat, { roughness: 0.85 })
  const shirt = mat(o.shirt, { roughness: 0.7 })
  const shoe = mat(o.shoes, { roughness: 0.35, metalness: 0.1 })
  const hair = mat(o.hair, { roughness: 0.6 })

  // ---- legs / skirt (feet at y = 0) ----
  const hipY = 0.92
  if (o.trousers !== undefined) {
    const tr = mat(o.trousers, { roughness: 0.85 })
    for (const x of [-0.1, 0.1]) {
      g.add(mesh(new THREE.CylinderGeometry(0.088, 0.07, hipY - 0.06, 16), tr, [x, (hipY + 0.06) / 2, 0]))
      g.add(mesh(new THREE.BoxGeometry(0.11, 0.07, 0.27), shoe, [x, 0.035, 0.05]))
    }
  } else {
    const sk = mat(o.skirt ?? o.coat, { roughness: 0.8 })
    // A long period skirt flaring to the floor.
    g.add(lathe([[0.001, 0.02], [0.34, 0.02], [0.3, 0.3], [0.22, 0.75], [0.16, hipY + 0.02], [0.001, hipY + 0.02]], sk))
    for (const x of [-0.08, 0.08]) g.add(mesh(new THREE.BoxGeometry(0.09, 0.05, 0.12), shoe, [x, 0.025, 0.3]))
  }

  // ---- torso (animated as "body") ----
  const body = new THREE.Group()
  body.position.y = hipY
  const torso = lathe(o.female
    ? [[0.001, 0], [0.16, 0], [0.135, 0.14], [0.15, 0.3], [0.17, 0.42], [0.15, 0.5], [0.07, 0.56], [0.001, 0.56]]
    : [[0.001, 0], [0.16, 0], [0.165, 0.18], [0.185, 0.36], [0.2, 0.48], [0.17, 0.55], [0.07, 0.58], [0.001, 0.58]], cloth)
  torso.scale.set(1.08, 1, 0.72)
  body.add(torso)
  const front = 0.72 * (o.female ? 0.15 : 0.18)

  if (!o.female || look === 'doctor') {
    // Shirt V and tie, framed by lapels.
    const v = mesh(new THREE.ConeGeometry(0.06, 0.22, 3), shirt, [0, 0.44, front + 0.01])
    v.rotation.z = Math.PI
    v.scale.z = 0.15
    body.add(v)
    if (o.tie !== undefined) body.add(mesh(new THREE.BoxGeometry(0.03, 0.17, 0.01), mat(o.tie, { roughness: 0.5 }), [0, 0.41, front + 0.025]))
    for (const side of [-1, 1]) {
      const lapel = mesh(new THREE.BoxGeometry(0.05, 0.22, 0.012), mat(o.coat, { roughness: 0.6 }), [side * 0.05, 0.43, front + 0.02])
      lapel.rotation.z = side * 0.35
      body.add(lapel)
    }
    for (let i = 0; i < 3; i++) body.add(mesh(new THREE.SphereGeometry(0.009, 8, 6), mat(0x111111), [0, 0.28 - i * 0.07, front + 0.012]))
  }
  if (o.extras.includes('waistcoat')) body.add(mesh(new THREE.BoxGeometry(0.16, 0.2, 0.01), mat(0x3a3a2a, { roughness: 0.7 }), [0, 0.22, front + 0.008]))
  if (o.extras.includes('apron')) {
    const apron = mat(0xf4f1e8, { roughness: 0.9, side: THREE.DoubleSide })
    body.add(mesh(new THREE.PlaneGeometry(0.2, 0.22), apron, [0, 0.28, front + 0.012]))
    const skirtApron = mesh(new THREE.PlaneGeometry(0.34, 0.66), apron, [0, -0.33, 0.235])
    skirtApron.rotation.x = -0.1
    body.add(skirtApron)
    body.add(mesh(new THREE.TorusGeometry(0.155, 0.008, 6, 24), apron, [0, 0.02, 0]).rotateX(Math.PI / 2))
  }
  if (o.extras.includes('medals')) {
    const ribbon = [0x2a5ad1, 0xd1a12a, 0x2aa15a]
    ribbon.forEach((c, i) => {
      body.add(mesh(new THREE.BoxGeometry(0.03, 0.035, 0.01), mat(c), [-0.1 + i * 0.035, 0.42, front + 0.02]))
      body.add(mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.006, 12), mat(0xd8b34a, { metalness: 0.9, roughness: 0.25 }), [-0.1 + i * 0.035, 0.385, front + 0.024]).rotateX(Math.PI / 2))
    })
    for (let i = 0; i < 5; i++) body.add(mesh(new THREE.SphereGeometry(0.011, 8, 6), mat(0xd8b34a, { metalness: 0.9, roughness: 0.25 }), [0.03, 0.4 - i * 0.075, front + 0.014]))
  }
  if (o.extras.includes('sash')) {
    const sash = mesh(new THREE.BoxGeometry(0.06, 0.62, 0.012), mat(0x1d2a5a, { roughness: 0.5 }), [0.02, 0.3, front + 0.016])
    sash.rotation.z = 0.62
    body.add(sash)
  }
  if (o.extras.includes('pearls')) {
    for (let i = 0; i < 18; i++) {
      const a = Math.PI * (0.15 + (i / 17) * 0.7)
      body.add(mesh(new THREE.SphereGeometry(0.012, 8, 6), mat(0xf6f1e6, { roughness: 0.2, metalness: 0.2 }), [Math.cos(a) * 0.075, 0.51 - Math.sin(a) * 0.05, 0.05 + Math.sin(a) * 0.04]))
    }
    // Bare shoulders above an evening gown's neckline.
    body.add(scaled(mesh(new THREE.SphereGeometry(0.15, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2.6), skin, [0, 0.47, 0]), 1, 0.6, 0.7))
  }

  // ---- arms: shoulder pivots so a scene can raise them ----
  function arm(side: -1 | 1) {
    const pivot = new THREE.Group()
    pivot.position.set(side * (o.female ? 0.2 : 0.245), 0.52, 0)
    const sleeve = o.extras.includes('pearls') ? skin : cloth
    const upper = mesh(new THREE.CapsuleGeometry(0.052, 0.24, 4, 10), sleeve, [0, -0.15, 0])
    const fore = mesh(new THREE.CapsuleGeometry(0.045, 0.22, 4, 10), sleeve, [0, -0.43, 0.02])
    fore.rotation.x = -0.12
    const cuff = mesh(new THREE.CylinderGeometry(0.043, 0.043, 0.03, 10), o.extras.includes('pearls') ? skin : shirt, [0, -0.57, 0.035])
    const hand = mesh(new THREE.SphereGeometry(0.045, 12, 10), skin, [0, -0.63, 0.04])
    hand.scale.set(0.8, 1.15, 0.55)
    pivot.add(upper, fore, cuff, hand)
    if (o.extras.includes('epaulettes')) pivot.add(mesh(new THREE.BoxGeometry(0.1, 0.02, 0.1), mat(0xd8b34a, { metalness: 0.8, roughness: 0.3 }), [0, 0.03, 0]))
    pivot.rotation.z = side * 0.08
    return pivot
  }
  const armL = arm(-1)
  const armR = arm(1)
  body.add(armL, armR)

  // ---- neck and head ----
  body.add(mesh(new THREE.CylinderGeometry(0.045, 0.05, 0.09, 12), skin, [0, 0.6, 0]))
  const head = new THREE.Group()
  head.position.y = 0.74
  const skull = mesh(new THREE.SphereGeometry(0.11, 28, 20), skin)
  skull.scale.set(0.9, 1.12, 1)
  head.add(skull)
  // Jaw and chin, slightly narrower.
  head.add(scaled(mesh(new THREE.SphereGeometry(0.075, 18, 12), skin, [0, -0.06, 0.03]), 1, 0.8, 0.95))
  const white = mat(0xf7f5f0, { roughness: 0.3 })
  const iris = mat(look === 'heir' ? 0x3b6aa0 : 0x3b2a1a, { roughness: 0.2 })
  for (const x of [-0.037, 0.037]) {
    head.add(mesh(new THREE.SphereGeometry(0.016, 12, 10), white, [x, 0.015, 0.093]))
    head.add(mesh(new THREE.SphereGeometry(0.009, 10, 8), iris, [x, 0.015, 0.106]))
    const brow = mesh(new THREE.BoxGeometry(0.038, 0.007, 0.01), hair, [x, 0.043, 0.1])
    brow.rotation.z = x > 0 ? -0.12 : 0.12
    head.add(brow)
    head.add(scaled(mesh(new THREE.SphereGeometry(0.022, 10, 8), skin, [x * 2.75, 0, 0]), 0.45, 1, 0.8))
  }
  const nose = mesh(new THREE.ConeGeometry(0.014, 0.045, 8), skin, [0, -0.008, 0.112])
  nose.rotation.x = Math.PI / 2.4
  head.add(nose)
  head.add(mesh(new THREE.BoxGeometry(0.04, 0.007, 0.01), mat(o.female ? 0xa5404a : 0x8a5048, { roughness: 0.4 }), [0, -0.05, 0.1]))

  // Hair.
  const capGeo = (cover = 0.55) => new THREE.SphereGeometry(0.118, 28, 16, 0, Math.PI * 2, 0, Math.PI * cover)
  const cap = mesh(capGeo(o.hairStyle === 'bob' ? 0.62 : 0.5), hair, [0, 0.012, -0.008])
  cap.scale.set(0.95, 1.14, 1.06)
  cap.rotation.x = -0.25
  head.add(cap)
  if (o.hairStyle === 'bun') head.add(mesh(new THREE.SphereGeometry(0.05, 14, 10), hair, [0, 0.07, -0.1]))
  if (o.hairStyle === 'updo') {
    head.add(mesh(new THREE.SphereGeometry(0.065, 14, 10), hair, [0, 0.12, -0.05]))
    head.add(mesh(new THREE.TorusGeometry(0.05, 0.02, 8, 18), mat(0xd8b34a, { metalness: 0.8, roughness: 0.3 }), [0, 0.12, -0.05]).rotateX(Math.PI / 2))
  }
  if (o.hairStyle === 'bob') {
    const back = mesh(new THREE.CylinderGeometry(0.115, 0.12, 0.11, 22, 1, true, Math.PI * 0.75, Math.PI * 1.5), hair, [0, -0.03, -0.01])
    back.material = mat(o.hair, { roughness: 0.6, side: THREE.DoubleSide })
    head.add(back)
  }
  if (o.extras.includes('moustache')) {
    for (const side of [-1, 1]) {
      const m = mesh(new THREE.CapsuleGeometry(0.008, 0.03, 4, 6), hair, [side * 0.02, -0.033, 0.106])
      m.rotation.z = side * 1.2
      head.add(m)
    }
  }
  if (o.extras.includes('glasses')) {
    const gold = mat(0xc9a14a, { metalness: 0.9, roughness: 0.25 })
    for (const x of [-0.037, 0.037]) head.add(mesh(new THREE.TorusGeometry(0.022, 0.003, 6, 20), gold, [x, 0.015, 0.112]))
    head.add(mesh(new THREE.BoxGeometry(0.03, 0.003, 0.003), gold, [0, 0.02, 0.114]))
  }
  if (o.extras.includes('cap')) {
    const c = mesh(new THREE.CylinderGeometry(0.07, 0.08, 0.03, 18), mat(0xf4f1e8, { roughness: 0.9 }), [0, 0.12, -0.02])
    c.rotation.x = -0.35
    head.add(c)
  }
  body.add(head)
  g.add(body)
  g.scale.setScalar(s)
  g.userData = { head, armL, armR, body, scale: s }
  return g
}
