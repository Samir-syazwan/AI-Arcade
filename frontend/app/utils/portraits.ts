// Character looks shared by the 3D scenes and the 2D portraits in dialogue overlays.
// Pure data: no Three.js here, so pages can draw portraits without loading the 3D engine.

export type Look = 'housekeeper' | 'colonel' | 'doctor' | 'heir' | 'lady' | 'gentleman'

/** Pick an outfit from a suspect's role text. */
export function lookFor(role: string, name = ''): Look {
  const r = `${role} ${name}`.toLowerCase()
  if (/housekeep|maid|cook|servant/.test(r)) return 'housekeeper'
  if (/colonel|army|officer|major|captain/.test(r)) return 'colonel'
  if (/doctor|physician|dr\.|nurse/.test(r)) return 'doctor'
  if (/wife|lady|widow|mrs|duchess/.test(r)) return 'lady'
  if (/nephew|heir|son|young/.test(r)) return 'heir'
  return 'gentleman'
}

export type PortraitKey =
  | Look | 'inspector' | 'chef' | 'nutritionist' | 'critic' | 'host' | 'rookie' | 'professor' | 'joker' | 'player' | 'unknown'

export interface PortraitStyle {
  skin: string
  hair: string
  hairStyle: 'short' | 'bun' | 'long' | 'slick' | 'bald' | 'ponytail' | 'curly'
  coat: string
  collar: string
  bg: string
  hat?: 'cap' | 'toque' | 'beret' | 'jester' | 'maid' | 'backcap'
  extras: ('glasses' | 'moustache' | 'beard' | 'medals' | 'pearls' | 'tie' | 'bowtie' | 'scarf' | 'freckles' | 'apron' | 'badge')[]
}

export const PORTRAITS: Record<PortraitKey, PortraitStyle> = {
  housekeeper: { skin: '#e8c4a0', hair: '#8a8a8a', hairStyle: 'bun', coat: '#2b2b38', collar: '#f4f1ea', bg: '#4a2f2a', hat: 'maid', extras: ['apron'] },
  colonel: { skin: '#e2b48e', hair: '#c9c9c9', hairStyle: 'short', coat: '#8c1c1c', collar: '#d9b45a', bg: '#3a2418', extras: ['moustache', 'medals'] },
  doctor: { skin: '#d9a77f', hair: '#4a3020', hairStyle: 'short', coat: '#2e3440', collar: '#f4f1ea', bg: '#233038', extras: ['glasses', 'tie'] },
  heir: { skin: '#f0cfae', hair: '#d8b25a', hairStyle: 'slick', coat: '#2f4a33', collar: '#f4f1ea', bg: '#2b3a26', extras: ['scarf'] },
  lady: { skin: '#f2d2b6', hair: '#7a2e1c', hairStyle: 'long', coat: '#5b2a6e', collar: '#5b2a6e', bg: '#3c2340', extras: ['pearls'] },
  gentleman: { skin: '#c99a74', hair: '#1e1a18', hairStyle: 'short', coat: '#1f2230', collar: '#f4f1ea', bg: '#2a2a35', extras: ['tie'] },
  inspector: { skin: '#e0b08a', hair: '#3b2a1e', hairStyle: 'short', coat: '#2a4f7a', collar: '#f4f1ea', bg: '#1d3550', hat: 'cap', extras: ['badge'] },
  chef: { skin: '#d6a07a', hair: '#2a1d14', hairStyle: 'short', coat: '#f7f5f0', collar: '#e43d30', bg: '#7a2d1c', hat: 'toque', extras: ['moustache'] },
  nutritionist: { skin: '#f1cba8', hair: '#6b3d1f', hairStyle: 'ponytail', coat: '#3f9b62', collar: '#f4f1ea', bg: '#1f4a35', extras: ['glasses'] },
  critic: { skin: '#e6bf9c', hair: '#151515', hairStyle: 'short', coat: '#1b1b1f', collar: '#1b1b1f', bg: '#4a1f2c', hat: 'beret', extras: ['glasses', 'scarf'] },
  host: { skin: '#d8a682', hair: '#111', hairStyle: 'slick', coat: '#5b2bd1', collar: '#f4f1ea', bg: '#2a1452', extras: ['bowtie'] },
  rookie: { skin: '#f3cfa9', hair: '#c46a2b', hairStyle: 'curly', coat: '#3fdc8a', collar: '#3fdc8a', bg: '#164d33', hat: 'backcap', extras: ['freckles'] },
  professor: { skin: '#e3b894', hair: '#d8d8d8', hairStyle: 'bald', coat: '#7a5a34', collar: '#f4f1ea', bg: '#4d3a14', extras: ['glasses', 'beard', 'bowtie'] },
  joker: { skin: '#f0c9a3', hair: '#2b1a40', hairStyle: 'curly', coat: '#c35bff', collar: '#ffd23f', bg: '#3b1652', hat: 'jester', extras: [] },
  player: { skin: '#d9a77f', hair: '#2a1d14', hairStyle: 'short', coat: '#3ee6ff', collar: '#3ee6ff', bg: '#123a4a', extras: [] },
  unknown: { skin: '#9a8f86', hair: '#3b3330', hairStyle: 'short', coat: '#2b2b38', collar: '#2b2b38', bg: '#1d1a26', extras: [] },
}
