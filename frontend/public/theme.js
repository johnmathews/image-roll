// Sets the remembered theme before the first paint, so a light-theme reviewer never sees a dark
// flash. A file of its own, loaded from index.html, so a strict script policy still allows it.
// The key and the values are src/composables/theme.ts's (src/__tests__/theme.spec.ts holds
// the two together).
try {
  var remembered = localStorage.getItem('image-roll-theme')
  if (remembered === 'light' || remembered === 'dark') {
    document.documentElement.setAttribute('data-theme', remembered)
  }
} catch {
  // Storage is off. The page keeps the dark theme index.html names.
}
