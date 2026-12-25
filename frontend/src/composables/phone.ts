/** Whether the window is as narrow as a phone, where the photo pages have another order. */
import { type Ref, onBeforeUnmount, onMounted, ref } from 'vue'

const PHONE = '(max-width: 639px)'

export function usePhone(): Ref<boolean> {
  const phone = ref(false)
  let query: MediaQueryList | null = null
  const read = (): void => {
    phone.value = query?.matches ?? false
  }
  onMounted(() => {
    // jsdom has no matchMedia.
    if (typeof window.matchMedia !== 'function') return
    query = window.matchMedia(PHONE)
    read()
    query.addEventListener('change', read)
  })
  onBeforeUnmount(() => query?.removeEventListener('change', read))
  return phone
}
