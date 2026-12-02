import { createApp } from "vue";
import App from "./App.vue";
import { createAppRouter } from "./router";
import "vue-sonner/style.css";
import "./style.css";

createApp(App).use(createAppRouter()).mount("#app");
