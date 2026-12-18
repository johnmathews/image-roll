/**
 * The composition overlay as the app draws it (components/CompositionOverlay/README.md, mockup
 * 261218-composition-overlay, A): which layer a key or a reason shows, the lines and tags of a
 * layer over the photo, the screen readers' list and the legend. The server has traced every line
 * (docs/api.md §4.17); this only places them.
 *
 * The lines live in a box of 1000 by 1000 stretched over the photo, so a fraction of the photo
 * is that fraction of 1000. Their widths stay in screen pixels (styles/main.css, overlay-lines).
 */
import type {
  Overlay,
  OverlayBand,
  OverlayObject,
  OverlayPoint,
  OverlaySide,
  OverlaySubject,
} from '@/api/types'

import * as copy from './copy'

export type LayerId = copy.OverlayLayerId

/** The layers in the row's order. */
export const LAYERS: readonly LayerId[] = ['objects', 'mask', 'depth']

/**
 * The key that shows each layer, as the screens' key maps name it. S, the subject mask, alone is
 * the mask's; after G it is still Settings (brand-design.md §10, call 93).
 */
export const LAYER_KEYS: Readonly<Record<LayerId, 'o' | 's' | 'd'>> = {
  objects: 'o',
  mask: 's',
  depth: 'd',
}

/** The reason that says the subject is cut off: only with it does an edge's tag say "Cut off". */
export const CUT_OFF = 'Subject cut off'

/** The reasons a layer explains, and the layer each leads to (brand-design.md §10, call 92). */
const REASON_LAYERS: Readonly<Record<string, LayerId>> = {
  Cluttered: 'objects',
  [CUT_OFF]: 'mask',
  'Flat depth': 'depth',
  'Subject in a softer layer': 'depth',
}

/** The layer a reason leads to, or null for a reason no layer explains. */
export function layerOf(reason: string): LayerId | null {
  return REASON_LAYERS[reason] ?? null
}

/** The layer a key shows: `o`, `s` or `d`. */
export function layerOfKey(key: string): LayerId | null {
  return LAYERS.find((layer) => LAYER_KEYS[layer] === key) ?? null
}

export type StrokeKind = 'solid' | 'competes' | 'edge' | 'band'

/** One line: a path in the 1000 box and how it is drawn. */
export interface Stroke {
  readonly d: string
  readonly kind: StrokeKind
}

/** A tag on the photo, placed by CSS lengths against the photo's box. */
export interface Tag {
  readonly text: string
  readonly style: Readonly<Record<string, string>>
}

export interface Drawing {
  readonly strokes: readonly Stroke[]
  readonly tags: readonly Tag[]
  /** The same facts as one line each, for screen readers. */
  readonly said: readonly string[]
}

export interface LegendLine {
  readonly kind: StrokeKind
  readonly text: string
}

export interface Legend {
  readonly title: string
  readonly lines: readonly LegendLine[]
  /** The bands' shares, far to near, or null for a layer that has none. */
  readonly shares: string | null
  readonly fact: string
}

const BOX = 1000
/** A tag's height and the gap between it and its line, in pixels. */
const TAG = 18
const GAP = 4
/** Past this fraction of the width a tag is set from the right, so it stays on the photo. */
const RIGHT_HALF = 0.5

const at = (fraction: number): string => (fraction * BOX).toFixed(1).replace(/\.0$/, '')
const pct = (fraction: number): string => `${+(fraction * 100).toFixed(2)}%`

/** A traced line as a path: `M x y L x y …`, closed with `Z` when it ends where it began. */
export function pathOf(points: readonly OverlayPoint[]): string {
  if (points.length < 2) return ''
  const first = points[0]!
  const last = points.at(-1)!
  const closed = points.length > 2 && first[0] === last[0] && first[1] === last[1]
  const drawn = closed ? points.slice(0, -1) : points
  const steps = drawn.map(([x, y], index) => `${index === 0 ? 'M' : 'L'}${at(x)} ${at(y)}`)
  return `${steps.join(' ')}${closed ? ' Z' : ''}`
}

/** A box as a closed path. */
export function boxPath(left: number, top: number, right: number, bottom: number): string {
  return `M${at(left)} ${at(top)} H${at(right)} V${at(bottom)} H${at(left)} Z`
}

/**
 * Where a tag goes across: from the left at `left`, or from the right at `right` once it starts
 * past the middle, so a long tag stays on the photo.
 */
function across(left: number, right: number): Record<string, string> {
  return left > RIGHT_HALF ? { right: pct(1 - right) } : { left: pct(left) }
}

/** Above a line at `top`, or just under it when the line is too near the top for a tag. */
function above(top: number): Record<string, string> {
  return top < 0.08
    ? { top: `calc(${pct(top)} + ${GAP}px)` }
    : { top: `calc(${pct(top)} - ${TAG + GAP}px)` }
}

/** Under a line at `bottom`, kept on the photo. */
function below(bottom: number): Record<string, string> {
  return { top: `min(calc(${pct(bottom)} + ${GAP}px), calc(100% - ${TAG + GAP}px))` }
}

/** The objects the overlay draws, or none. */
function objectsDrawing(objects: readonly OverlayObject[]): Drawing {
  const strokes: Stroke[] = []
  const tags: Tag[] = []
  const said: string[] = []
  for (const each of objects) {
    const name = copy.overlay.className(each.name)
    strokes.push({
      d: boxPath(each.left, each.top, each.right, each.bottom),
      kind: each.role === 'competing' ? 'competes' : 'solid',
    })
    // An object's tag sits above its box, a supporting object's below it (README, Tags).
    tags.push({
      text: copy.overlay.objectTag(name, each.role),
      style: {
        ...across(each.left, each.right),
        ...(each.role === 'supporting' ? below(each.bottom) : above(each.top)),
      },
    })
    said.push(copy.overlay.objectSaid(name, each.role))
  }
  return { strokes, tags, said }
}

/** The heavier line along a side the subject touches, just inside the photo. */
function edgePath(side: OverlaySide, from: number, to: number): string {
  const inside = 3
  switch (side) {
    case 'top':
      return `M${at(from)} ${inside} H${at(to)}`
    case 'bottom':
      return `M${at(from)} ${BOX - inside} H${at(to)}`
    case 'left':
      return `M${inside} ${at(from)} V${at(to)}`
    case 'right':
      return `M${BOX - inside} ${at(from)} V${at(to)}`
  }
}

/** Where an edge's tag goes: by the end of its line, inside the photo. */
function edgeTagPlace(side: OverlaySide, from: number, to: number): Record<string, string> {
  switch (side) {
    case 'right':
      return { right: `${GAP}px`, ...below(to) }
    case 'left':
      return { left: `${GAP}px`, ...below(to) }
    case 'top':
      return { ...across(from, to), top: `${GAP + 3}px` }
    case 'bottom':
      return { ...across(from, to), top: `calc(100% - ${TAG + GAP + 3}px)` }
  }
}

function maskDrawing(subject: OverlaySubject, cutOff: boolean): Drawing {
  if (subject.box === null) return { strokes: [], tags: [], said: [copy.overlay.facts.noSubject] }
  const [left, top, right] = subject.box
  const strokes: Stroke[] = subject.outlines.map((line) => ({ d: pathOf(line), kind: 'solid' }))
  // A subject that runs off the top has the top edge's tag there: its own tag goes under it.
  const offTop = subject.edges.some((edge) => edge.side === 'top')
  const tags: Tag[] = [
    {
      text: copy.overlay.subjectTag,
      style: {
        ...across(left, right),
        ...(offTop ? { top: `${2 * GAP + 3 + TAG}px` } : above(top)),
      },
    },
  ]
  const edges: string[] = []
  for (const edge of subject.edges) {
    const words = copy.overlay.edgeTag(edge.side, cutOff)
    strokes.push({ d: edgePath(edge.side, edge.from, edge.to), kind: 'edge' })
    tags.push({ text: words, style: edgeTagPlace(edge.side, edge.from, edge.to) })
    edges.push(words)
  }
  return { strokes, tags, said: [copy.overlay.maskSaid(edges)] }
}

/** The bands far to near, as the tags and the legend list them. */
export function farToNear(bands: readonly OverlayBand[]): OverlayBand[] {
  const order = { background: 0, middle: 1, foreground: 2 }
  return [...bands].sort((a, b) => order[a.band] - order[b.band])
}

function depthDrawing(depth: NonNullable<Overlay['depth']>): Drawing {
  if (depth.bands.length === 0) {
    return { strokes: [], tags: [], said: [copy.overlay.facts.noDepth] }
  }
  const bands = farToNear(depth.bands)
  return {
    strokes: depth.lines.map((line) => ({ d: pathOf(line), kind: 'band' })),
    // Each band is named at its top, from the right edge, where the formats tag never is.
    tags: bands.map((each) => ({
      text: copy.overlay.bandTag(each.band, each.share, each.subject),
      style: {
        right: `${GAP + 2}px`,
        top: `min(calc(${pct(each.top)} + ${GAP}px), calc(100% - ${TAG + GAP}px))`,
      },
    })),
    said: bands.map((each) => copy.overlay.bandSaid(each.band, each.share, each.subject)),
  }
}

/** What a layer draws over the photo. A layer with nothing to draw says why to screen readers. */
export function drawingOf(overlay: Overlay, layer: LayerId, reasons: readonly string[]): Drawing {
  const facts = copy.overlay.facts
  if (layer === 'objects') {
    if (overlay.objects === null) return { strokes: [], tags: [], said: [facts.noObjects] }
    if (overlay.objects.length === 0) return { strokes: [], tags: [], said: [facts.noSubject] }
    return objectsDrawing(overlay.objects)
  }
  if (layer === 'mask') {
    if (overlay.subject === null) return { strokes: [], tags: [], said: [facts.noSubject] }
    return maskDrawing(overlay.subject, reasons.includes(CUT_OFF))
  }
  if (overlay.depth === null) return { strokes: [], tags: [], said: [facts.noDepth] }
  return depthDrawing(overlay.depth)
}

/** The legend under the row: the layer's name, a sample of each line, and one fact. */
export function legendOf(overlay: Overlay, layer: LayerId, reasons: readonly string[]): Legend {
  const { samples, facts, layers } = copy.overlay
  if (layer === 'objects') {
    const objects = overlay.objects
    return {
      title: layers.objects,
      lines: [
        { kind: 'solid', text: samples.subject },
        { kind: 'competes', text: samples.competes },
      ],
      shares: null,
      fact:
        objects === null
          ? facts.noObjects
          : objects.length === 0
            ? facts.noSubject
            : facts.competing(objects.filter((each) => each.role === 'competing').length),
    }
  }
  if (layer === 'mask') {
    const subject = overlay.subject
    const found = subject !== null && subject.box !== null
    const edges = found ? subject.edges.length : 0
    return {
      title: layers.mask,
      lines: [
        { kind: 'solid', text: samples.mask },
        ...(edges > 0 ? [{ kind: 'edge' as const, text: samples.edge }] : []),
      ],
      shares: null,
      fact: !found
        ? facts.noSubject
        : edges === 0
          ? facts.noEdge
          : reasons.includes(CUT_OFF)
            ? facts.cutOff
            : facts.atEdge,
    }
  }
  const bands = overlay.depth?.bands ?? []
  const held = bands.find((each) => each.subject)
  return {
    title: layers.depth,
    lines: [{ kind: 'band', text: samples.band }],
    shares: bands.length > 0 ? copy.overlay.bandShares(farToNear(bands)) : null,
    fact: bands.length === 0 ? facts.noDepth : held ? facts.inBand(held.band) : facts.noBand,
  }
}

/**
 * Where the photo lies inside its frame, as CSS percentages: a photo is fitted whole
 * (`object-contain`), so a photo wider than the frame has bands above and below it, and a
 * narrower one bands at its sides. The overlay lies on the photo, never on the bands.
 */
export function photoBox(photo: number | null, frame = 1.5): Record<string, string> {
  if (photo === null || !Number.isFinite(photo) || photo <= 0) return { inset: '0' }
  if (photo >= frame) {
    const height = frame / photo
    return { left: '0', width: '100%', top: pct((1 - height) / 2), height: pct(height) }
  }
  const width = photo / frame
  return { top: '0', height: '100%', left: pct((1 - width) / 2), width: pct(width) }
}
