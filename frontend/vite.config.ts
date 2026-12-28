// 将前端编译成静态文件，正式启动仅需一个后端进程
import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
export default defineConfig({
  plugins: [vue()],
  build: {
    // 与仍在运行的旧版静态资源分开，保留旧页签
    outDir: "dist-next",
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("node_modules/zrender")) return "canvas";
          if (id.includes("node_modules/echarts")) return "charts";
        },
      },
    },
  },
});
