<script setup lang="ts">
import { Moon, Sun } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { useTheme } from "@/composables/useTheme";

const { theme, toggleTheme } = useTheme();
</script>

<template>
  <Button
    variant="ghost"
    size="icon"
    :aria-label="theme === 'dark' ? 'Switch to the light theme' : 'Switch to the dark theme'"
    @click="toggleTheme"
  >
    <Sun v-if="theme === 'dark'" />
    <Moon v-else />
  </Button>
</template>
