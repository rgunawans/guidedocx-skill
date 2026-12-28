<template>
  <aside>
    <router-link to="/assets">Assets</router-link>
    <router-link v-if="hasRole('admin')" to="/login">Switch User</router-link>
  </aside>
</template>
