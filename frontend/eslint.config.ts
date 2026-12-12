import { globalIgnores } from 'eslint/config'
import { defineConfigWithVueTs, vueTsConfigs } from '@vue/eslint-config-typescript'
import pluginVue from 'eslint-plugin-vue'
import pluginVueA11y from 'eslint-plugin-vuejs-accessibility'

export default defineConfigWithVueTs(
  {
    name: 'app/files-to-lint',
    files: ['**/*.{ts,mts,tsx,vue}'],
  },

  globalIgnores(['**/dist/**', '**/coverage/**', '**/test-results/**', '**/playwright-report/**']),

  pluginVue.configs['flat/essential'],
  ...pluginVueA11y.configs['flat/recommended'],

  {
    name: 'app/rules',
    files: ['**/*.vue'],
    rules: {
      // A control nested inside its <label> is valid HTML. The rule's default wants both.
      'vuejs-accessibility/label-has-for': ['error', { required: { some: ['nesting', 'id'] } }],
      // Data never reaches the page as HTML.
      'vue/no-v-html': 'error',
    },
  },

  vueTsConfigs.recommended,
)
