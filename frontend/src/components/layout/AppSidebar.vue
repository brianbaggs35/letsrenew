<script setup lang="ts">
import { LogOut, ShieldCheck } from "@lucide/vue";
import { useRoute } from "vue-router";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
} from "@/components/ui/sidebar";
import { isCurrent, navigation } from "@/navigation";

defineEmits<{ signOut: [] }>();

const route = useRoute();
</script>

<template>
  <Sidebar collapsible="icon">
    <nav aria-label="Main" class="contents">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" as-child tooltip="LetsRenew">
              <RouterLink to="/">
                <span
                  class="bg-primary text-primary-foreground grid size-8 shrink-0 place-items-center rounded-lg shadow-sm"
                >
                  <ShieldCheck class="size-5" aria-hidden="true" />
                </span>
                <span class="text-base font-semibold tracking-tight">LetsRenew</span>
              </RouterLink>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel>Manage</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              <SidebarMenuItem v-for="item in navigation" :key="item.to">
                <SidebarMenuButton
                  as-child
                  :is-active="isCurrent(item, route.path)"
                  :tooltip="item.label"
                >
                  <RouterLink
                    :to="item.to"
                    :aria-current="isCurrent(item, route.path) ? 'page' : undefined"
                  >
                    <component :is="item.icon" aria-hidden="true" />
                    <span>{{ item.label }}</span>
                  </RouterLink>
                </SidebarMenuButton>
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton tooltip="Sign out" @click="$emit('signOut')">
              <LogOut aria-hidden="true" />
              <span>Sign out</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
    </nav>
    <SidebarRail />
  </Sidebar>
</template>
