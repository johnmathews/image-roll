/** Why a photo can't be drawn. The view has a sentence for each kind (docs/frontend.md §17.3). */
export type DrawingFailure =
  /** The browser has no WebGL2, or its graphics card refuses the program. */
  | 'no_webgl'
  /** The graphics card was taken away: too many pages, a sleep, a driver that restarted. */
  | 'lost'
  /** The picture, or the canvas, has more pixels on a side than the graphics card or the browser takes. */
  | 'too_large'
  /** The graphics card has no memory left for it. */
  | 'no_memory'
  /** A file did not come. `cause` is the ApiError. */
  | 'not_loaded'
  /** A file came and is not whole, or is no picture. */
  | 'damaged'
  /** The edit has a preset that the photo can't have, or not any more. */
  | 'preset_gone'
  /** Only of a small picture: its photo or the graphics card went before it was made. Not to show. */
  | 'stopped'
  /** A fault in the app itself. `cause` is the error. */
  | 'unexpected'

export class DrawingError extends Error {
  readonly kind: DrawingFailure

  constructor(kind: DrawingFailure, message: string, options?: ErrorOptions) {
    super(message, options)
    this.name = 'DrawingError'
    this.kind = kind
  }
}
