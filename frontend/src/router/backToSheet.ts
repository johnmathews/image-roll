/**
 * Back to a roll's contact sheet, as Esc goes from the shot view and G from the shot view and
 * the large view (docs/frontend.md §5, call 88). The sheet's address is reused when it is the one
 * before this, so the browser's Back does not return to the shot; otherwise it replaces this one.
 * The sheet keeps the same shot focused: the store holds it.
 *
 * Answers once the sheet is on screen, so a G place pressed meanwhile goes on from there.
 */
import type { Router } from 'vue-router'

export function backToSheet(router: Router, name: string): Promise<void> {
  const sheetPath = router.resolve({ name: 'sheet', params: { name } }).fullPath
  if (window.history.state?.back === sheetPath) {
    return new Promise((arrived) => {
      const stop = router.afterEach(() => {
        stop()
        arrived()
      })
      router.back()
    })
  }
  return router.replace(sheetPath).then(() => undefined)
}
