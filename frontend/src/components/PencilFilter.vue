<script setup lang="ts">
/**
 * The wax texture of every pencil mark, declared once per page (components/PencilMark/README.md:
 * one filter per mark is slow on a sheet of a hundred shots). PencilMark points at it by id.
 */
import { WAX_FILTER } from '@/lib/pencil'
</script>

<template>
  <svg width="0" height="0" class="absolute" aria-hidden="true" focusable="false">
    <defs>
      <filter :id="WAX_FILTER" x="-5%" y="-5%" width="110%" height="110%">
        <feTurbulence
          type="fractalNoise"
          baseFrequency=".8"
          numOctaves="2"
          seed="9"
          result="noise"
        />
        <feDisplacementMap
          in="SourceGraphic"
          in2="noise"
          scale="2.4"
          xChannelSelector="R"
          yChannelSelector="G"
        />
      </filter>
    </defs>
  </svg>
</template>
