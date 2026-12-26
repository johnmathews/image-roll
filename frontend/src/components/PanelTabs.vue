<script setup lang="ts" generic="T extends string">
/**
 * The parts of a panel, one at a time (components/PanelTabs/README.md): a row of tabs of one
 * width, and under it what the chosen one holds, in a slot with its name. The arrows go from tab
 * to tab and show each at once. Reka UI's Tabs has the roles and the keys.
 */
import { TabsContent, TabsList, TabsRoot, TabsTrigger } from 'reka-ui'

defineProps<{
  label: string
  tabs: Partial<Record<T, string>>
  /** Five tabs on a phone are as wide as their words. */
  many?: boolean
  /** The classes of the box that holds the chosen part, for a panel where it scrolls. */
  part?: string
  /** True while nothing in the part takes the focus. The box does then, so its keys can scroll it. */
  still?: boolean
}>()
const chosen = defineModel<T>({ required: true })
</script>

<template>
  <TabsRoot v-model="chosen" class="contents" data-part="tabs">
    <TabsList
      class="grid flex-none grid-flow-col gap-1"
      :class="many ? 'auto-cols-auto' : 'auto-cols-fr'"
      :aria-label="label"
      :loop="true"
      data-part="tab-list"
    >
      <TabsTrigger
        v-for="(words, tab) in tabs"
        :key="tab"
        :value="tab"
        class="label border-control-border hover:bg-tile aria-selected:bg-tile aria-selected:border-ink text-ink relative h-7 cursor-pointer rounded-sm border bg-transparent p-0 max-sm:h-9 max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-[5px]"
      >
        {{ words }}
      </TabsTrigger>
    </TabsList>
    <!-- What a tab shows mostly has something that takes the focus, so the box itself does not. -->
    <TabsContent
      v-for="(_, tab) in tabs"
      :key="tab"
      :value="tab"
      :tabindex="still ? 0 : -1"
      class="min-w-0"
      :class="part"
    >
      <slot :name="tab" />
    </TabsContent>
  </TabsRoot>
</template>
