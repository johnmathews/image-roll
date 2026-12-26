/**
 * The state of a card copy, from the runs `GET /api/progress` gives (docs/api.md §4.11), for
 * the band at the top of every screen (components/CardProgress/README.md, docs/frontend.md §11).
 *
 * The band follows the newest ingest. Its analysis is the analysis of its roll, or one that
 * started after it ended: the card script ingests, unmounts the card, then analyses, and the
 * server joins the two the same way for `card_removable`. An analysis with no ingest is about no
 * card and makes no band.
 */
import type { ProgressError, ProgressRun } from '@/api/types'

/**
 * The command that shows why a run stalled: the card script runs the ingest and the analysis
 * in the unit `image-roll-ingest@<device>` (docs/runbook.md). A command, so its quotes are the
 * shell's and it is not in `copy.ts`.
 */
export const LOG_COMMAND = "journalctl -u 'image-roll-ingest@*' -n 20"

/** The ingest's steps, in order. `checking` stands for `checksumming` too. */
export type CardStep = 'scanning' | 'checking' | 'copying' | 'reading_metadata' | 'saving'

const STEPS: Record<string, CardStep> = {
  scanning: 'scanning',
  checksumming: 'checking',
  checking: 'checking',
  copying: 'copying',
  reading_metadata: 'reading_metadata',
  saving: 'saving',
}

export interface Figures {
  done: number
  total: number
}

export type CardView =
  /** The ingest is under way. `bar` is the share of the card copied, from 0 to 100. */
  | {
      state: 'step'
      runId: string
      step: CardStep
      bar: number
      files: Figures | null
      bytes: Figures | null
      speed: number | null
      eta: number | null
      /** The card script unmounts this card as the copy ends. Nothing does for any other card. */
      unmounts: boolean
      stalled: boolean
      updatedAt: string
    }
  /** The ingest finished with a roll, and its analysis has not started yet. */
  | { state: 'saved'; runId: string; roll: string }
  /** The analysis of the card's roll is under way. `bar` is the share of shots analysed. */
  | {
      state: 'analysing'
      runId: string
      roll: string | null
      removable: boolean
      bar: number
      shots: Figures | null
      eta: number | null
      stalled: boolean
      updatedAt: string
    }
  /** The roll is analysed and ready for review. */
  | { state: 'ready'; runId: string; roll: string; removable: boolean }
  /** The ingest found no new file and made no roll. */
  | { state: 'nothing_new'; runId: string; removable: boolean }
  /** The ingest or its analysis failed. */
  | {
      state: 'failed'
      runId: string
      kind: 'ingest' | 'analysis'
      roll: string | null
      removable: boolean
      error: ProgressError
    }

const figures = (done: number | null, total: number | null): Figures | null =>
  done === null || total === null ? null : { done, total }

/** A share from 0 to 100. Nothing to do counts as done. */
const share = (part: Figures | null): number =>
  part === null || part.total <= 0 ? 0 : Math.min(100, Math.max(0, (part.done / part.total) * 100))

const ended = (run: ProgressRun): boolean => run.phase === 'finished' || run.phase === 'failed'

/** The analysis of an ingest's roll, or one that started after the ingest ended. */
function analysisOf(ingest: ProgressRun, runs: readonly ProgressRun[]): ProgressRun | null {
  const analyses = runs.filter((run) => run.kind === 'analysis')
  const ofRoll = analyses.filter((run) => ingest.roll !== null && run.roll === ingest.roll)
  const after = analyses.filter(
    (run) => ingest.ended_at !== null && Date.parse(run.started_at) >= Date.parse(ingest.ended_at),
  )
  return ofRoll.at(-1) ?? after.at(-1) ?? null
}

/** The newest ingest: the runs come oldest first, and are sorted again in case. */
function newestIngest(runs: readonly ProgressRun[]): ProgressRun | null {
  const ingests = runs
    .filter((run) => run.kind === 'ingest')
    .sort((a, b) => Date.parse(a.started_at) - Date.parse(b.started_at))
  return ingests.at(-1) ?? null
}

/** The band's state, or null when there is no card copy to show. */
export function cardView(runs: readonly ProgressRun[]): CardView | null {
  const ingest = newestIngest(runs)
  if (ingest === null) return null
  const runId = ingest.run_id
  const removable = ingest.card_removable === true

  if (ingest.phase === 'failed') {
    return ingest.error === null
      ? null
      : {
          state: 'failed',
          runId,
          kind: 'ingest',
          roll: ingest.roll,
          removable,
          error: ingest.error,
        }
  }
  if (ingest.phase !== 'finished') {
    const step = STEPS[ingest.phase]
    if (step === undefined) return null
    const files = figures(ingest.files_done, ingest.files_total)
    const copying = step === 'copying'
    const bytes = copying ? figures(ingest.bytes_done, ingest.bytes_total) : null
    const full = step === 'reading_metadata' || step === 'saving'
    return {
      state: 'step',
      runId,
      step,
      bar: full ? 100 : copying ? share(bytes) : 0,
      files: step === 'scanning' || step === 'saving' ? null : files,
      bytes,
      speed: copying ? ingest.bytes_per_second : null,
      eta: ingest.eta_seconds,
      unmounts: ingest.card_unmounts === true,
      stalled: ingest.stalled,
      updatedAt: ingest.updated_at,
    }
  }
  if (ingest.roll === null) return { state: 'nothing_new', runId, removable }

  const analysis = analysisOf(ingest, runs)
  if (analysis === null) return { state: 'saved', runId, roll: ingest.roll }
  if (analysis.phase === 'finished') return { state: 'ready', runId, roll: ingest.roll, removable }
  if (analysis.phase === 'failed') {
    return analysis.error === null
      ? null
      : {
          state: 'failed',
          runId,
          kind: 'analysis',
          roll: ingest.roll,
          removable,
          error: analysis.error,
        }
  }
  if (analysis.phase !== 'analysing') return null
  const shots = figures(analysis.files_done, analysis.files_total)
  return {
    state: 'analysing',
    runId,
    roll: ingest.roll,
    removable,
    bar: share(shots),
    shots,
    eta: analysis.eta_seconds,
    stalled: analysis.stalled,
    updatedAt: analysis.updated_at,
  }
}

/**
 * True while the server's answer will change soon: a run has not ended, or an ingest has
 * finished and waits for its analysis to free the card. The store asks more often then.
 */
export function isActive(runs: readonly ProgressRun[]): boolean {
  return runs.some(
    (run) =>
      !ended(run) ||
      (run.kind === 'ingest' &&
        run.phase === 'finished' &&
        run.roll !== null &&
        run.card_removable !== true),
  )
}

/** The figures of each roll whose analysis is running, for the roll list. */
export function analysingRolls(runs: readonly ProgressRun[]): Record<string, Figures> {
  const found: Record<string, Figures> = {}
  for (const run of runs) {
    const shots = figures(run.files_done, run.files_total)
    if (run.kind === 'analysis' && run.phase === 'analysing' && run.roll !== null && shots) {
      found[run.roll] = shots
    }
  }
  return found
}
