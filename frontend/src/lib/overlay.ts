/**
 * The composition overlay as the app draws it (components/CompositionOverlay/README.md, mockups
 * 261218-composition-overlay, A, and 261218-overlay-depth-fill): which layer a key or a reason
 * shows, the lines, fills and tags of a layer over the photo, where each tag goes, the screen
 * readers' list and the legend. The server has traced every line and area (docs/api.md §4.17);
 * this only places them.
 *
 * The lines live in a box of 1000 by 1000 stretched over the photo, so a fraction of the photo
 * is that fraction of 1000. Their widths stay in screen pixels (styles/main.css, overlay-lines).
 */
import type {
  DepthColours,
  Overlay,
  OverlayBand,
  OverlayBandName,
  OverlayObject,
  OverlayPoint,
  OverlayRole,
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

/**
 * How a line is drawn. Each role of a box has its own, so the line alone tells the role in greys:
 * solid for the subject, dotted for what supports it, dashed for what competes (D37). `band` is
 * the thin line between two depth bands, drawn with the pale-to-deep colours only (D36).
 */
export type StrokeKind = 'solid' | 'supports' | 'competes' | 'edge' | 'band'

/** One line: a path in the 1000 box and how it is drawn. */
export interface Stroke {
  readonly d: string
  readonly kind: StrokeKind
}

/** One depth band's shaded area: closed paths in the 1000 box, filled with `evenodd`. */
export interface Fill {
  readonly d: string
  readonly band: OverlayBandName
}

/**
 * Where a tag wants to sit, in the photo's fractions. Its pixels are found once the tags are
 * laid out (`placeTags`), since a tag never covers another.
 */
export type TagPlace =
  | { readonly kind: 'box'; readonly box: readonly [number, number, number, number] }
  | { readonly kind: 'band'; readonly top: number }
  | {
      readonly kind: 'edge'
      readonly side: OverlaySide
      readonly from: number
      readonly to: number
    }

/** A tag on the photo: its words, where it wants to sit, and a band's colour chip. */
export interface Tag {
  readonly text: string
  readonly place: TagPlace
  readonly chip: OverlayBandName | null
}

export interface Drawing {
  /** The depth bands' areas, far to near, under the lines. */
  readonly fills: readonly Fill[]
  readonly strokes: readonly Stroke[]
  readonly tags: readonly Tag[]
  /** The same facts as one line each, for screen readers. */
  readonly said: readonly string[]
}

export interface LegendLine {
  readonly kind: StrokeKind
  readonly text: string
}

/** A band in the depth legend, beside its chip: "Middle", "37%", ", with the subject". */
export interface LegendBand {
  readonly band: OverlayBandName
  readonly name: string
  readonly share: string
  readonly after: string
}

export interface Legend {
  readonly title: string
  readonly lines: readonly LegendLine[]
  /** The bands far to near, each with its chip: the depth layer's alone. */
  readonly bands: readonly LegendBand[]
  /** The facts under the lines, one sentence each. */
  readonly facts: readonly string[]
}

const BOX = 1000
/** The gap between a tag and its line, and a tag's margin inside the photo, in pixels. */
export const GAP = 4

const pct = (fraction: number): string => `${+(fraction * 100).toFixed(2)}%`
const at = (fraction: number): string => (fraction * BOX).toFixed(1).replace(/\.0$/, '')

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

/** An area's outlines as one path, each closed, for the `evenodd` rule. */
export function areaOf(outlines: readonly (readonly OverlayPoint[])[]): string {
  return outlines
    .filter((outline) => outline.length > 2)
    .map((outline) => {
      const first = outline[0]!
      const last = outline.at(-1)!
      const open = first[0] !== last[0] || first[1] !== last[1]
      const path = pathOf(open ? [...outline, first] : outline)
      return path.endsWith(' Z') ? path : `${path} Z`
    })
    .join(' ')
}

/** A box as a closed path. */
export function boxPath(left: number, top: number, right: number, bottom: number): string {
  return `M${at(left)} ${at(top)} H${at(right)} V${at(bottom)} H${at(left)} Z`
}

const ROLE_ORDER: readonly OverlayRole[] = ['subject', 'supporting', 'competing']
const ROLE_LINE: Readonly<Record<OverlayRole, StrokeKind>> = {
  subject: 'solid',
  supporting: 'supports',
  competing: 'competes',
}

/**
 * The objects the overlay draws: every box as the detector found it, with its own line and a tag
 * that names its role alone (D37, 2b). Screen readers hear how many boxes each role has.
 */
function objectsDrawing(objects: readonly OverlayObject[]): Drawing {
  const strokes: Stroke[] = []
  const tags: Tag[] = []
  for (const each of objects) {
    strokes.push({
      d: boxPath(each.left, each.top, each.right, each.bottom),
      kind: ROLE_LINE[each.role],
    })
    tags.push({
      text: copy.overlay.roleTag(each.role),
      place: { kind: 'box', box: [each.left, each.top, each.right, each.bottom] },
      chip: null,
    })
  }
  const said = ROLE_ORDER.flatMap((role) => {
    const count = objects.filter((each) => each.role === role).length
    return count > 0 ? [copy.overlay.roleSaid(role, count)] : []
  })
  return { fills: [], strokes, tags, said }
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

function maskDrawing(subject: OverlaySubject, cutOff: boolean): Drawing {
  if (subject.box === null) {
    return { fills: [], strokes: [], tags: [], said: [copy.overlay.facts.noSubject] }
  }
  const strokes: Stroke[] = subject.outlines.map((line) => ({ d: pathOf(line), kind: 'solid' }))
  // The "Subject" tag is placed as a box's is; an edge's tags are placed before it, so a subject
  // that runs off the top has its tag under the top edge's.
  const tags: Tag[] = [
    { text: copy.overlay.subjectTag, place: { kind: 'box', box: subject.box }, chip: null },
  ]
  const edges: string[] = []
  for (const edge of subject.edges) {
    const words = copy.overlay.edgeTag(edge.side, cutOff)
    strokes.push({ d: edgePath(edge.side, edge.from, edge.to), kind: 'edge' })
    tags.push({ text: words, place: { kind: 'edge', ...edge }, chip: null })
    edges.push(words)
  }
  return { fills: [], strokes, tags, said: [copy.overlay.maskSaid(edges)] }
}

const BAND_ORDER: Readonly<Record<OverlayBandName, number>> = {
  background: 0,
  middle: 1,
  foreground: 2,
}

/** The bands far to near, as the tags and the legend list them. */
export function farToNear(bands: readonly OverlayBand[]): OverlayBand[] {
  return [...bands].sort((a, b) => BAND_ORDER[a.band] - BAND_ORDER[b.band])
}

/**
 * The depth bands: each band's area shaded in its colour, far to near, and each named by a tag
 * with its chip (D36). The line where two bands meet is drawn with the pale-to-deep colours
 * only: with three hues the change of hue is the edge.
 */
function depthDrawing(depth: NonNullable<Overlay['depth']>, colours: DepthColours): Drawing {
  if (depth.bands.length === 0) {
    return { fills: [], strokes: [], tags: [], said: [copy.overlay.facts.noDepth] }
  }
  const bands = farToNear(depth.bands)
  const fills = [...depth.regions]
    .sort((a, b) => BAND_ORDER[a.band] - BAND_ORDER[b.band])
    .map((region) => ({ d: areaOf(region.outlines), band: region.band }))
    .filter((fill) => fill.d !== '')
  return {
    fills,
    strokes:
      colours === 'ramp' ? depth.lines.map((line) => ({ d: pathOf(line), kind: 'band' })) : [],
    tags: bands.map((each) => ({
      text: copy.overlay.bandTag(each.band, each.share, each.subject),
      place: { kind: 'band', top: each.top },
      chip: each.band,
    })),
    said: bands.map((each) => copy.overlay.bandSaid(each.band, each.share, each.subject)),
  }
}

const NOTHING = (said: string): Drawing => ({ fills: [], strokes: [], tags: [], said: [said] })

/**
 * What a layer draws over the photo, in the depth colours chosen. A layer with nothing to draw
 * says why to screen readers.
 */
export function drawingOf(
  overlay: Overlay,
  layer: LayerId,
  reasons: readonly string[],
  colours: DepthColours = 'hues',
): Drawing {
  const facts = copy.overlay.facts
  if (layer === 'objects') {
    if (overlay.objects === null) return NOTHING(facts.noObjects)
    if (overlay.objects.length === 0) return NOTHING(facts.noSubject)
    return objectsDrawing(overlay.objects)
  }
  if (layer === 'mask') {
    if (overlay.subject === null) return NOTHING(facts.noSubject)
    return maskDrawing(overlay.subject, reasons.includes(CUT_OFF))
  }
  if (overlay.depth === null) return NOTHING(facts.noDepth)
  return depthDrawing(overlay.depth, colours)
}

/**
 * The legend under the row: the layer's name, a sample of each line or a chip of each band, and
 * its facts. The depth legend names the colours in use, which Settings changes (D36).
 */
export function legendOf(
  overlay: Overlay,
  layer: LayerId,
  reasons: readonly string[],
  colours: DepthColours = 'hues',
): Legend {
  const { samples, facts, layers } = copy.overlay
  if (layer === 'objects') {
    const objects = overlay.objects
    const count = (role: OverlayRole): number =>
      objects?.filter((each) => each.role === role).length ?? 0
    const subjects = count('subject')
    return {
      title: layers.objects,
      lines: [
        { kind: 'solid', text: samples.subject },
        ...(count('supporting') > 0 ? [{ kind: 'supports' as const, text: samples.supports }] : []),
        ...(count('competing') > 0 ? [{ kind: 'competes' as const, text: samples.competes }] : []),
      ],
      bands: [],
      facts:
        objects === null
          ? [facts.noObjects]
          : objects.length === 0
            ? [facts.noSubject, facts.detectorKnows]
            : [
                ...(subjects > 1 ? [facts.subjectBoxes(subjects)] : []),
                facts.competing(count('competing')),
                facts.detectorKnows,
              ],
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
      bands: [],
      facts: [
        !found
          ? facts.noSubject
          : edges === 0
            ? facts.noEdge
            : reasons.includes(CUT_OFF)
              ? facts.cutOff
              : facts.atEdge,
      ],
    }
  }
  const bands = farToNear(overlay.depth?.bands ?? [])
  const held = bands.find((each) => each.subject)
  return {
    title: layers.depth,
    lines: [],
    bands: bands.map((each) => ({
      band: each.band,
      ...copy.overlay.bandLegend(each.band, each.share, each.subject),
    })),
    facts:
      bands.length === 0
        ? [facts.noDepth]
        : [held ? facts.inBand(held.band) : facts.noBand, facts.colours(colours)],
  }
}

/** A tag's box on the photo, in pixels from its top left corner. */
export interface Rect {
  readonly x: number
  readonly y: number
  readonly w: number
  readonly h: number
}

/** Where a tag goes: its top left corner on the photo, in pixels. */
export interface Spot {
  readonly x: number
  readonly y: number
}

/**
 * Places the tags on a photo `width` by `height` pixels (mockup 261218-overlay-depth-fill, 2b).
 * A tag stays `GAP` inside the photo and never covers another tag or anything in `taken` (the
 * formats tag), with 2px between them.
 *
 * - A box's tag sits above it, from the box's left edge, or ending at its right edge where it
 *   would run off. With no room there it tries, in turn: inside the box at its top, below it,
 *   inside at its bottom. With no room anywhere it sits inside the box's top and moves down
 *   until it is free.
 * - A band's tag sits at the right, at the band's top, and moves down past a tag in its way.
 * - An edge's tag sits by the end of its heavier line. The edges are placed first, so a subject
 *   that runs off the top has its own tag under the top edge's.
 *
 * Answers one spot per tag, in the order given.
 */
export function placeTags(
  width: number,
  height: number,
  tags: readonly { readonly place: TagPlace; readonly w: number; readonly h: number }[],
  taken: readonly Rect[] = [],
): Spot[] {
  const W = width
  const H = height
  const used: Rect[] = [...taken]
  const hits = (r: Rect): boolean =>
    used.some(
      (t) =>
        r.x < t.x + t.w + 2 && t.x < r.x + r.w + 2 && r.y < t.y + t.h + 2 && t.y < r.y + r.h + 2,
    )
  const inPhoto = (r: Rect): boolean =>
    r.x >= GAP - 0.5 && r.y >= GAP - 0.5 && r.x + r.w <= W - GAP + 0.5 && r.y + r.h <= H - GAP + 0.5
  const clampX = (x: number, w: number): number => Math.max(GAP, Math.min(x, W - GAP - w))
  /**
   * The first free height for a tag at `x`, from `start` (kept inside the photo): down in steps
   * of its height while it still fits, then up from the start. With no free place it keeps the
   * start, inside the photo, and may cover a tag rather than leave the photo.
   */
  function freeY(x: number, start: number, w: number, h: number): number {
    const lowest = H - GAP - h
    const from = Math.max(GAP, Math.min(start, lowest))
    for (let y = from; y <= lowest + 0.5; y += h + 2) if (!hits({ x, y, w, h })) return y
    for (let y = from - h - 2; y >= GAP - 0.5; y -= h + 2) if (!hits({ x, y, w, h })) return y
    return from
  }

  function spotOf(place: TagPlace, w: number, h: number): Spot {
    if (place.kind === 'band') {
      const x = clampX(W - GAP - 2 - w, w)
      return { x, y: freeY(x, place.top * H + GAP, w, h) }
    }
    if (place.kind === 'edge') {
      const { side, from, to } = place
      const along = from > 0.5 ? to * W - w : from * W
      let spot: { x: number; y: number }
      if (side === 'right') spot = { x: W - GAP - w, y: Math.min(to * H + GAP, H - GAP - h) }
      else if (side === 'left') spot = { x: GAP, y: Math.min(to * H + GAP, H - GAP - h) }
      else if (side === 'top') spot = { x: clampX(along, w), y: GAP + 3 }
      else spot = { x: clampX(along, w), y: H - GAP - 3 - h }
      const step = side === 'bottom' ? -(h + 2) : h + 2
      while (hits({ ...spot, w, h }) && spot.y + step >= GAP && spot.y + step + h <= H - GAP) {
        spot.y += step
      }
      return spot
    }
    const [x1, y1, x2, y2] = place.box
    const left = x1 * W
    const right = x2 * W
    const top = y1 * H
    const bottom = y2 * H
    // Across: from the box's left edge, or ending at its right edge when it would run off.
    const outside = left + w > W - GAP ? right - w : left
    const inside = left + GAP + w > W - GAP ? right - GAP - w : left + GAP
    const tries: Spot[] = [
      { x: clampX(outside, w), y: top - h - GAP }, // above the box
      { x: clampX(inside, w), y: top + GAP }, // inside, at its top
      { x: clampX(outside, w), y: bottom + GAP }, // below the box
      { x: clampX(inside, w), y: bottom - h - GAP }, // inside, at its bottom
    ]
    const found = tries.find((spot) => inPhoto({ ...spot, w, h }) && !hits({ ...spot, w, h }))
    if (found) return found
    const x = clampX(inside, w)
    return { x, y: freeY(x, top + GAP, w, h) }
  }

  const spots: Spot[] = new Array<Spot>(tags.length)
  const order = tags
    .map((tag, index) => ({ tag, index }))
    .sort((a, b) => Number(b.tag.place.kind === 'edge') - Number(a.tag.place.kind === 'edge'))
  for (const { tag, index } of order) {
    const spot = spotOf(tag.place, tag.w, tag.h)
    spots[index] = spot
    used.push({ ...spot, w: tag.w, h: tag.h })
  }
  return spots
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
