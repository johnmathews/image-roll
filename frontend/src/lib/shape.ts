/**
 * Which part of a photo is kept, and how it lies: quarter turns, crop, straightening and
 * perspective. The server has the same maths (`src/image_roll/edit/shape.py`), and one file of
 * cases holds the two together (`__tests__/shapeCases.spec.ts`): change both or neither.
 * docs/edit.md §1 says what each step is for. `lib/crop.ts` has what a hand does to a crop.
 *
 * Four systems of coordinates occur, all with y down:
 *
 * - file pixels: a point of the file, upright by its EXIF, from 0 to its width and height
 * - shares: 0 to 1 across and down the frame. The crop is kept in them
 * - the plane: the frame's centre at 0 and its corners at a distance of 1. The turn and the
 *   perspective act here, so that they are the same for each size and proportion
 * - result pixels
 *
 * The file's quarter turns come first, and the other three are of the photo as it is seen after
 * them. `frameOf`, `cut` and a `Lying` have the frame and the place of the file before them. All
 * else here and in `lib/crop.ts` takes the two after them: `turnedFrame`, `turnedRect` (ADR-0053).
 */

/** A rectangle in shares of a frame. */
export interface Rect {
  left: number
  top: number
  width: number
  height: number
}

export const RATIOS = ['free', 'original', '3:2', '4:3', '1:1', '16:9'] as const
export type Ratio = (typeof RATIOS)[number]

/** The part of an edit that says where, and nothing of tones. The fields are the document's. */
export interface Shape {
  /** Quarter turns clockwise, 0 to 3. The file is turned first, and all else holds after that. */
  turn: number
  /** Tenths of a degree, clockwise. */
  straighten: number
  vertical: number
  horizontal: number
  crop: Rect | null
  ratio: Ratio
  ratio_turned: boolean
  /** Whether a hand drew the crop past the camera's own picture, which only the RAW has room for. */
  beyond_camera: boolean
}

/** The photo as it stands, with nothing cropped. */
export const NO_CROP: Omit<Shape, 'turn'> = Object.freeze({
  straighten: 0,
  vertical: 0,
  horizontal: 0,
  crop: null,
  ratio: 'original',
  ratio_turned: false,
  beyond_camera: false,
})
export const NO_SHAPE: Shape = Object.freeze({ turn: 0, ...NO_CROP })

export const STRAIGHTEN_RANGE = { min: -150, max: 150, step: 1 } as const
export const LEAN_RANGE = { min: -100, max: 100, step: 1 } as const

export interface Size {
  width: number
  height: number
}

/**
 * What a shape is measured in: the picture of the shot's RAW, or of its only file. `camera` is
 * where the camera's own JPG or HEIC lies in it. The camera can have cropped it.
 */
export interface Frame extends Size {
  camera: Rect
}

export type Point = readonly [x: number, y: number]
/** Three rows of three. */
export type Matrix = readonly number[]
/** The points with `a x + b y <= c`. */
export type Side = readonly [a: number, b: number, c: number]
export type Space = readonly [x: number, y: number, z: number]

export const WHOLE: Rect = Object.freeze({ left: 0, top: 0, width: 1, height: 1 })

const PROPORTIONS: Partial<Record<Ratio, number>> = {
  '3:2': 3 / 2,
  '4:3': 4 / 3,
  '1:1': 1,
  '16:9': 16 / 9,
}

/**
 * What a perspective of 100 is: how much nearer the frame's corner comes, as a share. Two at 100
 * make 0.57, so no point of a photo of any proportion ever reaches the horizon, at 1.
 */
const STRENGTH = 0.4
/** The focal length the perspective takes for granted, in half diagonals: 35 mm on full frame. */
const LENS = 1.62
/** How much a change of a crop's size weighs against a move of its centre. */
const SIZE_WEIGHT = 2
/** Shares have 6 decimals. An edge this little off a whole pixel, in shares, is on it. */
const ROUNDING = 1.5e-6
/** How far past a side a point may lie and still count as inside, in the plane. */
export const TOUCHING = 1e-9

/** The frame of a shot from the sizes of its RAW and its JPG or HEIC, or of its only file. */
export const frameOf = (raw: Size, camera: Size = raw): Frame => {
  // The camera's picture is taken to lie in the middle, as large as it can. That is a definition,
  // so a shape on the JPG never moves. How the RAW lies beside it comes from the server.
  const scale = Math.min(raw.width / camera.width, raw.height / camera.height)
  const width = (camera.width * scale) / raw.width
  const height = (camera.height * scale) / raw.height
  return {
    width: raw.width,
    height: raw.height,
    camera: { left: (1 - width) / 2, top: (1 - height) / 2, width, height },
  }
}

/** What `quarters` comes to between 0 and 3, for a turn back too. */
const within4 = (quarters: number): number => ((quarters % 4) + 4) % 4

/** Where a rectangle lies once its frame is turned clockwise by so many quarters. */
export function turnedRect(rect: Rect, quarters = 1): Rect {
  let { left, top, width, height } = rect
  for (let n = within4(quarters); n > 0; n -= 1)
    [left, top, width, height] = [1 - top - height, left, height, width]
  return { left, top, width, height }
}

/** The frame of the photo turned clockwise by so many quarters. */
export function turnedFrame({ width, height, camera }: Frame, quarters: number): Frame {
  const sides = within4(quarters) % 2 === 1 ? { width: height, height: width } : { width, height }
  return { ...sides, camera: turnedRect(camera, quarters) }
}

/**
 * The shape whose picture is that of `shape`, turned clockwise by so many quarters. The crop turns
 * with the photo, and what was a lean of one side is one of the next. It is exact: four quarters
 * give the same shape again.
 */
export function turned(shape: Shape, quarters = 1): Shape {
  let now = shape
  for (let n = within4(quarters); n > 0; n -= 1) {
    const crop = now.crop === null ? null : turnedRect(now.crop)
    now = {
      ...now,
      turn: (now.turn + 1) % 4,
      // A crop is kept with 6 decimals. `+ 0` and `0 -` make the 0 that comes out as -0 a plain one.
      crop: crop && { ...crop, left: Math.round(crop.left * 1e6) / 1e6 + 0 },
      vertical: 0 - now.horizontal,
      horizontal: now.vertical,
    }
  }
  return now
}

/** Half the frame's sides in the plane. */
export const halfOf = ({ width, height }: Size): Point => {
  const diagonal = Math.sqrt(width * width + height * height)
  return [width / diagonal, height / diagonal]
}

/**
 * True where the photo is neither straightened nor leaned, so its pixels stay as they are. Quarter
 * turns only change their order.
 */
export const isStraight = ({ straighten, vertical, horizontal }: Shape): boolean =>
  straighten === 0 && vertical === 0 && horizontal === 0

/** A shape on one file: the size of the result, and where its corners are in the file. */
export interface Cut extends Size {
  /** From result pixels to file pixels. */
  matrix: Matrix
  /** Top left, top right, bottom right, bottom left. */
  corners: [Point, Point, Point, Point]
}

/**
 * What a shape makes of a file with `size`. `place` is where the file lies in the shot's frame:
 * `frame.camera` for the JPG of a shot with a RAW, and what the server measured for the RAW. The
 * size is whole pixels, no larger than the crop, and the nearest to its ratio. All three are those
 * of the file before the shape's quarter turns.
 */
export function cut(shape: Shape, size: Size): Cut
export function cut(shape: Shape, size: Size, frame: Frame, place: Rect): Cut
export function cut(
  shape: Shape,
  size: Size,
  frame: Frame = frameOf(size),
  place: Rect = WHOLE,
): Cut {
  // The picture is that of the same shape before the quarter turns, turned. Worked out so, both
  // have the same pixels: the maths is the same for a turned photo, but not how it rounds.
  const flat = flatCut(turned(shape, -shape.turn), size, frame, place)
  const matrix = times(flat.matrix, turnBack(flat, shape.turn))
  const { width, height } = shape.turn % 2 === 1 ? { width: flat.height, height: flat.width } : flat
  return {
    width,
    height,
    matrix,
    corners: [
      put(matrix, [0, 0]),
      put(matrix, [width, 0]),
      put(matrix, [width, height]),
      put(matrix, [0, height]),
    ],
  }
}

/** From pixels of a picture turned by so many quarters to those of the picture before that. */
function turnBack({ width, height }: Size, quarters: number): Matrix {
  if (quarters === 1) return [0, 1, 0, -1, 0, height, 0, 0, 1]
  if (quarters === 2) return [-1, 0, width, 0, -1, height, 0, 0, 1]
  if (quarters === 3) return [0, -1, width, 1, 0, 0, 0, 0, 1]
  return [1, 0, 0, 0, 1, 0, 0, 0, 1]
}

/** `cut` for a shape without quarter turns. */
function flatCut(shape: Shape, size: Size, frame: Frame, place: Rect): Size & { matrix: Matrix } {
  const kept = shown(shape, frame, place)
  const [left, across] = whole(
    ((kept.left - place.left) / place.width) * size.width,
    ((kept.left + kept.width - place.left) / place.width) * size.width,
    (ROUNDING * size.width) / place.width,
  )
  const [top, down] = whole(
    ((kept.top - place.top) / place.height) * size.height,
    ((kept.top + kept.height - place.top) / place.height) * size.height,
    (ROUNDING * size.height) / place.height,
  )
  const [width, height] = inRatio(across, down, proportion(shape, frame))
  const start = [1, 0, left, 0, 1, top, 0, 0, 1]
  let matrix: Matrix = start
  if (!isStraight(shape)) {
    const plane = planeOf(size, frame, place)
    matrix = times(times(inverse(plane), times(inverse(bend(shape, halfOf(frame))), plane)), start)
  }
  return { width, height, matrix }
}

/**
 * The first of the whole pixels between two edges, and how many there are. Where there is none it
 * is the one pixel of the file that the middle lies in.
 */
function whole(start: number, end: number, slack: number): [first: number, count: number] {
  // `+ 0` makes the 0 that comes out as -0 a plain one.
  const first = Math.ceil(start - slack) + 0
  const last = Math.floor(end + slack)
  return last > first ? [first, last - first] : [Math.floor((start + end) / 2), 1]
}

/** The size nearest to the ratio that is no larger, with one of the two sides kept. */
function inRatio(across: number, down: number, asked: number | null): [number, number] {
  if (asked === null) return [across, down]
  const wantedDown = Math.max(1, Math.floor(across / asked + 0.5))
  if (wantedDown <= down) return [across, wantedDown]
  return [Math.max(1, Math.min(across, Math.floor(down * asked + 0.5))), down]
}

/** From pixels of a file to the plane. */
function planeOf(size: Size, frame: Frame, place: Rect): Matrix {
  const [x, y] = halfOf(frame)
  return [
    (2 * x * place.width) / size.width,
    0,
    2 * x * (place.left - 0.5),
    0,
    (2 * y * place.height) / size.height,
    2 * y * (place.top - 0.5),
    0,
    0,
    1,
  ]
}

/**
 * The CSS transform that lays the whole file on a frame drawn `on` pixels large, before the crop.
 * The element is the file's picture after its quarter turns, at its size in that frame (`place.width * on.width` and so
 * on), with its top left at the frame's and `transform-origin: 0 0`.
 */
export function cssMatrix(shape: Shape, frame: Frame, place: Rect, on: Size): string {
  const element = { width: place.width * on.width, height: place.height * on.height }
  const toPlane = planeOf(element, frame, place)
  const fromPlane = inverse(planeOf(on, frame, WHOLE))
  const all = times(fromPlane, times(bend(shape, halfOf(frame)), toPlane))
  const [a, b, c, d, e, f, g, h] = all.map((value) => value / all[8]!)
  const columns = [a, d, 0, g, b, e, 0, h, 0, 0, 1, 0, c, f, 0, 1]
  return `matrix3d(${columns.map((value) => Number(value!.toFixed(12))).join(', ')})`
}

/**
 * Whether the photo stands upright, as the camera made it. `frame` is as it is seen after `turn`
 * quarters. A square lies on its side, and stands once it is turned, as any lying photo does.
 */
export function isUpright({ width, height, camera }: Frame, turn: number): boolean {
  const [across, down] = [width * camera.width, height * camera.height]
  return across < down || (across === down && turn % 2 === 1)
}

/**
 * The width of the crop for each pixel of its height, or null where it is free. A ratio lies as
 * the photo does, on its side or upright, and the other way when turned. A free crop that nobody
 * has drawn yet has the photo's own.
 */
export function proportion(shape: Shape, frame: Frame): number | null {
  const { ratio, ratio_turned, crop, turn } = shape
  if (ratio === 'free' && crop !== null) return null
  const own = (frame.width * frame.camera.width) / (frame.height * frame.camera.height)
  const named = PROPORTIONS[ratio]
  const asked = named === undefined ? own : isUpright(frame, turn) ? 1 / named : named
  return ratio_turned ? 1 / asked : asked
}

/**
 * The crop as it was asked for, whatever the photo has room for. Without a crop it is the largest
 * of the ratio in the middle of the camera's picture.
 *
 * The document keeps a crop as a hand drew it. Another ratio, or its sides swapped, is worked out
 * from that each time, so going back gives what was there.
 */
export function wanted(shape: Shape, frame: Frame): Rect {
  if (shape.crop !== null) return refitted(shape.crop, shape, frame)
  const { camera } = frame
  const asked = proportion(shape, frame)
  const own = shape.ratio === 'free' || shape.ratio === 'original'
  if (asked === null || (own && !shape.ratio_turned)) return camera
  const across = (asked * frame.height) / frame.width
  const width = Math.min(camera.width, camera.height * across)
  const height = width / across
  return {
    left: camera.left + (camera.width - width) / 2,
    top: camera.top + (camera.height - height) / 2,
    width,
    height,
  }
}

/**
 * A drawn crop in the ratio asked for: the same area and centre, as far as there is room. There is
 * room up to the camera's edge, and up to the frame's for a crop drawn beyond that.
 */
function refitted(crop: Rect, shape: Shape, frame: Frame): Rect {
  let asked = proportion(shape, frame)
  if (asked === null) {
    if (!shape.ratio_turned) return crop
    asked = (crop.height * frame.height) / (crop.width * frame.width)
  }
  const across = (asked * frame.height) / frame.width
  if (Math.abs(crop.width - crop.height * across) <= ROUNDING * (1 + across)) return crop
  const limits = shape.beyond_camera ? WHOLE : frame.camera
  const area = crop.width * crop.height
  const width = Math.min(Math.sqrt(area * across), limits.width, limits.height * across)
  const height = width / across
  const left = crop.left + (crop.width - width) / 2
  const top = crop.top + (crop.height - height) / 2
  return {
    left: Math.max(limits.left, Math.min(limits.left + limits.width - width, left)),
    top: Math.max(limits.top, Math.min(limits.top + limits.height - height, top)),
    width,
    height,
  }
}

/**
 * The crop with no empty corner that is nearest to the one asked for: the same one where that has
 * none. Otherwise it moves and shrinks in one go and keeps its proportions. The document keeps the
 * crop that was asked for, so it comes back by itself when the photo is turned back.
 *
 * A crop is kept inside the camera's picture on both files, turned or not, so both show the same
 * part. Only one that a hand drew beyond that picture has the RAW's room. On the camera's picture
 * it is cut to the edge, and it returns with the RAW.
 */
export function shown(shape: Shape, frame: Frame, place: Rect): Rect {
  const { camera } = frame
  let crop = wanted(shape, frame)
  if (shape.beyond_camera && sameRect(place, camera) && proportion(shape, frame) === null)
    crop = cutTo(crop, camera)
  // The RAW can lack a pixel that the camera's picture has.
  for (const space of shape.beyond_camera ? [place] : [camera, place])
    crop = fitted(crop, frame, room(shape, frame, space))
  return crop
}

const sameRect = (one: Rect, other: Rect): boolean =>
  one.left === other.left &&
  one.top === other.top &&
  one.width === other.width &&
  one.height === other.height

/**
 * The part of a free crop that the camera's picture has. A crop with less than half of its width
 * or height there stays as it is, and is moved in instead.
 */
function cutTo(crop: Rect, camera: Rect): Rect {
  const left = Math.max(crop.left, camera.left)
  const top = Math.max(crop.top, camera.top)
  const width = Math.min(crop.left + crop.width, camera.left + camera.width) - left
  const height = Math.min(crop.top + crop.height, camera.top + camera.height) - top
  if (width < crop.width / 2 || height < crop.height / 2) return crop
  return { left, top, width, height }
}

function fitted(crop: Rect, frame: Frame, sides: readonly Side[]): Rect {
  const half = halfOf(frame)
  const across = crop.width * half[0]
  const down = crop.height * half[1]
  const start: Space = [
    (2 * crop.left + crop.width - 1) * half[0],
    (2 * crop.top + crop.height - 1) * half[1],
    SIZE_WEIGHT,
  ]
  const point = nearest(
    start,
    sides.map(([a, b, limit]): Wall => {
      const reach = (Math.abs(a) * across + Math.abs(b) * down) / SIZE_WEIGHT
      return [[a, b, reach], limit]
    }),
  )
  if (point === start) return crop
  const [x, y, weighed] = point
  const size = weighed / SIZE_WEIGHT
  const width = crop.width * size
  const height = crop.height * size
  return {
    left: (x / half[0] + 1 - width) / 2,
    top: (y / half[1] + 1 - height) / 2,
    width,
    height,
  }
}

/**
 * Where the four corners of a file go once it is straightened, in shares of the frame: top left, top
 * right, bottom right, bottom left. `place` is where the file lies before that.
 */
export function outlineOf(shape: Shape, frame: Frame, place: Rect): [Point, Point, Point, Point] {
  const half = halfOf(frame)
  const bent = bend(shape, half)
  const corner = (x: number, y: number): Point => {
    const [toX, toY] = put(bent, [(2 * x - 1) * half[0], (2 * y - 1) * half[1]])
    return [(toX / half[0] + 1) / 2, (toY / half[1] + 1) / 2]
  }
  const right = place.left + place.width
  const bottom = place.top + place.height
  return [
    corner(place.left, place.top),
    corner(right, place.top),
    corner(right, bottom),
    corner(place.left, bottom),
  ]
}

/**
 * Where a crop may lie, in the plane: inside `place` before and after it is straightened. It never
 * leaves the frame, whatever `place` is. A strong perspective can move a small place off itself.
 * The room then goes as far as where the place's middle went, so there is always some.
 */
export function room(shape: Shape, frame: Frame, place: Rect): Side[] {
  const half = halfOf(frame)
  const bent = bend(shape, half)
  const left = (2 * place.left - 1) * half[0]
  const top = (2 * place.top - 1) * half[1]
  const right = left + 2 * place.width * half[0]
  const bottom = top + 2 * place.height * half[1]
  const corners = (
    [
      [left, top],
      [right, top],
      [right, bottom],
      [left, bottom],
    ] as const
  ).map((corner) => put(bent, corner))
  const [middleX, middleY] = put(bent, [(left + right) / 2, (top + bottom) / 2])
  return [
    [1, 0, Math.min(Math.max(right, middleX), half[0])],
    [-1, 0, Math.min(Math.max(-left, -middleX), half[0])],
    [0, 1, Math.min(Math.max(bottom, middleY), half[1])],
    [0, -1, Math.min(Math.max(-top, -middleY), half[1])],
    ...corners.map(([x, y], each): Side => {
      const [toX, toY] = corners[(each + 1) % 4]!
      const length = Math.sqrt((toX - x) * (toX - x) + (toY - y) * (toY - y))
      const a = (toY - y) / length
      const b = (x - toX) / length
      return [a, b, a * x + b * y]
    }),
  ]
}

/**
 * What the shape does to a point of the plane: the turn, the perspective, then the fit. The
 * perspective is what aiming the camera elsewhere would have done, with a lens of `LENS`. The fit
 * makes the picture as much smaller as it takes for the middles of the frame's four sides to stay
 * inside the frame, so that a crop can reach them.
 */
function bend({ straighten, vertical, horizontal }: Shape, half: Point): Matrix {
  const angle = ((straighten / 10) * Math.PI) / 180
  const cos = Math.cos(angle)
  const sin = Math.sin(angle)
  const turn = [cos, -sin, 0, sin, cos, 0, 0, 0, 1]
  if (vertical === 0 && horizontal === 0) return turn
  const p = (-STRENGTH * horizontal) / 100
  const q = (STRENGTH * vertical) / 100
  const steep = p * p + q * q
  const longer = (Math.sqrt(1 + LENS * LENS * steep) - 1) / steep
  const both = longer * p * q
  const aimed = [1 + longer * p * p, both, 0, both, 1 + longer * q * q, 0, p, q, 1]
  const middles = (
    [
      [0, -half[1]],
      [0, half[1]],
      [-half[0], 0],
      [half[0], 0],
    ] as const
  ).map((middle) => put(aimed, middle))
  const xs = middles.map(([x]) => x)
  const ys = middles.map(([, y]) => y)
  const [lowX, highX] = [Math.min(...xs), Math.max(...xs)]
  const [lowY, highY] = [Math.min(...ys), Math.max(...ys)]
  const smaller = Math.max(1, (highX - lowX) / (2 * half[0]), (highY - lowY) / (2 * half[1]))
  const fit = [
    1 / smaller,
    0,
    -(lowX + highX) / 2 / smaller,
    0,
    1 / smaller,
    -(lowY + highY) / 2 / smaller,
    0,
    0,
    1,
  ]
  return times(fit, times(aimed, turn))
}

/** The points with `normal . point <= limit`. */
export type Wall = readonly [normal: Space, limit: number]

/**
 * The point nearest to `start` that is inside every wall. It lies on none of them, on one, on two
 * or on three, and there are few enough to try them all.
 */
export function nearest(start: Space, walls: readonly Wall[]): Space {
  const inside = (point: Space): boolean =>
    walls.every(([normal, limit]) => dot(normal, point) <= limit + TOUCHING)
  if (inside(start)) return start
  let best = start
  let least = Infinity
  const attempt = (...chosen: Wall[]): void => {
    const point = onto(start, chosen)
    if (point === null || !inside(point)) return
    const away = Math.sqrt(
      (point[0] - start[0]) ** 2 + (point[1] - start[1]) ** 2 + (point[2] - start[2]) ** 2,
    )
    if (away < least - 1e-12) [best, least] = [point, away]
  }
  walls.forEach((one) => attempt(one))
  walls.forEach((one, i) => walls.slice(i + 1).forEach((two) => attempt(one, two)))
  walls.forEach((one, i) =>
    walls
      .slice(i + 1)
      .forEach((two, j) => walls.slice(i + j + 2).forEach((three) => attempt(one, two, three))),
  )
  return best
}

/** The point nearest to `start` that lies on each of up to three walls. */
function onto(start: Space, walls: readonly Wall[]): Space | null {
  const count = walls.length
  // The point is start less a mix of the normals. A 3 by 3 system, with ones for absent walls.
  const system = Array.from({ length: 9 }, (_, at) => {
    const [i, j] = [Math.floor(at / 3), at % 3]
    if (i < count && j < count) return dot(walls[i]![0], walls[j]![0])
    return i === j ? 1 : 0
  })
  if (Math.abs(determinant(system)) < 1e-12) return null
  const back = inverse(system)
  const over = walls.map(([normal, limit]) => dot(normal, start) - limit)
  const share = walls.map((_, i) =>
    over.reduce((sum, value, j) => sum + back[3 * i + j]! * value, 0),
  )
  const along = (axis: 0 | 1 | 2): number =>
    start[axis] - share.reduce((sum, value, i) => sum + value * walls[i]![0][axis], 0)
  return [along(0), along(1), along(2)]
}

const dot = (one: Space, other: Space): number =>
  one[0] * other[0] + one[1] * other[1] + one[2] * other[2]

export function put(matrix: Matrix, [x, y]: Point): Point {
  const row = (at: number): number => matrix[at]! * x + matrix[at + 1]! * y + matrix[at + 2]!
  return [row(0) / row(6), row(3) / row(6)]
}

const times = (one: Matrix, other: Matrix): Matrix =>
  Array.from({ length: 9 }, (_, at) => {
    const [row, column] = [3 * Math.floor(at / 3), at % 3]
    return (
      one[row]! * other[column]! +
      one[row + 1]! * other[3 + column]! +
      one[row + 2]! * other[6 + column]!
    )
  })

type Nine = [number, number, number, number, number, number, number, number, number]

const determinant = (matrix: Matrix): number => {
  const [a, b, c, d, e, f, g, h, k] = matrix as Nine
  return a * (e * k - f * h) + b * (f * g - d * k) + c * (d * h - e * g)
}

function inverse(matrix: Matrix): Matrix {
  const [a, b, c, d, e, f, g, h, k] = matrix as Nine
  const size = determinant(matrix)
  return [
    e * k - f * h,
    c * h - b * k,
    b * f - c * e,
    f * g - d * k,
    a * k - c * g,
    c * d - a * f,
    d * h - e * g,
    b * g - a * h,
    a * e - b * d,
  ].map((value) => value / size)
}
