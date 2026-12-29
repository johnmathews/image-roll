/**
 * The shapes the review API returns, written from docs/api.md §3 and §4.
 *
 * The API's OpenAPI document types its request bodies and leaves every response as free JSON,
 * so these types are the contract's only written form on this side. e2e/api-contract.spec.ts
 * checks them against a running server: the paths and methods in /api/openapi.json, the enums,
 * and the keys of each real response.
 */
import type { Drawing } from '@/lib/drawing'

/**
 * What the server stores: undecided or keep (ADR-0013). On screen a shot that is not kept is Rejected
 * or Not viewed, by `viewed` (ADR-0056). Every shot starts undecided, and only a shot marked
 * keep goes on: at Approve every other shot is set aside and later deleted.
 */
export type Decision = 'keep' | 'undecided'
/**
 * What became of a shot once its roll is past review: kept (on its way to Immich and the
 * library, or there), `not_kept` (still in the inbox until the roll is closed), set aside (in
 * `set_aside.path`) or deleted. Null while the roll is in review.
 */
export type Outcome = 'kept' | 'not_kept' | 'set_aside' | 'deleted'
/**
 * A roll's states, in the order a roll goes through them (docs/catalogue.md §4). `nothing_kept`
 * is an approved roll with no shot kept. A roll is `closed` once its kept files are in the
 * library and every other file is set aside.
 */
export const ROLL_STATES = [
  'ingested',
  'analysed',
  'approved',
  'uploaded',
  'nothing_kept',
  'closed',
] as const
export type RollState = (typeof ROLL_STATES)[number]
export type UploadStatus = 'none' | 'ready' | 'uploading' | 'failed'
export type GroupKind = 'burst' | 'similar' | 'single'
/** The analysis's hint. `skip` marks a clear failure. Neither is a decision. */
export type Suggestion = 'pick' | 'skip' | 'none'
export type ShotShape = 'raw+rendered' | 'raw' | 'rendered' | 'live_photo' | 'video' | 'other'
export type FileKind = 'raw' | 'rendered' | 'video' | 'sidecar' | 'other'

/**
 * In review, `kept` is the shots marked keep and `not_kept` every other shot. Past review they
 * say what the approval did, read from the files (§4.2). `deleted` is how many of the shots not
 * kept have had their files deleted.
 */
export interface Counts {
  shots: number
  kept: number
  not_kept: number
  /** The shots neither kept nor viewed. 0 past review. */
  not_viewed: number
  deleted: number
  videos: number
}

export interface UploadInfo {
  status: UploadStatus
  /** Text for a person when the roll needs attention, or null. */
  reason: string | null
}

/** One roll as `GET /api/rolls` lists it (§4.2). */
export interface RollSummary {
  name: string
  source: string
  state: RollState
  /** True while decisions can change. */
  reviewable: boolean
  created_at: string
  counts: Counts
  upload: UploadInfo
  /** True when `state` is `closed`. */
  closed: boolean
  /** How many days a file of a rejected shot stays set aside before it is deleted. */
  retention_days: number
  /** Where the roll's set-aside files are and when they go. Null unless closed with files set aside. */
  set_aside: SetAside | null
  /**
   * The kept files Immich does not hold although the upload finished: immich-go left them out,
   * or the checksum check after it did not find them (§4.2.2, ADR-0014, ADR-0019). Null until the upload is recorded: under review, approved, nothing kept.
   */
  not_in_immich: NotInImmich | null
  /**
   * The finished photos of the roll's edits (§4.22). Null under review, and for a roll without any.
   * A server from before them leaves it out.
   */
  finished_photos?: FinishedPhotos | null
}

/** How the finished photos of a roll stand (§4.22). Each is counted once. */
export interface FinishedPhotos {
  in_immich: number
  /** 1 while the server makes one of this roll's, else 0. */
  making: number
  /** To be made, or made and to be sent. */
  waiting: number
  failed: number
  /** When the quiet hours end, ISO 8601 with the owner's offset, while they keep photos waiting or
   *  keep failed ones from being tried again. */
  waits_until: string | null
  /** A photo waits to be made and its service has not come for two minutes. Sentences to show. */
  not_started: { message: string; hint: string } | null
  failures: FinishedPhotoFailure[]
}

export type FinishedPhotoFault =
  | 'program'
  | 'no_room'
  | 'disk'
  | 'memory'
  | 'no_answer'
  | 'refused'
  | 'unknown'
  | 'preset_gone'
  | 'preset_damaged'
  | 'original'
  | 'no_picture'
  | 'recipe'
  | 'in_trash'

export interface FinishedPhotoFailure {
  id: number
  shot_key: string
  /** The shot's name, for example `DSCF0074`. */
  name: string
  kind: FinishedPhotoFault
  /** What happened and what to do, in whole sentences. */
  reason: string
  /** When the server tries it again by itself: with its next run once that is past. Null when it
   *  does not. */
  next_try_at: string | null
  /** Whether `POST …/finished-photos/retry` puts this one back. */
  can_retry: boolean
}

/** `POST /api/rolls/{name}/finished-photos/retry` (§4.22). */
export interface FinishedPhotosRetried {
  roll: string
  /** How many failed photos were put back. */
  retried: number
  finished_photos: FinishedPhotos | null
}

/** `GET /api/rolls/{name}/ready-to-edit` (§4.23): the kept shots with a RAW file. */
export interface ReadyToEdit {
  /** Those that Edit opens at once. */
  ready: number
  of: number
  /** Not ready, and not tried again by the server itself. */
  given_up: number
  /** The end of the quiet hours, with the offset of their zone, while they last: also with nothing
   *  left to prepare, for each answer reads the dataset. */
  waits_until: string | null
  /** Why the rest waits until a person does something. */
  held_up_by: 'no_room' | 'program' | 'not_started' | null
}

/** A keeper whose finished photo would fail, were the roll approved now (§4.22). With the kind
 *  `disk` the approval itself is refused, `luts_not_read`, until the server's disk works. */
export interface CannotBeFinished {
  shot_id: number
  name: string
  kind: FinishedPhotoFault
  reason: string
}

/** The files of an uploaded or closed roll that immich-go left out of the upload (§4.2.2). */
export interface NotInImmich {
  count: number
  /** Every one of them, in the order catalogued. */
  files: NotInImmichFile[]
}

export interface NotInImmichFile {
  /** The file's path in the roll. */
  path: string
  /** Where its copy is, relative to the photos root: `library/YYYY/MM/DD/<name>`. Null until archived. */
  library_path: string | null
  /** What immich-go's log said about it: the event's name, and its reason when the log gives one. */
  reason: string
}

/** What became of the files a closed roll did not keep (§4.2.1). */
export interface SetAside {
  /** The folder that holds them, relative to the photos root: `_rejected/<roll name>`. */
  path: string
  files: number
  shots: number
  /** ISO 8601, in UTC with its offset. */
  set_aside_at: string
  /** The earliest time the files may be deleted, in the same form. */
  delete_after: string
}

/** The roll inside `GET /api/rolls/{name}` (§4.3). */
export interface RollHead extends RollSummary {
  /** The number of actions, decisions and edits together, that an undo can still reverse. */
  undoable: number
  /** The number of undone actions that a redo can bring back. */
  redoable?: number
  /** The keepers whose edit can't become a finished photo as things are. Null past review. */
  cannot_be_finished?: CannotBeFinished[] | null
}

export interface ShotAnalysis {
  /** The shot's place in its group in capture order, from 0. */
  position: number
  rank: number | null
  /** 0 to 100, or null for a shot the analysis could not read. */
  score: number | null
  reasons: string[]
  suggestion: Suggestion
  suggestion_reason: string | null
  has_preview: boolean
  no_preview_reason: string | null
}

export interface ShotFormat {
  kind: FileKind
  format: string
}

/** A shot as the contact sheet draws it (§4.3). */
export interface Shot {
  id: number
  key: string
  name: string
  /** The shot's place on the roll by capture time, from 1. The number under the photo. */
  frame: number
  shape: ShotShape
  decision: Decision
  /**
   * The stars of a kept shot, 1 to 5, or null: a keeper with no stars, or a shot that is not kept
   * (§4.3, mockup 261216-star-ratings). A roll past review keeps its keepers' stars.
   */
  rating: number | null
  /** Whether the reviewer moved on from it or decided on it (§4.3 item 14). A kept shot always is. */
  viewed: boolean
  /** Whether it has a saved edit (§4.20). A server from before edits leaves it out. */
  edited?: boolean
  /** Null while the roll is in review. */
  outcome: Outcome | null
  capture_time: string | null
  format_label: string
  formats: ShotFormat[]
  duration_seconds: number | null
  /** A video's size as shown, a portrait clip upright. Null for every other shape. */
  resolution: { width: number; height: number } | null
  /**
   * Null for any shot of a roll not analysed yet. A video's holds only its poster's state:
   * it has no score, no rank and no suggestion.
   */
  analysis: ShotAnalysis | null
  /** The photo without its edit. */
  thumb_url: string | null
  preview_url: string | null
  /** The photo with its saved edit. Null without one. A server from before them leaves it out. */
  edited_pictures?: EditedPictures | null
}

/** Where the photo with its saved edit is (§4.5.1). Use each address as it comes. */
export interface EditedPictures {
  /** Another address when the edit, its preset's look or the RAW's state changes. */
  thumb_url: string
  preview_url: string
  /** Both addresses give the plain photo when this is not null, and the page has to say so. */
  problem: EditedPictureProblem | null
  /**
   * True for a quick version: the edits on the JPG, until the RAW file is ready. The exact picture has
   * other addresses then. A server from before them leaves it out.
   */
  quick?: boolean
}

export interface EditedPictureProblem {
  code: 'raw_not_ready' | 'preset_missing' | 'damaged' | 'not_made'
  message: string
  hint: string
}

export interface Group {
  id: number
  /** The group's place on the sheet, from 0. */
  position: number
  kind: GroupKind
  capture_time: string | null
  pick_shot_id: number | null
  shots: Shot[]
}

/** `GET /api/rolls/{name}` (§4.3). */
export interface RollDetail {
  roll: RollHead
  groups: Group[]
  not_scored: Shot[]
}

export interface Signal {
  name: string
  value: number
  /** 0 to 1. */
  score: number
  reasons: string[]
}

export interface FileMetadata {
  capture_time: string | null
  utc_offset_minutes: number | null
  make: string | null
  model: string | null
  width: number | null
  height: number | null
  duration_seconds: number | null
  codec: string | null
  content_identifier: string | null
  extra: Record<string, unknown>
}

export interface ShotFile {
  id: number
  path: string
  name: string
  kind: FileKind
  format: string
  size: number
  stage: string
  sha256: string
  metadata: FileMetadata
}

export interface ShotAnalysisFull extends ShotAnalysis {
  analysed_at: string
  signals: Signal[]
}

/** `GET /api/shots/{id}` (§4.4). */
export interface ShotFull extends Omit<Shot, 'analysis'> {
  roll: string
  make: string | null
  model: string | null
  files: ShotFile[]
  /** Null for a shot that can't be edited, such as a video. Left out by a server from before edits. */
  edit?: ShotEdit | null
  analysis: ShotAnalysisFull | null
}

/** What a crop keeps, in shares of the straightened frame: 0 to 1, with 6 decimals at most. */
export interface EditCrop {
  left: number
  top: number
  width: number
  height: number
}

export type EditRatio = 'free' | 'original' | '3:2' | '4:3' | '1:1' | '16:9'

/** The edit of one photo, whole (docs/catalogue.md §16.2). Every number but the crop's is whole. */
export interface EditDocument {
  /** The name of a preset, as in `ShotEdit.presets`. */
  preset: string | null
  /** Tenths of a stop, -50 to 50. */
  exposure: number
  /** These three go from -100 to 100. */
  contrast: number
  shadows: number
  highlights: number
  /** Tones from 0 to 255, or null to leave them. */
  darkest: number | null
  lightest: number | null
  /** At most 5, by the rules of a preset's curve. */
  points: CurvePoint[]
  /** 0 to 100, or null for the preset's own. */
  black_point: number | null
  white_point: number | null
  /** Quarter turns clockwise, 0 to 3. The rest of the shape is of the photo as it is seen after them. */
  turn: number
  /** Tenths of a degree, -150 to 150. Positive is clockwise. */
  straighten: number
  /** These two go from -100 to 100. */
  vertical: number
  horizontal: number
  /** Null for the camera's own edge. A crop of the whole frame can be larger. */
  crop: EditCrop | null
  ratio: EditRatio
  /** Whether the sides of the ratio are swapped. */
  ratio_turned: boolean
  /** Whether a hand drew the crop past the camera's own edge, on the RAW. False without a crop. */
  beyond_camera: boolean
}

/** The edit in `GET /api/shots/{id}` (§4.20). */
export interface ShotEdit {
  /** Stands for the stored edit, and goes back with a save. Null when there is none. */
  version: string | null
  /** With no edit stored, a document that changes nothing. */
  document: EditDocument
  /** The id of the file in `files` that the edit reads. */
  reads: number
  /**
   * The size of the RAW's picture, for a shot with a RAW and a JPG or HEIC: what `frameOf` takes.
   * It is that before the edit's own quarter turns, so it doesn't change with the document.
   * Null for a shot with one file or an unknown size, and the picture on show is the frame then.
   */
  frame?: { width: number; height: number } | null
  /** The presets that this photo can have, by name. */
  presets: string[]
  /** Why there are none: no RAW, no preset was fitted to its camera, or their LUTs are damaged. */
  presets_off: 'no_raw' | 'no_preset_fits' | 'damaged' | null
  /** The edit has a preset that is not in `presets` any more. */
  preset_missing: boolean
}

/** The body of `PUT /api/shots/{id}/edit` (§4.20). */
export interface EditSave {
  /** The version that the change was made on. */
  version: string | null
  /** Null removes the edit. */
  document: EditDocument | null
}

/** The answer to `PUT /api/shots/{id}/edit` (§4.20) and to `POST /api/shots/{id}/edit/turn` (§4.26). */
export interface EditResult {
  roll: string
  shot_id: number
  /** Identifies the save for undo. Null when nothing changed. */
  action: string | null
  edit: ShotEdit
  /** As on the shot. */
  edited_pictures?: EditedPictures | null
  undoable: number
  redoable?: number
}

/** `GET /api/shots/{id}/auto-exposure` (§4.24). */
export interface AutoExposure {
  /** True when a dark photo is left alone, for a lighter exposure would turn too much of it white. */
  held_back: boolean
  /** In tenths of a stop. */
  exposure: number
}
/** `POST /api/shots/{id}/edit/auto-exposure` (§4.24). `changed` is false when nothing was saved. */
export interface AutoExposureResult extends EditResult, AutoExposure {
  changed: boolean
}

/** `GET /api/rolls/{name}/edited-pictures` (§4.25). */
export interface EditedPicturesNow {
  /** By the shot's id. Null for a shot without an edit. */
  edited_pictures: Record<string, EditedPictures | null>
  /** In seconds. Null when nothing changes soon: then not before something changed on the page. */
  ask_again_after: number | null
}

/** How far the RAW file of a shot is (§4.21). */
export type RawState =
  'not_asked' | 'waiting' | 'waiting_for_analysis' | 'preparing' | 'ready' | 'failed'

/** `GET` and `POST /api/shots/{id}/raw` (§4.21). */
export interface RawFile {
  state: RawState
  file: string
  /** The roll that the server analyses first, in `waiting_for_analysis`. */
  analysis: { roll: string; done: number; total: number; eta_seconds: number | null } | null
  /** Why it could not be prepared, in `failed`: sentences for a person. */
  reason: { code: string; message: string; hint: string } | null
  /** The reduced picture and what draws an edit on it, in `ready`. */
  picture: { url: string; width: number; height: number } | null
  drawing: Drawing | null
}

/** A position on the photo: a fraction of its width (`x`) and of its height (`y`), 0 to 1. */
export type OverlayPoint = [x: number, y: number]

/** The roles the overlay draws. A minor object is left out (§4.17). */
export type OverlayRole = 'subject' | 'supporting' | 'competing'

export interface OverlayObject {
  left: number
  top: number
  right: number
  bottom: number
  /** The COCO class as the model names it: "person", "diningtable". */
  name: string
  role: OverlayRole
}

export type OverlaySide = 'top' | 'right' | 'bottom' | 'left'

export interface OverlaySubject {
  /** Closed lines round the subject, one per separate part. */
  outlines: OverlayPoint[][]
  /** Left, top, right and bottom round the subject, or null with no subject. */
  box: [number, number, number, number] | null
  /** Each stretch of a side the subject touches, as fractions along that side. */
  edges: { side: OverlaySide; from: number; to: number }[]
}

export type OverlayBandName = 'foreground' | 'middle' | 'background'

export interface OverlayBand {
  band: OverlayBandName
  share: number
  /** Where the band starts, from the top. */
  top: number
  /** True for the band that holds the subject. */
  subject: boolean
}

/**
 * A band's area as closed paths on the photo, filled with SVG's `evenodd` rule so a hole is a
 * path inside another. The regions of one overlay tile the photo.
 */
export interface OverlayRegion {
  band: OverlayBandName
  outlines: OverlayPoint[][]
}

export interface OverlayDepth {
  /** Where one band meets the next. Drawn only with the pale-to-deep colours. */
  lines: OverlayPoint[][]
  bands: OverlayBand[]
  /** One per band present, near to far: the shaded areas. */
  regions: OverlayRegion[]
}

/** `GET /api/shots/{id}/overlay` (§4.17): what the composition overlay draws. A part not read is null. */
export interface Overlay {
  aspect: number | null
  objects: OverlayObject[] | null
  subject: OverlaySubject | null
  depth: OverlayDepth | null
}

/** The depth layer's colours: three hues (the default) or pale to deep, far to near. */
export type DepthColours = 'hues' | 'ramp'

/** `GET` and `PUT /api/preferences`: the reviewer's own choices, kept for the account. */
export interface Preferences {
  depth_colours: DepthColours
}

export interface DecisionChange {
  shot_id: number
  from: Decision
  to: Decision
  /**
   * The stars before and after: a change of rating alone is a change too (§4.6). A server from
   * before ratings leaves them out.
   */
  from_rating?: number | null
  to_rating?: number | null
  /** Whether it was viewed, before and after. */
  from_viewed: boolean
  to_viewed: boolean
}

/** The answer to both decision routes (§4.6). */
export interface DecisionResult {
  roll: string
  /** Identifies the action for undo. Null when nothing changed. */
  action: string | null
  decision: Decision
  changed: DecisionChange[]
  unchanged: number[]
  counts: Counts
  undoable: number
  redoable?: number
}

/** The answer to `POST /api/rolls/{name}/viewed` (§4.27). */
export interface ViewedResult {
  counts: Counts
  /** Those of the request's shots that are marked keep: they have no cross, whatever was sent. */
  kept?: number[]
}

/** `POST /api/rolls/{name}/undo` and `POST /api/rolls/{name}/redo` (§4.7). */
export interface UndoResult {
  roll: string
  /** The action that was undone, or the new one that a redo made. */
  action: string
  /** Empty when it was an edit. */
  restored: DecisionChange[]
  /** The shot whose edit was put back, and whether it has one now. Null for a decision. */
  edit?: { shot_id: number; edited: boolean; edited_pictures?: EditedPictures | null } | null
  counts: Counts
  undoable: number
  redoable?: number
}

/** `POST /api/rolls/{name}/approve` (§4.9). */
export interface ApproveResult {
  roll: RollSummary
  status: 'promoted' | 'nothing_to_upload'
  outbox_path: string | null
  counts: { shots_promoted: number; shots_not_kept: number; files_promoted: number }
  message: string
}

/** `GET`, `POST` and `DELETE /api/session` (§4.10). */
export interface Session {
  /** Who is logged in. Null after a logout, and on a server with no login. */
  username: string | null
  /** False on a server that answers every request without a login. */
  login_required: boolean
}

/** The length a new password must have (§4.12). Characters are Unicode code points. */
export interface PasswordRules {
  min_characters: number
  max_characters: number
}

/** `GET /api/account`, and the answer to a password change (§4.12). */
export interface Account {
  /** Null on a server with no login. */
  username: string | null
  login_required: boolean
  /** Where the password that logs in comes from. Null on a server with no login. */
  password: {
    source: 'settings_file' | 'catalogue'
    /** When the catalogue's password was set. Null while the settings file's logs in. */
    changed_at: string | null
    /** `web` for a change on the Profile page, `reset-password` for the server's command. */
    changed_by: 'web' | 'reset-password' | null
  } | null
  password_rules: PasswordRules
}

/** What `POST /api/account/password` takes: the password that logs in now, and the new one twice. */
export interface PasswordChange {
  current: string
  new: string
  again: string
}

/** A server setting and the variable in the settings file that changes it. */
interface Setting<T> {
  value: T
  setting: string
}

/**
 * `GET /api/settings` (§4.13): each fact with the setting that changes it, null when the value
 * is fixed in image-roll. No secret is ever in it.
 */
export interface ServerSettings {
  version: string
  photos_root: Setting<string | null>
  immich_server: Setting<string | null> & {
    /** Whether Immich answered while the request waited. Null with no server set. */
    answered: boolean | null
    checked_at: string | null
  }
  immich_api_key: { set: boolean; setting: string }
  login_user: Setting<string | null>
  session: { idle_days: number; lifetime_days: number; setting: null }
  retention: { days: number; setting: null }
  docs_server: { set: boolean; link_base: string | null; settings: string[] }
}

export interface Health {
  status: string
  version: string
  dataset_ready: boolean
  /** The model files that are missing or the wrong size, by name (§4.1). Empty when all are there. */
  models_not_ready: string[]
  writes_in_progress: number
}

/**
 * The one shape every error has (§3). A refused login (`login_failed`, `login_held`) and a wrong
 * current password (`current_password_wrong`, §4.12) also carry the whole seconds until the
 * server takes the next login, and the failures in a row that start such a wait (§4.10).
 */
export interface ErrorBody {
  error: {
    code: string
    message: string
    hint: string | null
    retry_after_seconds?: number
    failures_before_wait?: number
  }
}

/**
 * The phases of a run (docs/api.md §4.11). An ingest goes `scanning`, then the check for files
 * an earlier roll may hold, then `copying`, `reading_metadata` and `saving`. The check is
 * `checksumming` until the card is read once and `checking` after it: the app takes both. An
 * analysis has `analysing` and a render `rendering`. All end `finished` or `failed`.
 */
export const PROGRESS_PHASES = [
  'scanning',
  'checksumming',
  'checking',
  'copying',
  'reading_metadata',
  'saving',
  'analysing',
  'rendering',
  'finished',
  'failed',
] as const
export type ProgressPhase = (typeof PROGRESS_PHASES)[number]

/** Why a run failed: what its command printed, and the phase it stopped in. */
export interface ProgressError {
  message: string
  hint: string | null
  phase: string
}

/**
 * One run of `image-roll ingest`, `analyse` or `render`, as `GET /api/progress` gives it.
 * The counts are for the current phase and are null where it counts nothing. An analysis
 * counts shots in `files_*`, a render RAW files. No screen shows a render yet.
 */
export interface ProgressRun {
  run_id: string
  kind: 'ingest' | 'analysis' | 'render'
  source_label: string | null
  source_path: string | null
  /** The roll's name once it is known. */
  roll: string | null
  started_at: string
  updated_at: string
  ended_at: string | null
  /** A string the app does not know is possible: a newer server may add a phase. */
  phase: ProgressPhase | (string & {})
  files_done: number | null
  files_total: number | null
  bytes_done: number | null
  bytes_total: number | null
  later_files: number
  later_bytes: number
  bytes_per_second: number | null
  files_per_second: number | null
  error: ProgressError | null
  /** A run that has not ended and whose record has not changed for 60 seconds. */
  stalled: boolean
  /** Whole seconds left, counted from the answer. Null until there is a rate. */
  eta_seconds: number | null
  /** Null for an analysis. True once the card script is done with the card. */
  card_removable: boolean | null
  /** Null for an analysis. True when the card script unmounts this card as the copy ends. */
  card_unmounts: boolean | null
}

/** A shot's state in the words of the screens, as search lists it (§4.14). */
export type FoundState = 'kept' | 'rejected' | 'not_viewed'

/** One shot `GET /api/search/shots` found (§4.14). */
export interface FoundShot {
  id: number
  roll: string
  key: string
  name: string
  frame: number
  shape: ShotShape
  capture_time: string | null
  make: string | null
  model: string | null
  /** The shot's analysis group, its place in its roll from 0, and how many shots it holds. Null without one. */
  group: { id: number; position: number; size: number } | null
  /** What its tile shows: "Blurry", "Soft", "Exact duplicate", … */
  reasons: string[]
  suggestion: Suggestion | null
  decision: Decision
  viewed: boolean
  outcome: Outcome | null
  state: FoundState
  /** The photo without its edit. */
  thumb_url: string | null
  /** As on the sheet's shot. A server from before them leaves it out. */
  edited_pictures?: EditedPictures | null
}

/** What `GET /api/search/shots` answers (§4.14). */
export interface ShotSearch {
  query: string
  /** The reason or state the query named, as the tile writes it, or null. */
  matched: string | null
  /** The roll searched, or null for every roll. */
  roll: string | null
  /** Every match in the roll searched. `shots` holds the first 200. */
  count: number
  /** The matches in every other roll, or null when every roll was searched. */
  other_rolls: number | null
  shots: FoundShot[]
}

/**
 * `ok`, no documentation server set, one that didn't answer, or a search a newer one took the
 * place of before it was sent (§4.15 item 7), which the panel drops as it drops an aborted one.
 */
export type DocsSearchState = 'ok' | 'not_set' | 'no_answer' | 'superseded'

/** One passage of image-roll's docs (§4.15). */
export interface Passage {
  title: string
  /** The headings over the passage, joined with " › ". */
  section: string
  path: string
  snippet: string
  /** The documentation web app's address of the doc at that section. */
  link: string
}

/** What `GET /api/search/docs` answers (§4.15). */
export interface DocsSearch {
  state: DocsSearchState
  passages: Passage[]
}

/** An image-roll doc the chat read for its answer (§4.16). */
export interface AskSource {
  source: string
  path: string
  link: string
}

/**
 * A `status` event of `POST /api/search/ask` (§4.16 item 3), as `api.ask` reports it once read
 * against its allowlist: the chat thinking, a search with the words it chose (null when they
 * did not come as short text), or an image-roll doc it reads.
 */
export type AskStep =
  | { step: 'thinking' }
  | { step: 'searching'; words: string | null }
  | { step: 'reading'; path: string }

/** The `answer` event of `POST /api/search/ask` (§4.16): markdown, whole, and its sources. */
export interface AskAnswer {
  answer: string
  sources: AskSource[]
}

/**
 * The tuning file's values (§4.8). The weights are one number of 0 or more per signal: only their
 * ratios count, since a shot's score is a weighted average. `blur_floor` runs 0 to 1. The last
 * three change the groups, so they take effect at the next analysis: the panel leaves them be.
 */
export interface Tuning {
  weights: Record<string, number>
  blur_floor: number
  burst_gap_seconds: number
  similar_distance: number
  look_alike_similarity: number
}

/** `GET /api/tuning` (§4.8): the stored values, a new dataset's, and the signals in their order. */
export interface TuningState {
  tuning: Tuning
  defaults: Tuning
  signals: string[]
}

/** What the panel changes and sends: the weights and the blur floor. */
export interface WeightValues {
  weights: Record<string, number>
  blur_floor: number
}

/**
 * The answer to `PUT /api/tuning` and `POST /api/tuning/preview` (§4.8): the tuning with the
 * values sent, whether it was written, and, when a roll was named, the roll ranked with it, as
 * `GET /api/rolls/{name}` gives it.
 */
export interface TuningResult extends Partial<RollDetail> {
  tuning: Tuning
  saved: boolean
}

/**
 * How a photo with a preset, or a preset, came out of the preset check (§4.19). Only the first
 * two are verdicts. `photo_missing` is a photo's alone.
 */
export const PRESET_STATES = [
  'passes',
  'fails',
  'waiting',
  'photo_missing',
  'chart_missing',
  'not_judged',
] as const
export type PresetState = (typeof PRESET_STATES)[number]

/** One kind of colour in a photo: its typical score, and which way image-roll is off. */
export interface PresetKind {
  name: string
  typical: number
  direction: string | null
}

/** The figures of one photo with one preset, and the key its pictures are asked for by. */
export interface PresetResult {
  key: string
  width: number
  height: number
  /** The two scores, on the one decimal they are judged on. */
  typical: number
  worst: number
  /** The share of the photo that was judged. */
  judged: number
  /** The shares of what was judged: within the first limit, up to the second, and over that. */
  within: number
  seen: number
  over: number
  kinds: PresetKind[]
  /** The place furthest off, in shares of the picture. */
  spot: { across: number; down: number; side: number; mean: number }
  /** The photo's own change before the LUT: exposure in stops, and contrast as a factor. */
  change: { stops: number; contrast: number }
}

export interface PresetPhoto {
  name: string
  state: PresetState
  /** Whether it fails by so much that its preset can't pass. */
  badly: boolean
  reason: string | null
  hint: string | null
  result: PresetResult | null
}

/** The three sliders that define a preset's look, each a whole number from -100 to 100. */
export interface PresetSliders {
  shadows: number
  midtone_contrast: number
  highlights: number
}

/**
 * How far of the way each photo's darkest tones go to black and its lightest to white, each a whole
 * number from 0, which is off, to 100 (ADR-0042).
 */
export interface PresetEndPoints {
  black_point: number
  white_point: number
}

/** One point of a preset's curve: the tone in and the tone out, whole numbers from 0 to 255. */
export type CurvePoint = [toneIn: number, toneOut: number]

/**
 * How a preset looks: its three sliders, its curve and its black and white points, saved together
 * (ADR-0041, ADR-0042). Null leaves the darkest or the lightest tone as it comes.
 */
export interface PresetLook extends PresetSliders, PresetEndPoints {
  darkest: number | null
  lightest: number | null
  /** At most 5. Tones in rise from one to the next, and tones out never fall. */
  points: CurvePoint[]
}

export interface Preset {
  id: string
  /** Null for the photos with no preset. */
  name: string | null
  state: PresetState
  /** Null while there is none. It can come before the last photo is judged. */
  verdict: 'passes' | 'fails' | null
  /** How many photos it is judged on, how many of them don't pass so far, and how many may. */
  count: number
  not_passing: number
  may_fail: number
  unjudged: number
  /** What is worth knowing about its chart, in whole sentences. */
  remarks: string[]
  /** Why it has no verdict and gets none: there whenever no photo of it waits any more. */
  reason: string | null
  hint: string | null
  /** As saved, or one that changes nothing. Null for the photos with no preset, which have none. */
  look: PresetLook | null
  photos: PresetPhoto[]
}

/**
 * The pictures of a result: both versions, image-roll's again as a small one, and the two masks
 * of the difference map. The reduced ones are for the view of all photos.
 */
export type PresetPicture =
  'ours' | 'lightroom' | 'ours-reduced' | 'lightroom-reduced' | 'small' | 'seen' | 'over'

/** What the check judged by. The page has no limit of its own. */
export interface PresetLimits {
  typical: number
  worst: number
  /** A photo over one of these fails badly. */
  badly: { typical: number; worst: number }
  /** One photo in this many may fail. */
  one_in: number
}

/** `GET /api/presets` (§4.19). `presets` is empty before the first check. */
export interface PresetCheck {
  folder: string
  /** What the check does now, or null when none runs. */
  running: 'rendering' | 'fitting' | 'judging' | null
  finished_at: string | null
  /** Why the last check ended before it was done. */
  stopped: { message: string; hint: string | null } | null
  limits: PresetLimits
  presets: Preset[]
}
