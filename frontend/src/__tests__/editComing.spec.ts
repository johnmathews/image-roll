import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import ComingButton from '@/components/ComingButton.vue'
import { sayEditComing } from '@/composables/editComing'
import * as copy from '@/lib/copy'
import { useSheetStore } from '@/stores/sheet'

describe('Edit, shown as coming', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('says that Edit is coming, with no Undo', () => {
    const sheet = useSheetStore()
    sayEditComing()
    expect(sheet.toast).toMatchObject({ text: 'Edit is coming. Nothing changed.', undo: false })
    expect(copy.edit.message).toBe('Edit is coming. Nothing changed.')
  })

  it('shows a new toast for each press, so the 8 seconds start again', () => {
    const sheet = useSheetStore()
    sayEditComing()
    const first = sheet.toast!.id
    sayEditComing()
    expect(sheet.toast!.id).not.toBe(first)
  })

  it('draws a control that is aria-disabled and never disabled, so it keeps focus', () => {
    const button = mount(ComingButton, { slots: { default: 'Edit shot' } })
    const element = button.get('button')
    expect(element.attributes('aria-disabled')).toBe('true')
    expect(element.attributes('disabled')).toBeUndefined()
    expect(element.attributes('aria-describedby')).toBeTruthy()
    expect(button.text()).toContain('Edit is coming.')
  })

  it('emits a press and does nothing else', async () => {
    const button = mount(ComingButton, { slots: { default: 'Edit shot' } })
    await button.get('button').trigger('click')
    expect(button.emitted('press')).toHaveLength(1)
  })
})
